# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Extensions run in a process that can do nothing. These tests use the real Deno with made-up extensions."""

from __future__ import annotations

import io
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.comics import folio_of
from tests.extensions import HOST, SECRET, ComicSite, foreign_program, program, source_mark, two_halves
from tests.helpers import Answer, FakeWeb, Seen
from tests.tools import Listener, needs_tools, use_tools
from veil.addons.folio import engine as engines
from veil.addons.folio.engine import Engine, Refusal
from veil.addons.folio.fetching import BROWSER_CHECK, EXPIRED
from veil.addons.folio.visits import AGENT, Trip, Visitor
from veil.app import Application
from veil.core import sandbox
from veil.core.errors import Problem
from veil.core.process import NotHeard, RunningProcess
from veil.core.sandbox import pack, unpack
from veil.core.site_session import Session, entered

WORK = {
    "key": "/work/1", "title": "Moon Garden 1", "cover": None, "artists": None, "authors": None, "about": None,
    "url": None, "tags": None, "status": 0, "rating": 0, "viewer": 0, "strategy": 0, "next": None, "chapters": None,
}  # fmt: skip
CHAPTER = {
    "key": "/work/1/chapter/1", "title": None, "number": 1, "volume": None, "published": None, "teams": None,
    "url": None, "language": None, "thumbnail": None, "locked": False,
}  # fmt: skip


class Runner:
    def __init__(self, app: Application) -> None:
        use_tools(app)
        addon = folio_of(app)
        self.engine = Engine(addon.context, addon.desk.books.ask)
        self.visitor = Visitor(addon.context)
        self.saved: dict[str, Any] = {}

    def run(self, name: str, task: dict[str, Any], more: Sequence[bytes] = ()) -> engines.Outcome:
        found = self.engine.run(program(name), self.visitor, {"saved": self.saved, **task}, more)
        self.saved.update(found.changes)
        return found

    def probe(self, *lines: str) -> str:
        """Let the hostile extension do something, and return what it says."""
        found = self.run("probe", {"do": "search", "words": "\n".join(lines), "page": 1, "filters": []})
        return str(found.result["entries"][0]["title"])


@pytest.fixture
def runner(veil: Application) -> Runner:
    return Runner(veil)


@pytest.fixture
def site(web: FakeWeb) -> ComicSite:
    return ComicSite(web)


@pytest.mark.parametrize("name", ["shelf", "probe"])
def test_the_test_extensions_belong_to_their_source(name: str) -> None:
    assert program(name).endswith(source_mark(name)), "Run python -m tests.extensions."


def test_messages_are_read_strictly(monkeypatch: pytest.MonkeyPatch) -> None:
    head, parts = unpack(pack({"a": 1}, (b"xy", b"", b"z"))[4:])
    assert (head["a"], parts) == (1, [b"xy", b"", b"z"])
    good = pack({"a": 1}, (b"xy",))[4:]
    for wrong in (b"", good[:-1], good + b"x", b"\xff\xff\xff\xff{}", b"\x00\x00\x00\x02[]", b"\x00\x00\x00\x0c{\"parts\":-1}",
                  b"\x00\x00\x00\x0e{\"parts\":[-5]}", b"\x00\x01\x86\xa0" + b"[" * 100_000):  # fmt: skip
        with pytest.raises(ValueError):
            unpack(wrong)
    monkeypatch.setattr(sandbox, "MAX_HEAD", 5)
    with pytest.raises(ValueError, match="no message"):
        unpack(good)


# --- What a harmless extension does ---


@needs_tools
def test_an_extension_searches_a_site(runner: Runner, site: ComicSite) -> None:
    filters = [
        {"type": "select", "id": "genre", "value": "moon"}, {"type": "sort", "id": "sort", "index": 1, "ascending": True},
        {"type": "check", "id": "done", "value": -1}, {"type": "text", "id": "author", "value": "Ä"},
        {"type": "multi-select", "id": "tags", "included": ["Quiet"], "excluded": ["Loud"]},
        {"type": "range", "id": "chapters", "from": 2, "to": None},
    ]  # fmt: skip
    runner.saved["languages"] = ["texts", ["de"]]
    found = runner.run("shelf", {"do": "search", "words": "moon", "page": 1, "filters": filters}).result
    assert [work["title"] for work in found["entries"]] == [f"Moon Garden {at}" for at in range(1, 5)]
    assert found["entries"][0]["key"] == "/work/1" and found["more"] is True
    cover = f"https://{HOST}/art/cover/1.png"
    assert found["entries"][0]["cover"] == cover
    assert found["covers"][cover] == {"url": cover, "headers": {"referer": f"https://{HOST}/"}}
    assert site.asked[-1].path == (
        "/search?q=moon&page=1&genre=moon&sort=1up&done=-1&author=%C3%84&tags=.Quiet-Loud&chapters=.2&language=de"
    )
    sent = site.asked[-1].headers
    assert sent["User-Agent"] == AGENT and "Veil" not in AGENT and "Python" not in AGENT
    assert sent["Accept"].startswith("text/html") and sent["Accept-Language"].startswith("en")


@needs_tools
def test_an_extension_reads_a_work_and_its_pages(runner: Runner, site: ComicSite) -> None:
    found = runner.run("shelf", {"do": "update", "work": WORK, "details": True, "chapters": True}).result
    assert (found["title"], found["about"], found["authors"]) == (
        "Moon Garden 1",
        "A garden & its moon.",
        ["A. Writer"],
    )
    assert (found["status"], found["viewer"], found["tags"]) == (1, 2, ["Adventure", "Moon"])
    first = found["chapters"][0]
    assert (first["key"], first["title"], first["number"], first["teams"]) == (
        "/work/1/chapter/3", "Night 3", 3, ["Night Shift"],
    )  # fmt: skip
    assert first["published"] == 1709424000 and first["url"] == f"https://{HOST}/work/1/chapter/3"
    pages = runner.run("shelf", {"do": "pages", "work": WORK, "chapter": CHAPTER, "most": 100}).result
    assert [page.get("url") for page in pages] == [
        f"https://{HOST}/art/page/1.png", f"https://{HOST}/art/page/2-mixed.png", f"https://{HOST}/art/page/3.png", None,
    ]  # fmt: skip
    assert pages[1]["headers"] == {"referer": f"https://{HOST}/", "x-key": SECRET}
    assert pages[1]["context"] == {"mixed": "1", "secret": SECRET}
    assert pages[3] == {"text": "Thank you for reading."}


@needs_tools
def test_an_extension_puts_a_page_together(runner: Runner, site: ComicSite) -> None:
    from tests.extensions import mixed_up

    whole = two_halves()
    response = {"code": 200, "headers": {}, "request": {"url": None, "headers": {}}}
    task = {"do": "page", "context": {"mixed": "1"}, "response": response}
    (made,) = runner.run("shelf", task, [mixed_up(whole)]).parts
    with Image.open(io.BytesIO(made)) as image, Image.open(io.BytesIO(whole)) as wanted:
        assert image.size == wanted.size
        for place in ((5, 5), (30, 40), (30, 50), (55, 85)):
            colours = image.convert("RGB").getpixel(place), wanted.getpixel(place)
            assert all(abs(a - b) < 12 for a, b in zip(*colours, strict=True)), place  # type: ignore[arg-type]


@needs_tools
def test_an_extension_makes_its_start_page_filters_and_settings(runner: Runner, site: ComicSite) -> None:
    home = runner.run("shelf", {"do": "home"}).result
    assert [(part["title"], part["value"]["type"]) for part in home["components"]] == [
        ("Fresh today", "big"), ("More of it", "links"),
    ]  # fmt: skip
    assert len(home["covers"]) == 2
    assert home["components"][1]["value"]["links"][0]["value"] == {
        "type": "listing", "listing": {"id": "popular", "name": "Popular", "kind": 0},
    }  # fmt: skip
    (made,) = runner.run("shelf", {"do": "filters"}).result
    assert (made["type"], made["id"], made["options"]) == ("select", "year", ["Any", "2024"])
    (setting,) = runner.run("shelf", {"do": "settings"}).result
    assert (setting["type"], setting["key"], setting["subtitle"], setting["default"]) == (
        "switch", "small", "Loads faster", False,
    )  # fmt: skip


@needs_tools
def test_an_extension_logs_in_and_keeps_its_cookies_apart(
    runner: Runner, site: ComicSite, veil: Application
) -> None:
    site.members_only = True
    pages = {"do": "pages", "work": WORK, "chapter": CHAPTER, "most": 100}
    with pytest.raises(Refusal, match="The extension says: “Log in to read this"):
        runner.run("shelf", pages)
    login = {"do": "login", "key": "account", "user": "reader"}
    assert runner.run("shelf", {**login, "password": "wrong"}).result == {"good": False}
    assert runner.run("shelf", {**login, "password": "pass"}).result == {"good": True}
    assert len(runner.run("shelf", pages).result) == 4
    kept = runner.visitor.cookies()
    assert [(item["name"], item["value"], item["domain"]) for item in kept] == [("member", "yes", HOST)]
    runner.visitor = Visitor(folio_of(veil).context, kept)  # After a restart.
    assert len(runner.run("shelf", pages).result) == 4
    runner.visitor = Visitor(folio_of(veil).context)  # Another extension.
    with pytest.raises(Refusal, match="Log in"):
        runner.run("shelf", pages)


@needs_tools
def test_an_extension_can_only_do_what_it_offers(runner: Runner, site: ComicSite) -> None:
    offered = runner.run("shelf", {"do": "look"}).result["can"]
    assert "get_home" in offered and "handle_deep_link" not in offered
    with pytest.raises(Refusal, match="cannot do that"):
        runner.run("shelf", {"do": "link", "url": "https://a.example"})
    runner.run("shelf", {"do": "notify", "name": "clean"})
    assert runner.saved == {"heard": ["text", "clean"]}
    keys = [["/old/work/1", None], ["/work/1", "/old/work/1/chapter/2"]]
    assert runner.run("shelf", {"do": "migrate", "keys": keys}).result == ["/work/1", "/work/1/chapter/2"]


# --- The functions of the interface ---

PAGE = (
    '<div id=top class="a b"><p>One <b>two</b></p><p class=x>Three</p><a href="../c?d=1#e">Go</a><ul><li>1<li>2<li>3</ul>'
    '<script>var a = "<p>no</p>"</script></div><span data-id=7>Out</span>'
)


@needs_tools
@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("p", "2|One two|Three"), ("div > p.x", "1|Three"), ("p:has(b)", "1|One two"), ("p:contains(three)", "1|Three"),
        ("p:containsOwn(two)", "0"), ("p:not(.x)", "1|One two"), ("li:nth-child(2)", "1|2"), ("li:eq(0), li:gt(1)", "2|1|3"),
        ("li:last-child", "1|3"), ("[data-id]", "1|Out"), ("[^data-]", "1|Out"), ("a[href*=c?d]", "1|Go"),
        ("a[href^='../'], a[href$=e]", "1|Go"), ("p + p", "1|Three"), ("p ~ ul li:first-of-type", "1|1"),
        ("p:matches(^T.*e$)", "1|Three"), ("span[data-id~=[0-9]+]", "1|Out"), ("DIV.A.b#top > a", "1|Go"),
        ("p:eq(1)", "1|Three"), ("li:nth-child(odd)", "2|1|3"), ("nothing", "0"), ("p[", "code -4"), ("", "code -4"),
    ],
)  # fmt: skip
def test_pages_are_searched_like_in_aidoku(runner: Runner, query: str, found: str) -> None:
    assert runner.probe("select", PAGE, query) == found


@needs_tools
def test_addresses_dates_and_values(runner: Runner) -> None:
    assert runner.probe("attr", PAGE, "a", "href") == "../c?d=1#e"
    assert runner.probe("attr", PAGE, "a", "abs:href") == "https://comics.example/c?d=1#e"
    assert runner.probe("attr", PAGE, "a", "title") == "code -5"
    assert runner.probe("outer", "<i>a &amp; b<br></i>", "i") == "1|<i>a &amp; b<br></i>"
    assert runner.probe("date", "2024-03-01T10:00:00+02:00", "yyyy-MM-dd'T'HH:mm:ssZZZZZ") == "1709280000"
    assert runner.probe("date", "1 mars 2024", "d MMMM yyyy", "fr_FR", "UTC") == "1709251200"
    assert (
        runner.probe("date", "03/01/24 10:00 PM", "MM/dd/yy hh:mm a", "en_US_POSIX", "America/New_York")
        == "1709348400"
    )
    assert runner.probe("date", "soon", "yyyy") == "-5"
    assert (runner.probe("recall", "a"), runner.probe("remember", "a", "ü"), runner.probe("recall", "a")) == (
        "code -2", "code 0", "ü",
    )  # fmt: skip


@needs_tools
def test_pictures_are_drawn(runner: Runner, web: FakeWeb) -> None:
    web.pages[f"{HOST}/a.png"] = Answer(200, {"Content-Type": "image/png"}, two_halves())
    web.pages[f"{HOST}/a.svg"] = Answer(
        200, {"Content-Type": "image/svg+xml"}, b"<svg xmlns='http://www.w3.org/2000/svg'/>"
    )
    assert runner.probe("draw", f"https://{HOST}/a.png").startswith("drawn ")
    assert runner.probe("draw", f"https://{HOST}/a.svg") == "code -12"
    assert runner.probe("canvas", "100000") == "code -6"


# --- What a hostile extension tries ---


@needs_tools
def test_an_extension_reaches_nothing_but_the_internet(runner: Runner, web: FakeWeb) -> None:
    web.pages["open.example/"] = Answer(body=b"hello")
    assert runner.probe("fetch", "https://open.example/") == "200 https://open.example/ hello"
    web.addresses |= {
        "home.example": [["127.0.0.1"]], "router.example": [["192.168.1.1"]], "carrier.example": [["100.64.0.1"]],
        "cloud.example": [["169.254.169.254"]], "six.example": [["fd00::1"]], "mapped.example": [["::ffff:10.0.0.1"]],
        "turning.example": [["127.0.0.1"], ["93.184.215.14"]],
    }  # fmt: skip
    for name in tuple(web.addresses):
        web.pages[name] = Answer(body=b"secret")
        web.pages[f"{name}.jump.example"] = Answer(302, {"Location": f"https://{name}/"})
        if name != "turning.example":
            assert runner.probe("fetch", f"https://{name}.jump.example/") == "code -10", name
        web.connections.clear()
        assert runner.probe("fetch", f"https://{name}/") == "code -10", name
        assert web.connections == []
    seen: list[str] = []
    with Listener(seen) as port:
        for url in (f"http://127.0.0.1:{port}/", f"https://127.0.0.1:{port}/", f"https://localhost:{port}/", "https://[::1]/",
                    "https://169.254.169.254/latest/meta-data/", "https://0x7f000001/", "https://open.example:8443/",
                    "https://user:word@127.0.0.1/"):  # fmt: skip
            assert runner.probe("fetch", url) == "code -10", url
    assert seen == []
    for url in ("file:///etc/passwd", "ftp://open.example/", "data:text/plain,x", "blob:x", "nonsense"):
        assert runner.probe("fetch", url) == "code -4", url


@needs_tools
def test_an_extension_cannot_send_everything(runner: Runner, web: FakeWeb) -> None:
    web.pages["open.example/"] = lambda seen: Answer(body=f"{seen.host} {seen.headers.get('Cookie')} {seen.headers.get('Te')}".encode())  # fmt: skip
    own = runner.probe("fetch", "https://open.example/", "Host=evil.example", "TE=x", "Cookie=a=1")
    assert own == "200 https://open.example/ open.example a=1 None"
    assert runner.probe("fetch", "https://open.example/", "X=a\r", "Transfer-Encoding=chunked").startswith(
        ("200", "code")
    )
    assert [runner.probe("method", number) for number in ("7", "8")] == ["code -3", "code -3"]
    web.pages["jump.example"] = Answer(302, {"Location": "https://open.example/"})
    assert runner.probe("fetch", "https://jump.example/", "Cookie=secret=1").endswith(
        "open.example None None"
    )


@needs_tools
def test_an_extension_gets_only_so_much(
    runner: Runner, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    from veil.addons.folio import visits

    monkeypatch.setattr(visits, "MAX_REQUESTS", 5)
    web.pages["open.example/"] = Answer(body=b"x" * 1000)
    assert runner.probe("many", "9", "https://open.example/") == "good 5"
    monkeypatch.setattr(visits, "MAX_BODIES", 2500)
    monkeypatch.setattr(visits, "MAX_REQUESTS", 300)
    # A few more are on their way when the limit is reached.
    assert (
        int(runner.probe("many", "40", "https://open.example/").removeprefix("good ")) <= 3 + visits.PARALLEL
    )
    monkeypatch.setattr(visits, "MAX_BODY", 500)
    assert runner.probe("fetch", "https://open.example/") == "code -10"
    monkeypatch.setattr(visits, "MAX_BODY", 5000)
    assert runner.probe("fetch", "https://open.example/", f"X={'a' * visits.MAX_HEADER}") != "code -10"
    before = len(web.requests)
    assert runner.probe("fetch", "https://open.example/", f"X={'a' * (visits.MAX_HEADER + 1)}") == "code -10"
    assert len(web.requests) == before


@needs_tools
@pytest.mark.parametrize(
    "code",
    [
        "typeof Deno", "typeof Worker", "typeof fetch", "typeof process", "typeof WebSocket",
        "typeof Function('return this')().Deno", "typeof (0, eval)('this').Deno", "Object.keys(globalThis).includes('Deno')",
        "typeof console.log.constructor('return globalThis.Deno')()", "typeof globalThis.__bootstrap",
        "typeof Deno?.core", "typeof WebAssembly.Module.constructor('return Deno')",
    ],
)  # fmt: skip
def test_scripts_find_nothing_to_escape_with(runner: Runner, code: str) -> None:
    assert runner.probe("eval", code) in {"undefined", "false", "code -1", "function"}


@needs_tools
def test_scripts_cannot_get_out(runner: Runner, web: FakeWeb) -> None:
    web.pages["open.example/"] = Answer(body=b"hello")
    assert runner.probe("eval", "[1, 2].map(value => value * 2).join('-')") == "2-4"
    assert runner.probe("wait", "new Promise(done => setTimeout(() => done('later'), 5))") == "later"
    assert runner.probe("get", "var secret = 'x' + 1", "secret") == "x1"
    assert runner.probe("apart", "globalThis.shared = 1", "typeof shared") == "undefined"
    for code in ("import('node:fs').then(fs => fs.readFileSync('/etc/passwd', 'utf8'))",
                 "import('file:///etc/passwd')", "import('https://open.example/').then(() => 'in')",
                 "import('data:text/javascript,export default typeof Deno').then(found => found.default)",
                 "import('node:child_process').then(found => found.execSync('id').toString())",
                 "import('node:worker_threads').then(found => typeof new found.Worker('1', { eval: true }))",
                 "import('node:net').then(net => new Promise((good, bad) => net.connect(80, '127.0.0.1', () => good('in')).on('error', bad)))",
                 "import('node:process').then(found => JSON.stringify(found.default.env))",
                 ):  # fmt: skip
        assert runner.probe("wait", code) in {"code -1", "undefined"}, code
    assert web.requests == []


@needs_tools
def test_the_process_itself_may_do_nothing(runner: Runner, tmp_path: Path) -> None:
    """This lock holds even if an extension or a script finds a way to everything that Deno has."""
    (tmp_path / "secret.txt").write_text("secret")
    deno = runner.engine._context.find_binary("deno")
    assert deno is not None
    script = str(Path(__file__).with_name("extension") / "locked.js")
    seen: list[str] = []
    options = (*sandbox.OPTIONS, script)
    with Listener(seen) as port, runner.engine._context.talk(None, deno, options, environment={**sandbox.QUIET, "HTTPS_PROXY": f"http://127.0.0.1:{port}"}) as process:  # fmt: skip
        question = {"hostname": "127.0.0.1", "port": port, "file": (tmp_path / "secret.txt").as_posix(),
                    "target": (tmp_path / "new.txt").as_posix(), "program": str(deno)}  # fmt: skip
        found, _ = unpack(process.ask(pack(question), sandbox.MAX_HEAD, 30.0))
    assert found.pop("permissions") == ""
    assert {name for name, result in found.items() if result == "worked"} <= {"worker"}  # With as few rights.
    assert {
        name: found[name] for name in ("read", "write", "environment", "run", "connect", "fetch")
    } == dict.fromkeys(("read", "write", "environment", "run", "connect", "fetch"), "NotCapable")
    assert seen == [] and not (tmp_path / "new.txt").exists()


@needs_tools
def test_scripts_cannot_speak_for_the_extension(runner: Runner, web: FakeWeb) -> None:
    """Whatever a script writes, it can only be an answer to the question it was asked."""
    web.pages["open.example/"] = Answer(body=b"hello")
    forged = pack({"ask": "fetch", "limit": None, "requests": [{"method": "GET", "url": "https://open.example/", "headers": {},
                                                               "timeout": 0, "body": -1}]})  # fmt: skip
    code = f"import('node:process').then(found => {{ found.default.stdout.write(Uint8Array.from({list(forged)})); return 'sent'; }})"
    assert runner.probe("wait", code).startswith(("code", "sent"))
    code = f"import('node:fs').then(found => {{ found.writeSync(1, Uint8Array.from({list(forged)})); return 'sent'; }})"
    assert runner.probe("wait", code).startswith(("code", "sent"))
    assert web.requests == []


@needs_tools
@pytest.mark.parametrize(
    "lines", [("loop",), ("eval", "for (;;) {}"), ("wait", "new Promise(() => {})"), ("keep",)]
)
def test_endless_work_is_ended(
    runner: Runner, monkeypatch: pytest.MonkeyPatch, lines: tuple[str, ...]
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(engines, "MAX_TURN", 4.0)
        patch.setattr(engines, "MAX_SCRIPT_TIME", 2.0)
        before = time.monotonic()
        try:
            assert runner.probe(*lines) == "code -1"
        except Refusal as exc:
            assert exc.kind == "crash" and str(exc) == engines.STUCK
        assert time.monotonic() - before < 15
    assert runner.probe("echo", "still here") == "still here"


@needs_tools
def test_endless_questions_are_ended(runner: Runner, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engines, "MAX_TOTAL", 2.0)
    before = time.monotonic()
    for lines in (("talk",), ("sleep",)):
        with pytest.raises(Refusal, match="stopped working"):
            runner.probe(*lines)
    assert time.monotonic() - before < 10
    monkeypatch.setattr(engines, "MAX_TOTAL", 60.0)
    monkeypatch.setattr(engines, "MAX_TURNS", 20)
    with pytest.raises(Refusal, match="stopped working"):
        runner.probe("talk")
    assert time.monotonic() - before < 30


@needs_tools
@pytest.mark.parametrize(
    ("lines", "limit"), [(("loop",), "MAX_TURN"), (("eval", "for (;;) {}"), "MAX_SCRIPT_TIME")]
)
def test_each_time_limit_works_on_its_own(
    runner: Runner, monkeypatch: pytest.MonkeyPatch, lines: tuple[str, ...], limit: str
) -> None:
    monkeypatch.setattr(engines, limit, 1.0)
    before = time.monotonic()
    try:
        assert runner.probe(*lines) == "code -1"
    except Refusal as exc:
        assert exc.kind == "crash"
    assert time.monotonic() - before < 8  # The other limits are 10 seconds and more.


@needs_tools
def test_only_so_many_scripts_run_at_once(runner: Runner, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engines, "MAX_SCRIPTS", 1)
    assert runner.probe("apart", "globalThis.shared = 1", "typeof shared") == "code -1"


@needs_tools
def test_memory_has_a_limit(runner: Runner) -> None:
    grown = runner.probe("grow")
    assert 1024 <= int(grown.removeprefix("grown ")) <= sandbox.MEMORY * 16
    assert runner.probe("eval", "const all = []; for (;;) all.push(new Array(1e6).fill(1.5))") == "code -1"
    assert runner.probe("eval", "'x'.repeat(2 ** 29 - 24)") == "code -1"


@needs_tools
def test_nonsense_is_no_answer(runner: Runner) -> None:
    for lines in (("trap",), ("wild",), ("long",), ("refuse", "99")):
        with pytest.raises(Refusal):
            runner.probe(*lines)
    with pytest.raises(Refusal, match="The extension says: “No, thanks”"):
        runner.probe("say", "No,\tthanks")
    assert runner.probe("bounds").startswith("code -")
    assert runner.probe("partial") == "sent"


@needs_tools
def test_other_programs_are_refused(runner: Runner) -> None:
    task = {"do": "look", "saved": {}}
    for wasm in (foreign_program("wasi_snapshot_preview1", "fd_write"), foreign_program("env", "open")):
        with pytest.raises(Refusal, match="another version of Aidoku"):
            runner.engine.run(wasm, runner.visitor, task)
    for wasm in (b"", b"\x00asm\x01\x00\x00\x00", b"MZ" * 100):
        with pytest.raises(Refusal):
            runner.engine.run(wasm, runner.visitor, task)


@needs_tools
def test_a_browser_check_is_explained(runner: Runner, site: ComicSite) -> None:
    site.guarded = True
    with pytest.raises(Refusal) as caught:
        runner.run("shelf", {"do": "home"})
    assert str(caught.value) == BROWSER_CHECK and caught.value.code == "browser_check"


HTML = {"Content-Type": "text/html; charset=UTF-8", "Server": "cloudflare"}
CHECK_PAGE = b"<title>Just a moment...</title><script>window._cf_chl_opt = {}</script>"


@needs_tools
@pytest.mark.parametrize(
    ("answer", "part", "code"),
    [
        (Answer(403, {"cf-mitigated": "challenge"}, b"x"), "checks browsers before", "browser_check"),
        (Answer(503, HTML, CHECK_PAGE), "checks browsers before", "browser_check"),
        (Answer(403, HTML, b"<h1>Forbidden</h1>"), "refused the request (status 403)", ""),
        (Answer(403, HTML, b'<h1>Sorry, you have been blocked</h1><script src="/cdn-cgi/challenge-platform/x.js"></script>'), "blocks the connection (status 403)", ""),
        (Answer(503, HTML, b"<h1>Down for a while</h1>"), "status 503", ""),
        (Answer(429, HTML, b"slow down"), "asks for a break", ""),
        (Answer(404, HTML, b"gone"), "does not have this any more", ""),
    ],
)  # fmt: skip
def test_refusals_are_told_apart(
    runner: Runner, site: ComicSite, answer: Answer, part: str, code: str
) -> None:
    site.turned_away = answer
    with pytest.raises(Refusal) as caught:
        runner.run("shelf", {"do": "update", "work": WORK, "details": True, "chapters": True})
    assert part in str(caught.value) and caught.value.code == code


def _ask(
    visitor: Visitor, url: str, trip: Trip, headers: dict[str, str] | None = None, body: bytes = b""
) -> dict[str, Any]:
    request = {
        "method": "POST" if body else "GET",
        "url": url,
        "headers": headers or {},
        "body": 0 if body else -1,
        "timeout": 0,
    }
    found, _parts = visitor.fetch([request], [body] if body else [], trip)
    return dict(found["answers"][0])


def test_the_headers_of_an_extension_arrive_as_they_are(runner: Runner, site: ComicSite) -> None:
    own = {
        "user-agent": "Own Browser/1", "referer": "https://comics.example/start", "accept": "application/json",
        "origin": "https://comics.example", "accept-language": "ja", "x-requested-with": "XMLHttpRequest",
    }  # fmt: skip
    _ask(runner.visitor, f"https://{HOST}/work/1", Trip(), own)
    sent = {name.lower(): value for name, value in site.asked[-1].headers.items()}
    assert {name: sent[name] for name in own} == own


def test_a_check_only_counts_until_the_site_answers(runner: Runner, site: ComicSite) -> None:
    trip = Trip()
    site.guarded = True
    _ask(runner.visitor, f"https://{HOST}/work/1", trip)
    assert trip.checked and trip.trouble == BROWSER_CHECK
    asked = len(site.asked)
    for _again in range(3):  # An extension that tries again and again does not bother the site.
        assert _ask(runner.visitor, f"https://{HOST}/work/1", trip)["status"] == 403
    assert len(site.asked) == asked
    site.guarded = False
    trip = Trip()
    _ask(runner.visitor, f"https://{HOST}/work/1", trip)
    assert not trip.checked and not trip.trouble


def test_a_check_that_expired_is_forgotten(runner: Runner, site: ComicSite) -> None:
    runner.visitor.join(entered("Mine/2", "cf_clearance=old; member=yes", (HOST,)))
    site.guarded = True
    trip = Trip()
    _ask(runner.visitor, f"https://{HOST}/work/1", trip)
    assert trip.checked and trip.trouble == EXPIRED
    assert runner.visitor.session.cookies == "member=yes" and runner.visitor.changed
    trip = Trip()
    _ask(runner.visitor, f"https://{HOST}/work/1", trip)
    assert trip.trouble == BROWSER_CHECK and "cf_clearance" not in site.asked[-1].headers.get("Cookie", "")
    # A refusal that is no check never takes the cookies away.
    runner.visitor.join(entered("", "x" * 40, (HOST,)))
    site.guarded, site.turned_away = False, Answer(403, HTML, b"no")
    _ask(runner.visitor, f"https://{HOST}/work/1", Trip())
    assert runner.visitor.session.cookies == f"cf_clearance={'x' * 40}"


def test_a_redirect_with_cookies_never_reaches_the_home_network(runner: Runner, site: ComicSite) -> None:
    runner.visitor.join(entered("", "a=1", (HOST,)))
    for target in (
        "https://127.0.0.1/",
        "https://192.168.1.1/",
        "https://100.64.0.1/",
        "https://169.254.169.254/",
        f"http://{HOST}/",
    ):
        site.turned_away = Answer(302, {"Location": target})
        trip = Trip()
        assert _ask(runner.visitor, f"https://{HOST}/work/1", trip) == {"error": True}
        assert "not allowed" in trip.trouble or "HTTPS" in trip.trouble


def test_a_person_can_lend_the_session_of_their_browser(
    runner: Runner, site: ComicSite, web: FakeWeb
) -> None:
    others: list[Seen] = []

    def elsewhere(seen: Seen) -> Answer:
        others.append(seen)
        return Answer()

    web.pages["pictures.example"] = web.pages[f"not{HOST}"] = elsewhere
    site.guarded = True
    session = entered("User-Agent: Mine/2", "Cookie: passed=yes; theme=dark;", (HOST,))
    runner.visitor.join(session)
    answer = _ask(
        runner.visitor, f"https://{HOST}/work/1", Trip(), {"user-agent": "Own/1", "cookie": "theme=light"}
    )
    assert answer["status"] == 200
    sent = site.asked[-1].headers
    assert sent["User-Agent"] == "Mine/2" and sorted(sent["Cookie"].split("; ")) == [
        "passed=yes",
        "theme=light",
    ]
    # No other site learns the cookies, also not one with a similar name.
    for host in ("pictures.example", f"not{HOST}"):
        _ask(runner.visitor, f"https://{host}/x", Trip())
        assert "Cookie" not in others[-1].headers
    # What the site sends later is newer than what was typed.
    assert Session("", "a=1", (HOST,)).cookies_for(f"http://{HOST}/") == ""
    _ask(runner.visitor, f"https://{HOST}/login", Trip(), body=b"user=reader&word=pass")
    assert "member=yes" in _cookie_of(runner, site)


def _cookie_of(runner: Runner, site: ComicSite) -> str:
    _ask(runner.visitor, f"https://{HOST}/work/1", Trip())
    return str(site.asked[-1].headers["Cookie"])


@pytest.mark.parametrize(
    ("agent", "cookies", "hosts"),
    [("a\nb", "", (HOST,)), ("x" * 501, "", (HOST,)), ("Ä", "", (HOST,)), ("", "no cookie", (HOST,)),
     ("", "a=1\r\nHost: b", (HOST,)), ("", "a=" + "1" * 13_000, (HOST,)), ("", "a=1", ())],
)  # fmt: skip
def test_what_is_no_session_is_refused(agent: str, cookies: str, hosts: tuple[str, ...]) -> None:
    with pytest.raises(Problem):
        entered(agent, cookies, hosts)


@needs_tools
@pytest.mark.parametrize("bad_starts", [1, 2])
def test_a_program_that_never_started_properly_gets_a_second_try(
    runner: Runner, web: FakeWeb, monkeypatch: pytest.MonkeyPatch, bad_starts: int
) -> None:
    web.pages["open.example/"] = Answer(body=b"hello")
    real, starts = RunningProcess.ask, []

    def ask(self: RunningProcess, question: bytes, limit: int, timeout: float) -> bytes:
        if self not in starts:
            starts.append(self)
        if len(starts) <= bad_starts:
            raise NotHeard("The program ended.")
        return real(self, question, limit, timeout)

    monkeypatch.setattr(RunningProcess, "ask", ask)
    if bad_starts == 1:
        assert runner.probe("fetch", "https://open.example/").endswith("hello")
    else:
        with pytest.raises(engines.Refusal, match="stopped working"):
            runner.probe("fetch", "https://open.example/")
    assert len(starts) == 2
