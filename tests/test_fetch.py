# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch: the list, loading in parts, pauses and restarts, and servers that lie."""

from __future__ import annotations

import hashlib
import io
import os
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Answer, Browser, FakeWeb, Seen, finish, wait_for
from veil.addons.fetch import loader, runner
from veil.addons.fetch.addon import FetchAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.contract import Addon

API = "/api/addons/fetch/"
MB = 1_000_000
DATA = os.urandom(9 * MB)


class Site:
    """A server with one file. It can send pieces, and it can behave badly."""

    def __init__(self, web: FakeWeb, data: bytes = DATA, *, path: str = "files.example/big.iso", pieces: bool = True,
                 tag: str = '"one"', name: str = "") -> None:  # fmt: skip
        self.data, self.pieces, self.tag, self.name = data, pieces, tag, name
        self.url = f"https://{path}"
        self.asked: list[str] = []
        self.gate = threading.Event()  # Until it is set, only ``first`` bytes of every answer are sent.
        self.gate.set()
        self.first = 100_000
        self.cut: list[int] = []  # The next answers end after so many bytes.
        self.change: Callable[[Seen], Answer | None] = lambda seen: None
        self.busy = self.most = 0
        self._lock = threading.Lock()
        web.pages[path] = self

    def __call__(self, seen: Seen) -> Answer:
        wanted = seen.headers.get("Range", "")
        self.asked.append(wanted)
        if (answer := self.change(seen)) is not None:
            return answer
        start, end, status = 0, len(self.data), 200
        headers = {"ETag": self.tag, "Content-Type": "application/octet-stream"}
        if self.name:
            headers["Content-Disposition"] = self.name
        if self.pieces and wanted and seen.headers.get("If-Range", self.tag) == self.tag:
            first, _, last = wanted.removeprefix("bytes=").partition("-")
            start, end, status = (
                int(first),
                min(len(self.data), int(last) + 1 if last else len(self.data)),
                206,
            )
            if start >= len(self.data):
                return Answer(416, {"Content-Range": f"bytes */{len(self.data)}"})
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(self.data)}"
        headers["Content-Length"] = str(end - start)
        cut = self.cut.pop(0) if self.cut and wanted != "bytes=0-0" else end - start

        def send(write: Callable[[bytes], None]) -> None:
            with self._lock:
                self.busy += 1
                self.most = max(self.most, self.busy)
            try:
                body = self.data[start : start + min(cut, end - start)]
                write(body[: self.first])
                if not self.gate.wait(20):
                    return
                for at in range(self.first, len(body), 100_000):
                    write(body[at : at + 100_000])
            finally:
                with self._lock:
                    self.busy -= 1

        return Answer(status, headers, b"", send)


class Desk:
    def __init__(self, veil: Application, browser: Browser, web: FakeWeb, media: Path) -> None:
        addon: Addon = veil.addons.addons["fetch"]
        assert isinstance(addon, FetchAddon)
        self.veil, self.browser, self.web, self.addon, self.media = veil, browser, web, addon, media

    def post(self, route: str, **data: Any) -> Any:
        return self.browser.post(f"{API}{route}", data)

    def do(self, route: str, **data: Any) -> Any:
        reply = self.post(route, **data)
        assert reply.status == 200, reply.json
        return reply.json

    def folder(self) -> str:
        return str(self.browser.get("/api/shared-folders").json["folders"][0]["id"])

    def look(self, text: str) -> list[dict[str, Any]]:
        job = finish(self.veil.jobs, self.do("look", text=text)["job"]["id"])
        assert job.state == "succeeded", job.error
        return list(job.result["links"])

    def add(self, *urls: str, name: str = "", checksum: str = "", folder: bool = True, **data: Any) -> int:
        links = [
            {"url": url, "name": name or url.rpartition("/")[2] or "file", "checksum": checksum}
            for url in urls
        ]
        return int(self.do("add", links=links, folder=self.folder() if folder else "", **data)["package"])

    def items(self) -> list[dict[str, Any]]:
        return [
            item for package in self.browser.get(f"{API}state").json["packages"] for item in package["items"]
        ]

    def one(self) -> dict[str, Any]:
        (item,) = self.items()
        return item

    def ended(self, count: int = 1) -> list[dict[str, Any]]:
        def over() -> bool:
            states = [item["state"] for item in self.items()]
            return (
                sum(state in {"done", "failed"} for state in states) >= count
                and not self.addon.runner.running
            )

        wait_for(over, 30)
        return self.items()

    def loading(self, item_id: int, least: int = 1) -> None:
        wait_for(lambda: self.addon.runner.now().get(item_id, {}).get("loaded", 0) >= least, 20)

    def saved(self) -> dict[str, bytes]:
        found = {}
        for path in self.media.rglob("*"):
            if path.is_file():
                found[path.relative_to(self.media).as_posix()] = path.read_bytes()
        return found


@pytest.fixture
def desk(veil: Application, browser: Browser, web: FakeWeb, gallery: GalleryAddon, monkeypatch: pytest.MonkeyPatch) -> Desk:  # fmt: skip
    monkeypatch.setattr(loader, "AGAIN", (0.05,) * 6)
    monkeypatch.setattr(runner, "TICK", 0.05)
    return Desk(veil, browser, web, gallery.context.folders("folders")[0])


# --- Collecting ---


def test_links_are_found_and_looked_at(desk: Desk) -> None:
    Site(desk.web, name="attachment; filename*=UTF-8''Stra%C3%9Fe%20%2F..%2Fa.iso")
    Site(desk.web, b"x" * 50, path="files.example/a%20b.txt", pieces=False)
    desk.web.pages["pages.example"] = Answer(200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>")
    sums = hashlib.sha256(DATA).hexdigest()
    text = (
        f'First (https://files.example/big.iso), {sums}\nthen <a href="https://files.example/a%20b.txt">b</a>.\n'
        "https://files.example/big.iso again; https://gone.example/x and https://pages.example/watch?v=1&amp;t=2\n"
        "http://192.168.1.1/router ftp://no.example/x javascript:alert(1) https://files.example:8443/x"
    )
    found = {link["url"]: link for link in desk.look(text)}
    big = found["https://files.example/big.iso"]
    assert (big["name"], big["size"], big["checksum"], big["error"], big["page"]) == (
        "a.iso",
        len(DATA),
        sums,
        "",
        False,
    )
    small = found["https://files.example/a%20b.txt"]
    assert (small["name"], small["size"]) == ("a b.txt", 50)
    assert "no longer exists" in found["https://gone.example/x"]["error"]
    assert found["https://pages.example/watch?v=1&t=2"]["page"] is True
    assert "Private" in found["http://192.168.1.1/router"]["error"]
    assert found["https://files.example:8443/x"]["error"]
    assert len(found) == 6


@pytest.mark.parametrize("text", ["", "no links here", "https://", None, 7, ["https://a.example"]])
def test_a_text_without_links_is_explained(desk: Desk, text: Any) -> None:
    assert desk.post("look", text=text).status == 400


def test_there_is_a_limit_for_links(desk: Desk) -> None:
    text = "\n".join(f"https://a.example/{number}" for number in range(501))
    assert desk.post("look", text=text).status == 400
    assert desk.post("look", text="x" * 2_000_001).status == 413


def test_a_list_of_links_comes_as_a_file(desk: Desk) -> None:
    Site(desk.web)
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "links.txt"}
    sent = desk.browser.send(
        "POST", "/api/files/upload", "# Mine\r\nhttps://files.example/big.iso\r\n".encode("utf-16"), headers
    )
    job = finish(desk.veil.jobs, desk.do("look", file=sent.json["file"]["ref"])["job"]["id"])
    assert [link["size"] for link in job.result["links"]] == [len(DATA)]


def test_a_list_of_links_has_an_end(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.fetch.collecting.MAX_TEXT", 20)
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "links.txt"}
    sent = desk.browser.send("POST", "/api/files/upload", b"https://files.example/big.iso", headers)
    reply = desk.post("look", file=sent.json["file"]["ref"])
    assert reply.status == 413 and "too large" in reply.json["error"]


@pytest.mark.parametrize("link", [
    {"url": "file:///etc/passwd"}, {"url": "ftp://a.example/b"}, {"url": "https://a:b@a.example/b"}, {"url": "https://a.example:22/b"},
    {"url": "https://a.example/b\r\nX: 1"}, {"url": 7}, {}, {"url": "https://a.example/" + "b" * 5000}, {"url": "http://a.example:443/b"},
    {"url": "https://a.example/b", "checksum": "xyz"}, {"url": "https://a.example/b", "name": ""},
    {"url": "https://a.example/b", "name": 7},
])  # fmt: skip
def test_only_usual_links_get_on_the_list(desk: Desk, link: dict[str, Any]) -> None:
    assert desk.post("add", links=[{"name": "a", **link}], folder=desk.folder()).status == 400
    for links in ([], None, "x", [7], [{"url": "https://a.example/b", "name": "a"}] * 501):
        assert desk.post("add", links=links).status == 400
    assert desk.items() == []


def test_only_known_places_are_taken(desk: Desk, tmp_path: Path) -> None:
    link = [{"url": "https://a.example/b", "name": "a"}]
    for place in (
        {"folder": str(tmp_path)},
        {"folder": "0" * 32},
        {"folder": "../x"},
        {"keeper": "text"},
        {"keeper": "../drop"},
    ):
        assert desk.post("add", links=link, **place).status == 400
    assert desk.items() == []


# --- Loading ---


def test_a_large_file_comes_over_several_connections(desk: Desk) -> None:
    site = Site(desk.web)
    site.gate.clear()
    desk.add(site.url)
    wait_for(lambda: site.most == 4)
    site.gate.set()
    (item,) = desk.ended()
    assert (item["state"], item["size"], item["loaded"], item["saved"]) == (
        "done",
        len(DATA),
        len(DATA),
        "big.iso",
    )
    assert desk.saved() == {"Downloads/big.iso": DATA}
    assert site.most == 4


def test_only_as_many_connections_as_chosen(desk: Desk) -> None:
    desk.addon.context.settings.set("connections", 1)
    site = Site(desk.web)
    desk.add(site.url)
    desk.ended()
    assert site.asked == ["bytes=0-"]


def test_a_server_without_pieces_works_too(desk: Desk) -> None:
    site = Site(desk.web, pieces=False)
    desk.add(site.url)
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA} and len(site.asked) == 1


def test_a_file_of_unknown_size(desk: Desk) -> None:
    def answer(seen: Seen) -> Answer:
        def chunks(write: Callable[[bytes], None]) -> None:
            for at in range(0, len(DATA), 1000_000):
                piece = DATA[at : at + 1000_000]
                write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
            write(b"0\r\n\r\n")

        return Answer(200, {"Transfer-Encoding": "chunked"}, b"", chunks)

    desk.web.pages["open.example/a.bin"] = answer
    desk.add("https://open.example/a.bin")
    assert desk.ended()[0]["size"] == len(DATA)
    assert desk.saved() == {"Downloads/a.bin": DATA}


@pytest.mark.parametrize("pieces", [True, False])
def test_an_empty_file(desk: Desk, pieces: bool) -> None:
    site = Site(desk.web, b"", pieces=pieces)
    desk.add(site.url)
    (item,) = desk.ended()
    assert (item["state"], item["size"]) == ("done", 0), item
    assert desk.saved() == {"Downloads/big.iso": b""}


def test_nothing_is_ever_replaced(desk: Desk) -> None:
    site = Site(desk.web, b"new", path="files.example/a.tar.gz")
    (desk.media / "Downloads").mkdir()
    (desk.media / "Downloads" / "a.tar.gz").write_bytes(b"mine")
    if os.name != "nt":
        (desk.media / "Downloads" / "a (2).tar.gz").symlink_to("/nowhere")
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["saved"] == ("a (2).tar.gz" if os.name == "nt" else "a (3).tar.gz")
    assert (desk.media / "Downloads" / "a.tar.gz").read_bytes() == b"mine"
    assert (desk.media / "Downloads" / item["saved"]).read_bytes() == b"new"


def test_a_lost_connection_goes_on_where_it_was(desk: Desk) -> None:
    site = Site(desk.web)
    site.cut = [300_000, 200_000, 150_000, 100_000, 50_000]
    desk.add(site.url)
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}


def test_a_server_that_wants_fewer_connections(desk: Desk) -> None:
    site = Site(desk.web)
    site.change = lambda seen: Answer(503) if site.busy else None
    site.gate.clear()
    desk.add(site.url)
    wait_for(lambda: len(site.asked) > 1)
    site.gate.set()
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}


@pytest.mark.parametrize(
    ("status", "text"), [(404, "no longer"), (403, "log in"), (410, "no longer"), (451, "does not send")]
)
def test_a_refusal_is_explained_at_once(desk: Desk, status: int, text: str) -> None:
    site = Site(desk.web)
    site.change = lambda seen: Answer(status, {}, b"<h1>Secret internals</h1>")
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["state"] == "failed" and text in item["note"] and len(site.asked) == 1
    assert desk.saved() == {}


def test_a_busy_server_is_asked_again_but_not_forever(desk: Desk) -> None:
    site = Site(desk.web)
    site.change = lambda seen: Answer(503)
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["state"] == "failed" and "problem" in item["note"]
    assert len(site.asked) == 7
    site.change = lambda seen: None
    desk.do("resume", ids=[item["id"]])
    assert desk.ended()[0]["state"] == "done"


# --- Servers that lie ---


def test_two_versions_are_never_mixed(desk: Desk) -> None:
    site = Site(desk.web)
    desk.addon.context.settings.set("connections", 1)
    site.gate.clear()
    desk.add(site.url)
    item = desk.one()
    desk.loading(item["id"], 50_000)
    desk.do("pause", ids=[item["id"]])
    wait_for(lambda: not desk.addon.runner.running)
    site.data, site.tag = os.urandom(len(DATA)), '"two"'
    site.gate.set()
    desk.do("resume", ids=[item["id"]])
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": site.data}


@pytest.mark.parametrize(
    "lie", ["bytes 5-9/10", "bytes 0-9", "nonsense", f"bytes 0-{len(DATA)}/{len(DATA)}", "bytes 0-9/*", ""]
)
def test_a_wrong_piece_is_never_used(desk: Desk, lie: str) -> None:
    site = Site(desk.web)
    site.change = lambda seen: Answer(206, {"Content-Range": lie}, b"x" * 10)
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["state"] == "failed", item
    assert desk.saved() == {}


def test_a_piece_of_another_size_starts_again(desk: Desk) -> None:
    """The second connection gets a piece of a file that is longer. Then only one connection is used."""
    site = Site(desk.web, tag="")

    def change(seen: Seen) -> Answer | None:
        first = seen.headers.get("Range", "").removeprefix("bytes=").partition("-")[0]
        if first not in {"", "0"}:
            return Answer(
                206, {"Content-Range": f"bytes {first}-{int(first) + 9}/{len(DATA) + 5}"}, b"x" * 10
            )
        return None

    site.change = change
    desk.add(site.url)
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}


def test_a_server_that_forgets_how_to_send_pieces(desk: Desk) -> None:
    site = Site(desk.web)

    def change(seen: Seen) -> Answer | None:
        if seen.headers.get("Range") != "bytes=0-":
            return Answer(200, {"ETag": site.tag}, DATA)
        return None

    site.change = change
    desk.add(site.url)
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}


@pytest.mark.parametrize("target", [
    "http://127.0.0.1/x", "https://169.254.169.254/latest", "https://192.168.1.1/x", "https://100.64.0.1/x", "http://files.example/x",
    "file:///etc/passwd", "https://files.example:8765/x", "https://inside.example/x",
])  # fmt: skip
def test_no_redirect_leads_home(desk: Desk, target: str) -> None:
    desk.web.addresses["inside.example"] = [["10.0.0.5"]]
    site = Site(desk.web)
    site.change = lambda seen: Answer(302, {"Location": target})
    before = len(desk.web.connections)
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["state"] == "failed"
    assert set(desk.web.connections[before:]) == {desk.web.resolve("files.example")[0]}
    assert {seen.host for seen in desk.web.requests} == {"files.example"}


def test_every_connection_checks_the_address_again(desk: Desk) -> None:
    """The name leads to the internet at first and into the home network later."""
    site = Site(desk.web)
    public = desk.web.resolve("files.example")
    desk.web.addresses["files.example"] = [public, ["192.168.1.1"]]
    desk.add(site.url)
    (item,) = desk.ended()
    assert "192.168.1.1" not in desk.web.connections
    # Then the rest stays missing, unless the first connection was fast enough to load everything.
    assert item["state"] == "failed" or desk.saved() == {"Downloads/big.iso": DATA}


def test_no_cookie_or_password_is_sent(desk: Desk) -> None:
    site = Site(desk.web)
    desk.add(site.url)
    desk.ended()
    for seen in desk.web.requests:
        assert not {"cookie", "authorization", "referer", "origin"} & {name.lower() for name in seen.headers}


# --- Pauses, order and speed ---


def test_a_pause_costs_nothing(desk: Desk) -> None:
    site = Site(desk.web)
    site.first = 1 * MB
    site.gate.clear()
    desk.add(site.url)
    item = desk.one()
    desk.loading(item["id"], 2 * MB)  # A slow computer has too little left for a third connection.
    paused = desk.do("pause")
    assert paused["packages"][0]["items"][0]["state"] == "paused"
    wait_for(lambda: not desk.addon.runner.running)
    kept = desk.one()["loaded"]
    assert kept >= 2 * MB
    assert [path.name for path in (desk.media / "Downloads").iterdir()] != ["big.iso"]
    site.asked.clear()
    site.gate.set()
    desk.do("resume")
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}
    assert "bytes=0-" not in site.asked and all(asked for asked in site.asked)


def test_a_pause_before_the_last_part_began_costs_nothing(desk: Desk) -> None:
    """Then the unfinished file ends before the place where that part begins."""
    site = Site(desk.web)
    site.first = 1 * MB
    site.gate.clear()
    late = threading.Event()
    last: list[str] = []

    def change(seen: Seen) -> Answer | None:
        if seen.headers.get("Range", "").endswith(f"-{len(DATA) - 1}") and not late.is_set():
            last.append(seen.headers["Range"])
            late.wait(10)  # The connection for the last part gets no answer.
        return None

    site.change = change
    desk.add(site.url)
    desk.loading(desk.one()["id"], 1 * MB)
    wait_for(lambda: last)
    desk.do("pause")
    late.set()
    wait_for(lambda: not desk.addon.runner.running)
    site.asked.clear()
    site.gate.set()
    desk.do("resume")
    assert desk.ended()[0]["state"] == "done" and desk.saved() == {"Downloads/big.iso": DATA}
    assert "bytes=0-" not in site.asked


def test_the_list_goes_on_after_a_restart(desk: Desk, web: FakeWeb) -> None:
    site = Site(web)
    site.first = 1 * MB
    site.gate.clear()
    desk.add(site.url)
    desk.loading(desk.one()["id"], 2 * MB)
    folders = desk.veil.folders
    desk.veil.close()
    site.asked.clear()
    site.gate.set()
    again = Application(folders, outbound=web.client(), announce=lambda code: None)
    again.start()
    try:
        addon = again.addons.addons["fetch"]
        assert isinstance(addon, FetchAddon)
        wait_for(lambda: addon.store.items()[0].state == "done", 30)
        assert desk.saved() == {"Downloads/big.iso": DATA}
        assert "bytes=0-" not in site.asked
    finally:
        again.close()


def test_a_missing_unfinished_file_starts_again(desk: Desk) -> None:
    site = Site(desk.web)
    site.gate.clear()
    desk.add(site.url)
    desk.loading(desk.one()["id"], 50_000)
    desk.do("pause")
    wait_for(lambda: not desk.addon.runner.running)
    for path in (desk.media / "Downloads").iterdir():
        path.unlink()
    site.gate.set()
    desk.do("resume")
    assert desk.ended()[0]["state"] == "done"
    assert desk.saved() == {"Downloads/big.iso": DATA}


def test_the_order_of_the_list(desk: Desk) -> None:
    desk.addon.context.settings.set("files_at_once", 1)
    sites = [Site(desk.web, b"x", path=f"files.example/{name}") for name in "abcd"]
    desk.add(*(site.url for site in sites[:3]), start=False)
    desk.add(sites[3].url, start=False)
    ids = {item["name"]: item["id"] for item in desk.items()}
    desk.do("move", id=ids["c"], where="first")
    desk.do("move", id=ids["a"], where="down")
    assert [item["name"] for item in desk.items()] == ["c", "b", "a", "d"]
    desk.do("move", id=ids["c"], where="up")
    package = desk.browser.get(f"{API}state").json["packages"][1]["id"]
    desk.do("move", package=package, where="first")
    assert [item["name"] for item in desk.items()] == ["d", "c", "b", "a"]
    for wrong in (
        {"id": 99, "where": "up"},
        {"id": ids["a"], "where": "x"},
        {"id": "x", "where": "up"},
        {"where": "up"},
    ):
        assert desk.post("move", **wrong).status in {400, 404}
    desk.do("resume")
    desk.ended(4)
    assert [seen.path for seen in desk.web.requests] == ["/d", "/c", "/b", "/a"]


def test_not_more_files_at_once_than_chosen(desk: Desk) -> None:
    desk.addon.context.settings.set("files_at_once", 2)
    sites = [Site(desk.web, DATA[:400_000], path=f"files.example/{number}") for number in range(5)]
    for site in sites:
        site.gate.clear()
    desk.add(*(site.url for site in sites))
    wait_for(lambda: sum(bool(site.asked) for site in sites) == 2)
    time.sleep(0.3)
    assert [bool(site.asked) for site in sites] == [True, True, False, False, False]
    for site in sites:
        site.gate.set()
    assert {item["state"] for item in desk.ended(5)} == {"done"}


@pytest.mark.parametrize("alone", [True, False])
def test_the_speed_has_a_limit(desk: Desk, alone: bool) -> None:
    site = Site(desk.web, DATA[:1_000_000])
    if alone:
        desk.add(site.url, start=False)
        desk.do("limit", id=desk.one()["id"], speed=500)
        started = time.monotonic()
        desk.do("resume")
    else:
        desk.do("limit", speed=500)
        started = time.monotonic()
        desk.add(site.url)
    desk.ended()
    assert 1.5 < time.monotonic() - started < 8
    for wrong in (-1, 1_000_001, "fast", None, 1.5):
        assert desk.post("limit", speed=wrong).status == 400


def test_nothing_runs_when_there_is_nothing_to_do(desk: Desk) -> None:
    site = Site(desk.web, b"x")
    desk.add(site.url)
    desk.ended()
    wait_for(lambda: not [thread for thread in threading.enumerate() if thread.name.startswith("fetch")])
    wait_for(lambda: all(job.finished for job in desk.veil.jobs.all()))
    assert {job.state for job in desk.veil.jobs.all()} == {"succeeded"}
    version = desk.addon.store.version
    time.sleep(1.2)
    assert desk.addon.store.version == version


def test_an_unexpected_fault_is_told_calmly(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> bool:
        raise RuntimeError(f"secret detail in {desk.media}")

    monkeypatch.setattr(loader.Download, "run", broken)
    desk.add(Site(desk.web).url)
    (item,) = desk.ended()
    assert (item["state"], item["note"]) == ("failed", "Something went wrong. Please try again.")


def test_the_list_has_an_end(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.fetch.store.MAX_ITEMS", 3)
    urls = [f"https://files.example/{number}" for number in range(4)]
    links = [{"url": url, "name": "a", "checksum": ""} for url in urls]
    assert desk.post("add", links=links, folder=desk.folder(), start=False).status == 409
    assert desk.items() == []
    desk.do("add", links=links[:3], folder=desk.folder(), start=False)
    reply = desk.post("add", links=links[3:], folder=desk.folder(), start=False)
    assert (
        reply.status == 409 and "Remove finished ones first" in reply.json["error"] and len(desk.items()) == 3
    )


# --- Checksums and archives ---


@pytest.mark.parametrize("kind", ["sha256", "md5"])
def test_a_checksum_is_compared_before_the_file_gets_its_name(desk: Desk, kind: str) -> None:
    right = hashlib.new(kind, DATA).hexdigest()
    site = Site(desk.web)
    desk.add(site.url, checksum=right.upper())
    (item,) = desk.ended()
    assert (item["state"], item["checked"]) == ("done", "right")
    desk.do("remove", ids=[item["id"]])
    desk.add(site.url, checksum="0" * len(right), name="other.iso")
    (item,) = desk.ended()
    assert (item["state"], item["checked"]) == ("failed", "wrong") and "checksum" in item["note"]
    assert "Downloads/other.iso" not in desk.saved()
    asked = len(site.asked)
    desk.do("checksum", id=item["id"], checksum=right)
    (item,) = desk.ended()
    assert (item["state"], item["checked"], len(site.asked)) == ("done", "right", asked), "not loaded again"


def test_a_file_can_be_kept_or_loaded_again_after_a_wrong_checksum(desk: Desk) -> None:
    site = Site(desk.web)
    desk.add(site.url, checksum="0" * 64)
    (item,) = desk.ended()
    asked = len(site.asked)
    desk.do("again", id=item["id"])
    wait_for(lambda: len(site.asked) > asked)
    (item,) = desk.ended()
    assert item["checked"] == "wrong"
    desk.do("keep-anyway", id=item["id"])
    (item,) = desk.ended()
    assert (item["state"], item["checked"]) == ("done", "")
    assert desk.saved() == {"Downloads/big.iso": DATA}
    for route in ("again", "keep-anyway"):
        assert desk.post(route, id=item["id"]).status == 409


def test_a_finished_file_is_checked_later(desk: Desk) -> None:
    site = Site(desk.web)
    desk.add(site.url)
    (item,) = desk.ended()
    for wanted, right in ((hashlib.sha256(DATA).hexdigest(), True), ("1" * 32, False)):
        job = finish(desk.veil.jobs, desk.do("checksum", id=item["id"], checksum=wanted)["job"]["id"])
        assert job.result == {"right": right}
        assert desk.one()["checked"] == ("right" if right else "wrong")
    assert desk.saved() == {"Downloads/big.iso": DATA}
    for wrong in ("", None, "x" * 64, "1" * 40):
        assert desk.post("checksum", id=item["id"], checksum=wrong).status == 400


def packed(**files: bytes) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        for name, data in files.items():
            archive.writestr(name.replace("__", "/"), data)
    return file.getvalue()


def test_an_archive_is_unpacked_next_to_itself(desk: Desk) -> None:
    data = packed(a=b"1", b__c=b"2")
    site = Site(desk.web, data, path="files.example/Trip.zip")
    (desk.media / "Downloads" / "Trip").mkdir(parents=True)
    desk.add(site.url, unpack=True)
    (item,) = desk.ended()
    assert (item["state"], item["unpacked"], item["note"]) == ("done", "Trip (2)", "")
    assert desk.saved() == {
        "Downloads/Trip.zip": data,
        "Downloads/Trip (2)/a": b"1",
        "Downloads/Trip (2)/b/c": b"2",
    }


def test_a_bad_archive_stays_packed(desk: Desk) -> None:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("../../outside.txt", "x")
    site = Site(desk.web, file.getvalue(), path="files.example/Bad.zip")
    desk.add(site.url, unpack=True)
    (item,) = desk.ended()
    assert (item["state"], item["unpacked"]) == ("done", "") and "outside" in item["note"]
    assert set(desk.saved()) == {"Downloads/Bad.zip"}
    assert not list(desk.media.parent.rglob("outside.txt"))


# --- Where files go ---


def test_without_a_folder_files_stay_here(desk: Desk) -> None:
    site = Site(desk.web, b"\x89PNG", path="files.example/a.png")
    desk.add(site.url, folder=False)
    (item,) = desk.ended()
    assert item["here"] and desk.saved() == {}
    reply = desk.browser.get(f"{API}file/{item['id']}")
    assert reply.body == b"\x89PNG"
    assert (
        reply.headers["Content-Type"] == "application/octet-stream"
        and "a.png" in reply.headers["Content-Disposition"]
    )
    offered = desk.browser.get("/api/files?source=fetch&kinds=image").json
    assert [file["ref"] for file in offered["items"]] == [f"fetch:{item['id']}"]
    assert desk.veil.addons.inputs.open(f"fetch:{item['id']}").path.read_bytes() == b"\x89PNG"
    files = desk.addon._files
    if os.name != "nt":
        assert [path.stat().st_mode & 0o777 for path in files.iterdir()] == [0o600]
    desk.do("remove", ids=[item["id"]])
    assert not list(files.iterdir()) and desk.items() == []
    for wrong in (str(item["id"]), "0", "-1", "x", "1e5", "9" * 30):
        assert desk.browser.get(f"{API}file/{wrong}").status == 404


def test_files_go_to_drop(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    site = Site(desk.web, b"hello", path="files.example/a.txt")
    desk.do("add", links=[{"url": site.url, "name": "a.txt"}], keeper="drop")
    (item,) = desk.ended()
    assert item["state"] == "done" and "a.txt" in item["note"] and not item["ready"]
    assert [file["name"] for file in desk.browser.get("/api/addons/drop/files").json["files"]] == ["a.txt"]
    monkeypatch.setattr("veil.addons.drop.store.MAX_FILES", 1)
    desk.do("add", links=[{"url": site.url, "name": "b.txt"}], keeper="drop")
    item = desk.ended(2)[1]
    assert item["state"] == "done" and item["here"] and "here instead" in item["note"]


def test_a_folder_that_was_taken_away(desk: Desk, gallery: GalleryAddon) -> None:
    site = Site(desk.web)
    desk.add(site.url, start=False)
    gallery.context.settings.set("folders", [])
    desk.do("resume")
    (item,) = desk.ended()
    assert item["state"] == "failed" and "not there at the moment" in item["note"]
    assert desk.saved() == {} and site.asked == []


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_a_link_does_not_lead_out_of_the_folder(desk: Desk, tmp_path: Path) -> None:
    site = Site(desk.web, b"x")
    desk.add(site.url, start=False)
    (tmp_path / "outside").mkdir()
    (desk.media / "Downloads").rmdir()
    (desk.media / "Downloads").symlink_to(tmp_path / "outside")
    desk.do("resume")
    assert desk.ended()[0]["state"] == "failed"
    assert not list((tmp_path / "outside").iterdir())


def test_the_disk_keeps_its_reserve(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    room = 5 * MB
    monkeypatch.setattr(runner, "has_room", lambda folder, needed: needed <= room)
    site = Site(desk.web)
    desk.add(site.url)
    (item,) = desk.ended()
    assert item["state"] == "failed" and "disk space" in item["note"]
    assert site.asked == ["bytes=0-"]
    # Two files that fit alone but not together.
    room = 13 * MB
    other = Site(desk.web, path="files.example/other.iso")
    for one in (site, other):
        one.gate.clear()
    desk.do("resume", ids=[item["id"]])
    desk.loading(item["id"], 50_000)
    desk.add(other.url)
    wait_for(lambda: [entry["state"] for entry in desk.items()][1] == "failed")
    site.gate.set()
    assert desk.ended(2)[0]["state"] == "done"


def test_a_file_without_an_end_does_not_fill_the_disk(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loader, "SPACE_CHECK", 1 * MB)
    written = 0

    def room(folder: Path, needed: int) -> bool:
        return written < 3 * MB

    def answer(seen: Seen) -> Answer:
        def chunks(write: Callable[[bytes], None]) -> None:
            nonlocal written
            while written < 50 * MB:
                write(b"186a0\r\n" + bytes(100_000) + b"\r\n")
                written += 100_000

        return Answer(200, {"Transfer-Encoding": "chunked"}, b"", chunks)

    monkeypatch.setattr(runner, "has_room", room)
    desk.web.pages["open.example/a.bin"] = answer
    desk.add("https://open.example/a.bin")
    (item,) = desk.ended()
    assert item["state"] == "failed" and "disk space" in item["note"]
    assert written < 20 * MB


# --- Removing ---


def test_removing_stops_and_cleans_up(desk: Desk) -> None:
    site = Site(desk.web)
    site.gate.clear()
    desk.add(site.url)
    item = desk.one()
    desk.loading(item["id"], 50_000)
    desk.do("remove", ids=[item["id"]])
    assert desk.items() == []
    wait_for(lambda: not list((desk.media / "Downloads").iterdir()))
    site.gate.set()


def test_removing_a_paused_download_cleans_up_and_a_finished_file_stays(desk: Desk) -> None:
    site = Site(desk.web)
    site.gate.clear()
    desk.add(site.url)
    desk.loading(desk.one()["id"], 50_000)
    desk.do("pause")
    wait_for(lambda: not desk.addon.runner.running)
    assert list((desk.media / "Downloads").iterdir())
    desk.do("remove", ids=[desk.one()["id"]])
    assert not list((desk.media / "Downloads").iterdir())
    site.gate.set()
    desk.add(site.url)
    desk.ended()
    desk.do("remove")
    assert desk.items() == [] and desk.saved() == {"Downloads/big.iso": DATA}


def test_the_state_is_small_while_nothing_changes(desk: Desk) -> None:
    desk.add("https://a.example/b", start=False)
    full = desk.browser.get(f"{API}state").json
    assert "packages" in full
    assert "packages" not in desk.browser.get(f"{API}state?version={full['version']}").json
    assert str(desk.media) not in str(full), "no address of this computer"


def test_leftovers_of_private_files_go_at_the_start(desk: Desk) -> None:
    files = desk.addon._files
    (files / ("a" * 32)).write_text("old")
    (files / f".veil-fetch-{'b' * 32}.loading").write_text("old")
    desk.addon._tidy()
    assert not list(files.iterdir())


def test_a_stranger_gets_nothing(desk: Desk, server: Any) -> None:
    stranger = Browser(server.port)
    for route in ("state", "file/1"):
        assert stranger.get(f"{API}{route}").status == 401
    for route in (
        "look",
        "add",
        "pause",
        "resume",
        "again",
        "keep-anyway",
        "checksum",
        "rename",
        "move",
        "limit",
        "remove",
    ):
        assert stranger.post(f"{API}{route}", {}).status in {401, 403}


# --- One group with settings of its own ---


def test_a_group_has_its_own_connections_and_speed(desk: Desk) -> None:
    site = Site(desk.web)
    desk.add(site.url, connections=1, speed=50_000)
    (item,) = desk.ended()
    assert (item["state"], item["limit"]) == ("done", 50_000)
    assert site.asked == ["bytes=0-"]
    link = [{"url": site.url, "name": "a"}]
    for wrong in ({"connections": 9}, {"connections": -1}, {"connections": True}, {"connections": "2"}, {"speed": 1.5}, {"speed": 1_000_001}):  # fmt: skip
        assert desk.post("add", links=link, **wrong).status == 400


def test_a_wrong_link_does_not_stop_the_others(desk: Desk) -> None:
    site = Site(desk.web)
    links = [
        {"url": site.url, "name": "good.iso"}, {"url": "file:///etc/passwd", "name": "bad"},
        {"url": "https://a.example/b", "name": ""}, {"url": "https://a.example/c", "name": "c", "checksum": "xyz"},
    ]  # fmt: skip
    reply = desk.do("add", links=links, folder=desk.folder())
    assert reply["added"] == 1 and [one["name"] for one in reply["left_out"]] == [
        "bad",
        "https://a.example/b",
        "c",
    ]
    assert all(one["why"] for one in reply["left_out"])
    assert [item["name"] for item in desk.ended()] == ["good.iso"]


def test_files_that_are_there_are_left_out_if_wanted(desk: Desk) -> None:
    site = Site(desk.web)
    size = len(DATA)

    def add(*links: dict[str, Any], **data: Any) -> tuple[int, int]:
        reply = desk.do("add", links=list(links), folder=desk.folder(), **data)
        return reply["added"], len(reply["left_out"])

    big = {"url": site.url, "name": "big.iso", "size": size}
    assert add(big, big, duplicates="skip") == (1, 1), "the same link twice in one group"
    desk.ended()
    other = {**big, "url": "https://mirror.example/big.iso"}
    assert add(big, other, duplicates="skip", start=False) == (0, 2)
    assert add({**other, "size": size + 1}, duplicates="skip", start=False) == (1, 0), (
        "another file with this name"
    )
    assert add(big) == (1, 0)
    desk.ended(2)
    assert sorted(desk.saved()) == ["Downloads/big (2).iso", "Downloads/big.iso"]
    # Somebody took both away. Then the file is wanted again.
    for name in desk.saved():
        (desk.media / name).unlink()
    assert add(big, duplicates="skip", start=False) == (1, 0)
