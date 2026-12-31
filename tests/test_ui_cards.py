# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cards in a real browser: writing, learning, attacks, packages, numbers and every kind of input."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import (  # type: ignore[attr-defined]
    CHECK_DESIGN,
    FAKE_PAD,
    OpenPage,
    Pad,
    SlowAnswer,
    playwright,
)
from tests.cards import png, wav, write_package
from tests.helpers import Browser, wait_for

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
BASIC, REVERSED, GAPS, TYPED = 1, 2, 3, 4
# Counts what would be heard instead of playing it.
SILENT = """(() => {
  window.played = [];
  HTMLMediaElement.prototype.play = function () { window.played.push(this.src); return Promise.resolve(); };
})()"""


class Cards:
    """Does things behind the page, like another device of the owner."""

    def __init__(self, browser: Browser) -> None:
        self.browser = browser

    def send(self, path: str, /, **data: Any) -> dict[str, Any]:
        reply = self.browser.post(f"/api/addons/cards/{path}", data)
        assert reply.status == 200, reply.body
        return reply.json

    def get(self, path: str) -> dict[str, Any]:
        reply = self.browser.get(f"/api/addons/cards/{path}")
        assert reply.status == 200, reply.body
        return reply.json

    def deck(self, name: str = "Words") -> int:
        return int(self.send("deck", name=name)["id"])

    def add(self, deck: int, *fields: str, kind: int = BASIC, tags: tuple[str, ...] = ()) -> None:
        self.send("add", kind=kind, deck=deck, fields=list(fields), tags=list(tags))


@pytest.fixture
def cards(browser: Browser) -> Cards:
    return Cards(browser)


def press(page: Any, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def rate(page: Any, name: str) -> Any:
    return page.get_by_role("group", name="How well did you know it?").get_by_role("button", name=name)


def face(page: Any) -> Any:
    return page.locator(".cd-face .cd-content")


# --- Writing and learning ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_cards_are_written_learned_and_taken_back(
    open_page: OpenPage, theme: str, size: dict[str, Any]
) -> None:
    page = open_page("#/cards", color_scheme=theme, **size)

    def check(place: str) -> None:
        assert page.evaluate(CHECK_DESIGN) == [], place

    expect(page.get_by_role("heading", name="Learn with cards")).to_be_visible()
    check("empty")
    press(page, "Create a deck")
    page.get_by_role("textbox", name="Name").fill("Language::Portuguese")
    press(page, "Create")
    expect(page.get_by_role("button", name="Learn Language, Portuguese.")).to_be_visible()
    check("decks")
    page.get_by_role("button", name="More for Portuguese").click()
    check("menu")
    press(page, "Add a card")
    expect(page.get_by_role("heading", name="New card")).to_be_visible()
    expect(page.get_by_role("button", name="Language › Portuguese")).to_be_visible()
    page.get_by_role("textbox", name="Front").fill("What is *water*?")
    page.get_by_role("textbox", name="Back").fill("água")
    preview = page.get_by_role("region", name="Preview")
    expect(preview.get_by_text("água")).to_be_visible()
    expect(preview.locator("em, i")).to_have_text(["water", "water"])
    check("writing")
    press(page, "Add")
    expect(page.get_by_text("1 card added.")).to_be_visible()

    page.get_by_role("button", name="Type the answer").click()
    page.get_by_role("textbox", name="Front").fill("bread")
    page.get_by_role("textbox", name="Back").fill("pão")
    press(page, "Add")
    expect(page.get_by_role("textbox", name="Front")).to_have_value("")
    page.get_by_role("button", name="Fill in the gaps").click()
    text = page.get_by_role("textbox", name="Text with gaps")
    text.fill("Lisbon lies at the Tagus")
    text.evaluate("field => field.setSelectionRange(0, 6)")
    press(page, "Gap")
    text.evaluate("field => field.setSelectionRange(field.value.length - 5, field.value.length)")
    press(page, "Gap")
    assert text.input_value() == "{{c1::Lisbon}} lies at the {{c2::Tagus}}"
    expect(preview.get_by_text("Card 2")).to_be_visible()
    check("gaps")
    press(page, "Add")
    expect(page.get_by_text("2 cards added.")).to_be_visible()
    press(page, "Done")

    page.get_by_role("button", name=re.compile("^Learn Language, Portuguese. 4 new")).click()
    expect(face(page)).to_have_text("What is water?")
    check("question")
    press(page, "Show answer")
    expect(face(page)).to_contain_text("água")
    expect(rate(page, "Good")).to_be_focused()
    waits = rate(page, "").locator(".small").all_inner_texts()
    assert waits == ["1 min", "6 min", "10 min", waits[3]] and "days" in waits[3]
    check("answer")
    rate(page, "Easy").click()
    field = page.get_by_role("textbox", name="Your answer")
    expect(field).to_be_focused()
    field.fill("pao")
    page.keyboard.press("Enter")
    expect(page.locator(".cd-wrong")).to_have_text("a")
    expect(page.locator(".cd-missing")).to_have_text("ã")
    check("compared")
    press(page, "Undo last answer")
    expect(face(page)).to_have_text("What is water?")
    press(page, "Show answer")
    rate(page, "Easy").click()
    field.fill("pão")
    press(page, "Show answer")
    expect(page.locator(".cd-compare")).to_contain_text("Right: pão")
    check("right")
    rate(page, "Easy").click()
    expect(page.locator(".cd-gap")).to_be_visible()
    press(page, "Show answer")
    expect(page.locator(".cd-solved")).to_have_text("Lisbon")
    rate(page, "Easy").click()
    # The other card of the same text waits until tomorrow.
    expect(page.get_by_role("heading", name="Done for now")).to_be_visible()
    check("done")
    press(page, "Undo last answer")
    expect(page.locator(".cd-gap")).to_be_visible()


def test_learning_with_the_keyboard(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    for number in range(6):
        cards.add(deck, f"question {number}", f"answer {number}")
    page = open_page(f"#/cards/study/{deck}")
    expect(face(page)).to_have_text("question 0")
    page.keyboard.press("Space")
    expect(face(page)).to_contain_text("answer 0")
    page.keyboard.press("4")
    expect(face(page)).to_have_text("question 1")
    page.keyboard.press("Enter")
    expect(rate(page, "Good")).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(face(page)).to_have_text("question 2")
    page.keyboard.press("u")
    expect(face(page)).to_have_text("question 1")
    page.keyboard.press("Control+z")
    expect(face(page)).to_have_text("question 0")
    # A key that is held down does not answer everything.
    page.keyboard.down("Enter")
    for _ in range(12):
        page.keyboard.down("Enter")
        page.wait_for_timeout(20)
    page.keyboard.up("Enter")
    expect(face(page)).to_contain_text("answer 0")


def test_what_can_be_done_with_a_card_while_learning(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    for word in ("one", "two", "three"):
        cards.add(deck, word, word.upper())
    page = open_page(f"#/cards/study/{deck}")
    menu = page.get_by_role("button", name="More for this card")
    expect(face(page)).to_have_text("one")
    menu.click()
    page.get_by_role("button", name="Flag").click()
    page.get_by_role("dialog").get_by_role("button", name="Green flag").click()
    expect(page.locator(".cd-study").get_by_role("img", name="Green flag")).to_be_visible()
    menu.click()
    page.get_by_role("button", name="Not today").click()
    expect(face(page)).to_have_text("two")
    menu.click()
    page.get_by_role("button", name="Pause").click()
    expect(face(page)).to_have_text("three")
    menu.click()
    page.get_by_role("button", name="Edit").click()
    expect(page.get_by_role("textbox", name="Front")).to_have_value("three")
    page.get_by_role("textbox", name="Front").fill("drei")
    press(page, "Save")
    expect(face(page)).to_have_text("drei")
    menu.click()
    press(page, "Delete")
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_role("heading", name="Nothing to learn here")).to_be_visible()
    states = {item["title"]: item["state"] for item in cards.get("find")["items"]}
    assert states == {"one": "buried", "two": "suspended"}


def test_pictures_and_sound_of_a_card(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    page = open_page(f"#/cards/add/{deck}")
    page.context.add_init_script(SILENT)
    page.reload()
    page.get_by_role("textbox", name="Front").fill("Look")
    press(page, "Picture or sound")
    page.get_by_role("dialog").locator("input[type=file]").set_input_files(
        [
            {"name": "a cat.png", "mimeType": "image/png", "buffer": png()},
            {"name": "../../mi au.wav", "mimeType": "audio/wav", "buffer": wav()},
        ]
    )
    expect(page.get_by_text("2 files, ", exact=False)).to_be_visible()
    page.get_by_role("dialog").get_by_role("button", name="Add", exact=True).click()
    preview = page.get_by_role("region", name="Preview")
    expect(preview.get_by_role("button", name="Play sound").first).to_be_visible()
    wait_for(
        lambda: page.evaluate(
            "() => [...document.querySelectorAll('.cd-card img')].some(i => i.naturalWidth === 2)"
        )
    )
    press(page, "Add")
    expect(page.get_by_text("1 card added.")).to_be_visible()
    assert page.evaluate("played") == []
    page.evaluate(f"() => {{ location.hash = '#/cards/study/{deck}'; }}")
    expect(face(page).locator("img")).to_be_visible()
    wait_for(lambda: page.evaluate("played.length") == 1)
    page.keyboard.press("r")
    wait_for(lambda: page.evaluate("played.length") == 2)
    page.keyboard.press("Space")
    expect(rate(page, "Good")).to_be_visible()
    # The sound of the question is on the back again, but was heard already.
    assert page.evaluate("played.length") == 2
    assert re.search(r"/api/addons/cards/media/[0-9a-f]{32}$", page.evaluate("played[0]"))


# --- Attacks ---

EVIL = """<script>hacked = 1</script><svg onload="hacked = 2"><script>hacked = 3</script></svg><img src=x onerror="hacked = 4">
<a href="javascript:hacked = 5">click me</a> [and me](javascript:hacked=6) <iframe src="https://evil.example"></iframe><object data="https://evil.example"></object>
<embed src="https://evil.example"><style>body { background: url(https://evil.example/style) }</style><link rel=stylesheet href="https://evil.example/css">
<div style="background:url(https://evil.example/leak)" onclick="hacked = 7">styled</div><img src="https://evil.example/pixel.png"><form action="https://evil.example"><input name=password></form>
<math><mtext><style><img src=x onerror="hacked = 8"></style></mtext></math> {{constructor.constructor('hacked = 9')()}} ${hacked = 10} <base href="https://evil.example/"><meta http-equiv=refresh content="0;url=https://evil.example">"""


@pytest.mark.parametrize("way", ["written", "imported"])
def test_a_hostile_card_does_nothing(open_page: OpenPage, cards: Cards, tmp_path: Path, way: str) -> None:
    page = open_page("#/cards")
    strange: list[str] = []
    page.on(
        "request", lambda request: strange.append(request.url) if "127.0.0.1" not in request.url else None
    )
    if way == "written":
        deck = cards.deck()
        cards.add(deck, "Q " + EVIL, "A " + EVIL, tags=("<img/src=x>",))
        cards.add(
            deck,
            "{{c1::x " + EVIL.replace("{{", "").replace("}}", "") + "::<img src=x onerror=hacked=11>}}",
            "",
            kind=GAPS,
        )
    else:
        path = write_package(
            tmp_path / "evil.apkg",
            [{"fields": ["Q " + EVIL, "A " + EVIL], "tags": " <b>tag "}, {"model": 12, "fields": ["w", EVIL, EVIL]}],
            {"<img src=x onerror=hacked=12>.png": png(), "a.svg": b"<svg xmlns='http://www.w3.org/2000/svg' onload='hacked=13'/>"},
            decks={"5": {"id": 5, "name": "<img src=x onerror=hacked=14>"}},
        )  # fmt: skip
        press(page, "Import cards")
        page.get_by_role("dialog").locator("input[type=file]").set_input_files(path)
        page.get_by_role("dialog").get_by_role("button", name="Import", exact=True).click()
        expect(page.get_by_role("heading", name="2 cards added")).to_be_visible()
        press(page, "Done")
        deck = cards.get("overview")["decks"][0]["id"]
    bad = "() => [window.hacked, document.querySelectorAll('.addon-cards :is(script, iframe, object, embed, style, link, form[action], base, meta, math, a[href^=javascript], [onclick], [onerror], [onload], [style*=url])').length]"
    page.evaluate(f"() => {{ location.hash = '#/cards/study/{deck}'; }}")
    for _ in range(2):
        expect(page.get_by_role("button", name="Show answer")).to_be_visible()  # The next card is there.
        expect(page.locator(".cd-face")).to_contain_text(re.compile("styled|hacked=11"))
        assert page.evaluate(bad) == [None, 0]
        press(page, "Show answer")
        expect(rate(page, "Good")).to_be_visible()
        assert page.evaluate(bad) == [None, 0]
        for link in page.locator(".cd-face a").all():
            assert str(link.get_attribute("href")).startswith("https://")
        rate(page, "Easy").click()
    page.evaluate("() => { location.hash = '#/cards/browse'; }")
    page.locator(".cd-item").first.click()
    expect(page.get_by_role("dialog").locator(".cd-content").first).to_be_visible()
    assert page.evaluate(bad) == [None, 0]
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    expect(page.get_by_role("region", name="Preview").locator(".cd-content").first).to_be_visible()
    assert page.evaluate(bad) == [None, 0]
    assert strange == []


def test_the_page_only_builds_known_elements(open_page: OpenPage) -> None:
    """Even if the server sent something else one day."""
    page = open_page("#/cards")
    expect(page.get_by_role("heading", name="Learn with cards")).to_be_visible()
    result = page.evaluate("""async () => {
      const { createContent } = await import('/addons/cards/content.js');
      const { h, icon, button } = await import('/kit/dom.js');
      const { draw } = createContent({ h, icon, button, url: path => `/x/${path}` }, { play() {}, stop() {} });
      const { element } = draw([['script', { look: 'evil' }, ['window.hacked = 1']], ['iframe', { src: 'https://evil.example' }, []],
        ['b', { onclick: 'window.hacked = 2', style: 'color:red', tone: 'x y', look: 'gap' }, ['<img src=x onerror="hacked = 3">']]]);
      document.querySelector('main').append(element);
      return element.innerHTML;
    }""")
    assert result == (
        "<span>window.hacked = 1</span><span></span>"
        '<b class="cd-gap">&lt;img src=x onerror="hacked = 3"&gt;</b>'
    )
    assert page.evaluate("window.hacked") is None


# --- Packages ---


def test_a_package_comes_in_and_goes_out(open_page: OpenPage, cards: Cards, tmp_path: Path) -> None:
    page = open_page("#/cards")
    path = write_package(
        tmp_path / "words.apkg",
        [{"fields": ["water <img src=w.png>", "água"], "tags": " a "}, {"fields": ["bread", "pão"]}],
        {"w.png": png()},
    )
    press(page, "Import cards")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Import", exact=True)).to_be_disabled()
    dialog.locator("input[type=file]").set_input_files(path)
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_role("heading", name="2 cards added")).to_be_visible()
    expect(page.get_by_text("With 1 picture or sound.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Done")
    expect(page.get_by_role("button", name=re.compile("^Learn Language, Words. 2 new"))).to_be_visible()

    page.get_by_role("button", name="More for Words").click()
    page.get_by_role("dialog").get_by_role("button", name="Export").click()
    assert page.evaluate(CHECK_DESIGN) == []
    with page.expect_download() as download:
        page.get_by_role("dialog").get_by_role("button", name="Export", exact=True).click()
    assert download.value.suggested_filename.endswith(".apkg")
    expect(page.get_by_role("heading", name="2 cards exported")).to_be_visible()
    press(page, "Done")
    page.get_by_role("button", name="More for Words").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("Deleted, with 2 cards.")).to_be_visible()

    copy = tmp_path / "copy.apkg"
    download.value.save_as(copy)
    page.goto(re.sub("#.*", "#/drop", page.url))
    page.locator("input[type=file]").set_input_files(copy)
    page.get_by_role("button", name="Use copy.apkg").click()
    learn = page.get_by_role("dialog").get_by_role("button", name="Learn")
    if learn.count():
        learn.click()
    expect(page.get_by_role("heading", name="Import cards")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_text("copy.apkg")).to_be_visible()
    page.get_by_role("dialog").get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_role("heading", name="2 cards added")).to_be_visible()


def test_a_damaged_package_is_explained(open_page: OpenPage, tmp_path: Path) -> None:
    page = open_page("#/cards")
    path = tmp_path / "broken.apkg"
    path.write_bytes(write_package(tmp_path / "whole.apkg", [{"fields": ["a", "b"]}]).read_bytes()[:300])
    press(page, "Import cards")
    dialog = page.get_by_role("dialog")
    dialog.locator("input[type=file]").set_input_files(path)
    dialog.get_by_role("button", name="Import", exact=True).click()
    expect(dialog.locator("p", has_text=re.compile("damaged|not a package"))).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.locator(".button.primary", has_text="Done").click()
    expect(page.get_by_role("dialog")).to_have_count(0)


# --- Many cards ---


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_finding_and_changing_many(open_page: OpenPage, cards: Cards, size: dict[str, Any]) -> None:
    words, other = cards.deck("Words"), cards.deck("Other")
    for number in range(70):
        cards.add(words, f"word {number:02}", "x", tags=("verb",) if number < 5 else ())
    cards.add(other, "something else", "y")
    page = open_page("#/cards/browse", **size)
    rows = page.locator(".cd-item")
    expect(page.get_by_text("71 cards", exact=True)).to_be_visible()
    expect(rows).to_have_count(60)
    press(page, "Show more")
    expect(rows).to_have_count(71)
    expect(page.get_by_role("button", name="Show more")).to_be_hidden()
    search = page.get_by_role("searchbox", name="Search all cards")
    search.fill("word 1")
    expect(rows).to_have_count(16)
    search.fill("")
    page.get_by_role("button", name="All tags").click()
    page.get_by_role("dialog").get_by_role("button", name="verb").click()
    expect(rows).to_have_count(5)
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Select")
    rows.first.click()
    expect(page.get_by_text("1 of 5 cards chosen")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "Move")
    page.get_by_role("dialog").get_by_role("button", name="Other").click()
    expect(page.get_by_text("1 card changed.")).to_be_visible()

    page.get_by_role("button", name="verb", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="All tags").click()
    expect(page.get_by_text("71 cards", exact=True)).to_be_visible()
    press(page, "Select")
    press(page, "All")
    expect(page.get_by_text("71 of 71 cards chosen")).to_be_visible()
    actions = page.get_by_role("group", name="Change the chosen cards")
    actions.get_by_role("button", name="Pause").click()
    expect(page.get_by_text("71 cards changed.")).to_be_visible()  # Also those that were not on the page.
    assert cards.get("find?state=suspended")["total"] == 71
    press(page, "Select")
    press(page, "All")
    rows.first.click()  # Without this one.
    expect(page.get_by_text("59 of 71 cards chosen")).to_be_visible()
    actions.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("12 cards", exact=True)).to_be_visible()
    page.get_by_role("button", name="All cards").click()
    page.get_by_role("dialog").get_by_role("button", name="In review", exact=True).click()
    expect(rows).to_have_count(0)


def test_a_text_that_loses_a_gap_asks_first(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    cards.add(deck, "{{c1::one}} and {{c2::two}}", "", kind=GAPS)
    page = open_page("#/cards/browse", expect="409")
    page.locator(".cd-item").first.click()
    page.get_by_role("dialog").get_by_role("button", name="Edit").click()
    page.get_by_role("textbox", name="Text with gaps").fill("{{c1::one}} and two")
    press(page, "Save")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="Delete cards?")).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    assert cards.get("find")["total"] == 2
    press(page, "Save")
    press(page, "Save and delete")
    expect(page.locator(".cd-item")).to_have_count(1)


def test_cancel_forgets_what_was_typed(open_page: OpenPage, cards: Cards) -> None:
    cards.add(cards.deck(), "before", "x")
    page = open_page("#/cards/browse")
    for button in ("Cancel", "Save"):
        page.locator(".cd-item").first.click()
        page.get_by_role("dialog").get_by_role("button", name="Edit").click()
        front = page.get_by_role("textbox", name="Front")
        expect(front).to_have_value("before")
        front.fill("after")
        press(page, button)
        expect(page.locator(".cd-item")).to_contain_text("before" if button == "Cancel" else "after")


def test_a_deck_with_own_options(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    page = open_page("#/cards", expect="400")
    page.get_by_role("button", name="More for Words").click()
    press(page, "Learning options")
    page.get_by_text("Custom options for this deck").click()
    assert page.evaluate(CHECK_DESIGN) == []
    press(page, "10 cards")
    page.get_by_role("textbox", name="Steps for new cards").fill("soon")
    press(page, "Save")
    expect(page.get_by_text("Write the steps like this", exact=False)).to_be_visible()
    page.get_by_role("textbox", name="Steps for new cards").fill("5m 1d")
    press(page, "Save")
    expect(page.get_by_role("dialog")).to_have_count(0)
    state = cards.get(f"options/{deck}")
    assert (state["own"], state["options"]["new"], state["options"]["steps"]) == (True, 10, "5m 1d")


# --- Numbers ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_numbers_can_be_seen_and_read(
    open_page: OpenPage, cards: Cards, theme: str, size: dict[str, Any]
) -> None:
    deck = cards.deck()
    for number in range(3):
        cards.add(deck, f"word {number}", "x")
    for _ in range(2):
        card = cards.get(f"next/{deck}")["card"]
        cards.send("answer", id=card["id"], revision=card["revision"], rating=4, took=5000)
    page = open_page("#/cards/stats", color_scheme=theme, **size)
    expect(page.get_by_text("2 answers", exact=True)).to_be_visible()
    expect(page.get_by_text("in 10 seconds")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    year = page.get_by_role("group", name=re.compile("^Answers on each day of the last year"))
    expect(page.get_by_text(re.compile(r"day, .*: 2 answers$"))).to_be_visible()
    year.focus()
    page.keyboard.press("ArrowLeft")
    expect(page.get_by_text(re.compile(r"day, .*: 0 answers$"))).to_be_visible()
    page.get_by_text("Show as a table").nth(1).click()
    assert page.get_by_role("row", name=re.compile("^Today 0")).count() == 1
    assert page.evaluate(CHECK_DESIGN) == []


# --- Several devices ---


def test_two_devices_learn_together(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    cards.add(deck, "one", "1", kind=TYPED)
    cards.add(deck, "two", "2")
    phone, computer = open_page(f"#/cards/study/{deck}", **PHONE), open_page(f"#/cards/study/{deck}")
    expect(face(phone)).to_contain_text("one")
    field = computer.get_by_role("textbox", name="Your answer")
    field.fill("half an ans")
    cards.add(deck, "three", "3")
    expect(computer.locator(".cd-count.new")).to_contain_text("3")
    expect(field).to_have_value("half an ans")  # What somebody is typing stays.
    press(phone, "Show answer")
    rate(phone, "Easy").click()
    expect(face(phone)).to_have_text("two")
    expect(face(computer)).to_have_text("two")
    press(phone, "Undo last answer")
    expect(face(phone)).to_contain_text("one")
    expect(computer.locator(".cd-count.new")).to_contain_text("3")


def test_an_old_answer_never_replaces_a_newer_one(open_page: OpenPage, cards: Cards) -> None:
    cards.deck("First")
    page = open_page("")
    slow = SlowAnswer(page, "**/api/addons/cards/overview")
    page.evaluate("location.hash = '#/cards'")
    slow.wait()
    cards.deck("Second")
    expect(page.get_by_role("button", name="Second").first).to_be_visible()
    slow.arrive()
    expect(page.get_by_role("button", name="Second").first).to_be_visible()

    deck = cards.deck("Third")
    cards.add(deck, "one", "1")
    page.unroute_all()
    slow = SlowAnswer(page, "**/api/addons/cards/stats?*")
    page.evaluate("location.hash = '#/cards/stats'")
    slow.wait()
    cards.add(deck, "two", "2")
    expect(page.get_by_text("of 2 cards")).to_be_visible()
    slow.arrive()
    expect(page.get_by_text("of 2 cards")).to_be_visible()


def test_nothing_happens_while_nobody_does_anything(open_page: OpenPage, cards: Cards) -> None:
    deck = cards.deck()
    cards.add(deck, "one", "1")
    page = open_page(f"#/cards/study/{deck}")
    expect(face(page)).to_have_text("one")
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url))
    page.wait_for_timeout(1500)
    assert sent == []


# --- Gamepad ---


def test_everything_works_with_a_gamepad(open_page: OpenPage, cards: Cards) -> None:
    page = open_page("#/cards")
    page.context.add_init_script(FAKE_PAD)
    page.context.add_init_script(SILENT)
    page.reload()
    expect(page.get_by_role("heading", name="Learn with cards")).to_be_visible()
    pad = Pad(page)
    pad.press("DOWN")
    pad.walk_to("Create a deck")
    pad.press("A")
    expect(page.get_by_role("textbox", name="Name")).to_be_focused()
    pad.press("A")
    pad.type("tiere")
    pad.press("START")
    expect(page.get_by_role("button", name=re.compile("^Learn tiere"))).to_be_visible()
    pad.walk_to("Add card")
    pad.press("A")
    front = page.get_by_role("textbox", name="Front")
    expect(front).to_be_focused()
    pad.walk_to("Type the answer")
    pad.press("A")
    pad.go_to("Front", ("DOWN",))
    pad.press("A")
    pad.type("cat")
    pad.press("START")  # Only this field is finished.
    expect(front).to_be_focused()
    assert cards.get("find")["total"] == 0
    pad.go_to("Back", ("DOWN",))
    pad.press("A")
    pad.type("katze")
    pad.press("START")
    pad.walk_to("Add")
    pad.press("A")
    expect(page.get_by_text("1 card added.")).to_be_visible()
    for number in range(4):
        cards.add(cards.get("overview")["decks"][0]["id"], f"card {number}", f"back {number}")
    pad.press("B")
    study = page.get_by_role("button", name=re.compile("^Learn tiere. 5 new"))
    expect(study).to_be_visible()
    pad.go_to("tiere", ("UP", "DOWN"))
    pad.press("A")

    expect(page.get_by_role("textbox", name="Your answer")).to_be_focused()
    pad.press("A")
    pad.type("katse")
    pad.press("START")
    expect(page.locator(".cd-wrong")).to_have_text("s")
    expect(page.locator(".prompts")).to_contain_text("Again")
    pad.press("Y")  # Easy
    expect(face(page)).to_have_text("card 0")
    pad.press("X")  # Nothing can be answered before the answer was seen.
    pad.press("A")
    expect(face(page)).to_contain_text("back 0")
    pad.press("A")  # Good
    expect(face(page)).to_have_text("card 1")
    pad.press("A", "X")  # Again
    expect(face(page)).to_have_text("card 2")
    pad.press("A", "LT")  # Hard
    expect(face(page)).to_have_text("card 3")
    pad.press("LB")
    expect(face(page)).to_have_text("card 2")
    pad.press("LB")
    expect(face(page)).to_have_text("card 1")
    states = {item["title"]: item["state"] for item in cards.get("find")["items"]}
    assert states["card 0"] == "learning" and states["card 1"] == states["card 2"] == "new"
    pad.press("B")
    pad.walk_to("Browse")
    pad.press("A")
    expect(page.locator(".cd-item")).to_have_count(5)
    pad.press("Y", "Y")  # The search of everything, and then the one of the page.
    pad.type("cat")
    pad.press("START")
    expect(page.locator(".cd-item")).to_have_count(1)
    pad.go_to("cat", ("DOWN",))
    pad.press("X")
    expect(page.get_by_text("1 of 1 card chosen")).to_be_visible()
    pad.go_to("Pause", ("DOWN", "RIGHT"))
    pad.press("A")
    expect(page.get_by_text("1 card changed.")).to_be_visible()
    assert pad.focused() != "nothing"


def test_sound_is_played_again_with_a_gamepad(open_page: OpenPage, cards: Cards, tmp_path: Path) -> None:
    page = open_page("#/cards")
    page.context.add_init_script(FAKE_PAD)
    page.context.add_init_script(SILENT)
    page.reload()
    path = write_package(tmp_path / "s.apkg", [{"fields": ["listen [sound:a.wav]", "x"]}], {"a.wav": wav()})
    press(page, "Import cards")
    page.get_by_role("dialog").locator("input[type=file]").set_input_files(path)
    page.get_by_role("dialog").get_by_role("button", name="Import", exact=True).click()
    press(page, "Done")
    page.get_by_role("button", name=re.compile("^Learn Language, Words")).click()
    wait_for(lambda: page.evaluate("played.length") == 1)
    pad = Pad(page)
    pad.press("RB")
    wait_for(lambda: page.evaluate("played.length") == 2)
