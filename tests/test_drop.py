# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop: files go from one device to another, and never fill the disk or run anywhere."""

from __future__ import annotations

import hashlib
import http.client
import os
import socket
import threading
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.conftest import Serve
from tests.files import picture
from tests.helpers import PASSWORD, Browser, FakeWeb, Reply, finish, wait_for
from veil.addons.drop import store as store_module
from veil.addons.drop.addon import DropAddon
from veil.addons.drop.keeping import GIGABYTE
from veil.addons.drop.names import MAX_BYTES, clean_name
from veil.addons.drop.store import DropStore
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core import snapshot
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.jobs import DISK_RESERVE
from veil.desktop import uninstall

API = "/api/addons/drop"
RAW = {"Content-Type": "application/octet-stream"}


def drop_of(app: Application) -> DropAddon:
    addon = app.addons.addons["drop"]
    assert isinstance(addon, DropAddon)
    return addon


@pytest.fixture
def store(veil: Application) -> DropStore:
    return drop_of(veil).store


@pytest.fixture
def disk(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A disk whose free space the test decides. What is written there makes it smaller."""
    disk = SimpleNamespace(free=100 * GIGABYTE)

    def usage(folder: Path) -> SimpleNamespace:
        written = sum(entry.stat().st_size for entry in Path(folder).iterdir())
        return SimpleNamespace(free=disk.free - written)

    monkeypatch.setattr(store_module, "shutil", SimpleNamespace(disk_usage=usage))
    return disk


def begin(browser: Browser, name: str, size: Any) -> Reply:
    return browser.post(f"{API}/start", {"name": name, "size": size})


def part(browser: Browser, file_id: str, start: int, data: bytes, checksum: str = "") -> Reply:
    checksum = checksum or hashlib.sha256(data).hexdigest()
    return browser.send("POST", f"{API}/part/{file_id}?from={start}&sum={checksum}", data, dict(RAW))


def put(browser: Browser, name: str, data: bytes = b"data", size: int = 0) -> str:
    """Send a whole file in parts of ``size`` and return its id."""
    file_id = str(begin(browser, name, len(data)).json["id"])
    for start in range(0, len(data), size or len(data) or 1):
        assert part(browser, file_id, start, data[start : start + (size or len(data))]).status == 200
    assert browser.post(f"{API}/finish", {"id": file_id}).status == 200
    return file_id


def listed(browser: Browser) -> dict[str, Any]:
    return browser.get(f"{API}/files").json


def names(browser: Browser) -> list[str]:
    return [file["name"] for file in listed(browser)["files"]]


def on_disk(store: DropStore) -> list[str]:
    return sorted(entry.name for entry in store._folder.iterdir())


# --- From one device to another ---


def test_a_file_goes_from_one_device_to_another(browser: Browser, store: DropStore) -> None:
    data = os.urandom(300_000)
    file_id = put(browser, "Ferien ü.html", data, size=100_000)
    phone = Browser(browser.port)
    assert phone.get(f"{API}/files").status == 401
    assert phone.get(f"{API}/download/{file_id}").status == 401
    phone.login()
    (file,) = listed(phone)["files"]
    assert (file["id"], file["name"], file["size"], file["expires"]) == (
        file_id,
        "Ferien ü.html",
        300_000,
        None,
    )
    reply = phone.get(f"{API}/download/{file_id}")
    assert reply.body == data
    assert "filename*=UTF-8''Ferien%20%C3%BC.html" in reply.headers["Content-Disposition"]
    assert str(store._folder) not in str(listed(phone))
    phone.post(f"{API}/remove", {"ids": [file_id]})
    assert (names(browser), on_disk(store)) == ([], [])
    assert browser.get(f"{API}/download/{file_id}").status == 404


def test_a_broken_download_continues_where_it_stopped(browser: Browser) -> None:
    data = os.urandom(50_000)
    file_id = put(browser, "film.mp4", data)
    reply = browser.get(f"{API}/download/{file_id}", Range="bytes=20000-")
    assert (reply.status, reply.headers["Content-Range"]) == (206, "bytes 20000-49999/50000")
    assert reply.headers["Accept-Ranges"] == "bytes" and reply.headers["Last-Modified"]
    assert reply.body == data[20000:]
    assert browser.get(f"{API}/download/{file_id}", Range="bytes=50000-").status == 416


def test_an_empty_file_arrives_too(browser: Browser) -> None:
    file_id = put(browser, "empty.txt", b"")
    assert browser.get(f"{API}/download/{file_id}").body == b""


def test_only_media_can_be_looked_at(browser: Browser) -> None:
    for name in ("page.html", "drawing.svg", "script.js", "notes.txt", "page", "film.mp4.html", "words.srt"):
        reply = browser.get(f"{API}/media/{put(browser, name, b'<script>alert(1)</script>')}")
        assert reply.status == 404 and b"script" not in reply.body, name
    # A page with the name of a picture is sent as a picture, which no browser runs.
    reply = browser.get(f"{API}/media/{put(browser, 'page.png', b'<script>alert(1)</script>')}")
    assert reply.headers["Content-Type"] == "image/png"
    assert reply.headers["X-Content-Type-Options"] == "nosniff"


def test_the_name_never_reaches_the_disk(browser: Browser, store: DropStore) -> None:
    file_id = put(browser, "run-me.sh")
    assert on_disk(store) == [file_id] and len(file_id) == 32
    if os.name == "posix":
        assert (store._folder / file_id).stat().st_mode & 0o777 == 0o600
        assert store._folder.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("name", ["page.html", "drawing.svg", "script.js", "app.xhtml", "a.jpg", "feed.xml"])
def test_no_file_can_ever_run_as_a_part_of_veil(browser: Browser, name: str) -> None:
    """A page from another device must not get the rights of Veil's own page."""
    file_id = put(browser, name, b"<script>alert(1)</script>")
    for headers in ({}, {"Range": "bytes=0-5"}, {"Accept": "text/html"}):
        reply = browser.get(f"{API}/download/{file_id}", **headers)
        assert reply.headers["Content-Type"] == "application/octet-stream"
        assert reply.headers["Content-Disposition"].startswith("attachment;")
        assert reply.headers["X-Content-Type-Options"] == "nosniff"
        assert reply.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert "no-store" in reply.headers["Cache-Control"]


@pytest.mark.parametrize(
    ("given", "shown"),
    [("../../evil", "evil"), ("..\\..\\evil.exe", "evil.exe"), ("\\\\server\\share\\a.txt", "a.txt"), ("C:\\x\\b.txt", "b.txt"),
     ("/etc/passwd", "passwd"), ("--output=x.txt", "output=x.txt"), (".-.-hidden", "hidden"), (".bashrc", "bashrc"),
     ("..", "File"), ("", "File"), ("///", "File"), ("-", "File"), ("CON", "_CON"), ("-nul.txt", "_nul.txt"), ("a\r\nSet-Cookie: x", "a_Set-Cookie_ x"),
     ("photo\u202egpj.exe", "photogpj.exe"), ("a\ud800b.txt", "ab.txt"), ("u\u0308.txt", "\u00fc.txt"), ("a\0b.txt", "a_b.txt")],
)  # fmt: skip
def test_strange_names_become_harmless(browser: Browser, store: DropStore, given: str, shown: str) -> None:
    file_id = put(browser, given)
    assert names(browser) == [shown]
    assert on_disk(store) == [file_id]
    assert browser.get(f"{API}/download/{file_id}").status == 200


def test_long_names_stay_usable_and_equal_names_are_numbered(browser: Browser) -> None:
    name = clean_name("\U0001f600" * 200 + ".jpg")
    assert name.endswith("\U0001f600.jpg") and len(name.encode()) <= MAX_BYTES
    assert len(clean_name("x" * 5000).encode()) <= MAX_BYTES
    for _ in range(3):
        put(browser, "image.jpg")
    assert sorted(names(browser)) == ["image.jpg", "image_2.jpg", "image_3.jpg"]


@pytest.mark.parametrize("file_id", ["../../veil.db", "..%2f..%2fveil.db", "%2e%2e", "a" * 32, "A" * 32, "x"])
def test_only_known_files_can_be_reached(browser: Browser, store: DropStore, file_id: str) -> None:
    (store._folder / "x").write_bytes(b"secret")
    assert browser.get(f"{API}/download/{file_id}").status == 404
    assert store.find(file_id) is None


def test_other_websites_cannot_send_parts(browser: Browser, store: DropStore) -> None:
    file_id = begin(browser, "a.txt", 4).json["id"]
    path = f"{API}/part/{file_id}?from=0&sum={hashlib.sha256(b'data').hexdigest()}"
    for headers in (
        {"Origin": "https://evil.example"},
        {"Origin": None},
        {"X-Veil-CSRF": "wrong"},
        {"Cookie": None},
    ):
        assert browser.send("POST", path, b"data", {**RAW, **headers}).status in {401, 403}
    assert browser.send("POST", path, b"data", {"Content-Type": "text/plain"}).status == 415
    assert store.progress(file_id) == 0


# --- Never too much ---


def test_the_room_is_reserved_before_anything_arrives(browser: Browser, store: DropStore) -> None:
    store._capacity = lambda place: 1000
    first = begin(browser, "a.bin", 600).json["id"]
    assert (listed(browser)["used"], listed(browser)["arriving"], listed(browser)["room"]) == (0, 600, 400)
    reply = begin(browser, "b.bin", 401)
    assert (reply.status, "not enough room" in reply.json["error"]) == (507, True)
    assert begin(browser, "b.bin", 400).status == 200
    browser.post(f"{API}/cancel", {"id": first})
    assert listed(browser)["room"] == 600


def test_devices_that_send_at_the_same_moment_cannot_pass_the_limit(store: DropStore) -> None:
    """All of them see the same free room, but only as many as fit get a place."""
    store._capacity = lambda place: 1000
    barrier, accepted, refused = threading.Barrier(24), [], []
    real = store._stored

    def slowly(place: str) -> int:
        stored = real(place)
        time.sleep(0.002)  # A race would show here.
        return stored

    store._stored = slowly  # type: ignore[method-assign]

    def device(number: int) -> None:
        barrier.wait()
        try:
            accepted.append(store.start(f"{number}.bin", 150)["id"])
        except Problem as exc:
            refused.append(exc.status)

    threads = [threading.Thread(target=device, args=(number,)) for number in range(24)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert (len(accepted), refused) == (6, [507] * 18)
    assert real("") == 900


def test_a_file_that_is_larger_than_announced_is_deleted(browser: Browser, store: DropStore) -> None:
    keep = put(browser, "keep.txt")
    file_id = begin(browser, "small.txt", 10).json["id"]
    assert part(browser, file_id, 0, b"12345").status == 200
    assert part(browser, file_id, 5, b"123456").status == 413  # One byte more than announced.
    assert on_disk(store) == [keep]
    assert part(browser, file_id, 5, b"12345").json["code"] == "gone"


def test_the_bytes_count_and_not_what_was_announced(store: DropStore) -> None:
    """Even if the web server passed on more than a request announced, nothing more is written."""
    file_id = store.start("a.bin", 100)["id"]
    receiver = store.receive(file_id, 0, 50, "")
    receiver.write(b"x" * 50)
    with pytest.raises(Problem, match="larger than announced"):
        receiver.write(b"x")
    receiver.close()
    assert on_disk(store) == [] and store._stored("") == 0


def test_a_part_that_cannot_fit_is_refused_before_it_arrives(store: DropStore) -> None:
    file_id = store.start("a.bin", 10)["id"]
    with pytest.raises(Problem, match="larger than announced"):
        store.receive(file_id, 0, 11, "")
    assert on_disk(store) == [] and store._stored("") == 0


@pytest.mark.parametrize("size", [-1, "5", 1.5, None, True, [1], 10**30])
def test_strange_sizes_are_refused(browser: Browser, store: DropStore, size: Any) -> None:
    assert begin(browser, "a.txt", size).status in {400, 507}
    assert on_disk(store) == []


def test_a_part_may_not_be_too_large(
    browser: Browser, store: DropStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "PART", 100)
    file_id = begin(browser, "a.bin", 1000).json["id"]
    assert part(browser, file_id, 0, b"x" * 101).status == 413
    assert part(browser, file_id, 0, b"").status == 413
    assert part(browser, file_id, 0, b"x" * 100).json["sent"] == 100


def test_one_gigabyte_of_the_disk_always_stays_free(
    browser: Browser, store: DropStore, disk: SimpleNamespace
) -> None:
    disk.free = DISK_RESERVE + 1000
    assert listed(browser)["room"] == 1000
    reply = begin(browser, "a.bin", 1001)
    assert (reply.status, "disk space" in reply.json["error"]) == (507, True)
    assert begin(browser, "a.bin", 700).status == 200
    assert begin(browser, "b.bin", 301).status == 507, "what is promised to others is not free"
    assert begin(browser, "b.bin", 300).status == 200


def test_an_upload_ends_when_something_else_fills_the_disk(
    browser: Browser, store: DropStore, disk: SimpleNamespace
) -> None:
    keep = put(browser, "keep.txt")
    disk.free = DISK_RESERVE + 1000
    file_id = begin(browser, "a.bin", 900).json["id"]
    assert part(browser, file_id, 0, b"x" * 400).status == 200
    disk.free = DISK_RESERVE + 4 + 400 + 499  # Another program wrote something.
    assert part(browser, file_id, 400, b"x" * 500).status == 507
    assert on_disk(store) == [keep]
    assert [row["id"] for row in store._rows()] == [keep]


def test_a_full_disk_is_noticed_even_without_a_warning(
    store: DropStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    file_id = store.start("a.bin", 100)["id"]
    receiver = store.receive(file_id, 0, 100, "")

    def full(data: object) -> int:
        raise OSError(28, "No space left on device")

    receiver.file.close()
    receiver.file = SimpleNamespace(write=full, close=lambda: None)  # type: ignore[assignment]
    with pytest.raises(Problem, match="free disk space"):
        receiver.write(b"x")
    receiver.close()
    assert on_disk(store) == []


def test_the_number_of_files_is_limited(
    browser: Browser, store: DropStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MAX_FILES", 3)
    put(browser, "a.txt")
    put(browser, "b.txt")
    begin(browser, "c.txt", 1)
    reply = begin(browser, "d.txt", 0)
    assert (reply.status, "up to 3 files" in reply.json["error"]) == (507, True)


def test_large_files_need_little_memory(browser: Browser, store: DropStore) -> None:
    data = os.urandom(store_module.PART)
    checksum, count = hashlib.sha256(data).hexdigest(), 12
    file_id = begin(browser, "film.mkv", len(data) * count).json["id"]
    tracemalloc.start()
    try:
        for number in range(count):
            assert part(browser, file_id, number * len(data), data, checksum).status == 200
        _, sending = tracemalloc.get_traced_memory()
        assert browser.post(f"{API}/finish", {"id": file_id}).status == 200
        tracemalloc.reset_peak()
        connection = http.client.HTTPConnection("127.0.0.1", browser.port, timeout=10)
        connection.request("GET", f"{API}/download/{file_id}", headers={"Cookie": browser.cookie})
        response, received = connection.getresponse(), 0
        while piece := response.read(65536):
            received += len(piece)
        connection.close()
        _, loading = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert received == len(data) * count
    assert max(sending, loading) < 6 * 1024**2, f"{sending:,} and {loading:,} bytes for a file of 96 MB"


# --- Bad connections ---


def raw_part(browser: Browser, file_id: str, start: int, length: int, sent: bytes) -> socket.socket:
    """Begin to send a part and stop in the middle."""
    connection = socket.create_connection(("127.0.0.1", browser.port), 5)
    connection.sendall(
        f"POST {API}/part/{file_id}?from={start}&sum=x HTTP/1.1\r\nHost: 127.0.0.1:{browser.port}\r\n"
        f"Origin: http://127.0.0.1:{browser.port}\r\nCookie: {browser.cookie}\r\nX-Veil-CSRF: {browser.csrf}\r\n"
        f"Content-Type: application/octet-stream\r\nContent-Length: {length}\r\n\r\n".encode()
        + sent
    )
    return connection


def test_an_interrupted_part_is_sent_again(browser: Browser, store: DropStore) -> None:
    data = os.urandom(3000)
    file_id = begin(browser, "a.bin", 3000).json["id"]
    part(browser, file_id, 0, data[:1000])
    temporary = store._folder / f"{file_id}.part"
    with raw_part(browser, file_id, 1000, 1000, b"wrong" * 100):
        wait_for(lambda: temporary.stat().st_size == 1500)
    assert browser.get(f"{API}/sent/{file_id}").json["sent"] == 1000
    assert names(browser) == [], "it cannot be used before it is complete"
    assert browser.post(f"{API}/finish", {"id": file_id}).json["code"] == "offset"
    assert part(browser, file_id, 1000, data[1000:]).json["sent"] == 3000
    browser.post(f"{API}/finish", {"id": file_id})
    assert browser.get(f"{API}/download/{file_id}").body == data


def test_a_hanging_connection_cannot_spoil_the_next_try(browser: Browser, store: DropStore) -> None:
    data = os.urandom(1000)
    file_id = begin(browser, "a.bin", 1000).json["id"]
    with raw_part(browser, file_id, 0, 1000, b"old") as hanging:
        wait_for(lambda: (store._folder / f"{file_id}.part").stat().st_size == 3)
        assert part(browser, file_id, 0, data).json["sent"] == 1000
        hanging.sendall(b"x" * 997)
        assert b"409" in hanging.recv(100)
    assert browser.post(f"{API}/finish", {"id": file_id}).status == 200
    assert browser.get(f"{API}/download/{file_id}").body == data


def test_a_damaged_part_does_not_count(browser: Browser) -> None:
    file_id = begin(browser, "a.bin", 4).json["id"]
    reply = part(browser, file_id, 0, b"dada", hashlib.sha256(b"data").hexdigest())
    assert (reply.status, reply.json["code"]) == (422, "damaged")
    assert browser.get(f"{API}/sent/{file_id}").json["sent"] == 0
    assert part(browser, file_id, 0, b"data").status == 200


def test_a_lost_answer_does_no_harm(browser: Browser) -> None:
    file_id = begin(browser, "a.bin", 8).json["id"]
    part(browser, file_id, 0, b"data")
    assert part(browser, file_id, 0, b"data").json["code"] == "offset"
    assert part(browser, file_id, 4, b"data").json["sent"] == 8
    first = browser.post(f"{API}/finish", {"id": file_id}).json["file"]
    assert browser.post(f"{API}/finish", {"id": file_id}).json["file"] == first
    assert browser.get(f"{API}/sent/{file_id}").json["sent"] == 8


def test_a_cancelled_upload_leaves_nothing(browser: Browser, store: DropStore) -> None:
    file_id = begin(browser, "a.bin", 1000).json["id"]
    with raw_part(browser, file_id, 0, 1000, b"x" * 100) as connection:
        wait_for(lambda: (store._folder / f"{file_id}.part").stat().st_size == 100)
        browser.post(f"{API}/cancel", {"id": file_id})
        connection.sendall(b"x" * 900)
        assert b"404" in connection.recv(100)
    wait_for(lambda: on_disk(store) == [] and store._rows() == [])


def test_an_abandoned_upload_is_deleted_by_itself(
    veil: Application, browser: Browser, store: DropStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep = put(browser, "keep.txt")
    monkeypatch.setattr(store_module, "SILENCE", 1.0)
    file_id = begin(browser, "a.bin", 1000).json["id"]
    part(browser, file_id, 0, b"x" * 100)
    assert len(on_disk(store)) == 2
    wait_for(lambda: on_disk(store) == [keep], 8)  # Nobody asks for anything meanwhile.
    assert browser.get(f"{API}/sent/{file_id}").json["code"] == "gone"
    wait_for(lambda: veil.addons.alarms.of("drop") is None)  # Nothing wakes Drop while nothing is expected.


# --- Restarts ---


@pytest.fixture
def restart(folders: Folders, web: FakeWeb) -> Any:
    apps: list[Application] = []

    def start() -> Application:
        while apps:
            apps.pop().close()
        app = Application(folders, outbound=web.client(), announce=lambda code: None)
        apps.append(app)
        return app

    yield start
    while apps:
        apps.pop().close()


Restart = Callable[[], Application]


def fill(store: DropStore, name: str, data: bytes = b"data") -> str:
    file_id = str(store.start(name, len(data))["id"])
    receiver = store.receive(file_id, 0, len(data), hashlib.sha256(data).hexdigest())
    receiver.write(data)
    receiver.finish()
    receiver.close()
    store.finish(file_id)
    return file_id


def test_a_restart_keeps_files_and_deletes_unfinished_ones(restart: Restart) -> None:
    store = drop_of(restart()).store
    keep = fill(store, "keep.txt")
    unfinished = str(store.start("a.bin", 1000)["id"])
    receiver = store.receive(unfinished, 0, 500, "")
    receiver.write(b"x" * 200)
    receiver.close()
    (store._folder / f"{'a' * 32}.part").write_bytes(b"left behind by a crash")
    assert len(on_disk(store)) == 3
    store = drop_of(restart()).store
    assert on_disk(store) == [keep]
    assert [(row["id"], row["state"]) for row in store._rows()] == [(keep, "ready")]


def test_a_crash_between_disk_and_database_is_repaired(restart: Restart) -> None:
    store = drop_of(restart()).store
    gone, leaving, unknown = fill(store, "gone.txt"), fill(store, "leaving.txt"), fill(store, "unknown.txt")
    (store._folder / gone).unlink()
    store._database.write("UPDATE drop_files SET state = 'leaving' WHERE id = ?", leaving)
    store._database.write("DELETE FROM drop_files WHERE id = ?", unknown)  # An older copy of the database.
    store = drop_of(restart()).store
    assert [(file["id"], file["name"]) for file in store.public()["files"]] == [(unknown, "Recovered file")]
    assert on_disk(store) == [unknown]


def test_a_file_that_cannot_be_deleted_yet_is_hidden_and_deleted_later(
    browser: Browser, store: DropStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows keeps files that somebody downloads at the moment."""
    monkeypatch.setattr(store_module, "TRY_AGAIN", 0.1)
    file_id, busy = put(browser, "a.txt"), [True]
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if busy[0]:
            raise PermissionError("in use")
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    browser.post(f"{API}/remove", {"ids": [file_id]})
    assert names(browser) == [] and browser.get(f"{API}/download/{file_id}").status == 404
    assert store._stored("") == 4, "it still needs its place"
    busy[0] = False
    wait_for(lambda: on_disk(store) == [] and store._stored("") == 0)


# --- Settings ---


def test_files_disappear_when_the_owner_wants_that(
    veil: Application, browser: Browser, store: DropStore
) -> None:
    def keep(value: str) -> None:
        assert browser.post("/api/settings", {"addon": "drop", "values": {"keep": value}}).status == 200

    def alarm() -> float | None:
        return veil.addons.alarms.of("drop")

    old = put(browser, "old.txt")
    store._database.write("UPDATE drop_files SET created = 1 WHERE id = ?", old)
    assert alarm() is None
    keep("24 hours")
    (file,) = listed(browser)["files"]
    assert 86000 < file["expires"] - time.time() <= 86400, "an old file gets the whole new time"
    assert alarm() is not None
    keep("Until I delete them")
    assert listed(browser)["files"][0]["expires"] is None and alarm() is None
    keep("7 days")
    store._database.write("UPDATE drop_files SET expires = ?", time.time() + 0.2)
    store._schedule()
    wait_for(lambda: on_disk(store) == [])  # Again without a request.
    assert browser.post("/api/settings", {"addon": "drop", "values": {"keep": "forever"}}).status == 400


def test_drop_cannot_be_made_larger_than_the_disk(browser: Browser, disk: SimpleNamespace) -> None:
    def room(value: Any) -> Reply:
        return browser.post("/api/settings", {"addon": "drop", "values": {"capacity": value}})

    assert listed(browser)["capacity"] == 2 * GIGABYTE
    disk.free = DISK_RESERVE + int(5.5 * GIGABYTE)
    assert room(5).status == 200 and listed(browser)["capacity"] == 5 * GIGABYTE
    reply = room(6)
    assert (reply.status, "room for 5 GB" in reply.json["error"]) == (400, True)
    for wrong in (0, -1, "2", 2.5, 10**9):
        assert room(wrong).status == 400
    disk.free = DISK_RESERVE
    assert "almost full" in room(1).json["error"]
    assert (listed(browser)["capacity"], listed(browser)["room"]) == (5 * GIGABYTE, 0)


# --- Other devices and addons ---


def test_every_change_is_announced(veil: Application, browser: Browser) -> None:
    def news() -> int:
        events = [event for event in veil.events._recent if event.kind == "addon"]
        assert all(event.data == {"addon": "drop"} for event in events), "no names in events"
        return len(events)

    counts = [news()]
    file_id = put(browser, "a.txt")
    counts.append(news())
    browser.post(f"{API}/remove", {"ids": [file_id]})
    counts.append(news())
    browser.get(f"{API}/files")
    assert counts[0] < counts[1] < counts[2] == news()


def test_other_addons_can_use_pictures_from_drop(
    veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path
) -> None:
    file_id = put(browser, "Strand 1.png", picture(1))
    put(browser, "notes.txt")
    page = browser.get("/api/files?source=drop&kinds=image,video&search=strand&limit=9").json
    assert [(item["ref"], item["name"], item["kind"]) for item in page["items"]] == [
        (f"drop:{file_id}", "Strand 1.png", "image")
    ]
    assert veil.addons.inputs.open(f"drop:{file_id}").name == "Strand 1.png"
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"]
    for expected in ("Strand 1.png", "Strand 1 (2).png"):
        job = browser.post(f"{API}/save", {"files": [f"drop:{file_id}"], "folder": folder}).json["job"]
        done = finish(veil.jobs, job["id"])
        assert (done.state, done.result["files"][0]["name"]) == ("succeeded", expected)
        assert (tmp_path / "media" / "Dropped" / expected).read_bytes() == picture(1)
    assert len(names(browser)) == 2, "the file stays in Drop"
    assert len(gallery.index.find()) == 2


def test_only_media_goes_into_the_gallery(browser: Browser, gallery: GalleryAddon) -> None:
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"]
    file_id = put(browser, "page.html")
    for body in (
        {"files": [f"drop:{file_id}"], "folder": folder},
        {"files": ["drop:../../x"], "folder": folder},
        {"files": [f"drop:{put(browser, 'a.png')}"], "folder": ""},
        {"files": [f"drop:{file_id}"], "folder": "/etc"},
    ):
        assert browser.post(f"{API}/save", body).status == 400


# --- Updates and removal ---


# What the launcher of 0.16.0 does not copy before an update, and what it deletes with all data. It
# stays on a computer until somebody runs an installer again, so these must never change.
NOT_COPIED_BY_0_16 = {"app", "backups", "cache", "logs", "programs", "veil.lock", "instance.json"}
DELETED_BY_0_16 = {"app", "backups", "cache", "logs", "programs"}


def test_an_update_does_not_copy_gigabytes(
    veil: Application, browser: Browser, store: DropStore, tmp_path: Path
) -> None:
    file_id = put(browser, "a.bin")
    place = store._folder.relative_to(veil.folders.data.resolve()).parts[0]
    assert place in NOT_COPIED_BY_0_16 & DELETED_BY_0_16
    assert place in snapshot.LEFT_OUT and place in uninstall.OWN_FOLDERS
    assert not any(file_id in str(path) for path in snapshot._files(veil.folders.data))
    assert not store._folder.is_relative_to(veil.folders.cache.resolve()), (
        "a cache may be emptied at any time"
    )


def test_a_server_that_stops_ends_the_uploads(veil: Application, serve: Serve, store: DropStore) -> None:
    veil.owner.set(PASSWORD)
    browser = serve(veil)
    browser.login()
    begin(browser, "a.bin", 100)
    assert veil.addons.alarms.of("drop") is not None
    store.close()
    assert begin(browser, "b.bin", 1).status == 503


# --- New files from other addons ---


def test_another_addon_can_give_a_file_to_drop(
    veil: Application, browser: Browser, store: DropStore, tmp_path: Path
) -> None:
    inputs = veil.addons.inputs
    assert browser.get("/api/files").json["keepers"] == [
        {"id": "tunes", "name": "Tunes", "kinds": ["audio"]},
        {"id": "books", "name": "Books", "kinds": ["ebook"]},
        {"id": "drop", "name": "Drop"},
        {"id": "notes", "name": "Notes", "kinds": ["text"]},
    ]
    data = b"some text " * 200_000  # More than one part.
    path = tmp_path / "made"
    path.write_bytes(data)
    assert inputs.keep("drop", "notes.txt", path) == "notes.txt"
    assert inputs.keep("drop", "../notes.txt", path) != "notes.txt"
    assert path.read_bytes() == data and all("/" not in name for name in names(browser))
    (item,) = browser.get("/api/files?source=drop&kinds=text&search=notes.txt").json["items"][-1:]
    assert item["kind"] == "text" and inputs.open(item["ref"]).path.read_bytes() == data
    assert browser.get("/api/files?source=drop&kinds=image").json["total"] == 0
    with pytest.raises(Problem, match="Choose where"):
        inputs.keep("gallery", "notes.txt", path)


def test_drop_refuses_a_given_file_without_room(
    veil: Application, store: DropStore, disk: SimpleNamespace, tmp_path: Path
) -> None:
    path = tmp_path / "made"
    path.write_bytes(b"x" * 1000)
    disk.free = DISK_RESERVE
    with pytest.raises(Problem):
        veil.addons.inputs.keep("drop", "notes.txt", path)
    assert on_disk(store) == []
