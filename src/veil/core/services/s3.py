# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Storage that speaks the language of S3, which many clouds and programs for home servers understand.

Requests are signed after AWS Signature Version 4, with the key of the owner. The signature covers the content as well,
so a file that was damaged on its way is refused.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from functools import partial
from typing import Any, BinaryIO
from urllib.parse import quote, urlsplit

from veil.core.i18n import N, t
from veil.core.markup import tokens
from veil.core.services.base import (
    BUSY,
    FOLDER,
    HOME,
    LONG,
    MAX_ANSWER,
    MAX_ENTRIES,
    PLAIN,
    SHORT,
    Download,
    Entry,
    Field,
    Preset,
    ServiceProblem,
    StorageService,
    Tell,
    pieces,
)
from veil.security.outbound import OutboundError, OutboundResponse

ALGORITHM = "AWS4-HMAC-SHA256"
EMPTY = hashlib.sha256(b"").hexdigest()
LARGE = 64 * 1024**2  # Larger files go in parts, so that a fault only costs one of them.
PART = 16 * 1024**2
MOST_PARTS = 9000  # 10,000 are allowed.
_BY_CODE = {
    "InvalidAccessKeyId": N("The service does not know this key. Check the access key."),
    "SignatureDoesNotMatch": N("The secret key does not fit. Copy it again, without spaces."),
    "NoSuchBucket": N(
        "There is no bucket with this name. Check its name, or create it at the service first."
    ),
    "AuthorizationHeaderMalformed": N("The region does not fit this bucket. Check the region."),
    "PermanentRedirect": N("The bucket is somewhere else. Check the address and the region."),
    "RequestTimeTooSkewed": N("The clock of this computer is wrong. Correct it and try again."),
    "QuotaExceeded": N("There is no room left at the service."),
}


def sign(method: str, host: str, path: str, query: Mapping[str, str], payload: str, *,
         key: str, secret: str, region: str, now: datetime) -> tuple[str, dict[str, str]]:  # fmt: skip
    """Return the target and the headers of a signed request. ``path`` is encoded, ``payload`` is the hash of the body."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    text = "&".join(f"{quote(name, safe='-_.~')}={quote(value, safe='-_.~')}" for name, value in sorted(query.items()))  # fmt: skip
    names = "host;x-amz-content-sha256;x-amz-date"
    asked = "\n".join(
        (method, path, text, f"host:{host}", f"x-amz-content-sha256:{payload}", f"x-amz-date:{stamp}", "", names, payload)
    )  # fmt: skip
    scope = f"{day}/{region}/s3/aws4_request"
    to_sign = "\n".join((ALGORITHM, stamp, scope, hashlib.sha256(asked.encode()).hexdigest()))
    signing = f"AWS4{secret}".encode()
    for part in (day, region, "s3", "aws4_request"):
        signing = hmac.new(signing, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(signing, to_sign.encode(), hashlib.sha256).hexdigest()
    return path + (f"?{text}" if text else ""), {
        "X-Amz-Date": stamp,
        "X-Amz-Content-Sha256": payload,
        "Authorization": f"{ALGORITHM} Credential={key}/{scope}, SignedHeaders={names}, Signature={signature}",
    }


class S3Storage(StorageService):
    type = "s3"
    name = "S3 storage"
    note = N("Many clouds and programs for home servers offer it. You need a bucket and a key.")
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://s3.example.com")),
        Field("bucket", "text", N("Bucket"), help=N("The bucket must exist already. Veil only uses its own folders in it.")),
        Field("region", "text", N("Region"), required=False, default="us-east-1", help=N("Many services ignore it.")),
        Field("key", "text", N("Access key")),
        Field("secret", "secret", N("Secret key")),
        FOLDER, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "aws", N("Amazon S3"), N("Create a bucket and a key that may only use this bucket."),
            {"url": "https://s3.eu-central-1.amazonaws.com", "region": "eu-central-1"},
            helps={"url": N("The address contains the region of your bucket."), "region": N("The same region as in the address.")},
        ),
        Preset(
            "r2", N("Cloudflare R2"), N("In the dashboard, create a bucket and an API token for it."), {"region": "auto"},
            helps={"url": N("It looks like https://<account>.r2.cloudflarestorage.com.")},
        ),
        Preset(
            "b2", N("Backblaze B2"), N("Create a private bucket and an application key for it."),
            helps={"url": N("The “Endpoint” of your bucket, with https:// in front."), "region": N("The part of the address after “s3.”, such as eu-central-003.")},
            labels={"key": "keyID", "secret": "applicationKey"},
        ),
        Preset(
            "minio", N("MinIO or another server at home"), N("Your own server. Create a bucket and a key there."), {"home": True},
            helps={"url": N("For example https://nas.local:9000.")},
        ),
        Preset("s3", N("Other S3 storage"), note),
    )  # fmt: skip

    @property
    def _root(self) -> str:
        """The encoded path of the bucket."""
        return f"{urlsplit(self.place.url).path}/{quote(str(self.values['bucket']).strip(), safe='-_.~')}"

    def _call(self, method: str, name: str = "", query: Mapping[str, str] = {}, *, payload: str = EMPTY,
              body: Any = (), size: int = 0, headers: Mapping[str, str] = {}, limit: int = MAX_ANSWER,
              timeout: float = SHORT) -> OutboundResponse:  # fmt: skip
        path = f"{self._root}/{quote(name, safe='/-_.~')}" if name else self._root
        target, signed = sign(
            method, self.place.name, path, query, payload, key=str(self.values["key"]).strip(), secret=str(self.values["secret"]).strip(),
            region=str(self.values.get("region") or "us-east-1").strip(), now=datetime.now(UTC),
        )  # fmt: skip
        try:
            return self._client.open(
                self.place, method, target, headers={**headers, **signed}, body=body, size=size, max_bytes=limit, total_timeout=timeout,
            )  # fmt: skip
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None

    def _refused(self, response: OutboundResponse) -> ServiceProblem:
        """Turn an answer into words. What the service wrote itself is not shown, because it may repeat the request."""
        code = ""
        try:
            code = _texts(response.read_decoded(MAX_ANSWER)).get("code", "")
        except OutboundError:
            pass
        status = response.status
        if code in _BY_CODE:
            return ServiceProblem(_BY_CODE[code])
        if status in {401, 403}:
            return ServiceProblem("The service does not allow this. Check the keys and what they may do.")
        if status == 404:
            return ServiceProblem(
                "The service does not have this. Check the address and the bucket.", code="missing"
            )
        if status == 507:
            return ServiceProblem(_BY_CODE["QuotaExceeded"])
        if 300 <= status < 400:
            return ServiceProblem(_BY_CODE["PermanentRedirect"])
        if status in BUSY:
            return ServiceProblem("The service is busy or out of order. Veil tries again later.", later=True)
        return ServiceProblem(t("The service answered with an error ({status}).", status=status))

    def _ask(self, method: str, name: str = "", query: Mapping[str, str] = {}, *, body: bytes = b"") -> bytes:
        """Make a small request and return the whole answer."""

        def once() -> bytes:
            payload = hashlib.sha256(body).hexdigest()
            with self._call(method, name, query, payload=payload, body=(body,) if body else (), size=len(body)) as response:  # fmt: skip
                if response.status not in {200, 204}:
                    raise self._refused(response)
                try:
                    return response.read_decoded(MAX_ANSWER)
                except OutboundError as exc:
                    raise ServiceProblem(str(exc), later=True) from None

        found: bytes = self._again(once)
        return found

    def test_connection(self) -> None:
        self._ask("GET", query={"list-type": "2", "max-keys": "1"})

    def stat(self, name: str) -> Entry | None:
        def once() -> Entry | None:
            with self._call("HEAD", name) as response:
                if response.status == 404:
                    return None
                if response.status != 200:
                    raise self._refused(response)
                length = response.headers.get("Content-Length") or ""
                return Entry(name, int(length) if length.isascii() and length.isdigit() else -1)

        found: Entry | None = self._again(once)
        return found

    def list(self, folder: str, limit: int = MAX_ENTRIES) -> Iterator[Entry]:
        start, following, told = f"{folder}/", "", 0
        while True:
            query = {"list-type": "2", "prefix": start, "delimiter": "/", "max-keys": str(min(1000, limit))}
            answer = self._ask("GET", query={**query, **({"continuation-token": following} if following else {})})  # fmt: skip
            for item in _items(answer, "contents"):
                name = item.get("key", "")
                if (
                    name.startswith(start)
                    and "/" not in name[len(start) :]
                    and item.get("size", "").isdigit()
                ):
                    if told >= limit:
                        return
                    told += 1
                    if name != start:
                        yield Entry(
                            name[len(start) :], int(item["size"]), _time(item.get("lastmodified", ""))
                        )
            texts = _texts(answer)
            before, following = following, texts.get("nextcontinuationtoken", "")
            if texts.get("istruncated") != "true" or not following or following == before:
                return

    def upload_stream(self, name: str, source: BinaryIO, size: int, tell: Tell) -> None:
        if size <= LARGE:
            self._again(lambda: self._put(name, {}, source, 0, size, tell))
            return
        length = max(PART, -(-size // MOST_PARTS))
        upload = _texts(self._ask("POST", name, {"uploads": ""})).get("uploadid", "")
        if not upload:
            raise ServiceProblem("The service did not accept a large file.")
        try:
            tags = []
            for number, at in enumerate(range(0, size, length), 1):
                query = {"partNumber": str(number), "uploadId": upload}
                tags.append(
                    self._again(partial(self._put, name, query, source, at, min(length, size - at), tell))
                )
            parts = "".join(f"<Part><PartNumber>{number}</PartNumber><ETag>{_plain(tag)}</ETag></Part>" for number, tag in enumerate(tags, 1))  # fmt: skip
            body = f"<CompleteMultipartUpload>{parts}</CompleteMultipartUpload>".encode()
            if "code" in _texts(answer := self._ask("POST", name, {"uploadId": upload}, body=body)) and b"<Error" in answer:  # fmt: skip
                raise ServiceProblem("The service could not put the parts of the file together.", later=True)
        except BaseException:
            try:
                self._ask("DELETE", name, {"uploadId": upload})
            except ServiceProblem:
                pass  # The parts stay hidden. Services have a rule that deletes such leftovers.
            raise

    def _put(
        self, name: str, query: Mapping[str, str], source: BinaryIO, start: int, size: int, tell: Tell
    ) -> str:
        """Send one piece of a file and return the name that the service gives to it."""
        payload = hashlib.sha256()
        for data in pieces(source, start, size, lambda count: tell(0)):
            payload.update(data)
        sent = 0

        def count(more: int) -> None:
            nonlocal sent
            sent += more
            tell(more)

        try:
            body = pieces(source, start, size, count)
            with self._call("PUT", name, query, payload=payload.hexdigest(), body=body if size else (), size=size, timeout=LONG) as response:  # fmt: skip
                if response.status != 200:
                    raise self._refused(response)
                return response.headers.get("ETag") or ""
        except ServiceProblem:
            tell(-sent)  # This piece does not count.
            raise

    def download_stream(self, name: str, start: int = 0, end: int | None = None) -> Download:
        def open_it(headers: Mapping[str, str]) -> OutboundResponse:
            response = self._call("GET", name, headers=headers, limit=2**63, timeout=LONG)
            if response.status not in {200, 206}:
                with response:
                    raise self._refused(response)
            return response

        found: Download = self._again(lambda: self._download(open_it, start, end))
        return found

    def delete(self, name: str) -> None:
        try:
            self._ask("DELETE", name)
        except ServiceProblem as exc:
            if exc.code != "missing":
                raise


def _plain(tag: str) -> str:
    """A tag is a few letters and numbers in quotes. Nothing else gets into the message."""
    return "".join(character for character in tag if character.isalnum() or character in "-+/=")[:200]


def _texts(answer: bytes) -> dict[str, str]:
    """The first text of every element, by its small name."""
    found: dict[str, str] = {}
    name = ""
    for kind, value, _ in tokens(answer.decode("utf-8", "replace")):
        if kind == "text" and name:
            found.setdefault(name, value.strip())
        name = value if kind == "start" else ""
    return found


def _items(answer: bytes, element: str) -> Iterator[dict[str, str]]:
    """The texts inside of every element with this name."""
    item: dict[str, str] | None = None
    name = ""
    for kind, value, _ in tokens(answer.decode("utf-8", "replace")):
        if kind == "start" and value == element:
            item = {}
        elif kind == "end" and value == element and item is not None:
            yield item
            item = None
        elif kind == "text" and item is not None and name:
            item.setdefault(name, value)
        name = value if kind == "start" else ""


def _time(value: str) -> float:
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return 0.0
