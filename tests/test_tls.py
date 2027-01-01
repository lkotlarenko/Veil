# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import datetime
import os
import ssl
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from veil import network
from veil.core.database import Database
from veil.core.errors import Problem
from veil.security import secrets, tls
from veil.security.secrets import FileKeeper, SecretStore
from veil.security.tls import CertificateManager, can_vouch_for, matches


class Setup:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.now = datetime.datetime.now(datetime.UTC)
        self.database = Database(folder / "veil.db")
        self.database.migrate({"secrets": secrets.MIGRATIONS})
        self.store = SecretStore(self.database, [FileKeeper(folder)])
        self.manager = self.restart()

    def restart(self) -> CertificateManager:
        self.manager = CertificateManager(
            self.store, self.folder, lambda: ["veilbox", "veilbox.local"], lambda: self.now
        )
        return self.manager

    def names(self) -> set[str]:
        stored = self.manager._load("tls/certificate")
        assert stored is not None
        certificate = x509.load_pem_x509_certificate(stored["certificate"].encode())
        names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        return {str(name.value) for name in names}


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    value = Setup(tmp_path)
    yield value
    value.database.close()


def handshake(server: ssl.SSLContext, trusted: bytes, name: str) -> str:
    """Connect like a browser that trusts ``trusted``. Return the TLS version."""
    client = ssl.create_default_context(cadata=trusted.decode())
    to_server, to_client = ssl.MemoryBIO(), ssl.MemoryBIO()
    browser = client.wrap_bio(to_client, to_server, server_hostname=name)
    veil = server.wrap_bio(to_server, to_client, server_side=True)
    for _ in range(4):
        for side in (browser, veil):
            try:
                side.do_handshake()
            except ssl.SSLWantReadError:
                pass
    return str(browser.version())


def test_browsers_that_trust_the_authority_accept_every_local_name(setup: Setup) -> None:
    context = setup.manager.context("192.168.1.5")
    trusted = setup.manager.authority_pem()
    for name in ("127.0.0.1", "::1", "localhost", "192.168.1.5", "veilbox", "veilbox.local"):
        assert handshake(context, trusted, name).startswith("TLSv1."), name
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(context, trusted, "192.168.1.6")


def test_a_new_network_address_gets_a_new_certificate_but_the_same_authority(setup: Setup) -> None:
    setup.manager.context("192.168.1.5")
    trusted = setup.manager.authority_pem()
    assert setup.manager.is_ready("192.168.1.5")
    assert not setup.manager.is_ready("10.0.0.7")
    context = setup.manager.context("10.0.0.7")
    assert setup.names() >= {"10.0.0.7", "192.168.1.5"}, "both networks keep working"
    handshake(context, trusted, "10.0.0.7")
    assert setup.manager.authority_pem() == trusted, "devices must not have to trust Veil again"


def test_the_number_of_addresses_is_limited(setup: Setup) -> None:
    for number in range(tls.MAX_ADDRESSES + 10):
        setup.manager.context(f"10.0.0.{number + 1}")
    addresses = [name for name in setup.names() if name.startswith("10.")]
    assert len(addresses) == tls.MAX_ADDRESSES


def test_certificates_survive_a_restart_and_are_renewed_in_time(setup: Setup) -> None:
    setup.manager.context("192.168.1.5")
    trusted = setup.manager.authority_pem()
    first = setup.manager._load("tls/certificate")
    setup.restart().context("192.168.1.5")
    assert setup.manager._load("tls/certificate") == first
    setup.now += datetime.timedelta(days=tls.CERTIFICATE_DAYS - 20)
    assert not setup.manager.is_ready("192.168.1.5")
    setup.manager.context("192.168.1.5")
    assert setup.manager._load("tls/certificate") != first
    assert setup.manager.authority_pem() == trusted
    setup.now += datetime.timedelta(days=tls.AUTHORITY_DAYS)
    assert setup.manager.authority_pem() != trusted


def test_a_certificate_of_an_older_version_gets_a_short_life(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Certificates for 397 days could be refused by a browser one day. They are replaced, and no device has to do anything."""
    monkeypatch.setattr(tls, "CERTIFICATE_DAYS", 397)
    setup.manager.context("192.168.1.5")
    trusted, old = setup.manager.authority_pem(), setup.manager._load("tls/certificate")
    monkeypatch.undo()
    handshake(setup.restart().context("192.168.1.5"), trusted, "192.168.1.5")
    new = setup.manager._load("tls/certificate")
    assert new != old and setup.manager.authority_pem() == trusted
    setup.restart().context("192.168.1.5")
    assert setup.manager._load("tls/certificate") == new, "once is enough"


def test_private_keys_are_never_stored_readable(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[bytes, int]] = []
    real_load = ssl.SSLContext.load_cert_chain

    def load(self: ssl.SSLContext, certfile: Path, *args: object, **kwargs: object) -> None:
        seen.append((certfile.read_bytes(), stat.S_IMODE(certfile.stat().st_mode)))
        real_load(self, certfile, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ssl.SSLContext, "load_cert_chain", load)
    setup.manager.context("127.0.0.1")
    ((content, mode),) = seen
    assert content.count(b"PRIVATE KEY") == content.count(b"ENCRYPTED PRIVATE KEY") == 2
    assert os.name != "posix" or mode == 0o600
    left = {file.name for file in setup.folder.iterdir()}
    assert not any(name.startswith("tls-") for name in left), left
    assert b"PRIVATE KEY" not in b"".join(file.read_bytes() for file in setup.folder.iterdir())
    assert b"PRIVATE KEY" not in setup.manager.authority_pem()


def test_a_stolen_authority_cannot_vouch_for_public_websites(setup: Setup) -> None:
    for name in ("bank.example", "8.8.8.8", "localhost.evil.example", "otherbox"):
        assert not can_vouch_for(name, "veilbox"), name
    authority = setup.manager._authority()
    forged = setup.manager._issue(authority, ["bank.example"])
    context = setup.manager._server_context(forged["certificate"], forged["key"])
    with pytest.raises(ssl.SSLCertVerificationError, match="permitted subtree"):
        handshake(context, setup.manager.authority_pem(), "bank.example")


def own_certificate(name: str, days: int = 90) -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    title = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Own")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder().subject_name(title).issuer_name(title).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - datetime.timedelta(days=100))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return certificate.public_bytes(serialization.Encoding.PEM).decode(), private.decode()


def test_an_own_certificate_is_used_for_its_names_only(setup: Setup) -> None:
    certificate, key = own_certificate("*.home.example")
    assert setup.manager.use_custom(certificate, key) == ["*.home.example"]
    context = setup.manager.context("192.168.1.5")
    handshake(context, certificate.encode(), "veil.home.example")
    handshake(context, setup.manager.authority_pem(), "192.168.1.5")
    assert setup.restart().custom_names() == ["*.home.example"]
    setup.manager.remove_custom()
    assert setup.manager.custom_names() == []
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(setup.manager.context("192.168.1.5"), certificate.encode(), "veil.home.example")


def test_unusable_own_certificates_are_explained(setup: Setup) -> None:
    certificate, _key = own_certificate("a.example")
    other_key = own_certificate("a.example")[1]
    expired = own_certificate("a.example", days=-1)
    for values, message in (
        ((certificate, other_key), "belong together"), (expired, "expired"), (("x", "y"), "could not read"),
        ((certificate, "x" * 100_000), "too large"),
    ):  # fmt: skip
        with pytest.raises(Problem, match=message) as problem:
            setup.manager.use_custom(*values)
        assert "PRIVATE" not in str(problem.value)
    assert setup.manager.custom_names() == []


def test_wildcards_cover_one_level() -> None:
    assert matches("A.home.example", ["*.home.example"])
    for name in ("home.example", "a.b.home.example", "ahome.example"):
        assert not matches(name, ["*.home.example"]), name


def test_the_certificate_covers_every_address_of_this_computer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A phone that accepted it once is not asked again when it arrives under another address."""
    addresses = ["192.168.1.5", "10.0.0.7"]
    monkeypatch.setattr(network, "network_addresses", lambda: addresses)
    setup = Setup(tmp_path)
    setup.manager = CertificateManager(setup.store, tmp_path, network.known_as, lambda: setup.now)
    context = setup.manager.context("127.0.0.1")
    trusted = setup.manager.authority_pem()
    for name in addresses:
        assert handshake(context, trusted, name).startswith("TLSv1.")
    first = setup.names()
    addresses[:] = ["192.168.7.9"]  # The router gave it another one.
    assert handshake(setup.manager.context("192.168.7.9"), trusted, "192.168.7.9").startswith("TLSv1.")
    assert first <= setup.names(), "earlier addresses stay"
    setup.database.close()


def test_the_certificates_are_what_phones_demand(setup: Setup) -> None:
    setup.manager.context("192.168.1.5")
    stored = setup.manager._load("tls/certificate")
    assert stored is not None
    leaf = x509.load_pem_x509_certificate(stored["certificate"].encode())
    authority = x509.load_pem_x509_certificate(setup.manager.authority_pem())
    assert leaf.not_valid_after_utc - leaf.not_valid_before_utc <= datetime.timedelta(days=90)
    leaf.verify_directly_issued_by(authority)

    def of(certificate: x509.Certificate, kind: type[x509.ExtensionType]) -> Any:
        return certificate.extensions.get_extension_for_class(kind)

    limits, usage = of(authority, x509.BasicConstraints), of(authority, x509.KeyUsage)
    assert limits.critical and limits.value.ca and limits.value.path_length == 0
    assert usage.critical and usage.value.key_cert_sign and usage.value.crl_sign
    own = of(authority, x509.SubjectKeyIdentifier).value.digest
    assert of(leaf, x509.AuthorityKeyIdentifier).value.key_identifier == own
    assert list(of(leaf, x509.ExtendedKeyUsage).value) == [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]
    # Keys of this kind only sign. RFC 8813 forbids that such a certificate also claims to encrypt keys.
    assert (
        of(leaf, x509.KeyUsage).value.digital_signature and not of(leaf, x509.KeyUsage).value.key_encipherment
    )
    for certificate in (leaf, authority):
        assert isinstance(certificate.signature_hash_algorithm, hashes.SHA256)
