# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon answers with, and the requests it gets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from veil.core.errors import Problem

if TYPE_CHECKING:
    pass

MAX_BODY = 64 * 1024
MAX_LIST_BODY = 4 * 1024 * 1024  # 1000 saved items with their tags.


@dataclass(frozen=True)
class FileReply:
    """A file of this computer. The path must already be checked."""

    path: Path
    media_type: str
    download_name: str = ""
    immutable: bool = False  # The address changes with the content, so browsers may keep it.


@dataclass(frozen=True)
class StreamReply:
    """Data that is passed on while it arrives."""

    status: int
    media_type: str
    read: Callable[[int], bytes]
    close: Callable[[], None]
    abort: Callable[[], None]  # Called by another thread when the browser has gone.
    length: int | None = None
    content_range: str = ""
    ranges: bool = False
    download_name: str = ""
    immutable: bool = False


class Source(Protocol):
    """A file that is read from another computer."""

    def read(self, count: int, /) -> bytes: ...

    def abort(self) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class RemoteReply:
    """A file at a service. ``open`` gets the first byte, and the one behind the last."""

    size: int
    media_type: str
    open: Callable[[int, int], Source]
    download_name: str = ""


Reply = dict[str, Any] | FileReply | StreamReply | RemoteReply


class Receiver(Protocol):
    """Takes a file while it arrives."""

    def write(self, data: bytes) -> None: ...

    def finish(self) -> Reply: ...

    def close(self) -> None:
        """Called in the end, whatever happened."""


@dataclass(frozen=True)
class Call:
    """A checked request from a logged-in browser.

    ``data`` is the JSON body of a POST, or the query of a GET or an upload. ``state`` is what
    the addon remembers for this browser until it logs out. ``here`` is true for a browser on the
    computer that runs Veil.
    """

    data: dict[str, Any]
    params: dict[str, str] = field(default_factory=dict)
    byte_range: str = ""
    state: Any = None
    here: bool = False

    def text(self, name: str, limit: int = 500) -> str:
        value = self.data.get(name, "")
        return value[:limit] if isinstance(value, str) else ""

    def number(self, name: str, default: int) -> int:
        try:
            return max(-1, min(int(self.data.get(name, default)), 10**9))
        except (TypeError, ValueError, OverflowError):
            return default


def _only_uploads(call: Call) -> Reply:
    raise Problem("Not found.", status=404)


@dataclass(frozen=True)
class Route:
    """An address below ``/api/addons/<addon id>/``. The last part may be ``{name}``.

    Handlers run in a thread, so they may wait for files and networks. With ``upload``, the
    body is a file instead of JSON. It learns the announced length and must check that itself.
    """

    method: Literal["GET", "POST"]
    path: str
    handler: Callable[[Call], Reply] = _only_uploads
    max_body: int = MAX_BODY
    upload: Callable[[Call, int], Receiver] | None = None
