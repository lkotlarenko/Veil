# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The search of the web in Veil's core: reading engines, joining their answers, and leaving those alone that want it."""

from __future__ import annotations

import gzip
import json
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.helpers import Answer, FakeWeb, Seen
from tests.searching import ENGINE, WIKI, results, serve, serve_wiki, site
from veil.app import Application
from veil.core.errors import Problem
from veil.core.web import own_engines, search
from veil.core.web.asking import NEWS, PICTURES, SCIENCE, VIDEOS, Hit, Question
from veil.core.web.fetching import Fetcher
from veil.core.web.ranking import HIDE, LOWER, RAISE, merge
from veil.core.web.search import WebSearch

ADDRESS = f"https://{ENGINE}/search?q={{query}}"


@pytest.fixture
def seeker(veil: Application, web: FakeWeb) -> WebSearch:
    return veil.addons.web


def add(seeker: WebSearch, host: str = ENGINE, **more: Any) -> str:
    return seeker.save_engine({"name": host.partition(".")[0], "form": "page", "address": f"https://{host}/search?q={{query}}", "kinds": ["web"], **more}).id  # fmt: skip


def urls(found: Any) -> list[str]:
    return [one.hit.url for one in found.results]


# --- Reading what engines answer ---


def test_results_are_found_in_a_page_for_people() -> None:
    hits = own_engines.results_in_page(results(*(site(number) for number in range(1, 7))).decode(), f"https://{ENGINE}/search")  # fmt: skip
    assert [hit.url for hit in hits] == [f"https://one{number}.example/page" for number in range(1, 7)]
    assert hits[0].title == "Result 1 of one" and hits[0].text.endswith("Number 1.")
    assert not any(name in hit.url for hit in hits for name in ("paid", "evil", "shop", "social"))


@pytest.mark.parametrize("address", ["javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "https://127.0.0.1:1/x", "//", "https://user:secret@a.example/"])  # fmt: skip
def test_only_addresses_of_websites_become_results(address: str) -> None:
    page = f'<h2><a href="{address}">A result with a long name</a></h2><h2><a href="https://good.example/">Another good result</a></h2>'
    assert [hit.url for hit in own_engines.results_in_page(page, f"https://{ENGINE}/")] == ["https://good.example/"]  # fmt: skip


def test_texts_of_results_are_plain() -> None:
    page = "<h2><a href='https://a.example/'>&lt;img src=x onerror=alert(1)&gt; title</a></h2><p>A text &lt;script&gt;evil()&lt;/script&gt; that is long enough</p>"
    (hit,) = own_engines.results_in_page(page, f"https://{ENGINE}/")
    assert hit.title == "<img src=x onerror=alert(1)> title" and "<script>" in hit.text


@pytest.mark.parametrize(
    "page", ["", "<" * 50_000, "<a href=https://a.example>" * 20_000, "<div>" * 50_000, "\x00" * 1000]
)
def test_strange_pages_end_soon(page: str) -> None:
    started = time.monotonic()
    own_engines.results_in_page(page, f"https://{ENGINE}/")
    assert time.monotonic() - started < 5


def test_a_wiki_answers_with_articles_and_pictures(seeker: WebSearch, web: FakeWeb) -> None:
    serve_wiki(web)
    add(seeker, WIKI, form="wiki", address=f"https://{WIKI}/wiki/Main_Page", kinds=["web", "pictures"])
    found = seeker.search(Question("harbour"))
    assert urls(found) == [f"https://{WIKI}/wiki/Harbour", f"https://{WIKI}/wiki/Ship_%26_sea"]
    assert found.results[0].hit.title == "Harbour – Examplepedia" and found.results[0].hit.text == "The harbour of Harbour"  # fmt: skip
    pictures = seeker.search(Question("ships", PICTURES))
    assert len(pictures.results) == 12 and pictures.results[0].hit.picture == "https://pictures.example/1.png"
    assert (pictures.results[0].hit.width, pictures.results[0].hit.height) == (1200, 800)


def test_a_feed_is_an_engine_too(seeker: WebSearch, web: FakeWeb) -> None:
    web.pages["news.example"] = Answer(body=b'<?xml version="1.0"?><rss><channel><item><title>Ships</title><link>https://news.example/1</link><description>&lt;b&gt;Big&lt;/b&gt; ships</description></item></channel></rss>')  # fmt: skip
    add(seeker, "news.example", form="feed", kinds=["news"])
    (one,) = seeker.search(Question("ships", NEWS)).results
    assert (one.hit.url, one.hit.title, one.hit.text) == ("https://news.example/1", "Ships", "Big ships")


# --- Engines ---


@pytest.mark.parametrize(
    ("given", "words"),
    [({"address": "https://find.example/search"}, "replace the word test"), ({"address": "http://find.example/?q={query}", "form": "strange"}, "Choose what kind"),
     ({"address": "https://{query}.example/"}, "address that begins"), ({"address": "https://127.0.0.1/?q={query}"}, "address that begins"),
     ({"address": "https://localhost/?q={query}"}, "address that begins"), ({"address": ADDRESS, "kinds": ["pictures"]}, "only look for pictures"),
     ({"address": "https://empty.example/?q={query}"}, "found no results")],
)  # fmt: skip
def test_an_engine_has_to_work(seeker: WebSearch, web: FakeWeb, given: dict[str, Any], words: str) -> None:
    serve(web)
    web.pages["empty.example"] = Answer(body=b"<html><div id=app></div><script>draw()</script>")
    with pytest.raises(Problem) as refused:
        seeker.save_engine({"name": "x", "kinds": ["web"], **given})
    assert words in str(refused.value) and seeker.engines() == []


@pytest.mark.parametrize("host", ["10.0.0.8", "169.254.169.254", "::1", "192.168.1.1"])
def test_an_engine_never_leads_into_the_home_network(seeker: WebSearch, web: FakeWeb, host: str) -> None:
    serve(web)
    web.addresses[ENGINE] = [[host]]
    with pytest.raises(Problem):
        add(seeker)
    assert web.requests == []


def test_an_engine_cannot_send_veil_elsewhere(seeker: WebSearch, web: FakeWeb) -> None:
    web.pages[ENGINE] = Answer(302, headers={"Location": "https://other.example/"})
    serve(web, "other.example")
    with pytest.raises(Problem):
        add(seeker)
    assert [seen.host for seen in web.requests] == [ENGINE]


def test_browsers_write_the_place_of_the_words_differently(seeker: WebSearch, web: FakeWeb) -> None:
    serve(web)
    add(seeker, address=f"https://{ENGINE}/search?q=%s", short="F!")
    (known,) = seeker.engines()
    assert known.address == ADDRESS and known.short == "f"
    seeker.search(Question("fish & chips"))
    assert web.requests[-1].path == "/search?q=fish%20%26%20chips"
    assert web.requests[-1].headers["User-Agent"] == "Veil", "Veil never pretends to be a browser"
    assert "Cookie" not in web.requests[-1].headers


# --- Joining the answers ---


def hit(name: str, **more: Any) -> Hit:
    return Hit(f"https://{name}.example/", name, **more)


def test_what_several_engines_found_comes_first() -> None:
    found = merge([("A", 1, [hit("x"), hit("both")]), ("B", 1, [hit("y"), hit("both", text="more", preview="https://p.example/")])], {}, "web", 10)  # fmt: skip
    assert [one.hit.title for one in found] == ["both", "x", "y"]
    assert found[0].engines == ["A", "B"] and found[0].hit.text == "more" and found[0].hit.preview


def test_an_engine_can_count_more() -> None:
    found = merge([("A", 1, [hit("x")]), ("B", 2, [hit("y")])], {}, "web", 10)
    assert [one.hit.title for one in found] == ["y", "x"]


def test_the_same_page_is_shown_once() -> None:
    found = merge([("A", 1, [Hit("https://www.a.example/x/?utm_source=b", "one")]), ("B", 1, [Hit("https://a.example/x", "two")])], {}, "web", 10)  # fmt: skip
    assert len(found) == 1 and found[0].engines == ["A", "B"]


def test_rules_of_websites() -> None:
    names = ["a", "b", "c", "d"]
    rules = {"d.example": RAISE, "a.example": LOWER, "b.example": HIDE, "example": LOWER}
    found = merge([("A", 1, [Hit(f"https://www.{name}.example/", name) for name in names])], rules, "web", 10)
    assert [one.hit.title for one in found] == ["d", "a", "c"]
    assert [one.rule for one in found] == [RAISE, LOWER, LOWER]


def test_one_website_does_not_fill_the_list() -> None:
    many = [Hit(f"https://big.example/{number}", f"big {number}") for number in range(6)]
    found = merge([("A", 1, [*many, hit("small")])], {}, "web", 10)
    assert found[2].hit.title == "small"


# --- Asking several at once ---


def test_an_engine_that_is_slow_does_not_stop_the_others(seeker: WebSearch, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(search, "PATIENCE", 0.5)
    serve(web)
    serve(web, "slow.example", site(1, "slow"))
    add(seeker)
    add(seeker, "slow.example")
    go = threading.Event()

    def later(seen: Seen) -> Answer:
        go.wait(10)
        return Answer(body=results(site(1, "slow")))

    web.pages["slow.example"] = later
    try:
        found = seeker.search(Question("ships"))
    finally:
        go.set()
    assert len(found.results) == 8 and [bool(one.problem) for one in found.engines] == [False, True]


def test_a_slow_engine_is_worth_waiting_for_if_it_is_the_only_one(seeker: WebSearch, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(search, "PATIENCE", 0.05)
    serve(web)
    add(seeker)

    def later(seen: Seen) -> Answer:
        time.sleep(0.4)
        return Answer(body=results(site(1)))

    web.pages[ENGINE] = later
    assert len(seeker.search(Question("ships")).results) == 1


@pytest.mark.parametrize(
    "answer",
    [
        Answer(429),
        Answer(403),
        Answer(200, body=b"<html>unusual traffic. Solve this captcha</html>"),
        Answer(500),
    ],
)
def test_an_engine_that_wants_to_be_left_alone_is(seeker: WebSearch, web: FakeWeb, answer: Answer) -> None:
    now = [1000.0]
    seeker._clock = lambda: now[0]
    serve(web)
    engine = add(seeker)
    web.pages[ENGINE] = answer
    first = seeker.search(Question("one"))
    asked = len(web.requests)
    assert first.results == [] and first.engines[0].problem and not first.engines[0].resting
    assert seeker.search(Question("two")).engines[0].resting and len(web.requests) == asked, (
        "Veil does not ask again"
    )
    assert seeker.public()["engines"][0]["rest"] > 0
    first_rest = seeker._rests[engine].seconds
    now[0] += first_rest + 1
    seeker.search(Question("three"))
    assert len(web.requests) == asked + 1 and seeker._rests[engine].seconds == first_rest * 2
    now[0] += first_rest * 2 + 1
    serve(web)
    assert seeker.search(Question("four")).results and engine not in seeker._rests


def test_answers_are_kept_for_a_while(seeker: WebSearch, web: FakeWeb) -> None:
    now = [1000.0]
    seeker._clock = lambda: now[0]
    serve(web)
    add(seeker)
    first = seeker.search(Question("ships"))
    asked = len(web.requests)
    assert seeker.search(Question("ships")) is first and len(web.requests) == asked
    assert seeker.result(first.id, 2).title == "Result 3 of one"
    for wrong in (-1, 99):
        with pytest.raises(Problem):
            seeker.result(first.id, wrong)
    now[0] += search.KEPT + 1
    assert seeker.search(Question("ships")).id != first.id
    for number in range(search.MOST_KEPT + 5):
        seeker.search(Question(f"ships {number}"))
    assert len(seeker._answers) == search.MOST_KEPT


def test_nothing_runs_when_nobody_searches(seeker: WebSearch, web: FakeWeb) -> None:
    serve(web)
    add(seeker)
    seeker.search(Question("ships"))
    time.sleep(0.2)
    assert not [thread for thread in threading.enumerate() if thread.name == "search"]


def test_without_an_engine_nothing_is_asked(seeker: WebSearch, web: FakeWeb) -> None:
    assert not seeker.is_ready() and seeker.engines() == [], "Veil ships no engine"
    with pytest.raises(Problem) as refused:
        seeker.search(Question("ships"))
    assert refused.value.code == "no_engine" and web.requests == []


@pytest.mark.parametrize("given", [{}, {"words": " "}, {"words": "x" * 401}, {"words": 7}, {"words": "a", "kind": "evil"}, {"words": "a", "page": 0}, {"words": "a", "page": True}, {"words": "a", "since": "ever"}])  # fmt: skip
def test_strange_questions_are_refused(given: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        Question.checked(given)


# --- Services ---

ROW = {"url": "https://a.example/1", "title": "A <strong>title</strong>"}


@pytest.mark.parametrize(
    ("address", "kind", "answer", "told"),
    [("https://search.example.com", "web", {"results": [{**ROW, "content": "text"}]}, ("q", "categories")),
     ("https://search.example.com", "pictures", {"results": [{**ROW, "img_src": "https://a.example/p.png", "resolution": "1200 x 800"}]}, ("q", "safesearch")),
     ("https://api.search.brave.com/res/v1", "web", {"web": {"results": [{**ROW, "description": "text"}]}}, ("q", "safesearch")),
     ("https://api.search.brave.com/res/v1", "news", {"results": [{**ROW, "description": "text"}]}, ("q",)),
     ("https://api.tavily.com", "web", {"results": [{**ROW, "content": "text"}]}, ()),
     ("https://kagi.com/api/v0", "web", {"data": [{**ROW, "t": 0, "snippet": "text"}, {"t": 1, "list": ["a"]}]}, ("q",))],
)  # fmt: skip
def test_services_that_search(veil: Application, web: FakeWeb, seeker: WebSearch, address: str, kind: str, answer: Any, told: tuple[str, ...]) -> None:  # fmt: skip
    host = str(urlsplit(address).hostname)
    web.pages[host] = Answer(body=json.dumps({"results": [], "web": {"results": []}, "data": [], **answer}).encode())  # fmt: skip
    saved = veil.services.save("search", "Mine", {"url": address, "key": "k-12345678"})  # fmt: skip
    assert "k-12345678" not in json.dumps(veil.services.public(), default=str) + saved
    (known,) = seeker.engines()
    assert known.service and kind in known.kinds
    found = seeker.search(Question("ships", kind))
    assert urls(found) == ["https://a.example/1"] and "<" not in found.results[0].hit.title
    asked = parse_qs(urlsplit(web.requests[-1].path).query)
    assert set(told) <= set(asked) and "k-12345678" not in web.requests[-1].path
    assert "k-12345678" in json.dumps(web.requests[-1].headers) + web.requests[-1].body.decode()
    seeker.adjust(known.id, on=False, weight=9)
    assert not seeker.is_ready() and seeker.engines()[0].weight == 3


def test_a_kind_that_nobody_knows(veil: Application, web: FakeWeb, seeker: WebSearch) -> None:
    web.pages["api.tavily.com"] = Answer(body=b'{"results": []}')
    veil.services.save("search", "Mine", {"url": "https://api.tavily.com", "key": "k"})  # fmt: skip
    for kind in (VIDEOS, SCIENCE):
        with pytest.raises(Problem):
            seeker.search(Question("ships", kind))


# --- Opening what was found ---


def test_pages_lose_everything_that_runs(web: FakeWeb) -> None:
    body = f"""<title>The <b>harbour</b> &amp; more</title><article><h1>Harbour</h1><p onclick="evil()">{"Ships and the sea. " * 30}</p><script>evil()</script>
      <iframe src="https://evil.example/"></iframe><p><a href="javascript:evil()">a link</a> <img src="https://count.example/me.gif"></p></article>"""
    web.pages["page.example"] = Answer(body=body.encode(), headers={"Content-Type": "text/html"})
    page = Fetcher(web.client()).page("https://page.example/")
    shown = json.dumps(page.article.blocks)
    assert (
        page.title == "The harbour & more" and page.site == "page.example" and "Ships and the sea." in shown
    )
    assert not any(word in shown for word in ("evil", "javascript", "count.example", "onclick"))
    assert [seen.host for seen in web.requests] == ["page.example"]


@pytest.mark.parametrize(
    "data",
    [b"<svg xmlns='http://www.w3.org/2000/svg'><script>evil()</script></svg>", b"<html>", b"", b"MZ" * 100],
)
def test_only_pictures_are_pictures(web: FakeWeb, data: bytes) -> None:
    web.pages["page.example"] = Answer(body=data, headers={"Content-Type": "image/png"})
    with pytest.raises(Problem):
        Fetcher(web.client()).picture("https://page.example/")


def test_pages_in_the_home_network_stay_closed(web: FakeWeb) -> None:
    web.addresses["page.example"] = [["192.168.1.1"]]
    for address in (
        "https://page.example/",
        "http://page.example/",
        "https://127.0.0.1/",
        "file:///etc/passwd",
    ):
        with pytest.raises(Problem):
            Fetcher(web.client()).page(address)
    web.addresses["page.example"] = [["93.184.216.34"]]
    web.pages["page.example"] = Answer(302, headers={"Location": "http://10.0.0.1/"})
    with pytest.raises(Problem):
        Fetcher(web.client()).page("https://page.example/")
    assert len(web.requests) == 1


# --- Limits ---


def test_a_page_never_leads_to_an_address_without_encryption(seeker: WebSearch, web: FakeWeb) -> None:
    text = f"<article><p>{'Words of the page. ' * 30}</p></article>".encode()
    web.pages["b.example"] = Answer(body=text, headers={"Content-Type": "text/html"})
    web.pages["a.example"] = Answer(302, {"Location": "https://b.example/"})
    assert "Words of the page." in seeker.pages.page("https://a.example/").article.words
    web.pages["a.example"] = Answer(302, {"Location": "http://b.example/"})
    with pytest.raises(Problem):
        seeker.pages.page("https://a.example/")


def test_a_small_answer_cannot_become_a_huge_page(seeker: WebSearch, web: FakeWeb) -> None:
    packed = gzip.compress(b"<p>" + b"a" * 40_000_000)
    web.pages["a.example"] = Answer(body=packed, headers={"Content-Type": "text/html", "Content-Encoding": "gzip"})  # fmt: skip
    with pytest.raises(Problem):
        seeker.pages.page("https://a.example/")


def test_engines_and_rules_have_a_limit(seeker: WebSearch, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(search, "MAX_ENGINES", 1)
    monkeypatch.setattr(search, "MAX_RULES", 1)
    serve(web)
    first = add(seeker)
    with pytest.raises(Problem, match="too many"):
        add(seeker, short="two")
    assert seeker.save_engine({"id": first, "name": "New", "form": "page", "address": ADDRESS, "kinds": ["web"]}).name == "New"  # fmt: skip
    seeker.set_rule("a.example", RAISE)
    seeker.set_rule("a.example", HIDE)
    with pytest.raises(Problem, match="too many"):
        seeker.set_rule("b.example", HIDE)
