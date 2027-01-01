# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The website, served from a folder like GitHub Pages does: the demo without a program, and the downloads."""

from __future__ import annotations

import functools
import re
import threading
from collections.abc import Callable, Iterator
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any

import build_site
import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.local_server import LocalServer
from tests.looks import CHECK_STRUCTURE
from tests.test_ui_dictation import BROWSER, MICROPHONE
from tests.test_ui_text_tools import open_tool
from veil.addons.cards import fsrs
from veil.addons.kana.path import CHECK, lessons, things, units
from veil.addons.kana.walked import REVIEW
from veil.app import ADDONS

expect = playwright.expect
VERSION = "9.8.7"
RELEASE = {
    "tag_name": f"v{VERSION}",
    "assets": [{"name": f"Veil-{VERSION}-{end}", "size": 48_300_000} for *_, end in build_site.SYSTEMS],
}
AWAY = [addon.name for addon in ADDONS if addon.id not in build_site.LIVE]
Open = Callable[..., Any]


class Pages(SimpleHTTPRequestHandler):
    """Answers like GitHub Pages: files, folders with an index.html, and 404.html for everything else."""

    def guess_type(self, path: Any) -> str:
        return {".js": "text/javascript", ".webmanifest": "application/manifest+json"}.get(Path(path).suffix) or super().guess_type(path)  # fmt: skip

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        body = (Path(self.directory) / "Veil" / "404.html").read_bytes()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    folder = tmp_path_factory.mktemp("site")
    build_site.build(folder / "Veil", build_site.read_release(RELEASE))
    server = LocalServer(("127.0.0.1", 0), functools.partial(Pages, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/Veil/"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def visit(chromium: Any, site: str) -> Iterator[Open]:
    """Open pages of the website. Any message, any missing file and any other address fails the test."""
    contexts: list[Any] = []
    problems: list[str] = []

    def start(place: str = "", *, missing: bool = False, **options: Any) -> Any:
        context = chromium.new_context(
            **{"viewport": {"width": 1280, "height": 800}, "reduced_motion": "reduce", **options}
        )
        contexts.append(context)
        context.set_default_timeout(8000)
        page = context.new_page()

        def said(item: Any) -> None:
            if item.type in {"error", "warning"} and not missing:
                problems.append(item.text)

        def answered(response: Any) -> None:
            address = response.url
            if not address.startswith((site, "blob:", "data:")):
                problems.append(f"other address: {address}")
            elif response.status >= 400 and not missing:
                problems.append(f"{response.status}: {address}")

        page.on("console", said)
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("response", answered)
        page.goto(site + place)
        return page

    yield start
    for context in contexts:
        context.close()
    assert not problems, "\n".join(problems)


def test_every_tool_is_shown_and_those_that_need_the_program_say_so(visit: Open, site: str) -> None:
    page = visit()
    expect(page.locator(".addon-card")).to_have_count(len(ADDONS))
    away = page.locator(".addon-card.away")
    expect(away).to_have_count(len(AWAY))
    for name in AWAY:
        card = away.filter(has=page.locator(".name", has_text=re.compile(f"^{name}$")))
        expect(card.locator(".badge")).to_have_text("Desktop app")
        assert card.evaluate("card => card.href") == f"{site}download/"
    first = page.locator(".group").first
    expect(first.locator(".addon-card:not(.away)")).to_have_count(len(build_site.LIVE))
    away.first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Your own toolbox, on your own computer")


def test_the_address_of_a_tool_that_needs_the_program_leads_to_the_downloads(visit: Open, site: str) -> None:
    page = visit("#/gallery")
    page.wait_for_url(f"{site}download/")
    page = visit("#/nonsense")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()


def test_text_works(visit: Open) -> None:
    page = visit("#/text")
    page.locator("main textarea").first.fill("a\u200bb")
    page.get_by_role("button", name="Clean the text").click()
    expect(page.locator("main")).to_contain_text("1")


def test_the_tools_of_text_work_and_recipes_stay(visit: Open) -> None:
    page = visit("#/text")
    page.get_by_role("button", name="All tools").click()
    page.get_by_role("button", name="Pin: Recipes").click()
    page.locator("[data-tool='recipes']").click()
    page.get_by_role("button", name="Create your own from: Make a clean list").click()
    page.get_by_role("textbox", name="Name").fill("My list")
    page.get_by_role("button", name="Save", exact=True).last.click()
    page.reload()
    page.locator(".tx-tabs [data-key='recipes']").click()
    page.get_by_role("textbox", name="Your text").fill("2. b\n1. a\n")
    page.get_by_role("button", name="My list").first.click()
    expect(page.get_by_role("textbox", name="Your text")).to_have_value("a\nb")


def test_math_calculates_and_remembers(visit: Open) -> None:
    page = visit("#/math/calculator")
    field = page.locator("main input").first
    field.fill("12*4")
    field.press("Enter")
    history = page.locator("main").get_by_text("12*4").or_(page.locator("main").get_by_text("12 × 4"))
    expect(history.first).to_be_visible()
    expect(page.locator("main")).to_contain_text("48")
    page.reload()
    expect(history.first).to_be_visible()


def test_kana_shows_its_characters_and_keeps_the_progress(visit: Open, site: str) -> None:
    page = visit("#/kana")
    expect(page.locator("main h1")).to_have_text("Kana")
    ask = """async ([path, data]) => { const { api } = await import('./kit/api.js'); return api(path, data); }"""
    right = {"answers": [{"id": "h-a", "skill": "read", "right": True}]}
    state = page.evaluate(ask, ["/api/addons/kana/answer", right])
    assert state["progress"]["h-a"]["score"] == 0.35 and state["weakest"] == ["h-a"]
    page.reload()
    # Before the page has started, nobody answers in place of the program.
    expect(page.locator("main h1")).to_have_text("Kana")
    again = page.evaluate(ask, ["/api/addons/kana/state", None])
    assert again == state


def test_the_path_through_japanese_goes_on_like_in_the_program(visit: Open, browser: Browser) -> None:
    """The rules exist twice, in Python and for the demo."""
    page = visit("#/kana")
    expect(page.locator("main .kn-unit").first).to_be_visible()
    ask = """async ([path, data]) => { const { api } = await import('./kit/api.js'); return api(path, data); }"""
    steps = list(lessons().values())
    check = next(lesson for lesson in steps if lesson.kind == CHECK)
    words = list(things())[:12]
    first = [{"id": item, "skill": "read", "right": True} for item in steps[0].items[:3]]
    for lesson, answers, kana in (
        (steps[0].id, [], first),
        (steps[0].id, [{"id": words[0], "right": True}, {"id": words[1], "right": False}], first),
        (check.id, [{"id": word, "right": index > 5} for index, word in enumerate(words)], []),  # Not enough.
        (check.id, [{"id": word, "right": True} for word in words], []),
        (REVIEW, [{"id": words[0], "right": False}], []),
    ):
        done: Any = ["/api/addons/kana/lesson", {"lesson": lesson, "answers": answers, "kana": kana}]
        here, there = page.evaluate(ask, done), browser.post(done[0], done[1]).json
        assert here["result"] == there["result"]
        assert here["walk"] == there["walk"]
    later: Any = ["/api/addons/kana/open", {"unit": units()[3].id}]
    assert page.evaluate(ask, later)["walk"] == browser.post(later[0], later[1]).json["walk"]


def test_learning_with_cards_works_without_a_program(visit: Open) -> None:
    page = visit("#/cards")
    main = page.locator("main")
    expect(main).to_contain_text("Capitals")
    main.get_by_role("button", name=re.compile("^Learn Capitals")).click()
    expect(main).to_contain_text("Portugal")
    page.keyboard.press("Space")
    expect(main).to_contain_text("Lisbon")
    page.keyboard.press("4")
    expect(main).to_contain_text("Norway")
    page.keyboard.press("u")
    expect(main).to_contain_text("Portugal")


def test_the_demo_plans_cards_like_the_program(visit: Open) -> None:
    """The formulas exist twice, in Python and for the demo."""
    page = visit("#/cards")
    ratings = [3, 3, 4, 2, 1, 3, 3]
    found = page.evaluate(
        """async ratings => {
          const { plan } = await import('./demo/schedule.js');
          let card = { state: 2, due: 0, step: 0, days: 0, memory: null, last: null, reps: 0, lapses: 0 };
          let now = Date.UTC(2026, 0, 5, 12) / 1000;
          return ratings.map(rating => { card = plan(card, rating, now); card.state = 2; now += 86400 * 6; return [card.memory.s, card.memory.d, card.days]; });
        }""",
        ratings,
    )
    memory = None
    for rating, (stability, difficulty, days) in zip(ratings, found, strict=True):
        memory = fsrs.first(rating) if memory is None else fsrs.after(memory, rating, 6)
        assert (stability, difficulty) == pytest.approx((memory.stability, memory.difficulty))
        assert days == (0 if rating == fsrs.AGAIN else fsrs.interval(memory.stability, 0.9))


def test_a_new_card_is_shown_found_and_counted(visit: Open) -> None:
    page = visit("#/cards/add/1")
    page.get_by_role("textbox", name="Front").fill("Peru")
    page.get_by_role("textbox", name="Back").fill("**Lima**")
    expect(page.get_by_role("region", name="Preview").locator("b")).to_have_text("Lima")
    page.get_by_role("button", name="Add", exact=True).or_(page.get_by_role("button", name="Add card")).first.click()  # fmt: skip
    expect(page.locator("[role=status]", has_text="1 card added.")).to_be_visible()
    page.goto(page.url.split("#")[0] + "#/cards/browse")
    page.get_by_label("Search all cards").fill("peru")
    expect(page.locator(".cd-item")).to_have_count(1)
    page.goto(page.url.split("#")[0] + "#/cards/stats")
    expect(page.locator("main")).to_contain_text("Cards")


def test_what_needs_the_program_is_explained(visit: Open) -> None:
    page = visit("#/settings/remote")
    expect(page.locator("main")).to_contain_text("This is part of the desktop app")
    page = visit("#/cards")
    page.get_by_role("button", name="Import", exact=True).click()
    package = {"name": "words.apkg", "mimeType": "application/zip", "buffer": b"PK"}
    page.locator("dialog input[type=file]").set_input_files(package)
    expect(page.locator("dialog")).to_contain_text("This works in the desktop app")


def test_the_bar_can_be_arranged_in_the_demo(visit: Open) -> None:
    page = visit("#/settings/bar")
    menu = page.get_by_role("navigation", name="Main")
    page.get_by_role("switch", name="Show Math in the bar").click()
    expect(menu.get_by_role("link", name="Math")).to_have_count(0)
    page.reload()
    expect(menu.get_by_role("link", name="Kana")).to_be_visible()
    expect(menu.get_by_role("link", name="Math")).to_have_count(0)
    page.get_by_role("button", name="Most used first").click()
    expect(page.get_by_role("button", name="Reset usage order")).to_be_visible()
    menu.get_by_role("link", name="Kana").click()
    expect(page.get_by_role("heading", name="Kana", exact=True)).to_be_visible()
    menu.get_by_role("link", name="Home").click()
    expect(page.locator(".rail-tools .nav-item").first).to_have_text("Kana")


def test_own_themes_can_be_made_and_stay(visit: Open) -> None:
    page = visit("#/settings/appearance")
    page.get_by_role("button", name="Make your own theme").click()
    page.get_by_role("textbox", name="Name").fill("Mine")
    page.get_by_role("button", name="Save", exact=True).or_(page.get_by_role("button", name="Save theme")).first.click()  # fmt: skip
    expect(page.get_by_role("button", name="Change Mine")).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Change Mine")).to_be_visible()


def test_the_demo_works_with_a_gamepad(visit: Open) -> None:
    page = visit()
    page.evaluate(FAKE_PAD)
    page.evaluate("dispatchEvent(new Event('gamepadconnected'))")
    pad = Pad(page)
    pad.press("DOWN")
    pad.go_to("Math")
    pad.press("A")
    expect(page.locator("main h1")).to_have_text("Math")


AGENTS = {
    "Windows": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "windows-x64-setup.exe"),
    "Mac": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "macos-arm64.dmg"),
    "Linux": ("Mozilla/5.0 (X11; Linux x86_64)", "linux-x64.deb"),
}


@pytest.mark.parametrize("name", AGENTS)
def test_the_download_fits_the_computer(visit: Open, name: str) -> None:
    agent, end = AGENTS[name]
    page = visit("download/", user_agent=agent)
    # Chromium also says which system it really runs on. Other browsers do not.
    page.context.add_init_script("Object.defineProperty(navigator, 'userAgentData', { value: undefined })")
    page.reload()
    button = page.locator("#best a")
    expect(button).to_have_text(f"Download for {name}")
    file = f"{build_site.REPOSITORY}/releases/download/v{VERSION}/Veil-{VERSION}-{end}"
    assert button.get_attribute("href") == file


@pytest.mark.parametrize(
    ("language", "download", "phone"),
    [("es", "Descargar para Windows", "Veil funciona"), ("pt-BR", "Baixar para Windows", "O Veil funciona")],
)
def test_the_download_page_speaks_the_language_of_the_demo(visit: Open, site: str, language: str, download: str, phone: str) -> None:  # fmt: skip
    page = visit("#/settings", locale=language)
    expect(page.locator(f'a[href="download/{language}/"]').first).to_be_visible()
    agent = AGENTS["Windows"][0]
    page = visit(f"download/{language}/", user_agent=agent)
    page.context.add_init_script("Object.defineProperty(navigator, 'userAgentData', { value: undefined })")
    page.reload()
    expect(page.locator("#best a")).to_have_text(download)
    page.get_by_label(page.locator("label .label").inner_text()).fill("https://example.com")
    page.locator(".mine button[type=submit]").click()
    expect(page.locator("#said")).to_contain_text("Veil")
    page.get_by_role("link", name="English").click()
    page.wait_for_url(f"{site}download/")
    page = visit(f"download/{language}/", user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9)")
    expect(page.locator("#other")).to_contain_text(phone)


def test_a_phone_is_not_offered_a_program_that_it_cannot_open(visit: Open) -> None:
    page = visit("download/", user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9)")
    expect(page.locator("#other")).to_contain_text("Veil runs on a computer")
    expect(page.locator("#best")).to_be_hidden()


def test_the_downloads_are_there_without_scripts(visit: Open) -> None:
    page = visit("download/", java_script_enabled=False)
    expect(page.locator(".downloads a")).to_have_count(len(build_site.SYSTEMS))


def test_an_unknown_address_has_a_way_back(visit: Open) -> None:
    page = visit("nothing/here", missing=True)
    page.get_by_role("link", name="Go to the demo").click()
    expect(page.locator(".addon-card").first).to_be_visible()


@pytest.mark.parametrize("place", ["", "#/cards", "#/math", "#/kana", "#/settings/security", "#/settings/remote", "#/settings/navigation", "#/settings/gamepad", "#/settings/studio", "#/settings/studio/look", "#/settings/statistics", "download/", "download/es/", "download/pt-BR/"])  # fmt: skip
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [320, 390, 1024, 1366, 1920])
def test_every_page_fits_and_can_be_read(visit: Open, place: str, theme: str, width: int) -> None:
    page = visit(place, viewport={"width": width, "height": 800}, color_scheme=theme)
    expect(page.locator("main h1")).to_be_visible()
    expect(page.locator("main h1")).not_to_have_text("This page could not be opened")
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []
    if not place.startswith("download"):
        assert page.evaluate(CHECK_STRUCTURE) == []


def test_feeds_can_be_read_marked_and_found(visit: Open) -> None:
    page = visit("#/feeds")
    expect(page.get_by_text("What to do in the garden this week")).to_be_visible()
    page.get_by_text("What to do in the garden this week").click()
    expect(page.get_by_role("heading", name="Three jobs for an hour")).to_be_visible()
    page.get_by_role("button", name="Give it a star").click()
    expect(page.get_by_role("button", name="Take the star away")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.goto(page.url.split("#")[0] + "#/feeds/starred")
    page.reload()
    expect(page.locator(".fd-item")).to_have_count(1)
    page.goto(page.url.split("#")[0] + "#/feeds/all")
    page.get_by_role("button", name="Mark all as read").click()
    expect(page.get_by_text("6 articles are marked as read.")).to_be_visible()
    page.get_by_role("button", name="Undo").click()
    page.goto(page.url.split("#")[0] + "#/feeds/unread")
    expect(page.locator(".fd-item")).to_have_count(6)
    page.get_by_role("button", name="Look for new articles").click()
    expect(page.get_by_text("The demo only has these feeds.")).to_be_visible()


def test_a_text_becomes_short_and_long_again(visit: Open) -> None:
    page = visit("#/text")
    field = page.get_by_role("textbox", name="Your text")
    text = "The quick brown fox jumps over the lazy dog, and then it sleeps until the morning."
    field.fill(text)
    open_tool(page, "compress")
    pair = page.locator(".tx-pairs")
    pair.get_by_role("button", name="Compress", exact=True).click()
    expect(page.get_by_text("Opening it again was tested, and nothing is lost.")).to_be_visible()
    assert len(field.input_value()) < len(text) / 2
    pair.get_by_role("button", name="Decompress", exact=True).click()
    expect(field).to_have_value(text)


def test_a_pattern_is_built_and_kept(visit: Open) -> None:
    page = visit("#/text")
    open_tool(page, "pattern")
    page.get_by_role("button", name="Add a block").click()
    page.get_by_role("dialog").get_by_role("button", name="Any digit").click()
    pattern = page.get_by_role("textbox", name="Pattern", exact=True)
    expect(pattern).to_have_value(r"\d")
    page.get_by_role("button", name="Save this pattern").click()
    page.get_by_role("dialog").get_by_role("textbox", name="Name").fill("One number")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.reload()
    open_tool(page, "pattern")
    page.get_by_role("button", name="My patterns").click()
    expect(page.get_by_role("dialog").get_by_text("One number")).to_be_visible()


def test_the_browser_can_listen_in_the_demo(visit: Open) -> None:
    page = visit("#/notes")
    page.context.add_init_script(MICROPHONE)
    page.context.add_init_script(BROWSER)
    page.reload()
    page.get_by_role("main").get_by_role("button", name="Speak instead of typing").first.click()
    dialog = page.get_by_role("dialog", name="Speak")
    dialog.get_by_role("button", name="My computer with Veil").click()
    expect(dialog.get_by_text("This demo cannot write down speech.")).to_be_visible()
    dialog.get_by_role("button", name="Who listens?").click()
    dialog.get_by_role("button", name="This browser").click()
    expect(dialog.locator(".listen-words")).to_have_text("blue")
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_role("searchbox")).to_have_value("blue sky")


def test_the_voice_is_chosen_in_the_demo(visit: Open) -> None:
    page = visit("#/settings/general")
    expect(page.get_by_text("The best one for the language")).to_be_visible()
    page.get_by_role("button", name="Choose a voice").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.get_by_text("This demo only has the voices of your browser.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_notes_stay_in_the_browser(visit: Open) -> None:
    page = visit("#/notes")
    page.get_by_role("textbox", name="A text, a link or some code").fill("https://example.org/")
    page.get_by_role("button", name="Share", exact=True).click()
    expect(page.get_by_role("link", name="https://example.org/")).to_be_visible()
    page.get_by_text("Delete automatically").click()
    page.get_by_role("button", name="1 hour").click()
    expect(page.get_by_text("deleted in 1 hour")).to_be_visible()
    page.get_by_role("link", name="Welcome").click()
    page.get_by_role("checkbox", name="Install Veil").click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.reload()
    expect(page.get_by_role("checkbox", name="Install Veil")).to_be_checked()
    page.get_by_role("button", name="All notes").click()
    page.get_by_role("button", name="New note").click()
    page.get_by_label("Title").fill("Second")
    page.get_by_role("button", name="Done").click()
    page.get_by_role("button", name="All notes").click()
    page.get_by_role("searchbox").fill("second")
    expect(page.locator(".notes-link")).to_have_count(1)


def test_the_demo_says_that_it_keeps_no_sound(visit: Open) -> None:
    page = visit("#/notes")
    page.get_by_role("button", name="Sound", exact=True).click()
    expect(page.get_by_role("dialog").get_by_text("This demo cannot keep sound.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_scan_works_in_the_demo(visit: Open) -> None:
    from tests.test_ui_scan import snap

    page = visit("#/scan")
    page.get_by_label("Photos").set_input_files(
        [{"name": "a.jpg", "mimeType": "image/jpeg", "buffer": snap()}]
    )
    page.get_by_text("Touch to change").click(timeout=30_000)
    expect(page.locator(".scan-result canvas")).to_be_visible(timeout=20_000)
    page.get_by_role("button", name="Black and white").click()
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Recognise text").click(timeout=20_000)
    expect(page.get_by_role("dialog")).to_contain_text(
        "This demo cannot read text. Veil on your computer can."
    )
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Make a PDF").click(timeout=20_000)
    with page.expect_download() as waiting:
        page.get_by_role("dialog").get_by_role("button", name="Save on this device").click()
    assert Path(waiting.value.path()).read_bytes().startswith(b"%PDF-")


def test_the_homepage_of_the_demo_is_arranged_too(visit: Open) -> None:
    page = visit("#/settings/navigation")
    page.get_by_role("switch", name="Cards that are due").click()
    page.get_by_role("group", name="Greeting").get_by_role("button", name="Time of day").click()
    page.get_by_role("group", name="Tools").get_by_role("button", name="Small cards").click()
    page.get_by_role("group", name="Background").get_by_role("button", name="Dots").click()
    page.get_by_role("link", name="Home").first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text(
        re.compile("^Good (morning|afternoon|evening|night)$")
    )
    expect(page.locator(".glance")).to_contain_text("Cards that are due")
    page.get_by_role("button", name="Arrange", exact=True).click()
    page.get_by_role("button", name="Pin: Math").click()
    expect(page.locator(".addon-card .name").first).to_have_text("Math")
    page.reload()
    expect(page.locator(".addon-card .name").first).to_have_text("Math")
    expect(page.locator(".home")).to_have_attribute("data-layout", "compact")
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_drawing_of_an_addon_is_in_the_demo(visit: Open) -> None:
    page = visit("download/")
    expect(page.locator(".flow")).to_have_count(8)
    page.get_by_role("link", name="See how addons plug into Veil").click()
    page.get_by_role("button", name=re.compile("^Your program")).click()
    expect(page.get_by_role("status", name="About this part")).to_contain_text(
        "It runs in Deno without a single permission"
    )
    page.get_by_role("link", name="Look", exact=True).click()
    expect(page.locator("body")).to_contain_text("--surface-raised")
    page.get_by_role("link", name="Plan yours").click()
    expect(page.locator("main")).to_contain_text("This is part of the desktop app")


def test_the_demo_can_be_searched(visit: Open) -> None:
    page = visit("")
    for words, group, name in (("lisbon", "Cards", "Portugal"), ("ka", "Kana", "か"), ("install", "Notes", "Welcome"),
                               ("percent", "Tools", "Percentages"), ("high contrast", "Settings", "Accessibility")):  # fmt: skip
        page.evaluate("() => { location.hash = '#/'; }")
        expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
        page.keyboard.press("Control+k")
        page.keyboard.type(words)
        found = page.get_by_role("region", name=group).get_by_role("link", name=name)
        expect(found.first).to_be_visible()
        if group != "Settings":
            place = found.first.get_attribute("href")
            found.first.click()
            page.wait_for_url(f"**/{place}")
            expect(
                page.locator("main:not([data-home])")
            ).to_be_visible()  # Changing the page closes all windows.
            if group == "Kana":  # Opens the window of this character.
                expect(page.get_by_role("dialog")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.get_by_role("dialog")).to_have_count(0)
        else:
            assert page.evaluate(CHECK_DESIGN) == []
            page.keyboard.press("Escape")


def test_the_statistics_work_in_the_demo(visit: Open) -> None:
    page = visit("#/math")
    expect(page.get_by_role("heading", name="Math", exact=True)).to_be_visible()
    page.evaluate("location.hash = '#/settings/statistics'")
    expect(page.get_by_role("link", name=re.compile("^Books [0-9]+ times$"))).to_be_visible()
    expect(page.get_by_text("The first weeks of this demo are examples.")).to_be_visible()
    expect(page.get_by_role("group", name="Taken doses of each month")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.locator("[data-card=each-tool]").get_by_role("link", name="Cards").click()
    expect(page.get_by_role("region", name="Opened")).to_be_visible()
    for name in ("7 days", "A year", "All time"):
        page.get_by_role("button", name=name).click()
        expect(page.get_by_role("button", name=name)).to_have_attribute("aria-pressed", "true")
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("link", name="All statistics").click()
    page.get_by_role("button", name="Reset my usage statistics").click()
    page.get_by_role("dialog").get_by_role("button", name="Reset").click()
    expect(page.get_by_text("There is nothing to show yet.")).to_be_visible()


def test_the_own_veil_is_only_remembered_here_and_never_leads_away(visit: Open, site: str) -> None:
    page = visit("download/")
    # Only the address counts here, so nothing is really opened.
    page.route(lambda address: not address.startswith(site), lambda route: route.abort())
    field, go = page.get_by_label("Address of your Veil"), page.get_by_role("button", name="Open my Veil")
    for wrong in ("example.com", "https://192.168.1.5.example.com", "javascript:alert(1)", "8.8.8.8", "http://me:pass@localhost", "http://localhost@example.com", "ftp://localhost", "http://"):  # fmt: skip
        field.fill(wrong)
        go.click()
        expect(page.get_by_text("This is not an address in your home network.")).to_be_visible()
        assert page.url.startswith(f"{site}download/"), wrong
        assert page.evaluate("localStorage.getItem('veil.own-address')") is None
    for right, address in (
        ("192.168.1.5:8765/#/gallery", "http://192.168.1.5:8765/"),
        ("https://my-computer.local:8765", "https://my-computer.local:8765/"),
        ("[fd00::1]:8765", "http://[fd00::1]:8765/"),
    ):
        field.fill(right)
        with page.expect_request(address):
            go.click()
        page.wait_for_url("chrome-error://**")  # The page of the browser would come in between otherwise.
        page.goto(f"{site}download/")
        expect(field).to_have_value(address)
    page.get_by_role("button", name="Forget it").click()
    assert page.evaluate("localStorage.getItem('veil.own-address')") is None


def test_a_ready_deck_can_be_added_in_the_demo(visit: Open) -> None:
    page = visit("#/cards")
    page.get_by_role("button", name="Find decks").first.click()
    dialog = page.get_by_role("dialog", name="Find decks")
    dialog.get_by_role("button", name="Add").first.click()
    expect(page.get_by_text("is in your decks, with")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".cd-open")).to_have_count(4)
