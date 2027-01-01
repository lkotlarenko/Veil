# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What every service can do, whatever is behind it, and what one that stores files can do."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, BinaryIO, ClassVar, Literal

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.security.outbound import OutboundError, OutboundResponse
from veil.security.service_client import ServiceAddress, ServiceClient, service_address

CHUNK = 64 * 1024
MAX_ANSWER = 8 * 1024**2  # Of a list or a message, never of a file.
MAX_ENTRIES = 5000
SHORT, LONG = 60.0, 12 * 3600.0
BUSY = {429, 500, 502, 503, 504}
# What services are for: files, descriptions of pictures, answers, tools for whoever answers, voices, and results from the web.
STORAGE, VISION, CHAT, TOOLS, SPEECH, SEARCH = "storage", "vision", "chat", "tools", "speech", "search"
WAITS = (1.0, 4.0)  # Seconds before the second and the third try.
Tell = Callable[[int], None]  # Learns how many more bytes went through. It may raise to stop.


class ServiceProblem(Problem):
    """The service refused something or cannot be reached. ``later`` says whether it is worth trying again."""

    status = 502

    def __init__(self, message: str, *, later: bool = False, status: int = 0, code: str = "") -> None:
        super().__init__(message, status=status, code=code)
        self.later = later


@dataclass(frozen=True)
class Field:
    """One line of the form for a service. The value of a ``secret`` never goes back to a page."""

    name: str
    kind: Literal["text", "address", "secret", "switch"]
    label: str
    help: str = ""
    required: bool = True
    default: Any = ""
    placeholder: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name, "kind": self.kind, "label": self.label, "help": self.help, "required": self.required,
            "default": self.default, "placeholder": self.placeholder,
        }  # fmt: skip


@dataclass(frozen=True)
class Preset:
    """A form that is partly filled in, for something that many people have."""

    id: str
    name: str
    note: str
    values: Mapping[str, Any] = field(default_factory=dict)
    labels: Mapping[str, str] = field(default_factory=dict)  # What a field is called there.
    helps: Mapping[str, str] = field(default_factory=dict)

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "note": self.note, "values": dict(self.values),
            "labels": dict(self.labels), "helps": dict(self.helps),
        }  # fmt: skip


HOME = Field(
    "home", "switch", N("This device is in my home network"), required=False, default=False,
    help=N("Veil usually only talks to servers on the internet. Switch this on for your own device at home."),
)  # fmt: skip
PLAIN = Field(
    "plain", "switch", N("Allow a connection without encryption"), required=False, default=False,
    help=N("Everyone in your network could read what Veil sends, also the password or key. Only use it if the device cannot do https."),
)  # fmt: skip
HERE = Field(
    "here", "switch", N("This program runs on this computer"), required=False, default=False,
    help=N("Here means the computer with Veil. Veil then talks to this one program, and still to nothing else on this computer."),
)  # fmt: skip
FOLDER = Field(
    "folder", "text", N("Folder"), required=False, placeholder=N("Optional"),
    help=N("Veil makes its own folders in here. Without a folder, they are at the top."),
)  # fmt: skip


@dataclass(frozen=True)
class Entry:
    """A file at the service. ``name`` is what follows after the asked folder."""

    name: str
    size: int
    changed: float = 0.0


class Download:
    """A file on its way from the service. Another thread may call ``abort``."""

    def __init__(self, response: OutboundResponse, size: int, start: int, total: int) -> None:
        self.size = size  # How many bytes come now.
        self.start = start
        self.total = total  # How large the whole file is.
        self._response = response

    def read(self, count: int = CHUNK) -> bytes:
        try:
            return self._response.read(count)
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None

    def abort(self) -> None:
        self._response.abort()

    def close(self) -> None:
        self._response.close()

    def __enter__(self) -> Download:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class Service(ABC):
    """One service with the values that the owner entered. ``purpose`` says what it is good for."""

    type: ClassVar[str]
    purpose: ClassVar[str]
    name: ClassVar[str]
    note: ClassVar[str]
    config_schema: ClassVar[tuple[Field, ...]]
    presets: ClassVar[tuple[Preset, ...]] = ()

    def __init__(self, client: ServiceClient, values: Mapping[str, Any], *,
                 pause: Callable[[float], None] = time.sleep, patient: bool = True) -> None:  # fmt: skip
        self._client = client
        self._pause = pause
        self._waits = WAITS if patient else ()  # Somebody who tries out a form wants an answer.
        self.values = values
        try:
            self.place: ServiceAddress = service_address(
                str(values.get("url", "")).strip(), home=bool(values.get("home")), plain=bool(values.get("plain")),
                here=bool(values.get("here")),
            )  # fmt: skip
        except OutboundError as exc:
            raise ServiceProblem(str(exc), status=400) from None

    @abstractmethod
    def test_connection(self) -> None:
        """Raise a ServiceProblem that says what is wrong with the values, if anything is."""


class StorageService(Service):
    """A place for files. Names are whole paths such as ``veil-drop/abc``.

    Only ``ScopedFolder`` uses this. It makes sure that a name stays inside of a folder that belongs to Veil.
    """

    purpose = STORAGE

    @abstractmethod
    def stat(self, name: str) -> Entry | None:
        """Describe one file, or return None if there is none."""

    @abstractmethod
    def list(self, folder: str, limit: int = MAX_ENTRIES) -> Iterator[Entry]:
        """Go through the files directly in a folder."""

    @abstractmethod
    def upload_stream(self, name: str, source: BinaryIO, size: int, tell: Tell) -> None:
        """Store ``size`` bytes. ``source`` can be read again from any place. Nobody sees an incomplete file."""

    @abstractmethod
    def download_stream(self, name: str, start: int = 0, end: int | None = None) -> Download:
        """Read a file, or the bytes from ``start`` up to but without ``end``."""

    @abstractmethod
    def delete(self, name: str) -> None:
        """Delete one file. It is fine if it is gone already."""

    def usage(self, folder: str) -> int:
        """Count the bytes of all files directly in a folder."""
        return sum(entry.size for entry in self.list(folder))

    # --- For the classes of the services ---

    def _again(self, work: Callable[[], Any]) -> Any:
        """Try something that does no harm twice up to three times, if the service is only busy or away."""
        for wait in self._waits:
            try:
                return work()
            except ServiceProblem as exc:
                if not exc.later:
                    raise
            self._pause(wait)
        return work()

    def _download(self, open_it: Callable[[Mapping[str, str]], OutboundResponse], start: int, end: int | None) -> Download:  # fmt: skip
        wanted = (
            {"Range": f"bytes={start}-{'' if end is None else end - 1}"} if start or end is not None else {}
        )
        response = open_it(wanted)
        length = response.headers.get("Content-Length") or ""
        if not length.isascii() or not length.isdigit():
            response.close()
            raise ServiceProblem("The service did not say how large the file is.")
        size, total, spread = int(length), int(length), response.headers.get("Content-Range") or ""
        if wanted:
            first, _, whole = spread.removeprefix("bytes ").partition("/")
            if response.status != 206 or not first.startswith(f"{start}-") or not whole.isdigit():
                response.close()
                raise ServiceProblem("The service cannot send a part of a file.", code="no_range")
            total = int(whole)
        return Download(response, size, start, total)


def pieces(source: BinaryIO, start: int, size: int, tell: Tell = lambda count: None) -> Iterator[bytes]:
    """Read exactly ``size`` bytes from a place of a file."""
    source.seek(start)
    left = size
    while left:
        data = source.read(min(CHUNK, left))
        if not data:
            raise ServiceProblem("The file became shorter while Veil was sending it.")
        left -= len(data)
        yield data
        tell(len(data))
