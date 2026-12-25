# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Storage that speaks WebDAV, such as Nextcloud and most network drives for the home."""

from __future__ import annotations

import base64
from collections.abc import Iterator, Mapping
from email.utils import parsedate_to_datetime
from typing import Any, BinaryIO
from urllib.parse import quote, unquote, urlsplit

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

UNFINISHED = ".part"
_QUESTION = (
    b'<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/>'
    b"<d:getlastmodified/></d:prop></d:propfind>"
)


class WebDavStorage(StorageService):
    type = "webdav"
    name = "WebDAV"
    note = N(
        "Nextcloud, many network drives and some clouds offer it. You need its address, your name and a password."
    )
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://cloud.example.com/dav")),
        Field("user", "text", N("Name")),
        Field("password", "secret", N("Password"), help=N("If the service offers passwords for apps, make one for Veil.")),
        FOLDER, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "nextcloud", N("Nextcloud"), N("Make an app password in your settings there, under “Security”."),
            helps={"url": N("In “Files”, open the settings at the bottom left and copy the WebDAV address.")},
            labels={"password": N("App password")},
        ),
        Preset(
            "nas", N("Network drive at home"), N("Switch on WebDAV on the device first."), {"home": True},
            helps={"url": N("For example https://nas.local:5006/home.")},
        ),
        Preset("webdav", N("Other WebDAV service"), note),
    )  # fmt: skip

    def __init__(self, client: Any, values: Mapping[str, Any], **options: Any) -> None:
        super().__init__(client, values, **options)
        self._made: set[str] = set()  # Folders that are there for sure.

    @property
    def _root(self) -> str:
        return urlsplit(self.place.url).path

    def _target(self, name: str) -> str:
        return f"{self._root}/{quote(name, safe='/-_.~')}"

    def _call(self, method: str, name: str, *, body: Any = (), size: int = 0, headers: Mapping[str, str] = {},
              limit: int = MAX_ANSWER, timeout: float = SHORT) -> OutboundResponse:  # fmt: skip
        login = base64.b64encode(f"{self.values['user']}:{self.values['password']}".encode()).decode("ascii")
        try:
            return self._client.open(
                self.place, method, self._target(name), headers={**headers, "Authorization": f"Basic {login}"}, body=body, size=size,
                max_bytes=limit, total_timeout=timeout,
            )  # fmt: skip
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None

    @staticmethod
    def _refused(status: int) -> ServiceProblem:
        if status in {401, 403}:
            return ServiceProblem("The service refused the name or the password, or does not allow this.")
        if status == 404:
            return ServiceProblem("There is nothing at this address. Check the address and the folder.", code="missing")  # fmt: skip
        if status in {405, 501}:
            return ServiceProblem("The server does not speak WebDAV at this address. Check the address.")
        if status == 507:
            return ServiceProblem("There is no room left at the service.")
        if 300 <= status < 400:
            return ServiceProblem("The server sends Veil to another address. Enter the address that is right for WebDAV.")  # fmt: skip
        if status in BUSY or status == 423:
            return ServiceProblem("The service is busy or out of order. Veil tries again later.", later=True)
        return ServiceProblem(t("The service answered with an error ({status}).", status=status))

    def _do(self, method: str, name: str, *, fine: frozenset[int], headers: Mapping[str, str] = {}) -> int:
        def once() -> int:
            with self._call(method, name, headers=headers) as response:
                if response.status not in fine:
                    raise self._refused(response.status)
                return response.status

        status: int = self._again(once)
        return status

    def _look(self, name: str, depth: str) -> list[tuple[str, bool, Entry]] | None:
        """Describe a file or folder, and what is in it. The names are whole paths at the server."""

        def once() -> bytes | None:
            headers = {"Depth": depth, "Content-Type": "application/xml; charset=utf-8"}
            with self._call("PROPFIND", name, body=(_QUESTION,), size=len(_QUESTION), headers=headers) as response:  # fmt: skip
                if response.status == 404:
                    return None
                if response.status != 207:
                    raise self._refused(response.status)
                try:
                    return response.read_decoded(MAX_ANSWER)
                except OutboundError as exc:
                    raise ServiceProblem(str(exc), later=True) from None

        answer: bytes | None = self._again(once)
        return None if answer is None else list(_responses(answer))

    def _folder(self, folder: str) -> None:
        """Make a folder and those above it, if they are not there yet."""
        path = ""
        for part in folder.split("/"):
            path = f"{path}/{part}" if path else part
            if path not in self._made:
                self._do("MKCOL", path, fine=frozenset({200, 201, 405}))  # 405 means that it is there.
                self._made.add(path)

    def test_connection(self) -> None:
        if self._look("", "0") is None:
            raise self._refused(404)

    def stat(self, name: str) -> Entry | None:
        found = self._look(name, "0")
        return Entry(name, found[0][2].size, found[0][2].changed) if found and not found[0][1] else None

    def list(self, folder: str, limit: int = MAX_ENTRIES) -> Iterator[Entry]:
        start = unquote(self._target(folder)) + "/"
        for path, is_folder, entry in (self._look(folder, "1") or [])[: limit + 1]:
            name = path.removeprefix(start)
            if not is_folder and path.startswith(start) and name and "/" not in name:
                yield Entry(name, entry.size, entry.changed)

    def upload_stream(self, name: str, source: BinaryIO, size: int, tell: Tell) -> None:
        folder, _, _ = name.rpartition("/")
        if folder:
            self._folder(folder)
        waiting = name + UNFINISHED

        def once() -> None:
            sent = 0

            def count(more: int) -> None:
                nonlocal sent
                sent += more
                tell(more)

            try:
                body = pieces(source, 0, size, count)
                with self._call("PUT", waiting, body=body if size else (), size=size, timeout=LONG,
                                headers={"Content-Type": "application/octet-stream"}) as response:  # fmt: skip
                    if response.status not in {200, 201, 204}:
                        raise self._refused(response.status)
            except ServiceProblem:
                tell(-sent)
                raise

        try:
            self._again(once)
            found = self.stat(waiting)
            if found is None or found.size != size:
                raise ServiceProblem("The file did not arrive completely.", later=True)
            goal = f"{'https' if self.place.secure else 'http'}://{self.place.name}{self._target(name)}"
            self._do("MOVE", waiting, fine=frozenset({201, 204}), headers={"Destination": goal, "Overwrite": "T"})  # fmt: skip
        except BaseException:
            try:
                self.delete(waiting)
            except ServiceProblem:
                pass
            raise

    def download_stream(self, name: str, start: int = 0, end: int | None = None) -> Download:
        def open_it(headers: Mapping[str, str]) -> OutboundResponse:
            response = self._call("GET", name, headers=headers, limit=2**63, timeout=LONG)
            if response.status not in {200, 206}:
                response.close()
                raise self._refused(response.status)
            return response

        found: Download = self._again(lambda: self._download(open_it, start, end))
        return found

    def delete(self, name: str) -> None:
        self._do("DELETE", name, fine=frozenset({200, 202, 204, 404}))


def _responses(answer: bytes) -> Iterator[tuple[str, bool, Entry]]:
    """Read the answer about files and folders: the path at the server, whether it is a folder, and its size."""
    values: dict[str, str] = {}
    folder = False
    name = ""
    for kind, value, _ in tokens(answer.decode("utf-8", "replace")):
        element = (
            value.rpartition(":")[2] if kind != "text" else ""
        )  # Every server has its own short name for DAV.
        if kind == "start" and element == "response":
            values, folder = {}, False
        elif kind == "start" and element == "collection":
            folder = True
        elif kind == "end" and element == "response" and "href" in values:
            size = values.get("getcontentlength", "")
            path = unquote(urlsplit(values["href"].strip()).path)
            yield path, folder, Entry(path, int(size) if size.isascii() and size.isdigit() else -1, _time(values.get("getlastmodified", "")))  # fmt: skip
        elif kind == "text" and name:
            values.setdefault(name, value)
        name = element if kind == "start" else ""


def _time(value: str) -> float:
    try:
        return parsedate_to_datetime(value).timestamp()
    except (ValueError, TypeError):
        return 0.0
