# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Requests against a real server on loopback."""

from __future__ import annotations

import asyncio
import re
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import GALLERY_THUMB, PASSWORD, Answer, Browser, FakeWeb, Seen, open_api_page
from veil import __version__
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.web import server as server_module
from veil.web.endpoints import all_endpoints
from veil.web.exchange import Endpoint, content_disposition

IMAGE = "https://img.gallery.example/gallery//images/105/a.jpg"
MEDIA = f"/api/addons/booru/media?source=gallery&url={IMAGE}"
JPEG = {"Content-Type": "image/jpeg"}


# --- Login and sessions ---


def endpoints(veil: Application, method: str) -> list[Endpoint]:
    return [item for item in all_endpoints(veil.own) if item.method == method and not item.public]


def test_only_these_routes_are_open_to_strangers(veil: Application) -> None:
    assert {item.path for item in all_endpoints(veil.own) if item.public} == {
        "/api/health", "/api/session", "/api/setup", "/api/setup/link", "/api/login",
        "/api/join", "/api/pair", "/api/password/reset", "/api/password/reset/link",
    }  # fmt: skip


def test_first_setup_needs_the_code_from_the_terminal(veil: Application, server: Browser) -> None:
    codes: list[str] = []
    veil.setup_code._announce = codes.append
    assert server.get("/api/session").json["setup_required"] is True
    assert server.post("/api/setup", {"code": "WRONG", "password": PASSWORD}).status == 401
    # What is refused never uses up the code, and an easy password is refused like a short one.
    for wrong in ({"password": "short"}, {"password": "Password1!"}, {"name": "x" * 500}, {"colour": "none"}):
        assert server.post("/api/setup", {"code": codes[0], "password": PASSWORD, **wrong}).status == 400, (
            wrong
        )
    reply = server.post("/api/setup", {"code": codes[0], "password": PASSWORD})
    assert reply.status == 200
    server.csrf = reply.json["csrf"]
    assert server.get("/api/addons").status == 200
    assert server.post("/api/setup", {"code": codes[0], "password": "another password"}).status == 409
    assert veil.owner.verify(PASSWORD)


def test_every_api_route_needs_a_session(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    for endpoint in endpoints(veil, "GET"):
        assert stranger.get(endpoint.path).status == 401, endpoint.path
    for endpoint in endpoints(veil, "POST"):
        assert stranger.post(endpoint.path, {}).status == 401, endpoint.path
    assert stranger.get("/api/addons/gallery/media/x").status == 401
    assert stranger.get("/api/unknown").status == 401


def test_every_change_needs_the_csrf_token(veil: Application, browser: Browser) -> None:
    for path in [endpoint.path for endpoint in endpoints(veil, "POST")]:
        for token in (None, "", "wrong", "ümlaut".encode().decode("latin-1")):
            assert browser.send("POST", path, {}, {"X-Veil-CSRF": token}).status == 403, path


@pytest.mark.parametrize(
    ("header", "value", "status"),
    [("Origin", None, 403), ("Origin", "http://evil.example", 403), ("Content-Type", "text/plain", 415),
     ("Content-Type", None, 415), ("Host", "evil.example", 403)],
)  # fmt: skip
def test_changes_from_other_websites_are_refused(
    browser: Browser, header: str, value: str | None, status: int
) -> None:
    assert (
        browser.send("POST", "/api/addons/booru/sources/remove", {"id": "gallery"}, {header: value}).status
        == status
    )
    assert len(browser.get("/api/addons/booru/sources").json["sources"]) == 3


def test_other_websites_cannot_embed_answers(browser: Browser) -> None:
    for site in ("cross-site", "same-site"):
        assert browser.get("/api/addons/booru/items", Sec_Fetch_Site=site).status == 403


def test_logout_ends_one_or_all_sessions(veil: Application, browser: Browser) -> None:
    phone = Browser(browser.port)
    phone.login()
    sessions = browser.get("/api/sessions").json["sessions"]
    assert [item["current"] for item in sessions] == [True, False]
    old_cookie = phone.cookie
    phone.post("/api/logout")
    phone.cookie = old_cookie
    assert phone.get("/api/addons").status == 401
    assert browser.get("/api/addons").status == 200

    phone.login()
    other = next(item["id"] for item in browser.get("/api/sessions").json["sessions"] if not item["current"])
    assert browser.post("/api/sessions/end", {"id": other}).status == 200
    assert phone.get("/api/addons").status == 401

    phone.login()
    old_cookie = browser.cookie
    browser.post("/api/logout-all")
    browser.cookie = old_cookie
    assert browser.get("/api/addons").status == 401
    assert phone.get("/api/addons").status == 401
    assert veil.sessions.all(veil.own.profile.id) == []


def test_a_new_login_replaces_the_old_cookie(browser: Browser) -> None:
    old = browser.cookie
    browser.login()
    assert browser.cookie != old
    browser.cookie = old
    assert browser.get("/api/addons").status == 401


def test_strangers_use_no_memory_and_end_no_session(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    for number in range(100):
        stranger.cookie = f"veil_session_{browser.port}=made-up-{number}"
        for path in ("/", "/shell/main.js", "/addons/gallery/index.js", "/api/addons/booru/items"):
            assert "Set-Cookie" not in stranger.get(path).headers
    assert len(veil.sessions.all(veil.own.profile.id)) == 1
    assert browser.get("/api/addons").status == 200


def test_wrong_passwords_are_slowed_down_and_waiting_helps(veil: Application, server: Browser) -> None:
    now = [0.0]
    veil.limiter._clock = lambda: now[0]
    veil.owner.set(PASSWORD)
    statuses = [Browser(server.port).login(f"guess {n}").status for n in range(30)]
    assert statuses == [401] * 5 + [429] * 25
    reply = server.login()
    assert reply.status == 429, "even the right password has to wait"
    now[0] += int(reply.headers["Retry-After"])
    assert server.login().status == 200


# --- Pages ---


def test_page_and_assets_are_served_with_one_version(server: Browser) -> None:
    page = server.get("/")
    assert page.status == 200
    assert f"tokens.css?v={__version__}".encode() in page.body
    assert b"__VEIL_VERSION__" not in page.body
    asset = server.get(f"/tokens.css?v={__version__}")
    assert asset.status == 200
    assert "immutable" in asset.headers["Cache-Control"]
    assert "immutable" not in server.get("/tokens.css?v=0").headers["Cache-Control"]


@pytest.mark.parametrize(
    "path",
    [
        "/sources.json",
        "/static/../sources.json",
        "/static/%2e%2e/app.py",
        "/../app.py",
        "//etc/passwd",
        "/static/C:/x",
        "/addons/booru/sources.py",
        "/addons/booru/../sources.py",
        "/addons/booru/%2e%2e/addon.py",
        "/addons/gallery/../../booru/ui/index.js",
        "/addons/unknown/index.js",
        "/addons/booru",
    ],
)
def test_private_files_are_not_served(browser: Browser, path: str) -> None:
    assert browser.get(path).status == 404


def test_public_source_list_has_no_credentials_or_paths(browser: Browser, tmp_path: Path) -> None:
    body = browser.get("/api/addons").body
    assert b"test-key" not in body
    assert b"1234567" not in body
    assert tmp_path.name.encode() not in body


def test_bad_requests_get_a_short_answer(browser: Browser) -> None:
    assert (
        browser.send("POST", "/api/addons/booru/search", None, {"Content-Length": "99999999"}).status == 413
    )
    assert browser.send("POST", "/api/addons/booru/search", None, {"Content-Length": "x"}).status == 400
    assert (
        browser.send("POST", "/api/addons/booru/search", None, {"Transfer-Encoding": "chunked"}).status == 411
    )
    assert browser.send("PUT", "/api/addons/booru/search").status == 501
    assert browser.post("/api/addons/booru/search", {"source": "missing"}).status == 400


def test_sources_can_be_removed_even_after_using_them(
    veil: Application, browser: Browser, web: FakeWeb
) -> None:
    web.pages["open.example"] = lambda seen: Answer(body=open_api_page(seen.path, 5))
    assert (
        len(browser.post("/api/addons/booru/search", {"source": "openapi", "tags": "cat"}).json["items"]) == 5
    )
    assert browser.post("/api/addons/booru/sources/remove", {"id": "openapi"}).status == 200
    assert "openapi" not in veil.addons.addons["booru"].sources.clients  # type: ignore[attr-defined]
    assert browser.get("/api/addons/booru/items").status == 200


def test_source_errors_do_not_reveal_credentials(browser: Browser, web: FakeWeb) -> None:
    web.pages["api.keyed.example"] = Answer(500)
    reply = browser.post("/api/addons/booru/search", {"source": "keyed", "tags": "cat"})
    assert reply.status == 502
    assert b"test-key" not in reply.body
    assert "test-key" in web.requests[0].path


# --- Media ---


def test_remote_media_is_passed_on_with_ranges(browser: Browser, web: FakeWeb) -> None:
    def answer(seen: object) -> Answer:
        wanted = web.requests[-1].headers.get("Range")
        if wanted == "bytes=2-4":
            return Answer(206, {**JPEG, "Content-Range": "bytes 2-4/10"}, b"234")
        if wanted:
            return Answer(416, {"Content-Range": "bytes */10"})
        return Answer(200, JPEG, b"0123456789")

    web.pages["img.gallery.example"] = answer
    whole = browser.get(MEDIA)
    assert (whole.status, whole.body, whole.headers["Content-Type"]) == (200, b"0123456789", "image/jpeg")
    part = browser.get(MEDIA, Range="bytes=2-4")
    assert (part.status, part.body, part.headers["Content-Range"]) == (206, b"234", "bytes 2-4/10")
    assert browser.get(MEDIA, Range="bytes=99-").status == 416
    assert browser.get(MEDIA, Range="bytes=0-1,3-4").body == b"0123456789"
    sent = web.requests[0].headers
    assert "Cookie" not in sent, "the login cookie must never leave Veil"


@pytest.mark.parametrize("content_type", ["image/svg+xml", "text/html", "application/javascript"])
def test_dangerous_media_types_are_refused(browser: Browser, web: FakeWeb, content_type: str) -> None:
    web.pages["img.gallery.example"] = Answer(
        body=b"<svg onload=alert(1)>", headers={"Content-Type": content_type}
    )
    for path in (MEDIA, MEDIA.replace("/media", "/download")):
        reply = browser.get(path)
        assert reply.status == 502
        assert b"svg" not in reply.body


def test_only_addresses_of_the_source_are_proxied(browser: Browser, web: FakeWeb) -> None:
    web.pages["thumbs.gallery.example"] = Answer(body=b"small", headers=JPEG)
    thumb = GALLERY_THUMB.replace("?", "%3F")
    assert browser.get(f"/api/addons/booru/media?source=gallery&kind=thumb&url={thumb}").body == b"small"
    before = len(web.requests)
    for url in (
        "https://evil.example/thumbnails/1/thumbnail_a.jpg",
        "http://127.0.0.1/",
        IMAGE.replace("gallery.", "x."),
    ):
        for kind in ("", "&kind=thumb"):
            assert browser.get(f"/api/addons/booru/media?source=gallery{kind}&url={url}").status == 400
    assert len(web.requests) == before


def test_media_redirects_stay_inside_the_source(browser: Browser, web: FakeWeb) -> None:
    web.pages["img.gallery.example"] = Answer(
        302, {"Location": "https://evil.example/gallery/images/1/a.jpg"}
    )
    assert browser.get(MEDIA).status == 502
    assert [seen.host for seen in web.requests] == ["img.gallery.example"]


@pytest.fixture
def media(gallery: GalleryAddon, browser: Browser, tmp_path: Path) -> Path:
    folder = tmp_path / "media"
    (folder / "clip ä.mp4").write_bytes(b"0123456789")
    (tmp_path / "outside.jpg").write_bytes(b"outside")
    return folder


def gallery_items(browser: Browser, gallery: GalleryAddon, **query: object) -> list[dict[str, Any]]:
    gallery.index.scan(lambda: None, lambda seen: None)
    name = browser.post("/api/addons/gallery/browse", query).json["list"]
    return list(browser.get(f"/api/addons/gallery/items?list={name}").json["items"])


def test_local_files_are_served_with_ranges(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    (item,) = gallery_items(browser, gallery)
    assert str(media) not in str(item)
    url = item["url"]
    assert browser.get(url).body == b"0123456789"
    for wanted, status, body in (("bytes=2-4", 206, b"234"), ("bytes=-3", 206, b"789"), ("bytes=7-", 206, b"789"),
                                 ("bytes=0-99", 206, b"0123456789"), ("bytes=10-", 416, b""), ("bytes=-0", 416, b"")):  # fmt: skip
        reply = browser.get(url, Range=wanted)
        assert (reply.status, reply.body) == (status, body), wanted
    assert (
        "filename*=UTF-8''clip%20%C3%A4.mp4"
        in browser.get(item["download_url"]).headers["Content-Disposition"]
    )
    for unknown in ("unknown", "0", "999", "-1", "1e3", "..%2Foutside.jpg", "9" * 30):
        for kind in ("media", "download", "tile", "view"):
            assert browser.get(f"/api/addons/gallery/{kind}/{unknown}").status == 404, unknown
    assert Browser(browser.port).get(url).status == 401


def test_saved_local_files_cannot_leave_the_folder(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    unsafe = [
        "../outside.jpg",
        str(media.parent / "outside.jpg"),
        "\\\\server\\share\\a.jpg",
        "C:\\a.jpg",
        5,
    ]
    old = "/api/addons/gallery/saved/import"
    for path in unsafe:
        assert browser.post(old, {"paths": ["clip ä.mp4", path]}).status == 400
        assert browser.post("/api/addons/gallery/saved/change", {"ids": [path], "saved": True}).status in {
            200,
            400,
        }
        assert gallery_items(browser, gallery, saved=True) == []
    assert browser.post(old, {"paths": ["clip ä.mp4", "gone.jpg"]}).status == 200
    items = gallery_items(browser, gallery, saved=True)
    assert [(item["name"], item["saved"]) for item in items] == [("clip ä.mp4", True)]
    assert browser.get(items[0]["url"]).status == 200


def test_a_batch_can_be_downloaded_in_parts_and_twice(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    (item,) = gallery_items(browser, gallery)
    browser.post("/api/addons/gallery/saved/change", {"ids": [item["id"]], "saved": True})
    job = browser.post("/api/addons/gallery/export", {}).json["job"]["id"]
    deadline = time.monotonic() + 10
    while browser.get(f"/api/jobs/{job}").json["job"]["state"] != "succeeded":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    path = f"/api/jobs/{job}/file"
    whole = browser.get(path).body
    assert whole.startswith(b"PK")
    assert browser.get(path, Range="bytes=1-3").body == whole[1:4]
    assert browser.get(path).body == whole
    assert browser.post("/api/jobs/cancel", {"id": job}).status == 200
    assert browser.get(path).status == 404


def test_large_lists_of_saved_items_are_accepted(browser: Browser) -> None:
    records = [
        {"url": IMAGE.replace("a.jpg", f"{n}.jpg"), "search_tags": ["a long tag name"] * 20}
        for n in range(1000)
    ]
    assert browser.post("/api/addons/booru/export", {"source": "gallery", "records": records}).status == 200


def test_download_names_are_safe_in_headers() -> None:
    header = content_disposition("video \N{CRAB}\r\nX: y.mp4")
    assert header.isascii()
    assert "\r" not in header
    assert 'filename="video _X: y.mp4"' in header
    assert "filename*=UTF-8''video%20%F0%9F%A6%80X%3A%20y.mp4" in header


# --- Limits of the server ---


def closed_by_server(connection: socket.socket) -> bool:
    connection.settimeout(5)
    try:
        return connection.recv(1000) == b""
    except ConnectionError:
        return True


def test_slow_requests_are_cut_off(server: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_module, "READ_DEADLINE", 0.4)
    with socket.create_connection(("127.0.0.1", server.port)) as connection:
        stop = threading.Event()

        def drip() -> None:
            while not stop.wait(0.05):
                try:
                    connection.sendall(b"G")
                except OSError:
                    return

        thread = threading.Thread(target=drip)
        thread.start()
        started = time.monotonic()
        assert closed_by_server(connection)
        assert time.monotonic() - started < 4
        stop.set()
        thread.join(5)


def test_the_end_of_an_answer_is_sent_at_once() -> None:
    """Without this option, a system keeps the last part of an answer back for up to 40 ms on a connection that is used again."""

    async def options() -> list[int]:
        found: list[int] = []

        def connected(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            found.append(writer.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY))
            writer.close()

        listener = server_module.open_socket("127.0.0.1", 0)
        async with await asyncio.start_server(connected, sock=listener):
            reader, writer = await asyncio.open_connection(*listener.getsockname())
            await reader.read()
            writer.close()
            await writer.wait_closed()
        return found

    # The loop that Veil uses. The usual one of Windows accepts connections in another way.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        (chosen,) = runner.run(options())
    assert chosen


def test_the_number_of_connections_is_limited(server: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_module, "MAX_CONNECTIONS", 5)
    address = ("127.0.0.1", server.port)
    waiting = [socket.create_connection(address) for _ in range(5)]
    time.sleep(0.2)
    with socket.create_connection(address) as extra:
        assert closed_by_server(extra)
    for connection in waiting:
        connection.close()
    wait_until(lambda: server_answers(server))


def server_answers(server: Browser) -> bool:
    try:
        return server.get("/api/health").status == 200
    except OSError:
        return False


def wait_until(ready: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not ready():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def read_until(browser: Browser, ready: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    """Ask for more posts like the page does, until something is there."""
    for _ in range(400):
        reply: dict[str, Any] = browser.get("/api/addons/booru/items").json
        if ready(reply):
            return reply
        time.sleep(0.02)
    raise AssertionError("nothing was found")


def test_a_first_page_full_of_avoided_posts_is_skipped(browser: Browser, web: FakeWeb) -> None:
    def page(seen: Seen) -> Answer:
        body = open_api_page(seen.path, 100)
        return Answer(body=re.sub(rb'tags="tag_(\d|[1-4]\d)"', b'tags="rain"', body))

    web.pages["open.example"] = page
    assert browser.post("/api/addons/booru/avoid", {"source": "openapi", "tags": ["rain"]}).status == 200
    first = browser.post("/api/addons/booru/search", {"source": "openapi", "tags": "cat"}).json
    assert first["items"] or first["loading"], "the page must learn that more is coming"
    reply = read_until(browser, lambda reply: bool(reply["items"]))
    assert reply["items"][0]["tags"] == ["tag_50"]


def test_looking_for_posts_that_are_not_hidden_ends(browser: Browser, web: FakeWeb) -> None:
    def page(seen: Seen) -> Answer:
        return Answer(body=re.sub(rb'tags="[^"]*"', b'tags="rain"', open_api_page(seen.path, 100_000)))

    web.pages["open.example"] = page
    browser.post("/api/addons/booru/avoid", {"source": "openapi", "tags": ["rain"]})
    browser.post("/api/addons/booru/search", {"source": "openapi", "tags": "cat"})
    reply = read_until(browser, lambda reply: bool(reply["error"]))
    assert "hide" in reply["error"] and not reply["loading"]
    pages = len(web.requests)
    assert 10 < pages < 40
    time.sleep(0.2)
    assert len(web.requests) == pages, "it does not go on by itself"
    browser.get("/api/addons/booru/items")  # The user asked to look further.
    read_until(browser, lambda reply: bool(reply["error"]))
    assert len(web.requests) > pages


def test_ratings_are_filtered_and_remembered(browser: Browser, web: FakeWeb, veil: Application) -> None:
    ratings = ["safe", "questionable", "explicit", "sensitive", ""]

    def page(seen: Seen) -> Answer:
        body = open_api_page(seen.path, 5).decode()
        for number, rating in enumerate(ratings):
            body = body.replace(f'tags="tag_{number}"', f'tags="{rating or "none"}" rating="{rating}"')
        return Answer(body=body.encode())

    def shown(reply: dict[str, Any]) -> set[str]:
        return {item["tags"][0] for item in reply["items"]}

    web.pages["open.example"] = page
    search = {"source": "openapi", "tags": "cat"}
    assert len(browser.post("/api/addons/booru/search", search).json["items"]) == 5
    reply = browser.post("/api/addons/booru/rating", {"rating": "Hide explicit posts"}).json
    assert shown(reply) == {"safe", "sensitive", "questionable"} and reply["reset"] and reply["hidden"] == 2
    assert browser.post("/api/addons/booru/rating", {"rating": "Only safe posts"}).status == 200
    assert shown(browser.post("/api/addons/booru/search", search).json) == {"safe"}, "also for new searches"
    assert browser.post("/api/addons/booru/rating", {"rating": "Nonsense"}).status == 400
    values = {addon["id"]: addon["values"] for addon in browser.get("/api/addons").json["addons"]}
    assert values["booru"]["rating"] == "Only safe posts"
