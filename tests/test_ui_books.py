# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Books in a real browser: the library, the reader with every kind of input, marks and what other addons get."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.books import epub, fb2, novel, zipped
from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import finish, wait_for
from tests.looks import LOOKS
from veil.addons.books.addon import BooksAddon
from veil.addons.books.library import Choice
from veil.app import Application

expect = playwright.expect
DESKTOP: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
PHONE: dict[str, Any] = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
SERIES = '<meta name="calibre:series" content="Tides"/><meta name="calibre:series_index" content="{}"/>'
TIDE = "The Long Tide"
SPOKEN = """
window.said = [];
const voice = { voiceURI: 'own', name: 'Own voice', lang: 'en-GB', localService: true, default: true };
const cloud = { voiceURI: 'cloud', name: 'Voice of a company', lang: 'en-US', localService: false, default: false };
Object.defineProperty(window, 'speechSynthesis', { value: { getVoices: () => [cloud, voice], cancel() {}, speak(words) { window.said.push([words.text, words.voice?.name]); if (window.said.length < 3) setTimeout(() => words.onend?.(), 30); }, addEventListener() {} } });
window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
"""


@pytest.fixture
def books(filled: Application, tmp_path: Path) -> BooksAddon:
    addon = filled.addons.addons["books"]
    assert isinstance(addon, BooksAddon)
    folder = tmp_path / "ebooks"
    folder.mkdir()
    (folder / "tide.epub").write_bytes(novel(TIDE, meta=SERIES.format(1)))
    (folder / "second.epub").write_bytes(
        novel(
            "The Second Tide, which has quite a long title for such a small book",
            meta=SERIES.format(2),
            chapters=2,
        )
    )
    (folder / "lake.fb2").write_bytes(fb2())
    (folder / "harbour.epub").write_bytes(epub())
    (folder / "comic.cbz").write_bytes(zipped({f"{at}.png": picture(at, 300, 450) for at in range(1, 5)}))
    addon.context.settings.set("folders", [str(folder)])
    assert finish(addon.context._jobs, addon.start_scan()["id"]).state == "succeeded"
    return addon


def number(books: BooksAddon, title: str) -> int:
    return next(int(book["id"]) for book in books.library.books(Choice())[0] if book["title"] == title)


def read(open_page: OpenPage, books: BooksAddon, title: str = TIDE, more: str = "", **size: Any) -> Any:
    page = open_page(f"#/books/read/{number(books, title)}{more}", **(size or DESKTOP))
    expect(page.locator(".bk-text, .bk-sheet").first).to_be_visible()
    return page


def on_the_page(page: Any) -> list[str]:
    """The numbers of all paragraphs that somebody sees on the page now, at least in part."""
    return list(
        page.evaluate("""() => {
        const window_ = (document.querySelector('.bk-window') || document.querySelector('.bk-area')).getBoundingClientRect();
        const seen = box => box.left >= window_.left - 2 && box.right <= window_.right + 2 && box.bottom > window_.top + 40 && box.top < window_.bottom;
        return [...document.querySelectorAll('.bk-text p')].filter(block => [...block.getClientRects()].some(seen)).map(block => block.textContent.split(' ')[0]);
    }""")
    )


def shown(page: Any) -> str:
    """The first paragraph that somebody sees on the page now."""
    return next(iter(on_the_page(page)), "")


def place(books: BooksAddon, title: str = TIDE) -> tuple[int, int]:
    row = books.library.row(number(books, title))
    return row["section"], row["letter"]


# --- The library ---


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_page_is_easy_to_read(
    open_page: OpenPage, books: BooksAddon, theme: str, size: dict[str, Any]
) -> None:
    tide = number(books, TIDE)
    books.library.judge(tide, {"rating": 4, "review": "Salty, and good.", "status": "reading"})
    books.library.judge(number(books, "The Lake"), {"status": "finished"})
    books.reading.set_goal(12)
    books.reading.note(tide, 1, 5, [10, 10, 10], 600)
    shelf = books.shelves.save(0, "Books for a very long summer at the sea")
    books.shelves.put(shelf, [tide])
    for at, colour in enumerate(("yellow", "green", "blue", "pink", "purple")):
        books.marks.save(
            {
                "book": tide,
                "kind": "highlight",
                "section": 0,
                "start": 20 * at,
                "finish": 20 * at + 9,
                "quote": "The boats came home.",
                "note": "A note" if at else "",
                "colour": colour,
            }
        )
    page = open_page("#/books", color_scheme=theme, **size)
    expect(page.get_by_role("heading", name="Continue reading")).to_be_visible()
    for path in (
        "",
        "library",
        "library/finished",
        "authors",
        "authors/Ada%20Example",
        "series",
        "series/Tides",
        "shelves",
        "places",
        f"shelf/{shelf}",
        f"book/{tide}",
        "marks",
        "statistics",
    ):
        page.evaluate("path => { location.hash = `#/books/${path}`; }", path)
        expect(page.locator(".bk-page > *:visible").first).to_be_visible()
        expect(page.get_by_text("Loading")).to_have_count(0)
        assert page.evaluate(CHECK_DESIGN) == [], path


@pytest.mark.parametrize("paper", ["Match Veil", "White", "Sepia", "Dark", "Black"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_reader_is_easy_to_read(
    open_page: OpenPage, books: BooksAddon, paper: str, size: dict[str, Any]
) -> None:
    tide = number(books, TIDE)
    for at, colour in enumerate(("yellow", "green", "blue", "pink", "purple")):
        books.marks.save(
            {
                "book": tide,
                "kind": "highlight",
                "section": 0,
                "start": 40 * at + 15,
                "finish": 40 * at + 35,
                "quote": "x",
                "colour": colour,
            }
        )
    page = read(open_page, books, **size)
    expect(page.locator(".bk-mark").first).to_be_visible()
    page.get_by_role("button", name="Display").click()
    page.get_by_role("button", name=paper).click()
    assert page.evaluate(CHECK_DESIGN) == [], "display"
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Contents and search").click()
    for tab in ("Chapters", "Marks", "Search"):
        page.locator(".stage-panel").get_by_role("button", name=tab, exact=True).click()
        assert page.evaluate(CHECK_DESIGN) == [], tab
    page.keyboard.press("Escape")
    page.keyboard.press("m")
    expect(page.get_by_role("toolbar", name="Chosen passage")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [], "choosing"


@pytest.mark.parametrize("language", ["es", "pt-BR"])
@pytest.mark.parametrize("look_of", ["small-largest", "phone-wide-letters"])
def test_long_words_and_large_letters_have_room(
    open_page: OpenPage, filled: Application, books: BooksAddon, language: str, look_of: str
) -> None:
    options, prefs = LOOKS[look_of]
    tide = number(books, TIDE)
    books.library.judge(tide, {"rating": 4, "review": "Good.", "status": "reading"})
    books.marks.save({"book": tide, "kind": "highlight", "section": 0, "start": 0, "finish": 9, "quote": "Home.", "note": "A note", "colour": "blue"})  # fmt: skip
    shelf = books.shelves.save(0, "Summer")
    books.shelves.put(shelf, [tide])
    page = open_page("#/books", locale=language, **options)
    page.evaluate("prefs => localStorage.setItem('veil.prefs', JSON.stringify(prefs))", {"guideSeen": True, **prefs})  # fmt: skip
    page.reload()
    for path in ("", "library", "shelves", f"shelf/{shelf}", f"book/{tide}", "marks", "statistics", f"read/{tide}"):  # fmt: skip
        page.evaluate("path => { location.hash = `#/books/${path}`; }", path)
        inside = ".bk-text" if path.startswith("read") else ".bk-page > *:visible"
        expect(page.locator(inside).first).to_be_visible()
        page.wait_for_load_state("networkidle")
        if font := prefs.get("font"):
            page.evaluate("font => document.documentElement.style.setProperty('--font', font)", font)
        assert page.evaluate(CHECK_DESIGN) == [], path
    for key in ("d", "c"):
        page.locator(".bk-area").focus()
        page.keyboard.press(key)
        expect(page.locator(".stage-panel")).to_be_visible()
        assert page.evaluate(CHECK_DESIGN) == [], key
        page.keyboard.press("Escape")
    page.locator(".bk-area").focus()
    page.keyboard.press("m")
    expect(page.locator(".bk-picking")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_the_library_finds_sorts_and_chooses(open_page: OpenPage, books: BooksAddon) -> None:
    page = open_page("#/books/library", **DESKTOP)
    tiles = page.locator(".bk-tile")
    expect(tiles).to_have_count(5)
    page.get_by_role("searchbox").fill("ada tide")
    expect(tiles).to_have_count(2)
    page.get_by_role("searchbox").fill("nothing like this")
    expect(page.get_by_role("heading", name="Nothing found")).to_be_visible()
    page.get_by_role("searchbox").fill("")
    expect(tiles).to_have_count(5)  # The search answers a moment later, and draws all books again.
    page.get_by_role("button", name="Choose several books").click()
    for title in ("The Lake", TIDE):
        page.locator(".bk-pick").filter(has_text=title).click()
    expect(page.get_by_text("2 books chosen")).to_be_visible()
    page.get_by_role("button", name="Add to shelf").click()
    page.get_by_role("button", name="New shelf…").click()
    page.get_by_role("textbox").fill("Water")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".bk-pick")).to_have_count(0)
    page.get_by_role("button", name="Shelves").click()
    page.get_by_role("button", name=re.compile("Water")).click()
    expect(tiles).to_have_count(2)
    page.get_by_role("button", name="Show as a list").click()
    expect(page.locator(".bk-row")).to_have_count(2)
    page.get_by_role("button", name=re.compile("The Lake")).click()
    page.get_by_role("button", name="Want to read").click()
    page.get_by_role("button", name="5 stars").click()
    wait_for(lambda: books.library.row(number(books, "The Lake"))["rating"] == 5)
    assert books.library.row(number(books, "The Lake"))["status"] == "want"
    page.get_by_role("button", name="Back", exact=True).click()
    expect(page.get_by_role("heading", name="Water")).to_be_visible()


def test_without_books_the_page_says_what_to_do(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/books", **DESKTOP)
    expect(page.get_by_role("heading", name="Where are your books?")).to_be_visible()


def test_a_file_of_the_device_is_added_and_opened(open_page: OpenPage, filled: Application) -> None:
    page = open_page("#/books", **DESKTOP)
    page.get_by_role("button", name="Add books").click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="From this device").click()
    chooser.value.set_files({"name": "harbour.epub", "mimeType": "application/epub+zip", "buffer": epub()})
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.locator(".bk-text")).to_contain_text("The harbour")


# --- Turning pages ---


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_pages_turn_and_the_place_stays(open_page: OpenPage, books: BooksAddon, size: dict[str, Any]) -> None:
    page = read(open_page, books, **size)
    assert shown(page) == "1.1"
    seen = ["1.1"]
    for _ in range(3):
        page.keyboard.press("PageDown")
        seen.append(shown(page))
    paragraphs = [int(name.split(".")[1]) for name in seen]
    assert paragraphs == sorted(paragraphs) and len(set(seen)) >= 3, seen
    page.keyboard.press("PageUp")
    assert shown(page) == seen[2]
    wait_for(lambda: place(books)[1] > 0)
    page.keyboard.press("End")
    expect(page.locator(".bk-text")).to_contain_text("6.40")
    page.keyboard.press("Home")
    expect(page.locator(".bk-text")).to_contain_text("1.1")
    for _ in range(40):  # From the end of one chapter to the start of the next one.
        page.keyboard.press("PageDown")
        page.wait_for_timeout(30)
        if "2.1 " in page.locator(".bk-text").inner_text():
            break
    expect(page.locator(".bk-text h1, .bk-text h2")).to_have_text("Chapter 2")
    page.keyboard.press("PageUp")
    expect(page.locator(".bk-text")).to_contain_text("1.40")
    wait_for(lambda: place(books)[0] == 0 and place(books)[1] > 5000)
    there = shown(page)
    page.reload()
    expect(page.locator(".bk-text")).to_be_visible()
    assert shown(page) == there


def test_another_size_of_the_text_keeps_the_place(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books, more="/at/2/4000")
    page.keyboard.press("PageDown")
    before = shown(page)
    page.get_by_role("button", name="Display").click()
    page.get_by_role("slider", name="Text size").fill("200")
    page.get_by_role("button", name="Readable").click()
    page.keyboard.press("Escape")
    # A page with large letters may begin a little earlier, but what was read is on it.
    assert before.startswith("3.")
    wait_for(lambda: before in on_the_page(page))
    page.get_by_role("button", name="Display").click()
    page.get_by_role("button", name="One long page").click()
    page.keyboard.press("Escape")
    expect(page.locator(".bk-strip")).to_be_visible()
    wait_for(lambda: before in on_the_page(page))


def test_one_long_page_goes_on_in_both_directions(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books, more="/at/3/0")
    page.get_by_role("button", name="Display").click()
    page.get_by_role("button", name="One long page").click()
    page.keyboard.press("Escape")
    expect(page.locator(".bk-strip")).to_be_visible()
    first = page.locator(".bk-strip > section").first
    for _ in range(200):
        page.keyboard.press("PageUp")
        page.wait_for_timeout(40)
        if (
            first.get_attribute("data-section") == "0"
            and page.evaluate("() => document.querySelector('.bk-area').scrollTop") <= 0
        ):
            break
    assert shown(page) == "1.1"
    assert page.locator(".bk-strip > section").count() <= 6, "only a few chapters stay in the memory"
    page.keyboard.press("End")
    expect(page.locator(".bk-strip")).to_contain_text("6.40")


def test_a_tap_on_the_side_turns_and_one_in_the_middle_shows_the_bars(
    open_page: OpenPage, books: BooksAddon
) -> None:
    page = read(open_page, books, **PHONE)
    stage = page.locator(".bk-stage")
    page.touchscreen.tap(300, 300)
    expect(stage).to_have_class(re.compile("quiet"))
    second = shown(page)
    assert second != "1.1"
    page.touchscreen.tap(160, 300)
    expect(stage).not_to_have_class(re.compile("quiet"))
    page.touchscreen.tap(20, 300)
    assert shown(page) == "1.1"


def test_links_in_a_book_lead_there_and_back(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books, "The Harbour", more="/at/1/0")
    page.get_by_role("link", name="the boat").click()
    expect(page.locator(".bk-text h1, .bk-text h2")).to_have_text("The harbour")
    page.get_by_role("button", name="Back to where you were").click()
    expect(page.locator(".bk-text h1, .bk-text h2")).to_have_text("The storm")
    assert page.get_by_role("link", name="out").get_attribute("rel") == "noopener noreferrer"


def test_the_contents_and_the_search(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books)
    page.keyboard.press("c")
    page.get_by_role("button", name="Chapter 4").click()
    expect(page.locator(".bk-text h1, .bk-text h2")).to_have_text("Chapter 4")
    page.get_by_role("button", name="Search", exact=True).first.click()
    page.get_by_role("searchbox").fill("5.7 the harbour")
    page.keyboard.press("Enter")
    page.get_by_role("button", name=re.compile("5.7 The harbour")).click()
    expect(page.locator(".bk-found")).to_have_text("5.7 The harbour")
    expect(page.locator(".bk-found")).to_be_in_viewport()


def test_the_last_page_ends_the_book(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books)
    page.keyboard.press("End")
    expect(page.locator(".bk-text")).to_contain_text("6.40")
    page.keyboard.press("PageDown")
    expect(page.get_by_role("heading", name="The end")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    expect(page.get_by_role("button", name=re.compile("The Second Tide"))).to_be_visible()
    page.get_by_role("button", name="4 stars").click()
    page.get_by_role("button", name="Mark as finished").click()
    expect(page.locator(".bk-stage")).to_have_count(0)
    told = books.library.show(number(books, TIDE))
    assert (told["status"], told["rating"], len(told["finished"])) == ("finished", 4, 1)
    wait_for(lambda: books.library.show(number(books, TIDE))["percent"] == 100)


def test_a_comic_and_its_place(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books, "comic", **PHONE)
    page.keyboard.press("PageDown")
    page.keyboard.press("PageDown")
    expect(page.locator(".bk-sheet-place")).to_have_attribute("data-section", "2")
    wait_for(lambda: place(books, "comic")[0] == 2)
    page.reload()
    expect(page.locator(".bk-sheet-place")).to_have_attribute("data-section", "2")
    assert (
        page.evaluate(
            "() => { const image = document.querySelector('.bk-sheet img'); return image.decode().then(() => image.naturalWidth); }"
        )
        == 300
    )


# --- Marks ---


def test_selected_words_are_marked_noted_and_learned(open_page: OpenPage, books: BooksAddon) -> None:
    page = read(open_page, books)
    page.evaluate("""() => {
        const text = document.querySelector('.bk-text p').firstChild, range = document.createRange();
        range.setStart(text, 4); range.setEnd(text, 15);
        getSelection().removeAllRanges(); getSelection().addRange(range);
    }""")
    page.get_by_role("button", name="Write a note").click()
    page.get_by_role("textbox", name="Your note").fill("Where it begins")
    page.get_by_role("dialog", name="Marked passage").get_by_role("button", name="Pink").click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".bk-mark")).to_have_text("The harbour")
    expect(page.locator(".bk-mark")).to_have_attribute("data-colour", "pink")
    [mark] = books.marks.of(number(books, TIDE))
    assert (mark["quote"], mark["note"], mark["colour"]) == ("The harbour", "Where it begins", "pink")
    page.locator(".bk-mark").click()
    page.get_by_role("button", name="Make a card").click()
    page.get_by_role("textbox", name="Front").fill("What lay still?")
    page.get_by_role("button", name="Save the card").click()
    expect(page.get_by_text("Saved in Cards.")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.evaluate("() => { location.hash = '#/books/marks'; }")
    page.get_by_role("searchbox").fill("begins")
    expect(page.locator(".bk-passages > li")).to_have_count(1)
    page.get_by_role("button", name=re.compile("Open in the book")).click()
    expect(page.locator(".bk-mark")).to_be_in_viewport()


def test_marked_passages_become_a_note_with_one_click(
    open_page: OpenPage, filled: Application, books: BooksAddon
) -> None:
    tide = number(books, TIDE)
    books.marks.save(
        {
            "book": tide,
            "kind": "highlight",
            "section": 0,
            "start": 9,
            "finish": 20,
            "quote": "The harbour",
            "note": "Mine",
            "colour": "blue",
        }
    )
    page = open_page(f"#/books/book/{tide}", **DESKTOP)
    page.get_by_role("button", name="Save as a note or a file").click()
    page.get_by_role("button", name=re.compile("Save in Notes")).click()
    expect(page.get_by_text(re.compile("Saved as .* in Notes"))).to_be_visible()
    notes: Any = filled.addons.addons["notes"]
    [note] = notes.notes.find("harbour", "", "", 0, 5)["notes"]
    body = notes.notes.get(note["id"])["body"]
    assert note["title"] == TIDE and "The harbour" in body and "Mine" in body


def test_a_book_is_read_aloud_with_the_voice_of_the_device(open_page: OpenPage, books: BooksAddon) -> None:
    page = open_page("#/books", **DESKTOP)
    page.context.add_init_script(SPOKEN)
    page.goto(f"{page.url.split('#')[0]}#/books/read/{number(books, TIDE)}")
    page.reload()
    expect(page.locator(".bk-text")).to_be_visible()
    page.get_by_role("button", name="Read aloud", exact=True).click()
    wait_for(lambda: len(page.evaluate("() => window.said")) == 3)
    said = page.evaluate("() => window.said")
    assert [voice for _, voice in said] == ["Own voice"] * 3, "a voice of a company would send the text away"
    assert said[0][0] == "Chapter 1" and said[1][0].startswith("1.1 The harbour")
    expect(page.locator(".bk-spoken").first).to_be_visible()
    page.get_by_role("button", name="Pause").click()
    page.get_by_role("button", name="Stop reading aloud").click()
    expect(page.locator(".bk-spoken")).to_have_count(0)


def test_everything_works_with_a_gamepad(open_page: OpenPage, books: BooksAddon) -> None:
    page = open_page("#/books/library", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".bk-tile")).to_have_count(5)
    pad = Pad(page)
    pad.walk_to(TIDE)
    pad.press("A")
    pad.go_to("Read")
    pad.press("A")
    expect(page.locator(".bk-text")).to_be_visible()
    pad.press("RIGHT")
    expect(page.locator(".bk-stage")).to_have_class(re.compile("quiet"))
    assert shown(page) != "1.1"
    pad.press("X")
    wait_for(lambda: len(books.marks.of(number(books, TIDE))) == 1)
    pad.press("A")
    pad.go_to("Mark a passage", ("RIGHT",))
    pad.press("A")
    expect(page.get_by_role("toolbar", name="Chosen passage")).to_be_visible()
    pad.press("A")
    pad.walk_to("Blue")
    pad.press("A")
    expect(page.locator(".bk-mark").first).to_have_attribute("data-colour", "blue")
    pad.press("Y")
    pad.go_to("Chapter 3", ("DOWN",))
    pad.press("A")
    expect(page.locator(".bk-text h1, .bk-text h2")).to_have_text("Chapter 3")
    for _ in range(4):
        if page.locator(".bk-stage").count():
            pad.press("B")
    expect(page.locator(".bk-stage")).to_have_count(0)
