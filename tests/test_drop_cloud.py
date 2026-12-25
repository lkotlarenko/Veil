# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drop with a service: files move there by themselves, come back when needed, and nothing is lost on the way."""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish, wait_for
from tests.storage_servers import DAV, S3, Storage
from tests.test_drop import API, begin, drop_of, on_disk, part, put
from veil.addons.drop import addon as addon_module
from veil.addons.drop import cloud as cloud_module
from veil.addons.drop.store import DropStore
from veil.app import Application
from veil.core.errors import Problem
from veil.core.services.folder import MARK


@pytest.fixture
def storage() -> Iterator[Storage]:
    server = Storage()
    yield server
    server.close()


@pytest.fixture(params=["s3", "webdav"])
def cloud(request: pytest.FixtureRequest, veil: Application, browser: Browser, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> str:  # fmt: skip
    """Drop keeps its files at a service. Return the id of the service."""
    monkeypatch.setattr("veil.core.services.base.WAITS", ())
    monkeypatch.setattr(cloud_module, "TELL", 0.0)
    veil.services.client = storage.client()
    values = S3 if request.param == "s3" else DAV
    reply = browser.post("/api/services", {"type": request.param, "name": "My cloud", "values": values})
    service = str(reply.json["id"])
    choose(browser, service)
    return service


@pytest.fixture
def store(veil: Application) -> DropStore:
    return drop_of(veil).store


def choose(browser: Browser, service: str) -> None:
    assert browser.post("/api/settings", {"addon": "drop", "values": {"place": service}}).status == 200


def files(browser: Browser) -> list[dict[str, Any]]:
    return list(browser.get(f"{API}/files").json["files"])


def places(browser: Browser) -> list[str]:
    return [file["place"] for file in files(browser)]


def there(storage: Storage) -> dict[str, bytes]:
    """What Drop has at the service, without the mark."""
    return {
        name.removeprefix("veil-drop/"): data
        for name, data in storage.files.items()
        if not name.endswith(MARK)
    }


def send_away(browser: Browser, store: DropStore, name: str, data: bytes) -> str:
    """Send a file, wait until it is at the service and delete the copy here."""
    file_id = put(browser, name, data)
    wait_for(lambda: places(browser)[0] == "both")
    store.cloud.drop_copies(everything=True)
    assert places(browser)[0] == "away" and on_disk(store) == []
    return file_id


def test_a_file_moves_to_the_service_and_can_be_fetched_by_every_device(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    data = bytes(range(256)) * 1000
    file_id = send_away(browser, store, "Plan <b>.html", data)
    assert there(storage) == {file_id: data}, "the service does not learn the name"
    assert "Plan" not in "".join(path for _, path in storage.log)
    state = browser.get(f"{API}/files").json
    assert (state["service"], state["files"][0]["service"], state["used"], state["elsewhere"]) == ("My cloud", "My cloud", len(data), 0)  # fmt: skip
    whole = browser.get(f"{API}/download/{file_id}")
    assert whole.status == 200 and whole.body == data
    assert whole.headers["Content-Type"] == "application/octet-stream"
    assert whole.headers["Content-Disposition"].startswith("attachment;")
    assert whole.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src" in whole.headers["Content-Security-Policy"]
    some = browser.send("GET", f"{API}/download/{file_id}", None, {"Range": "bytes=300-999"})
    assert (some.status, some.body, some.headers["Content-Range"]) == (206, data[300:1000], f"bytes 300-999/{len(data)}")  # fmt: skip
    end = browser.send("GET", f"{API}/download/{file_id}", None, {"Range": "bytes=-5"})
    assert (end.status, end.body) == (206, data[-5:])
    assert (
        browser.send("GET", f"{API}/download/{file_id}", None, {"Range": f"bytes={len(data)}-"}).status == 416
    )
    assert on_disk(store) == [], "it only passed through"


def test_dangerous_files_are_never_shown(cloud: str, browser: Browser, store: DropStore) -> None:
    for name in ("page.html", "picture.svg", "script.js"):
        file_id = send_away(browser, store, name, b"<script>alert(1)</script>")
        assert browser.get(f"{API}/media/{file_id}").status == 404
        assert browser.get(f"{API}/download/{file_id}").headers["Content-Type"] == "application/octet-stream"
        browser.post(f"{API}/remove", {"ids": [file_id]})
    assert Browser(browser.port).get(f"{API}/files").status == 401


def test_an_empty_file_works(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:
    file_id = send_away(browser, store, "empty.txt", b"")
    reply = browser.get(f"{API}/download/{file_id}")
    assert (reply.status, reply.body) == (200, b"")


def test_deleting_and_the_end_of_the_time_also_count_at_the_service(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    first, second = send_away(browser, store, "a.txt", b"1"), send_away(browser, store, "b.txt", b"2")
    browser.post(f"{API}/remove", {"ids": [first]})
    wait_for(lambda: set(there(storage)) == {second})
    store._database.write("UPDATE drop_files SET expires = ?", time.time() - 1)
    assert files(browser) == []
    wait_for(lambda: there(storage) == {} and store._rows() == [])


def test_without_a_connection_files_wait_and_nothing_is_lost(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    gone = send_away(browser, store, "old.txt", b"old")
    storage.trouble = lambda method, path: 503
    file_id = put(browser, "a.txt", b"hello")
    wait_for(lambda: browser.get(f"{API}/files").json["problem"] != "")
    assert places(browser) == ["waiting", "away"]
    assert "busy" in browser.get(f"{API}/files").json["problem"]
    assert browser.get(f"{API}/download/{file_id}").body == b"hello", "it can be used meanwhile"
    assert browser.get(f"{API}/download/{gone}").status == 502
    browser.post(f"{API}/remove", {"ids": [gone]})
    assert [file["name"] for file in files(browser)] == ["a.txt"]
    asked = len(storage.log)
    time.sleep(0.2)
    assert len(storage.log) == asked, "it does not ask all the time"
    wait = store.cloud.wait()
    assert wait is not None and 50 < wait <= 60
    storage.trouble = lambda method, path: None
    browser.post(f"{API}/again", {})
    wait_for(lambda: there(storage) == {file_id: b"hello"})
    wait_for(lambda: browser.get(f"{API}/files").json["problem"] == "" and store.cloud.wait() is None)


def test_the_wait_grows_and_has_an_end(
    cloud: str, store: DropStore, browser: Browser, storage: Storage
) -> None:
    storage.trouble = lambda method, path: 503
    put(browser, "a.txt")
    waits = []
    for _ in range(6):
        wait_for(lambda: not store.cloud._running and store.cloud.wait() not in {None, 0.0})
        waits.append(round(store.cloud.wait() or 0))
        store.cloud.again()
    assert waits == [60, 300, 900, 3600, 3600, 3600]


def test_nothing_runs_when_nothing_waits(
    veil: Application, cloud: str, browser: Browser, store: DropStore, storage: Storage
) -> None:
    send_away(browser, store, "a.txt", b"1")
    store._schedule()
    assert veil.addons.alarms.of("drop") is None and not store.cloud._running
    asked = len(storage.log)
    files(browser)
    assert len(storage.log) == asked, "looking at the list does not ask the service"


def test_the_copy_here_goes_after_its_time(veil: Application, cloud: str, browser: Browser, store: DropStore, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(cloud_module, "KEEP_SENT", 0.0)
    put(browser, "a.txt", b"hello")
    wait_for(lambda: on_disk(store) == [], 5)  # It happens without any page.
    assert places(browser) == ["away"]


def test_the_room_at_the_service_is_a_limit_of_its_own(
    cloud: str, browser: Browser, store: DropStore
) -> None:
    store._capacity = lambda place: 1000 if place else 50
    assert begin(browser, "a.bin", 700).status == 200
    assert begin(browser, "b.bin", 301).status == 507
    second = begin(browser, "c.bin", 300)
    assert second.status == 200
    choose(browser, "")
    assert begin(browser, "d.bin", 51).status == 507
    assert begin(browser, "e.bin", 50).status == 200


def test_a_full_disk_first_loses_the_copies(cloud: str, browser: Browser, store: DropStore, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    kept = put(browser, "a.bin", bytes(1000))
    wait_for(lambda: places(browser) == ["both"])
    room = lambda: 1500 if on_disk(store) == [] else 500  # noqa: E731
    monkeypatch.setattr(store, "_free", room)
    assert begin(browser, "b.bin", 1200).status == 200
    assert kept in there(storage) and [file["place"] for file in files(browser) if file["id"] == kept] == [
        "away"
    ]


def test_other_tools_get_the_file_back(cloud: str, veil: Application, browser: Browser, store: DropStore, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    data = b"text " * 1000
    file_id = send_away(browser, store, "a.txt", data)
    offered = drop_of(veil).locate_file(file_id)
    assert offered is not None and offered.path.read_bytes() == data and places(browser) == ["both"]
    store.cloud.drop_copies(everything=True)
    monkeypatch.setattr(addon_module, "SMALL", 10)
    with pytest.raises(Exception, match="Bring to this computer"):
        drop_of(veil).locate_file(file_id)
    job = browser.post(f"{API}/fetch", {"id": file_id}).json["job"]
    assert finish(veil.jobs, job["id"]).state == "succeeded" and places(browser) == ["both"]
    assert browser.post(f"{API}/fetch", {"id": file_id}).json["job"] is None
    assert browser.post(f"{API}/fetch", {"id": "0" * 32}).status == 404
    store.cloud.drop_copies(everything=True)
    monkeypatch.setattr(store.cloud, "_free", lambda: 10)
    job = browser.post(f"{API}/fetch", {"id": file_id}).json["job"]
    done = finish(veil.jobs, job["id"])
    assert done.state == "failed" and "disk space" in done.error and on_disk(store) == []


@pytest.mark.parametrize("answer", [b"", b"short", b"much longer than it was before"])
def test_a_changed_file_at_the_service_is_refused(cloud: str, veil: Application, browser: Browser, store: DropStore, storage: Storage, answer: bytes) -> None:  # fmt: skip
    file_id = send_away(browser, store, "a.txt", b"hello world")
    storage.files[f"veil-drop/{file_id}"] = answer
    assert browser.get(f"{API}/download/{file_id}").status == 502
    job = browser.post(f"{API}/fetch", {"id": file_id}).json["job"]
    assert finish(veil.jobs, job["id"]).state == "failed" and on_disk(store) == []


def test_a_file_that_is_deleted_while_it_moves_leaves_nothing(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    file_id = str(begin(browser, "a.bin", 2_000_000).json["id"])
    part(browser, file_id, 0, bytes(2_000_000))
    tell = store.cloud._tell
    seen: list[list[str]] = []

    def slowly(count: int) -> None:
        if not seen:
            seen.append(places(browser))
            browser.post(f"{API}/remove", {"ids": [file_id]})
        tell(count)

    store.cloud._tell = slowly  # type: ignore[method-assign]
    browser.post(f"{API}/finish", {"id": file_id})
    wait_for(lambda: store._rows() == [] and not store.cloud._running)
    assert seen == [["sending"]] and there(storage) == {} and on_disk(store) == [] and storage.uploads == {}


@pytest.mark.parametrize("gone", [False, True], ids=["service", "no service"])
def test_a_deleted_file_that_is_still_open_goes_later(gone: bool, cloud: str, browser: Browser, store: DropStore, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """Windows cannot delete a file while something reads it, such as the upload itself."""
    file_id = str(begin(browser, "a.bin", 2_000_000).json["id"])
    part(browser, file_id, 0, bytes(2_000_000))
    tell, unlink, still_open = store.cloud._tell, Path.unlink, [True]

    def slowly(count: int) -> None:
        browser.post(f"{API}/remove", {"ids": [file_id]})
        if gone:
            raise Problem("This service was removed.", code="no_service")
        tell(count)

    def like_windows(path: Path, missing_ok: bool = False) -> None:
        if path.name == file_id and still_open[0]:
            raise PermissionError("in use")
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", like_windows)
    store.cloud._tell = slowly  # type: ignore[method-assign]
    browser.post(f"{API}/finish", {"id": file_id})
    wait_for(lambda: files(browser) == [] and there(storage) == {} and not store.cloud._running)
    assert on_disk(store) == [file_id] and len(store._rows()) == 1, "Veil does not forget the file."
    still_open[0] = False
    store.tidy()
    assert on_disk(store) == [] and store._rows() == []


def test_a_start_after_a_crash_brings_everything_together(cloud: str, veil: Application, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    away = send_away(browser, store, "away.txt", b"away")
    storage.trouble = lambda method, path: 503
    waiting = put(browser, "waiting.txt", b"waiting")
    wait_for(lambda: browser.get(f"{API}/files").json["problem"] != "" and not store.cloud._running)
    unknown, unfinished, other = "a" * 32, "b" * 32 + ".part", "notes.txt"
    storage.files |= {f"veil-drop/{unknown}": b"unknown", f"veil-drop/{unfinished}": b"x", f"veil-drop/{other}": b"mine"}  # fmt: skip
    (store._folder / f"{away}.fetch").write_bytes(b"half")
    browser.post("/api/addons/switch", {"addon": "drop", "enabled": False})
    storage.trouble = lambda method, path: None
    browser.post("/api/addons/switch", {"addon": "drop", "enabled": True})
    wait_for(lambda: waiting in there(storage))
    assert set(there(storage)) == {away, waiting, unknown, other}, "only leftovers of Drop are deleted"
    assert sorted(file["name"] for file in files(browser)) == ["Recovered file", "away.txt", "waiting.txt"]
    assert not (drop_of(veil).store._folder / f"{away}.fetch").exists()
    assert browser.get(f"{API}/download/{unknown}").body == b"unknown"


def test_another_place_only_counts_for_new_files(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    send_away(browser, store, "cloud.txt", b"12345")
    choose(browser, "")
    put(browser, "here.txt", b"123")
    state = browser.get(f"{API}/files").json
    assert [(file["name"], file["place"]) for file in state["files"]] == [
        ("here.txt", "here"),
        ("cloud.txt", "away"),
    ]
    assert (state["service"], state["used"], state["elsewhere"]) == ("", 3, 5)
    reply = browser.post("/api/services/remove", {"id": cloud})
    assert reply.status == 409 and "Drop still uses" in reply.json["error"], "its files are still there"
    browser.post(f"{API}/remove", {"ids": [file["id"] for file in state["files"]]})
    wait_for(lambda: there(storage) == {})
    wait_for(lambda: browser.post("/api/services/remove", {"id": cloud}).status == 200)


def test_a_removed_service_does_not_trap_files(cloud: str, veil: Application, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    away = send_away(browser, store, "away.txt", b"1")
    storage.trouble = lambda method, path: 503
    put(browser, "waiting.txt", b"2")
    wait_for(lambda: browser.get(f"{API}/files").json["problem"] != "")
    veil.services.forget_use("drop")  # As if Drop was off for a long time.
    assert browser.post("/api/services/remove", {"id": cloud}).status == 200
    browser.post(f"{API}/again", {})
    wait_for(lambda: places(browser) == ["here", "away"])
    assert browser.get(f"{API}/download/{away}").status == 404
    browser.post(f"{API}/remove", {"ids": [away]})
    wait_for(lambda: [row["name"] for row in store._rows()] == ["waiting.txt"])


def test_only_a_real_service_can_be_chosen(browser: Browser) -> None:
    for value in ("nothing", 5, None, "../x"):
        assert browser.post("/api/settings", {"addon": "drop", "values": {"place": value}}).status in {
            400,
            404,
        }


def test_a_large_file_passes_through_with_little_memory(cloud: str, browser: Browser, store: DropStore, storage: Storage) -> None:  # fmt: skip
    size = 24_000_000
    file_id = str(begin(browser, "a.bin", size).json["id"])
    for start in range(0, size, 8_000_000):
        part(browser, file_id, start, bytes(8_000_000))
    row = store._rows()[0]
    (store._folder / f"{file_id}.part").rename(store._folder / file_id)
    store._database.write("UPDATE drop_files SET state = 'ready' WHERE id = ?", file_id)

    class Nothing:
        """A service that takes everything and remembers nothing."""

        def upload(self, name: str, source: Any, size: int, tell: Any) -> None:
            while data := source.read(65536):
                tell(len(data))

    store.cloud._open = lambda service: Nothing()  # type: ignore[assignment, return-value]
    tracemalloc.start()
    store.cloud._send(row)
    most = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert most < 2_000_000 and store.cloud.sent == size
