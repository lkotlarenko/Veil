# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Feeds: reading them, asking for them politely, and what happens with their articles."""

from __future__ import annotations

import gzip
import json
import time
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, Seen, finish, wait_for
from veil.addons.feeds import asking, refreshing, store
from veil.addons.feeds.addon import FeedsAddon
from veil.addons.feeds.cleaning import clean_link
from veil.addons.feeds.opml import read_opml
from veil.addons.feeds.page import main_part
from veil.addons.feeds.reading import BadFeed, feeds_in_page, moment, read_article, read_feed, web_address
from veil.addons.feeds.store import Which
from veil.app import Application
from veil.core.errors import Problem
from veil.core.finding import Query

BASE = "/api/addons/feeds/"
SITE = "news.example"
START = 1_800_000_000.0
LONG = "<p>" + "A long sentence about the harbour and its ships. " * 12 + "</p>"


def rss(*items: str, title: str = "Harbour news", more: str = "") -> bytes:
    return f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/"
      xmlns:media="http://search.yahoo.com/mrss/"><channel><title>{title}</title><link>https://{SITE}/</link>{more}{"".join(items)}</channel></rss>""".encode()


def item(number: int, title: str = "", body: str = "", more: str = "") -> str:
    day = f"{number % 28 + 1:02d}"
    return (
        f"<item><title>{title or f'Article {number}'}</title><link>https://{SITE}/{number}</link><guid>n{number}</guid>"
        f"<pubDate>{day} Mar 2026 10:00:00 GMT</pubDate><description><![CDATA[{body or f'<p>Text {number}</p>'}]]></description>{more}</item>"
    )


@pytest.fixture
def feeds(veil: Application) -> FeedsAddon:
    addon = veil.addons.addons["feeds"]
    assert isinstance(addon, FeedsAddon)
    return addon


@pytest.fixture
def clock(feeds: FeedsAddon) -> list[float]:
    now = [START]
    feeds.store._clock = feeds.asker._clock = feeds.refresher._clock = lambda: now[0]
    return now


def follow(browser: Browser, web: FakeWeb, *items: str, address: str = f"{SITE}/feed") -> int:
    web.pages[address] = Answer(body=rss(*items), headers={"ETag": '"one"'})
    reply = browser.post(f"{BASE}look", {"address": f"https://{address}"})
    assert reply.status == 200, reply.body
    return int(reply.json["feed"])


def titles(browser: Browser, query: str = "") -> list[str]:
    return [one["title"] for one in browser.get(f"{BASE}list?{query}").json["items"]]


def look(veil: Application, browser: Browser) -> dict[str, Any]:
    job = finish(veil.jobs, browser.post(f"{BASE}refresh", {}).json["job"]["id"])
    return job.result or {"error": job.error}


# --- Reading ---


def test_rss_with_everything() -> None:
    feed = read_feed(
        rss(
            item(1, "Ships &amp; <![CDATA[<b>boats</b>]]>", "short", "<content:encoded><![CDATA[<p>Whole&nbsp;text</p>]]></content:encoded><dc:creator>Ada</dc:creator>"
                 '<enclosure url="https://cdn.example/one.mp3" type="audio/mpeg" length="1234"/><media:content url="/film.mp4" medium="video"/>'),
            more="<image><url>/logo.png</url></image>",
        ),
        f"https://{SITE}/feed",
    )  # fmt: skip
    (entry,) = feed.entries
    assert (feed.title, feed.site, feed.icon) == (
        "Harbour news",
        f"https://{SITE}/",
        f"https://{SITE}/logo.png",
    )
    assert (entry.title, entry.author, entry.link) == ("Ships & boats", "Ada", f"https://{SITE}/1")
    assert "Whole" in entry.html and entry.published == moment("2026-03-02T10:00:00Z")
    assert [(one.address, one.type, one.size) for one in entry.files] == [("https://cdn.example/one.mp3", "audio/mpeg", 1234), (f"https://{SITE}/film.mp4", "video/*", 0)]  # fmt: skip


def test_atom_with_real_elements() -> None:
    feed = read_feed(
        b"""<feed xmlns="http://www.w3.org/2005/Atom" xml:base="https://atom.example/blog/"><title type="html">A &lt;i&gt;blog&lt;/i&gt;</title>
        <link href="https://atom.example/"/><link rel="self" href="/feed"/><entry><id>urn:1</id><title>1 &lt; 2</title><link href="first"/><updated>2026-05-01T08:00:00+02:00</updated>
        <author><name>Bo</name></author><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Real <b>elements</b><br/>here &amp; &lt;there&gt;</p></div></content></entry>
        <entry><id>urn:2</id><title>Two</title><summary>Only &lt;b&gt; text</summary><link rel="enclosure" href="a.ogg" type="audio/ogg"/></entry></feed>""",
        "https://atom.example/feed",
    )
    one, two = feed.entries
    assert (feed.title, one.title, one.author, one.link) == ("A blog", "1 < 2", "Bo", "https://atom.example/blog/first")  # fmt: skip
    assert read_article(one.html, one.link).words == "Real elements\nhere & <there>"
    assert read_article(two.html, "https://atom.example/").words == "Only <b> text"
    assert (
        two.published == 0
        and two.files[0].address == "https://atom.example/blog/a.ogg"
        and one.published == moment("2026-05-01T06:00:00Z")
    )


def test_json_and_old_rss() -> None:
    told = {"version": "https://jsonfeed.org/version/1.1", "title": "Notes", "home_page_url": "https://json.example/", "items": [
        {"id": 7, "url": "https://json.example/7", "title": "Seven", "content_html": "<p>Hi</p>", "authors": [{"name": "Cy"}], "date_published": "2026-01-02T03:04:05Z",
         "attachments": [{"url": "https://json.example/7.mp3", "mime_type": "audio/mpeg", "size_in_bytes": 9}]},
        {"id": "8", "content_text": "Just <text>"}, "nonsense", {"title": 5}]}  # fmt: skip
    feed = read_feed(json.dumps(told).encode(), "https://json.example/feed.json")
    assert [entry.title for entry in feed.entries] == ["Seven", "", ""] and feed.entries[0].author == "Cy"
    assert read_article(feed.entries[1].html, "https://json.example/").words == "Just <text>"
    old = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Old</title>
      <link>https://old.example/</link></channel><item><title>First</title><link>https://old.example/1</link><dc:date>2026-02-03</dc:date></item></rdf:RDF>"""
    (entry,) = read_feed(old, "https://old.example/rdf").entries
    assert (entry.title, entry.published) == ("First", moment("2026-02-03T00:00:00Z"))


def test_what_many_feeds_do_wrong() -> None:
    wrong = b'\xef\xbb\xbf \n<!DOCTYPE rss PUBLIC "-//x" "http://x.example/rss.dtd"><rss version="0.91"><channel><title>Caf&eacute;&nbsp;\x0bnews</title><item><title>T&uuml;r</title></item></channel></rss>'  # fmt: skip
    feed = read_feed(wrong, "https://x.example/")
    assert (feed.title, feed.entries[0].title) == ("Café news", "Tür")


@pytest.mark.parametrize(
    "attack",
    [
        b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel><title>&x;</title></channel></rss>',
        b'<!DOCTYPE r [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><rss><channel><title>&b;</title></channel></rss>',
        b'<!DOCTYPE r [<!ENTITY % p SYSTEM "https://evil.example/x.dtd"> %p;]><rss><channel/></rss>',
        b"<rss><channel>" + b"<a>" * 5000 + b"</a>" * 5000 + b"</channel></rss>",
        b"<html><body>no feed</body></html>", b"", b"{", b'{"version": 1, "items": []}', b"[" * 100_000, b'{"a":' * 50_000,
    ],
)  # fmt: skip
def test_hostile_feeds_are_refused(attack: bytes) -> None:
    with pytest.raises(BadFeed):
        read_feed(attack, "https://evil.example/")


def test_nothing_in_an_article_can_run() -> None:
    html = """<script>alert(1)</script><img src=x onerror=alert(1)><a href="javascript:alert(1)">a</a><a href="data:text/html,x">b</a><iframe src="https://evil.example"></iframe>
      <svg onload=alert(1)><style>*{}</style></svg><p style="position:fixed" onclick="x()">Text</p><form action="https://evil.example"><input name=a></form><img src="file:///etc/passwd">
      <a href="/good?a=1">c</a><img src="//cdn.example/p.png" width="600"><img src="https://count.example/p.gif" width="1" height="1"><object data="x"></object>"""
    article = read_article(html, f"https://{SITE}/1")
    told = json.dumps(article.blocks)
    for bad in ("alert", "javascript", "data:", "iframe", "evil", "onclick", "position", "file:", "form"):
        assert bad not in told + json.dumps(article.pictures), bad
    assert (
        f"https://{SITE}/good?a=1" in told and article.pictures[-1] == "https://cdn.example/p.png"
    ) or "https://cdn.example/p.png" in article.pictures
    assert not any("count.example" in one for one in article.pictures)
    assert any("count.example" in one for one in read_article(html, "", trackers=True).pictures)


@pytest.mark.parametrize(("address", "clean"), [
    ("https://a.example/x?utm_source=rss&id=5&UTM_Medium=b#part", "https://a.example/x?id=5#part"), ("https://a.example/?fbclid=1", "https://a.example/"),
    ("https://a.example/x?q=a%20b&&c", "https://a.example/x?q=a%20b&&c"), ("https://a.example/x", "https://a.example/x"),
])  # fmt: skip
def test_links_lose_their_trackers(address: str, clean: str) -> None:
    assert clean_link(address) == clean


def test_a_page_names_its_feeds() -> None:
    page = b"""<base href="https://b.example/de/"><link rel="alternate" type="application/rss+xml" title="All" href="rss"><link rel=alternate type="application/atom+xml; charset=utf-8" href="/atom">
      <link rel="alternate" type="text/html" href="/en"><link rel="stylesheet" type="application/rss+xml" href="/no"><a rel="alternate" type="application/rss+xml" href="/no">"""
    assert feeds_in_page(page, "https://a.example/") == [("https://b.example/de/rss", "All"), ("https://b.example/atom", "")]  # fmt: skip


def test_the_text_of_a_page_without_what_is_around_it() -> None:
    menu = (
        "<nav><a href='/'>Home</a></nav><div class='sidebar'><p>"
        + "Buy this now please. " * 60
        + "</p></div>"
    )
    links = "<ul>" + "<li><a href='/x'>Another headline that is rather long and leads away</a></li>" * 30 + "</ul>"  # fmt: skip
    found = main_part(f"<html><body>{menu}<div id=c><h2>Part</h2>{LONG * 3}<img data-src='https://a.example/i.jpg'></div>{links}<footer>Imprint</footer></body></html>")  # fmt: skip
    assert found.count("harbour") == 36 and "https://a.example/i.jpg" in found and "<h2>Part" in found
    for other in ("Home", "Buy this", "Another headline", "Imprint"):
        assert other not in found


# --- Following ---


def test_following_a_website(veil: Application, browser: Browser, web: FakeWeb) -> None:
    web.pages[f"{SITE}/"] = Answer(body=b'<link rel="alternate" type="application/rss+xml" href="/all.xml">')
    web.pages[f"{SITE}/all.xml"] = Answer(body=rss(item(1), item(2)))
    reply = browser.post(f"{BASE}look", {"address": SITE}).json
    assert titles(browser) == ["Article 2", "Article 1"]
    assert browser.post(f"{BASE}look", {"address": f"feed://{SITE}/all.xml"}).json == {"ok": True, "feed": reply["feed"], "known": True}  # fmt: skip
    source = browser.get(f"{BASE}sources").json["feeds"][0]
    assert (source["title"], source["unread"], source["articles"], source["problem"]) == ("Harbour news", 2, 2, "")  # fmt: skip


def test_a_website_with_several_feeds_lets_people_choose(browser: Browser, web: FakeWeb) -> None:
    link = '<link rel="alternate" type="application/rss+xml" title="{0}" href="/{0}.xml">'
    web.pages[f"{SITE}/"] = Answer(body=(link.format("sport") + link.format("world")).encode())
    found = browser.post(f"{BASE}look", {"address": SITE}).json["found"]
    assert [one["title"] for one in found] == ["sport", "world"]
    web.pages[f"{SITE}/world.xml"] = Answer(body=rss(item(3)))
    assert browser.post(f"{BASE}follow", {"address": found[1]["address"]}).status == 200
    assert titles(browser) == ["Article 3"]


def test_a_feed_that_the_page_does_not_name(browser: Browser, web: FakeWeb) -> None:
    web.pages[f"{SITE}/"] = Answer(body=b"<html>Nothing here")
    web.pages[f"{SITE}/rss.xml"] = Answer(body=rss(item(1)))
    assert browser.post(f"{BASE}look", {"address": SITE}).status == 200
    web.pages["empty.example/"] = Answer(body=b"<html>Nothing here")
    reply = browser.post(f"{BASE}look", {"address": "empty.example"})
    assert reply.status == 400 and "no feed" in reply.json["error"]


@pytest.mark.parametrize("address", ["", "localhost", "https://127.0.0.1/feed", "https://192.168.1.5/", "file:///etc/passwd", "https://user:pw@a.example/", "ftp://a.example/"])  # fmt: skip
def test_only_public_websites(browser: Browser, web: FakeWeb, address: str) -> None:
    assert browser.post(f"{BASE}look", {"address": address}).status in {400, 502}
    assert web.requests == []


def test_a_redirect_into_the_home_network_is_refused(browser: Browser, web: FakeWeb) -> None:
    web.pages[f"{SITE}/feed"] = Answer(302, headers={"Location": "https://10.0.0.1/feed"})
    assert browser.post(f"{BASE}look", {"address": f"{SITE}/feed"}).status == 502
    assert len(web.requests) == 1


def test_never_without_encryption(browser: Browser, web: FakeWeb) -> None:
    web.pages[f"{SITE}/feed"] = Answer(302, headers={"Location": "http://other.example/feed"})
    web.pages["other.example/feed"] = Answer(body=rss(item(1)))
    assert browser.post(f"{BASE}look", {"address": f"{SITE}/feed"}).status == 502
    assert len(web.requests) == 1
    assert web_address("https://name:secret@a.example/feed") == "", "a password is not part of an address"


def test_a_feed_that_unpacks_to_a_giant_is_refused(veil: Application, browser: Browser, web: FakeWeb, clock: list[float], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    follow(browser, web, item(1))
    large = gzip.compress(rss(item(2, body="x" * 100_000)))
    web.pages[f"{SITE}/feed"] = Answer(body=large, headers={"Content-Encoding": "gzip"})
    monkeypatch.setattr(asking, "MAX_FEED", 50_000)
    assert len(large) < asking.MAX_FEED
    clock[0] += 100
    look(veil, browser)
    assert titles(browser) == ["Article 1"]
    assert browser.get(f"{BASE}sources").json["feeds"][0]["problem"]


# --- Asking again ---


def test_a_server_only_sends_what_is_new(veil: Application, browser: Browser, web: FakeWeb, clock: list[float]) -> None:  # fmt: skip
    follow(browser, web, item(1))
    seen: list[Seen] = []

    def answer(request: Seen) -> Answer:
        seen.append(request)
        return Answer(304)

    web.pages[f"{SITE}/feed"] = answer
    assert look(veil, browser)["text"] == "There are no new articles." and not seen, "it was asked a moment ago"  # fmt: skip
    clock[0] += 100
    look(veil, browser)
    assert seen[0].headers["If-None-Match"] == '"one"'
    clock[0] += 100
    web.pages[f"{SITE}/feed"] = Answer(body=rss(item(1, "Article 1, corrected"), item(2)))
    browser.post(f"{BASE}mark", {"ids": [1], "read": True})
    assert look(veil, browser)["text"] == "One new article."
    assert titles(browser) == ["Article 2", "Article 1, corrected"]
    assert titles(browser, "only=unread") == ["Article 2"], "a correction does not come back as unread"


def test_a_busy_server_gets_a_break(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon, clock: list[float]) -> None:  # fmt: skip
    feed = follow(browser, web, item(1))
    web.pages[f"{SITE}/feed"] = Answer(429, headers={"Retry-After": "40000"})
    clock[0] += 100
    look(veil, browser)
    row = feeds.store.feed(feed)
    assert row["next"] == clock[0] + 40000 and "break" in row["problem"]
    web.pages[f"{SITE}/feed"] = Answer(410)
    clock[0] += 100
    look(veil, browser)
    assert feeds.store.feed(feed)["next"] == refreshing.NEVER, "what is gone for good is not asked for again"
    assert titles(browser) == ["Article 1"], "the articles stay"


def test_nothing_wakes_up_without_a_wish(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon, clock: list[float]) -> None:  # fmt: skip
    follow(browser, web, item(1))
    follow(browser, web, item(5), address="other.example/feed")
    alarms = feeds.context._alarms
    assert alarms.of("feeds") is None
    clock[0] += 50
    feeds.context.settings.set("every", "Every hour")
    assert alarms.of("feeds") == START + 3600
    requests = len(web.requests)
    clock[0] = START + 3600
    feeds.time_has_come()
    wait_for(lambda: len(web.requests) == requests + 2)
    wait_for(lambda: feeds.refresher.running() is None)
    assert alarms.of("feeds") == START + 7200, "both feeds together, and one moment for the next look"
    feeds.context.settings.set("every", "Only when I ask")
    assert alarms.of("feeds") is None


def test_one_host_is_never_asked_twice_at_once(veil: Application, browser: Browser, web: FakeWeb, clock: list[float]) -> None:  # fmt: skip
    import threading

    busy, most, lock = [0], [0], threading.Lock()

    def answer(request: Seen) -> Answer:
        with lock:
            busy[0] += 1
            most[0] = max(most[0], busy[0])
        threading.Event().wait(0.05)
        with lock:
            busy[0] -= 1
        return Answer(304)

    for number in range(4):
        follow(browser, web, item(number), address=f"{SITE}/feed{number}")
        web.pages[f"{SITE}/feed{number}"] = answer
    clock[0] += 100
    look(veil, browser)
    assert most[0] == 1


# --- Articles ---


def test_reading_marking_and_undoing(browser: Browser, web: FakeWeb) -> None:
    feed = follow(browser, web, *(item(number) for number in range(5)))
    numbers = {one["title"]: one["id"] for one in browser.get(f"{BASE}list").json["items"]}
    browser.post(f"{BASE}mark", {"ids": [numbers["Article 4"]], "read": True})
    browser.post(f"{BASE}star", {"id": numbers["Article 1"], "on": True})
    assert titles(browser, "only=starred") == ["Article 1"] and len(titles(browser, "only=unread")) == 4
    reply = browser.post(f"{BASE}mark/all", {"feed": feed}).json
    assert reply["text"] == "4 articles are marked as read." and titles(browser, "only=unread") == []
    browser.post(f"{BASE}mark/undo", {"undo": reply["undo"]})
    assert titles(browser, "only=unread") == ["Article 3", "Article 2", "Article 1", "Article 0"]
    browser.post(f"{BASE}mark", {"ids": [numbers["Article 4"]], "read": False})
    assert len(titles(browser, "only=unread")) == 5


def test_a_list_stays_while_somebody_reads_it(browser: Browser, web: FakeWeb) -> None:
    follow(browser, web, *(item(number) for number in range(5)))
    first = browser.get(f"{BASE}list?only=unread").json
    browser.post(f"{BASE}mark", {"ids": [first["items"][0]["id"]], "read": True})
    again = browser.get(f"{BASE}list?only=unread&since={first['now']}&until={first['until']}").json
    assert [one["id"] for one in again["items"]] == [one["id"] for one in first["items"]]


def test_searching(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon) -> None:
    follow(browser, web, item(1, "Ships", "<p>Über den Hafen</p>"), item(2, "100% sure", "<p>x_y</p>"))
    assert titles(browser, "words=uber%20HAFEN") == ["Ships"]
    assert titles(browser, "words=%25") == ["100% sure"] and titles(browser, "words=x_y") == ["100% sure"]
    assert titles(browser, "words=xzy") == []
    found = feeds.find_items(Query.of("ships"))
    assert [(one.title, one.path.split("/")[0]) for one in found] == [("Ships", "article")]
    assert feeds.find_items(Query.of("harbour"))[0].path.startswith("feed/")


def test_old_articles_go_and_never_come_back(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon, clock: list[float], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setitem(__import__("veil.addons.feeds.addon", fromlist=["KEEP"]).KEEP, "200 articles", 3)
    follow(browser, web, *(item(number) for number in range(1, 6)))
    assert titles(browser) == ["Article 5", "Article 4", "Article 3"]
    browser.post(f"{BASE}star", {"id": browser.get(f"{BASE}list").json["items"][2]["id"], "on": True})
    web.pages[f"{SITE}/feed"] = Answer(body=rss(*(item(number) for number in range(1, 9))))
    clock[0] += 100
    assert look(veil, browser)["fresh"] == 3
    assert titles(browser) == ["Article 8", "Article 7", "Article 6", "Article 3"], "one with a star stays"
    clock[0] += 100
    assert look(veil, browser)["fresh"] == 0


def test_the_whole_text_from_the_page(browser: Browser, web: FakeWeb) -> None:
    follow(browser, web, item(1, body="<p>Only the beginning …</p>"))
    number = browser.get(f"{BASE}list").json["items"][0]["id"]
    web.pages[f"{SITE}/1"] = Answer(body=f"<nav>Menu</nav><article>{LONG}{LONG}<script>x</script></article>".encode(), headers={"Content-Type": "text/html"})  # fmt: skip
    article = browser.post(f"{BASE}whole", {"id": number}).json
    assert article["whole"] and "harbour" in json.dumps(article["content"]) and "Menu" not in json.dumps(article["content"])  # fmt: skip
    web.pages[f"{SITE}/1"] = Answer(body=b"<p>Please log in</p>", headers={"Content-Type": "text/html"})
    assert browser.post(f"{BASE}whole", {"id": number}).status == 400
    assert "harbour" in json.dumps(browser.get(f"{BASE}article/{number}").json["content"])


def test_pictures_come_through_veil(browser: Browser, web: FakeWeb, feeds: FeedsAddon) -> None:
    follow(browser, web, item(1, body='<p>a</p><img src="/a.png"><img src="/dot.gif"><img src="/evil.svg">'))
    number = browser.get(f"{BASE}list").json["items"][0]["id"]
    web.pages[f"{SITE}/a.png"] = Answer(body=picture(40, 30, 1), headers={"Content-Type": "text/html"})
    web.pages[f"{SITE}/dot.gif"] = Answer(body=b"GIF89a\x01\x00\x01\x00" + b"\0" * 30)
    web.pages[f"{SITE}/evil.svg"] = Answer(body=b"<svg onload='x()'/>", headers={"Content-Type": "image/svg+xml"})  # fmt: skip
    shown = browser.get(f"{BASE}picture/{number}?at=0")
    assert shown.status == 200 and shown.headers["content-type"] == "image/png"
    asked = len(web.requests)
    assert browser.get(f"{BASE}picture/{number}?at=0").status == 200 and len(web.requests) == asked
    for index in (1, 2, 3, 99):
        assert browser.get(f"{BASE}picture/{number}?at={index}").status == 404
    feeds.context.settings.set("trackers", False)
    assert browser.get(f"{BASE}picture/{number}?at=1").status == 200
    feeds.context.settings.set("pictures", False)
    assert browser.get(f"{BASE}picture/{number}?at=0").status == 404


def test_the_drive_keeps_its_last_gigabyte(browser: Browser, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    follow(browser, web, item(1, body='<img src="/a.png">'))
    monkeypatch.setattr("veil.addons.feeds.addon.has_room", lambda folder: False)
    assert browser.get(f"{BASE}picture/1?at=0").status == 507


# --- Folders and lists of feeds ---


def test_folders_and_opml(veil: Application, browser: Browser, web: FakeWeb, clock: list[float]) -> None:
    for name in ("a", "b", "c"):
        web.pages[f"{name}.example/feed"] = Answer(body=rss(item(1), title=f"Feed {name}"))
    listed = """<?xml version="1.0" encoding="ISO-8859-1"?><opml version="1.0"><body><outline text="Küche"><outline text="Deep"><outline text="A" xmlUrl="http://a.example/feed"/></outline></outline>
      <outline text="B &amp; co" xmlUrl="https://b.example/feed"/><outline text="No" xmlUrl="file:///etc/passwd"/></body></opml>"""
    reply = browser.post(f"{BASE}import", {"content": listed}).json
    assert (reply["added"], reply["left"]) == (2, 0)
    finish(veil.jobs, reply["job"]["id"])
    sources = browser.get(f"{BASE}sources").json
    (folder,) = sources["folders"]
    assert folder["name"] == "Küche" and [(one["title"], one["folder"], one["unread"]) for one in sources["feeds"]] == [("Feed a", folder["id"], 1), ("Feed b", None, 1)]  # fmt: skip
    assert len(titles(browser, f"folder={folder['id']}")) == len(titles(browser, "folder=-1")) == 1
    out = browser.get(f"{BASE}export")
    assert out.headers["content-disposition"].endswith("feeds.opml") or "feeds.opml" in out.headers["content-disposition"]  # fmt: skip
    assert [(one.address, one.title, one.folder) for one in read_opml(out.body)] == [("https://a.example/feed", "Feed a", "Küche"), ("https://b.example/feed", "Feed b", "")]  # fmt: skip
    assert browser.post(f"{BASE}import", {"content": listed}).json["added"] == 0
    feed = sources["feeds"][1]["id"]
    browser.post(f"{BASE}feed/change", {"id": feed, "title": "My B", "folder_name": "New", "whole": True})
    browser.post(f"{BASE}folder/remove", {"id": folder["id"]})
    after = browser.get(f"{BASE}sources").json
    assert [one["title"] for one in after["feeds"]] == ["Feed a", "My B"] and after["feeds"][0]["folder"] is None  # fmt: skip
    browser.post(f"{BASE}feed/remove", {"id": feed})
    assert len(browser.get(f"{BASE}sources").json["feeds"]) == len(titles(browser)) == 1


@pytest.mark.parametrize("content", ["", "<opml><body/></opml>", "<html/>", '<!DOCTYPE o [<!ENTITY a "x">]><opml><body><outline xmlUrl="https://a.example/&a;"/></body></opml>'])  # fmt: skip
def test_what_is_no_list_of_feeds(browser: Browser, content: str) -> None:
    assert browser.post(f"{BASE}import", {"content": content}).status == 400


def test_limits(feeds: FeedsAddon, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "MAX_FEEDS", 1)
    feeds.store.add_feed("https://a.example/", "A", None)
    with pytest.raises(Problem):
        feeds.store.add_feed("https://b.example/", "B", None)
    monkeypatch.setattr(store, "MAX_FOLDERS", 1)
    feeds.store.folder("one")
    with pytest.raises(Problem):
        feeds.store.folder("two")


def test_articles_and_stars_have_a_limit(veil: Application, browser: Browser, web: FakeWeb, clock: list[float], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(store, "MAX_STARRED", 1)
    follow(browser, web, item(1), item(2), item(3))
    numbers = [one["id"] for one in browser.get(f"{BASE}list").json["items"]]
    assert browser.post(f"{BASE}star", {"id": numbers[2], "on": True}).status == 200
    assert browser.post(f"{BASE}star", {"id": numbers[1], "on": True}).status == 400
    monkeypatch.setattr(store, "MAX_ARTICLES", 2)
    web.pages[f"{SITE}/feed"] = Answer(body=rss(item(1), item(2), item(3), item(4)))
    clock[0] += 100
    look(veil, browser)
    left = titles(browser)
    assert len(left) <= 3 and "Article 4" in left and "Article 1" in left, "the newest, and the one with a star"  # fmt: skip


def test_a_page_with_endless_parts_inside_each_other() -> None:
    began = time.perf_counter()
    assert "Text" in main_part("<div>Word" * 12_000 + f"Text {LONG}")
    assert time.perf_counter() - began < 15


def test_a_large_file_is_no_list(browser: Browser) -> None:
    data = b"<opml>" + b" " * (4 * 1024**2)
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "Content-Length": str(len(data)), "X-Veil-Name": "feeds.opml"}  # fmt: skip
    ref = browser.send("POST", "/api/files/upload", data, headers).json["file"]["ref"]
    assert browser.post(f"{BASE}import", {"file": ref}).status == 413


# --- The rest of Veil ---


def test_an_article_goes_to_other_addons(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon) -> None:  # fmt: skip
    follow(
        browser, web, item(1, "Ships / boats", '<h2>Part</h2><p>See <a href="/x?utm_source=a">this</a></p>')
    )
    number = browser.get(f"{BASE}list").json["items"][0]["id"]
    offered = feeds.locate_file(str(number))
    assert offered is not None and offered.name == "Ships boats.md"
    text = offered.path.read_text("utf-8")
    assert text.startswith("# Ships / boats\n\nHarbour news · 2026-03-02\n") and f"(https://{SITE}/x)" in text
    assert feeds.locate_file("999") is None and feeds.locate_file("../x") is None
    (keeper,) = browser.get(f"{BASE}sources").json["keepers"]
    card = {"id": number, "keeper": keeper["id"], "front": "What floats?", "back": "Ships"}
    assert browser.post(f"{BASE}card", card).json["text"] == "The card is there."
    assert browser.post(f"{BASE}card", {**card, "front": " "}).status == 400


def test_the_homepage_and_the_statistics(veil: Application, browser: Browser, web: FakeWeb, feeds: FeedsAddon) -> None:  # fmt: skip
    assert feeds.glance("unread") is None
    follow(browser, web, item(1), item(2))
    glance = feeds.glance("unread")
    assert glance is not None and (glance.value, glance.text, glance.path) == ("2 new articles", "Harbour news: Article 2", "unread")  # fmt: skip
    browser.post(f"{BASE}mark/all", {})
    after = feeds.glance("unread")
    assert after is not None and after.value == "Everything read"


def test_a_backup_holds_no_texts_but_those_with_a_star(feeds: FeedsAddon, browser: Browser, web: FakeWeb) -> None:  # fmt: skip
    follow(browser, web, item(1), item(2))
    numbers = [one["id"] for one in browser.get(f"{BASE}list").json["items"]]
    browser.post(f"{BASE}star", {"id": numbers[0], "on": True})
    database = feeds.context.database
    database.write(f"DELETE FROM feeds_texts WHERE {feeds.stays_here['feeds_texts']}")  # noqa: S608
    FeedsAddon.restored(database, Path("unused"))
    article = browser.get(f"{BASE}article/{numbers[1]}").json
    assert article["content"] == [] and browser.get(f"{BASE}article/{numbers[0]}").json["content"]
    row = database.read("SELECT * FROM feeds_feeds")[0]
    feeds.refresher.refresh(row)
    assert browser.get(f"{BASE}article/{numbers[1]}").json["content"] != []


def test_what_a_model_can_see(feeds: FeedsAddon, browser: Browser, web: FakeWeb) -> None:
    follow(browser, web, item(1, "Ships", "<p>They float</p>"))
    job: Any = None
    assert "Ships (Harbour news, 2026-03-02" in feeds.tool_unread(job)
    assert feeds.tool_find(job, "nothing") == "There are no such articles."
    assert "They float" in feeds.tool_read(job, 1).text


def test_lists_are_bounded() -> None:
    which = Which("unread", 3, 0, "a b", 5.0, 9)
    condition, values = which.condition()
    assert condition.count("?") == len(values) == 5
    assert asking.MAX_FEED <= 16 * 1024**2
