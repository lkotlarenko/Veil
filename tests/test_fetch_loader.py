# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How Fetch loads one file, with a server that answers exactly as each test wants, and the names of files."""

from __future__ import annotations

import threading
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import wait_for
from veil.addons.fetch import loader
from veil.addons.fetch.links import checked_name, content_range, name_of
from veil.addons.fetch.loader import MAX_SIZE, SMALLEST, Download, State
from veil.core.errors import Problem

DATA = bytes(range(256)) * 40
SIZE = len(DATA)


def headers_of(**values: str) -> Message:
    headers = Message()
    for name, value in values.items():
        headers[name.replace("_", "-")] = value
    return headers


class Answer:
    def __init__(self, status: int, data: bytes = b"", *, wait: threading.Event | None = None, **headers: str) -> None:  # fmt: skip
        self.status, self.headers, self._data, self._wait = status, headers_of(**headers), data, wait

    def __enter__(self) -> Answer:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self, count: int) -> bytes:
        if self._wait and not self._data:
            self._wait.wait(20)
        data, self._data = self._data[:count], self._data[count:]
        return data

    def abort(self) -> None:
        if self._wait:
            self._wait.set()


def piece(start: int, end: int = SIZE, *, size: int = SIZE, data: bytes | None = None, tag: str = '"a"') -> Answer:  # fmt: skip
    return Answer(206, DATA[start:end] if data is None else data, Content_Range=f"bytes {start}-{end - 1}/{size}", ETag=tag)  # fmt: skip


class Server:
    """Gives the answers one after the other and notes what it was asked. It says nothing about lengths."""

    def __init__(self, *answers: Answer | Callable[[dict[str, str]], Answer]) -> None:
        self.answers, self.asked = list(answers), list[dict[str, str]]()
        self._lock = threading.Lock()

    def open(self, url: str, *, headers: Callable[[str], dict[str, str]], **options: Any) -> Any:
        with self._lock:
            self.asked.append(headers(url))
            answer = self.answers.pop(0)
        return answer(headers(url)) if callable(answer) else answer


Load = Callable[..., Download]


@pytest.fixture
def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Load:
    monkeypatch.setattr(loader, "AGAIN", (0.01,) * 3)

    def make(server: Server, state: State | None = None, *, connections: int = 1, room: Callable[[int], bool] = lambda size: True) -> Download:  # fmt: skip
        outbound: Any = server
        return Download(outbound, tmp_path / "file", state or State("https://files.example/a"), connections=lambda: connections,
                        limits=[loader.Limiter()], save=lambda known: None, room=room, private=False)  # fmt: skip

    return make


def half(tmp_path: Path, *, tag: str = '"a"', there: int = 5000) -> State:
    """The first half of the file is there already."""
    (tmp_path / "file").write_bytes(DATA[:there])
    return State("https://files.example/a", SIZE, tag, [[0, 5000, SIZE]])


def test_the_rest_is_only_wanted_of_the_same_version(load: Load, tmp_path: Path) -> None:
    server = Server(piece(5000))
    assert load(server, half(tmp_path)).run() and (tmp_path / "file").read_bytes() == DATA
    (asked,) = server.asked
    assert (asked["Range"], asked["If-Range"]) == (f"bytes=5000-{SIZE - 1}", '"a"')


def test_a_server_that_ignores_the_wanted_version_is_noticed(load: Load, tmp_path: Path) -> None:
    """The new file has the same size, so only its sign tells that the halves do not belong together."""
    new = bytes(SIZE)
    server = Server(piece(5000, data=new[5000:], tag='"b"'), piece(0, data=new, tag='"b"'))
    assert load(server, half(tmp_path)).run() and (tmp_path / "file").read_bytes() == new
    assert [asked["Range"] for asked in server.asked] == [f"bytes=5000-{SIZE - 1}", "bytes=0-"]


def test_a_piece_of_a_file_with_another_size_is_not_used(load: Load, tmp_path: Path) -> None:
    server = Server(piece(5000, size=SIZE + 1, tag=""), piece(0))
    assert load(server, half(tmp_path, tag="")).run() and (tmp_path / "file").read_bytes() == DATA


def test_a_shorter_file_on_the_disk_starts_again(load: Load, tmp_path: Path) -> None:
    server = Server(piece(0))
    assert load(server, half(tmp_path, there=4999)).run() and (tmp_path / "file").read_bytes() == DATA
    assert server.asked[0]["Range"] == "bytes=0-"


def test_an_answer_that_ends_early_is_not_the_whole_file(load: Load, tmp_path: Path) -> None:
    server = Server(piece(0, data=DATA[:3000]), piece(3000, data=DATA[3000:3100]), piece(3100))
    assert load(server).run() and (tmp_path / "file").read_bytes() == DATA
    server = Server(piece(0, data=DATA[:3000]), *(piece(3000, data=b"") for _ in range(9)))
    with pytest.raises(Problem, match="interrupted"):
        load(server).run()


def test_an_impossible_size_is_refused(load: Load, tmp_path: Path) -> None:
    for size in (MAX_SIZE + 1, 10**18 - 1):
        with pytest.raises(Problem, match="too large"):
            load(Server(piece(0, size=size))).run()
        assert not (tmp_path / "file").exists()


def test_the_room_is_looked_at_before_a_download_goes_on(load: Load, tmp_path: Path) -> None:
    wanted: list[int] = []

    def refuse(size: int) -> bool:
        wanted.append(size)
        return False

    server = Server()
    with pytest.raises(Problem, match="not enough free disk space"):
        load(server, half(tmp_path), room=refuse).run()
    assert server.asked == [] and wanted == [SIZE - 5000], "nothing was asked"
    assert (tmp_path / "file").stat().st_size == 5000, "what is there stays for later"


def test_a_full_disk_ends_all_connections_at_once(load: Load, monkeypatch: pytest.MonkeyPatch) -> None:
    """A refusal by the server only means fewer connections. A full disk is no matter of the server."""
    size, silent = 4 * SMALLEST, threading.Event()
    monkeypatch.setattr(loader, "SPACE_CHECK", 1000)
    begun = Answer(206, b"x" * 100, wait=silent, Content_Range=f"bytes 0-{size - 1}/{size}", ETag='"a"')

    def second(asked: dict[str, str]) -> Answer:
        start = asked["Range"].removeprefix("bytes=").partition("-")[0]
        return Answer(206, b"x" * 65536, Content_Range=f"bytes {start}-{size - 1}/{size}", ETag='"a"')

    server = Server(begun, second)
    download = load(server, connections=2, room=lambda wanted: wanted > 1000)
    ended: list[str] = []

    def run() -> None:
        try:
            download.run()
        except Problem as exc:
            ended.append(str(exc))

    thread = threading.Thread(target=run)
    thread.start()
    try:
        wait_for(lambda: ended == ["There is not enough free disk space."], 5)
    finally:
        silent.set()
        download.stop()
        thread.join(10)


# --- What servers say ---


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("bytes 0-9/10", (0, 10, 10)), ("bytes 5-5/6", (5, 6, 6)), ("bytes 0-9/*", None), ("bytes */10", None), ("bytes 5-4/10", None),
        ("bytes 0-10/10", None), ("bytes 0-9/10, 2-3/10", None), ("items 0-9/10", None), ("bytes -1-9/10", None), ("", None),
        (f"bytes 0-9/{'9' * 40}", None),
    ],
)  # fmt: skip
def test_only_clear_places_of_pieces_are_understood(text: str, place: tuple[int, int, int] | None) -> None:
    assert content_range(headers_of(Content_Range=text)) == place


HOSTILE = ["../../evil.sh", "..\\..\\evil.sh", "/etc/evil.sh", "C:\\evil.sh", ".evil.sh", "-evil.sh", " evil.sh ", "evil.sh\x00", "ev\u202eil.sh", "a:b", "CON"]  # fmt: skip


@pytest.mark.parametrize("name", HOSTILE)
def test_names_of_servers_and_people_are_only_names(name: str) -> None:
    given = checked_name(name)
    said = name_of("https://files.example/x", headers_of(Content_Disposition=f'attachment; filename="{name}"'.replace("\x00", "")))  # fmt: skip
    linked = name_of("https://files.example/" + name.replace("/", "%2F"), Message())
    for made in (given, said, linked):
        assert made and made[0] not in ".- " and made == made.strip() and made.isprintable()
        assert not set(made) & set('/\\:*?"<>|\x00\u202e') and made.upper() != "CON", made


@pytest.mark.parametrize("name", ["", "..", "- .", None, 5, "\u202e"])
def test_a_name_is_needed(name: object) -> None:
    with pytest.raises(Problem, match="name"):
        checked_name(name)
