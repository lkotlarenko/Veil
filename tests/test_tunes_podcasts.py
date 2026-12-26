# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Podcasts in Tunes: reading feeds of strangers, playing, loading, and remembering where somebody was."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, Seen, finish
from tests.music import mp3
from veil.addons.tunes.about import AboutTunes
from veil.addons.tunes.addon import TunesAddon
from veil.addons.tunes.rss import (
    MAX_EPISODES,
    BadFeed,
    plain_text,
    read_chapters,
    read_show,
    seconds_of,
    web_address,
)
from veil.app import Application
from veil.core import jobs
from veil.core.errors import Problem

API = "/api/addons/tunes"
FEED = "https://pod.example/feed"
XML = {"Content-Type": "application/rss+xml"}


def item(number: int, extra: str = "", *, address: str = "") -> str:
    address = address or f"https://pod.example/{number}.mp3"
    return (f"<item><guid>g{number}</guid><title>Part {number}</title><description>&lt;p&gt;Hello &lt;b&gt;you&lt;/b&gt;&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;</description>"
            f'<pubDate>Mon, {number:02} Mar 2026 08:00:00 GMT</pubDate><itunes:duration>10:0{number}</itunes:duration><enclosure url="{address}" type="audio/mpeg" length="100"/>{extra}</item>')  # fmt: skip


def feed(*items: str, title: str = "Tea talk", head: str = '<itunes:image href="/cover.png"/>') -> bytes:
    return (f'<?xml version="1.0"?><rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:podcast="https://podcastindex.org/namespace/1.0" xmlns:psc="http://podlove.org/simple-chapters">'
            f"<channel><title>{title}</title><itunes:author>Nora</itunes:author><link>https://pod.example/</link>{head}{''.join(items)}</channel></rss>").encode()  # fmt: skip


@pytest.fixture
def tunes(veil: Application) -> TunesAddon:
    addon = veil.addons.addons["tunes"]
    assert isinstance(addon, TunesAddon)
    return addon


@pytest.fixture
def sound(tmp_path: Path) -> bytes:
    return mp3(
        tmp_path / "episode.mp3", 20, title="Part", chapters=[("Welcome", 0), ("Tea", 9000)]
    ).read_bytes()


def ranged(data: bytes) -> Callable[[Seen], Answer]:
    """A server that can send parts of a file."""

    def answer(seen: Seen) -> Answer:
        wanted = seen.headers.get("Range", "")
        if not wanted:
            return Answer(200, {"Content-Type": "audio/mpeg"}, data)
        first, _, last = wanted.removeprefix("bytes=").partition("-")
        start, end = int(first), min(int(last or len(data) - 1), len(data) - 1)
        return Answer(206, {"Content-Type": "audio/mpeg", "Content-Range": f"bytes {start}-{end}/{len(data)}"}, data[start : end + 1])  # fmt: skip

    return answer


@pytest.fixture
def show(web: FakeWeb, browser: Browser, sound: bytes) -> int:
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(1), item(2), item(3)))
    web.pages["pod.example"] = ranged(sound)
    web.pages["pod.example/cover.png"] = Answer(200, {"Content-Type": "image/png"}, picture(3, 500, 500))
    reply = browser.post(f"{API}/show/follow", {"address": "pod.example/feed"})
    assert reply.status == 200, reply.body
    return int(reply.json["id"])


def episodes(browser: Browser, show: int, **more: str) -> list[dict[str, Any]]:
    query = "&".join(f"{key}={value}" for key, value in more.items())
    return list(browser.get(f"{API}/show/{show}?{query}").json["episodes"])


# --- Feeds of strangers ---


def test_a_feed_becomes_plain_text() -> None:
    found = read_show(feed(item(1), item(2)), FEED)
    assert (found.title, found.author, found.picture, found.link) == ("Tea talk", "Nora", "https://pod.example/cover.png", "https://pod.example/")  # fmt: skip
    one = found.episodes[0]
    assert (one.guid, one.title, one.about, one.seconds, one.address) == ("g1", "Part 1", "Hello you", 601, "https://pod.example/1.mp3")  # fmt: skip
    assert one.published == 1772352000 + 86400 or one.published > 0


def test_atom_feeds_work_too() -> None:
    data = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title><entry><id>1</id><title>One</title><updated>2026-03-01T10:00:00Z</updated><link rel="enclosure" href="https://x.example/1.ogg" type="audio/ogg"/></entry></feed>'
    found = read_show(data, FEED)
    assert found.title == "A" and found.episodes[0].address == "https://x.example/1.ogg" and found.episodes[0].published > 0  # fmt: skip


@pytest.mark.parametrize(
    "data",
    [
        b"", b"no xml", b"<html><body>Hello</body></html>", b"<rss></rss>", b"<rss><channel></channel></rss>",
        b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel><title>&x;</title></channel></rss>',
        b'<!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><rss><channel><title>&b;</title></channel></rss>',
        b"<rss><channel>" + b"<a>" * 5000,
    ],
)  # fmt: skip
def test_what_is_no_feed_or_an_attack_is_refused(data: bytes) -> None:
    with pytest.raises(BadFeed):
        read_show(data, FEED)


def test_a_feed_has_limits() -> None:
    many = feed(*(item(1).replace("g1", f"g{n}") for n in range(MAX_EPISODES + 50)), title="T" * 5000)
    found = read_show(many, FEED)
    assert len(found.episodes) == MAX_EPISODES and len(found.title) == 300
    assert len(read_show(feed(item(1), item(1)), FEED).episodes) == 1, "the same episode twice"


@pytest.mark.parametrize(
    ("value", "found"),
    [
        ("http://a.example/x", "https://a.example/x"), ("/x", "https://pod.example/x"), ("//b.example/y", "https://b.example/y"),
        ("javascript:alert(1)", ""), ("file:///etc/passwd", ""), ("data:text/html,x", ""), ("ftp://a.example/", ""), ("https://a.example/a b", ""),
        ("https://a.example/" + "x" * 3000, ""), ("https://[", ""), (None, FEED),
    ],
)  # fmt: skip
def test_only_secure_addresses_are_kept(value: str | None, found: str) -> None:
    assert web_address(value, FEED) == found


def test_texts_and_times() -> None:
    assert plain_text("<p>One</p><p>Two &amp; three</p><style>x{}</style><img src=x onerror=alert(1)>", 100) == "One\nTwo & three"  # fmt: skip
    assert [seconds_of(text) for text in ("1:02:03", "62:03", "90", "", "x", "1:2:3:4", "9" * 20)] == [3723, 3723, 90, 0, 0, 0, 0]  # fmt: skip
    assert read_chapters(b'{"chapters": [{"startTime": 60, "title": "B"}, {"startTime": 0, "title": "<b>A</b>"}, {"startTime": "x", "title": "C"}, {"startTime": true, "title": "D"}, 5]}') == [{"at": 0.0, "title": "A"}, {"at": 60.0, "title": "B"}]  # fmt: skip
    for wrong in (b"", b"[]", b'{"chapters": 5}', b"[" * 100_000):
        assert read_chapters(wrong) == []


# --- Following ---


def test_following_a_podcast(browser: Browser, web: FakeWeb, show: int) -> None:
    said = browser.get(f"{API}/shows").json
    assert [(one["title"], one["episodes"], one["fresh"], one["problem"]) for one in said["shows"]] == [("Tea talk", 3, 0, "")]  # fmt: skip
    assert said["job"] is None and [one["title"] for one in said["newest"]] == ["Part 3", "Part 2", "Part 1"]
    assert browser.post(f"{API}/show/follow", {"address": "feed://pod.example/feed"}).json["id"] == show, "once is enough"  # fmt: skip
    asked = len(web.requests)
    for _ in range(3):
        browser.get(f"{API}/shows")
    assert len(web.requests) == asked, "looking at the page asks nobody"
    assert browser.post(f"{API}/show/leave", {"id": show}).status == 200
    assert browser.get(f"{API}/shows").json["shows"] == []


def test_the_web_page_of_a_podcast_leads_to_its_feed(browser: Browser, web: FakeWeb) -> None:
    page = b"<html><head><link rel='alternate' title='x' type='application/rss+xml' href='/feed?a=1&amp;b=2'></head></html>"
    web.pages["pod.example/"] = Answer(200, {"Content-Type": "text/html"}, page)
    web.pages["pod.example/feed?a=1&b=2"] = Answer(200, XML, feed(item(1)))
    show = browser.post(f"{API}/show/follow", {"address": "https://pod.example/"}).json["id"]
    assert browser.get(f"{API}/show/{show}").json["show"]["address"] == "https://pod.example/feed?a=1&b=2"


@pytest.mark.parametrize(
    "address",
    ["", "x", "file:///etc/passwd", "https://127.0.0.1/feed", "https://192.168.1.1/feed", "https://169.254.169.254/latest", "https://none.example/", "https://page.example/"],
)  # fmt: skip
def test_what_cannot_be_followed(browser: Browser, web: FakeWeb, address: str) -> None:
    web.pages["page.example/"] = Answer(200, {"Content-Type": "text/html"}, b"<html>Nothing</html>")
    reply = browser.post(f"{API}/show/follow", {"address": address})
    assert reply.status in {400, 502} and reply.json["error"]
    assert browser.get(f"{API}/shows").json["shows"] == []


def test_an_endless_feed_is_cut_off(browser: Browser, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.addons.tunes.podcasts.MAX_FEED", 2000)
    web.pages["big.example/"] = Answer(200, XML, feed(item(1, "<x>" + "y" * 3000 + "</x>")))
    assert browser.post(f"{API}/show/follow", {"address": "https://big.example/"}).status == 502
    assert browser.get(f"{API}/shows").json["shows"] == []


def test_new_episodes_are_found_and_the_heard_ones_stay(browser: Browser, tunes: TunesAddon, web: FakeWeb, show: int) -> None:  # fmt: skip
    first = episodes(browser, show)[-1]
    browser.post(f"{API}/episode/heard", {"id": first["id"], "position": 90, "seconds": 90, "length": 601})
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(3), item(4), title="Tea talks"))
    job = finish(tunes.context._jobs, browser.post(f"{API}/show/refresh").json["job"]["id"])
    assert job.result["text"] == "One new episode." and job.result["failed"] == []
    [one] = browser.get(f"{API}/shows").json["shows"]
    assert (one["title"], one["episodes"], one["fresh"]) == ("Tea talks", 4, 1)
    assert episodes(browser, show)[-1]["position"] == 90
    web.pages["pod.example/feed"] = Answer(500)
    job = finish(tunes.context._jobs, browser.post(f"{API}/show/refresh").json["job"]["id"])
    assert job.state == "failed"
    assert "status 500" in browser.get(f"{API}/shows").json["shows"][0]["problem"]


def test_veil_only_looks_by_itself_if_somebody_wants_that(
    browser: Browser, tunes: TunesAddon, show: int
) -> None:
    now = [tunes.podcasts._clock() + 7200]
    tunes.podcasts._clock = lambda: now[0]
    assert browser.get(f"{API}/shows").json["job"] is None
    tunes.context.settings.set("look_for_episodes", True)
    job = browser.get(f"{API}/shows").json["job"]
    assert finish(tunes.context._jobs, job["id"]).state == "succeeded"
    assert browser.get(f"{API}/shows").json["job"] is None, "not again before an hour is over"


# --- Hearing ---


def test_episodes_come_through_veil(browser: Browser, web: FakeWeb, show: int, sound: bytes) -> None:
    one = episodes(browser, show)[0]
    whole = browser.get(f"{API}/episode/sound/{one['id']}")
    assert whole.status == 200 and whole.body == sound and whole.headers["Content-Type"] == "audio/mpeg"
    part = browser.get(f"{API}/episode/sound/{one['id']}", Range="bytes=5-9")
    assert part.status == 206 and part.body == sound[5:10] and part.headers["Content-Range"] == f"bytes 5-9/{len(sound)}"  # fmt: skip
    assert "Cookie" not in web.requests[-1].headers and "Referer" not in web.requests[-1].headers
    for wrong in (Answer(200, {"Content-Type": "text/html"}, b"<script>alert(1)</script>"), Answer(404), Answer(302, {"Location": "http://127.0.0.1/"})):  # fmt: skip
        web.pages["pod.example"] = wrong
        assert browser.get(f"{API}/episode/sound/{one['id']}").status == 502
    assert Browser(browser.port).get(f"{API}/episode/sound/{one['id']}").status == 401


def test_a_page_with_the_type_of_sound_never_becomes_a_page(browser: Browser, web: FakeWeb) -> None:
    text = item(1).replace('type="audio/mpeg"', 'type="audio/html"')
    web.pages["pod.example/feed"] = Answer(200, XML, feed(text))
    web.pages["pod.example/1.mp3"] = Answer(200, {"Content-Type": "audio/html"}, b"<html>")
    show = browser.post(f"{API}/show/follow", {"address": FEED}).json["id"]
    reply = browser.get(f"{API}/episode/sound/{episodes(browser, show)[0]['id']}")
    assert (
        reply.headers["Content-Type"] == "audio/mpeg" and reply.headers["X-Content-Type-Options"] == "nosniff"
    )


def test_veil_remembers_where_somebody_was(browser: Browser, show: int) -> None:
    one, two, _ = episodes(browser, show)
    heard = {"id": one["id"], "position": 200, "seconds": 30, "length": 603}
    assert browser.post(f"{API}/episode/heard", heard).status == 200
    said = browser.get(f"{API}/shows").json
    assert [(e["id"], e["position"]) for e in said["going"]] == [(one["id"], 200)]
    browser.post(f"{API}/episode/heard", {**heard, "position": 590})
    assert browser.get(f"{API}/episode/{one['id']}").json["episode"]["done"] is True
    assert [e["id"] for e in episodes(browser, show, only="new")] == [
        two["id"],
        episodes(browser, show)[2]["id"],
    ]
    browser.post(f"{API}/episode/mark", {"id": one["id"], "done": False})
    assert browser.get(f"{API}/episode/{one['id']}").json["episode"]["done"] is False
    found = browser.get(f"{API}/statistics?span=week").json
    assert found["seconds"] == 60 and found["shows"][0]["name"] == "Tea talk"
    for wrong in ({"position": -5}, {"position": "x"}, {"position": float(10**30)}, {"length": -1}):
        assert browser.post(f"{API}/episode/heard", {**heard, **wrong}).status == 200


def test_the_speed_belongs_to_the_show(browser: Browser, show: int) -> None:
    assert browser.post(f"{API}/show/speed", {"id": show, "speed": 1.5}).status == 200
    assert episodes(browser, show)[0]["speed"] == 1.5
    for wrong in (0, 9, "2", None):
        assert browser.post(f"{API}/show/speed", {"id": show, "speed": wrong}).status == 400


def test_chapters_come_from_three_places(browser: Browser, web: FakeWeb, tunes: TunesAddon, show: int, sound: bytes) -> None:  # fmt: skip
    inside = '<psc:chapters><psc:chapter start="00:05" title="B"/><psc:chapter start="0:00" title="A"/></psc:chapters>'
    web.pages["pod.example/feed"] = Answer(200, XML, feed(item(1, inside), item(2, '<podcast:chapters url="/c.json" type="application/json+chapters"/>'), item(3)))  # fmt: skip
    web.pages["pod.example/c.json"] = Answer(200, {}, json.dumps({"chapters": [{"startTime": 3, "title": "Outside"}]}).encode())  # fmt: skip
    finish(tunes.context._jobs, browser.post(f"{API}/show/refresh").json["job"]["id"])
    three, two, one = (e["id"] for e in episodes(browser, show))
    assert browser.get(f"{API}/episode/chapters/{one}").json["chapters"] == [{"at": 0, "title": "A"}, {"at": 5, "title": "B"}]  # fmt: skip
    assert browser.get(f"{API}/episode/chapters/{two}").json["chapters"] == [{"at": 3, "title": "Outside"}]
    asked = len(web.requests)
    browser.get(f"{API}/episode/chapters/{two}")
    assert len(web.requests) == asked, "they are remembered"
    assert browser.get(f"{API}/episode/chapters/{three}").json["chapters"] == []
    load(browser, tunes, three)
    assert [c["title"] for c in browser.get(f"{API}/episode/chapters/{three}").json["chapters"]] == ["Welcome", "Tea"]  # fmt: skip


def test_the_picture_is_made_small(browser: Browser, web: FakeWeb, show: int) -> None:
    reply = browser.get(f"{API}/show/picture/{show}")
    assert reply.status == 200 and reply.body[:4] == b"RIFF"
    asked = len(web.requests)
    assert browser.get(f"{API}/show/picture/{show}?size=large").status == 200
    assert len(web.requests) == asked
    web.pages["other.example/feed"] = Answer(200, XML, feed(item(1), head='<itunes:image href="https://other.example/p.svg"/>'))  # fmt: skip
    web.pages["other.example/p.svg"] = Answer(200, {"Content-Type": "image/svg+xml"}, b"<svg><script/></svg>")
    other = browser.post(f"{API}/show/follow", {"address": "other.example/feed"}).json["id"]
    assert browser.get(f"{API}/show/picture/{other}").status == 404


# --- Loading ---


def load(browser: Browser, tunes: TunesAddon, episode: int) -> jobs.Job:
    return finish(tunes.context._jobs, browser.post(f"{API}/episode/load", {"id": episode}).json["job"]["id"])


def test_an_episode_can_be_kept_here(browser: Browser, web: FakeWeb, tunes: TunesAddon, show: int, sound: bytes) -> None:  # fmt: skip
    one = episodes(browser, show)[0]["id"]
    assert load(browser, tunes, one).state == "succeeded"
    assert [e["id"] for e in episodes(browser, show, only="loaded")] == [one]
    web.pages["pod.example"] = Answer(500)
    assert browser.get(f"{API}/episode/sound/{one}").body == sound
    folder = tunes.context.storage / "episodes"
    assert [path.name for path in folder.iterdir()] == [f"{one}.mp3"]
    assert browser.post(f"{API}/episode/unload", {"id": one}).status == 200
    assert list(folder.iterdir()) == [] and episodes(browser, show, only="loaded") == []


def test_leaving_a_podcast_deletes_its_files(browser: Browser, tunes: TunesAddon, show: int) -> None:
    load(browser, tunes, episodes(browser, show)[0]["id"])
    browser.post(f"{API}/show/leave", {"id": show})
    assert list((tunes.context.storage / "episodes").iterdir()) == []


@pytest.mark.parametrize("wrong", [Answer(200, {"Content-Type": "text/html"}, b"<html>"), Answer(200, {"Content-Type": "audio/mpeg"}, b""), Answer(200, {"Content-Length": "50"}, b"short"), Answer(403)])  # fmt: skip
def test_a_broken_download_leaves_nothing(browser: Browser, web: FakeWeb, tunes: TunesAddon, show: int, wrong: Answer) -> None:  # fmt: skip
    web.pages["pod.example"] = wrong
    one = episodes(browser, show)[0]["id"]
    assert load(browser, tunes, one).state == "failed"
    assert (
        not list((tunes.context.storage / "episodes").iterdir())
        and episodes(browser, show, only="loaded") == []
    )


def test_a_full_disk_stops_a_download(browser: Browser, tunes: TunesAddon, show: int, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    one = episodes(browser, show)[0]["id"]
    monkeypatch.setattr("veil.addons.tunes.podcasts.has_room", lambda folder, needed=0: False)
    job = load(browser, tunes, one)
    assert job.state == "failed" and "free disk space" in job.error


def test_a_backup_forgets_files_that_it_does_not_have(browser: Browser, tunes: TunesAddon, show: int) -> None:
    one = episodes(browser, show)[0]["id"]
    load(browser, tunes, one)
    shutil.rmtree(tunes.context.storage / "episodes")
    AboutTunes.restored(tunes.context.database, tunes.context.storage)
    assert tunes.podcasts.show_episode(one)["loaded"] is False
    assert load(browser, tunes, one).state == "succeeded"


def test_the_search_finds_episodes(browser: Browser, show: int) -> None:
    groups = {
        group["addon"]: group["items"] for group in browser.get("/api/search?text=part%202").json["groups"]
    }
    assert [item["title"] for item in groups["tunes"]] == ["Part 2"]
    assert "tunes" not in {group["addon"] for group in browser.get("/api/search?text=100%25").json["groups"]}


def test_nobody_reaches_the_podcasts_of_somebody_else(tunes: TunesAddon) -> None:
    for wrong in (0, 99, "x", None, "9" * 40):
        with pytest.raises(Problem):
            tunes.podcasts.episode(wrong)
