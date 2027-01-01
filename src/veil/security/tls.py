# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local HTTPS: a private certificate authority and a certificate for this computer."""

from __future__ import annotations

import datetime
import hashlib
import ipaddress
import json
import secrets
import ssl
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import write_private
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric.types import CertificateIssuerPrivateKeyTypes

AUTHORITY_DAYS = 3650
# Browsers accept shorter and shorter times from public authorities: 200 days since March 2026, and 100 days from March 2027.
# Private ones like this are still free to choose, but a change of a browser must not lock anybody out. Veil renews it anyway.
CERTIFICATE_DAYS = 90
RENEW_BEFORE = datetime.timedelta(days=30)
MAX_ADDRESSES = 16
MAX_PEM = 64 * 1024
_AUTHORITY = "tls/authority"
_CERTIFICATE = "tls/certificate"
_CUSTOM = "tls/custom"

# The authority can only vouch for private addresses and local names. Even if its
# key were stolen, nobody could use it to imitate a website on the internet.
_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
                  "100.64.0.0/10", "::1/128", "fc00::/7", "fe80::/10")
)  # fmt: skip
_DOMAINS = ("localhost", "local", "lan", "internal", "home.arpa")

Now = Callable[[], datetime.datetime]


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def can_vouch_for(name: str, computer: str) -> bool:
    """Tell whether the authority may issue a certificate for this address or name."""
    if ip := _address(name):
        return any(ip in network for network in _NETWORKS if network.version == ip.version)
    return name == computer or any(name == domain or name.endswith(f".{domain}") for domain in _DOMAINS)


class CertificateManager:
    """Creates, renews and serves the certificates. Private keys never leave this class."""

    def __init__(
        self, store: SecretStore, folder: Path, names: Callable[[], Iterable[str]], now: Now = _now
    ) -> None:
        self._store = store
        self._folder = folder
        self._names = names
        self._now = now
        self._lock = threading.RLock()
        self._context: ssl.SSLContext | None = None
        self._covered: list[str] = []
        self._until = datetime.datetime.min.replace(tzinfo=datetime.UTC)
        self._custom_names: list[str] | None = None

    # --- Storage ---

    def _load(self, name: str) -> dict[str, Any] | None:
        text = self._store.get(name)
        return json.loads(text) if text else None

    # --- Authority ---

    def _authority(self) -> dict[str, Any]:
        from cryptography import x509

        with self._lock:
            stored = self._load(_AUTHORITY)
            if stored:
                certificate = x509.load_pem_x509_certificate(stored["certificate"].encode())
                if self._now() < certificate.not_valid_after_utc - RENEW_BEFORE:
                    return stored
            stored = self._new_authority()
            self._store.set(_AUTHORITY, json.dumps(stored))
            self._store.set(_CERTIFICATE, "")
            self._context = None
            return stored

    def _new_authority(self) -> dict[str, Any]:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        key = ec.generate_private_key(ec.SECP256R1())
        # The random part tells the authorities of two computers apart.
        title = t("Veil local certificate {upper}", upper=secrets.token_hex(3).upper())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, title)])
        computer = next((item for item in self._names() if "." not in item), "localhost")
        allowed: list[x509.GeneralName] = [
            x509.DNSName(item) for item in dict.fromkeys((*_DOMAINS, computer))
        ]
        allowed += [x509.IPAddress(network) for network in _NETWORKS]
        identifier = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
        now = self._now()
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=AUTHORITY_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(_key_usage(authority=True), critical=True)
            .add_extension(x509.NameConstraints(allowed, None), critical=True)
            .add_extension(identifier, critical=False)
            .sign(key, hashes.SHA256())
        )
        return {"certificate": _pem(certificate), "key": _key_pem(key), "computer": computer}

    def authority_pem(self) -> bytes:
        """Return the public certificate that other devices have to trust."""
        return str(self._authority()["certificate"]).encode("ascii")

    def fingerprint(self) -> str:
        """Return the fingerprint for comparing two screens."""
        digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.authority_pem().decode("ascii"))).hexdigest()
        return ":".join(digest[n : n + 2].upper() for n in range(0, len(digest), 2))

    # --- Certificate of this computer ---

    def context(self, address: str) -> ssl.SSLContext:
        """Return the settings for a connection that arrived on ``address``.

        This is where a changed network address is noticed, so nothing has to
        watch the network. It may take a moment and must not run on the event loop.
        """
        ip = _address(address)
        wanted = str(ip) if ip else address
        with self._lock:
            if self._context is None or not self._is_current(wanted):
                self._context = self._prepare(wanted)
            return self._context

    def is_ready(self, address: str) -> bool:
        """Tell whether ``context`` would answer at once."""
        ip = _address(address)
        return self._context is not None and self._is_current(str(ip) if ip else address)

    def _is_current(self, wanted: str) -> bool:
        return self._now() < self._until and wanted in self._covered

    def _prepare(self, wanted: str) -> ssl.SSLContext:
        from cryptography import x509

        authority = self._authority()
        stored = self._load(_CERTIFICATE)
        names = self._wanted_names(authority["computer"], wanted, stored["names"] if stored else [])
        if stored is not None:
            known = x509.load_pem_x509_certificate(stored["certificate"].encode())
            until = known.not_valid_after_utc
            # Older versions of Veil made certificates for a year.
            too_long = until - known.not_valid_before_utc > datetime.timedelta(days=CERTIFICATE_DAYS)
            if too_long or self._now() >= until - RENEW_BEFORE or not set(names) <= set(stored["names"]):
                stored = None
        if stored is None:
            stored = self._issue(authority, names)
            self._store.set(_CERTIFICATE, json.dumps(stored))
            until = x509.load_pem_x509_certificate(stored["certificate"].encode()).not_valid_after_utc
        self._until = until - RENEW_BEFORE
        # An address the authority must not vouch for still gets an answer, with a browser warning.
        self._covered = [*stored["names"], wanted]
        context = self._server_context(stored["certificate"] + authority["certificate"], stored["key"])
        custom = self._load(_CUSTOM)
        if custom:
            special = self._server_context(custom["certificate"], custom["key"])

            def choose(
                connection: ssl.SSLSocket | ssl.SSLObject, name: str | None, _: ssl.SSLContext
            ) -> None:
                if name and matches(name, custom["names"]):
                    connection.context = special

            context.sni_callback = choose
        return context

    def _wanted_names(self, computer: str, wanted: str, before: list[str]) -> list[str]:
        """Keep earlier addresses, so that a computer in two networks has one certificate."""
        fixed = ["localhost", "127.0.0.1", "::1", *self._names()]
        others = [name for name in before if name not in fixed and name != wanted]
        names = dict.fromkeys([*fixed, wanted, *others[: MAX_ADDRESSES - 1]])
        return [name for name in names if can_vouch_for(name, computer)]

    def _issue(self, authority: dict[str, Any], names: list[str]) -> dict[str, Any]:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

        issuer = x509.load_pem_x509_certificate(authority["certificate"].encode())
        issuer_key: Any = serialization.load_pem_private_key(authority["key"].encode(), None)
        key = ec.generate_private_key(ec.SECP256R1())
        now = self._now()
        ips = {name: _address(name) for name in names}
        covered = [x509.IPAddress(ip) if ip else x509.DNSName(name) for name, ip in ips.items()]
        certificate = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Veil")]))
            .issuer_name(issuer.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=CERTIFICATE_DAYS - 1))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_key_usage(authority=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName(covered), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False
            )
            .sign(issuer_key, hashes.SHA256())
        )
        return {"certificate": _pem(certificate), "key": _key_pem(key), "names": names}

    def _server_context(self, certificates: str, key: str) -> ssl.SSLContext:
        """Python reads keys only from files, so the file is encrypted and deleted at once."""
        from cryptography.hazmat.primitives import serialization

        password = secrets.token_hex(32)
        encrypted = serialization.load_pem_private_key(key.encode(), None).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password.encode()),
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.set_alpn_protocols(["http/1.1"])
        file = self._folder / f"tls-{secrets.token_hex(8)}.pem"
        try:
            write_private(file, certificates.encode() + encrypted)
            context.load_cert_chain(file, password=password)
        finally:
            file.unlink(missing_ok=True)
        return context

    # --- A certificate of the user ---

    def use_custom(self, certificates: str, key: str) -> list[str]:
        """Serve the user's own certificate for the names it contains."""
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        if max(len(certificates), len(key)) > MAX_PEM:
            raise Problem("These files are too large for a certificate.")
        try:
            certificate = x509.load_pem_x509_certificates(certificates.encode())[0]
            private = serialization.load_pem_private_key(key.encode(), None)
        except TypeError:
            raise Problem("The private key has a password. Please export it without one.") from None
        except Exception:
            raise Problem("Veil could not read the certificate or its private key (PEM files).") from None
        spki = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        if private.public_key().public_bytes(*spki) != certificate.public_key().public_bytes(*spki):
            raise Problem("The certificate and the private key do not belong together.")
        if self._now() >= certificate.not_valid_after_utc:
            raise Problem("This certificate has expired.")
        try:
            extension = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            names = [name.lower() for name in extension.value.get_values_for_type(x509.DNSName)]
        except x509.ExtensionNotFound:
            names = []
        if not names:
            raise Problem("This certificate contains no host name.")
        plain = private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode("ascii")
        with self._lock:
            try:
                self._server_context(certificates, plain)
            except ssl.SSLError:
                raise Problem("This certificate cannot be used for a website.") from None
            self._store.set(_CUSTOM, json.dumps({"certificate": certificates, "key": plain, "names": names}))
            self._context, self._custom_names = None, names
        return names

    def remove_custom(self) -> None:
        with self._lock:
            self._store.set(_CUSTOM, "")
            self._context, self._custom_names = None, []

    def custom_names(self) -> list[str]:
        with self._lock:
            if self._custom_names is None:
                custom = self._load(_CUSTOM)
                self._custom_names = list(custom["names"]) if custom else []
            return self._custom_names


def matches(name: str, patterns: Iterable[str]) -> bool:
    """Compare a host name with the names of a certificate, such as ``*.example.org``."""
    parent = name.lower().partition(".")[2]
    return any(name.lower() == item or (item.startswith("*.") and parent == item[2:]) for item in patterns)


def _key_usage(*, authority: bool) -> x509.KeyUsage:
    from cryptography import x509

    return x509.KeyUsage(
        digital_signature=not authority, key_cert_sign=authority, crl_sign=authority,
        content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
        encipher_only=False, decipher_only=False,
    )  # fmt: skip


def _pem(certificate: x509.Certificate) -> str:
    from cryptography.hazmat.primitives import serialization

    return certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")


def _key_pem(key: CertificateIssuerPrivateKeyTypes) -> str:
    from cryptography.hazmat.primitives import serialization

    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("ascii")
