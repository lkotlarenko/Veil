# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Books in the demo. The program gets the same three books, and has to say the same."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, finish
from tests.test_books import books_of, opened, scan
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from tests.twins import Twins
from veil.app import Application

ROOT = Path(__file__).resolve().parents[1]
expect = playwright.expect
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
PLACES = ["", "library", "authors", "series", "shelves", "places", "places/1", "book/1", "book/2", "shelf/1", "marks", "statistics", "read/1"]  # fmt: skip
ITEM = {"own": {}, "status": "", "rating": 0, "review": "", "started": "", "opened": 0, "touched": 0, "section": 0, "letter": 0, "percent": 0, "seconds": 0, "done": []}  # fmt: skip
EMPTY = {"last": {}, "items": [{"id": number, **ITEM} for number in (1, 2, 3)], "shelves": [], "marks": [], "days": [], "goals": {}, "given": {}}  # fmt: skip


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_pages_fit(visit: Open, place: str, size: dict[str, Any]) -> None:  # noqa: F811
    page = visit(f"#/books/{place}", **size)
    expect(page.locator("main h1, main .bk-text").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize(("language", "words"), [("en", "small island"), ("pt-BR", "pequena ilha"), ("es", "pequeña isla")])  # fmt: skip
def test_a_book_opens_and_can_be_saved_in_each_language(visit: Open, language: str, words: str) -> None:  # noqa: F811
    page = visit("#/books/read/1/at/0/0", locale=language)
    expect(page.locator(".bk-text").filter(has_text=words).first).to_be_attached()
    address = page.evaluate(
        "async () => (await import('./demo/api.js')).place('/api/addons/books/download/1')"
    )
    assert words in page.evaluate("async address => (await fetch(address)).text()", address)


@pytest.fixture
def twins(visit: Open, veil: Application, browser: Browser, tmp_path: Path) -> Iterator[Twins]:  # noqa: F811
    shutil.copytree(ROOT / "docs/site/demo/books/en", tmp_path / "books")
    addon = books_of(veil)
    addon.context.settings.set("folders", [str(tmp_path / "books")])
    scan(addon)
    for book in (1, 2, 3):
        opened(addon, browser, book)
    twins = Twins(visit("#/math"), browser, "books", {"opened", "version", "created", "place_name", "language", "keepers", "scan"})  # fmt: skip
    twins.begin(EMPTY)
    yield twins
    if addon._scan and veil.jobs.get(addon._scan):  # A finished one may be forgotten already.
        finish(veil.jobs, addon._scan)


def everything(twins: Twins) -> None:
    for path in ("library", "books", "books?sort=author", "books?sort=rating", "books?sort=year", "books?view=status&of=reading", "books?view=status&of=none",
                 "authors", "series", "shelves", "book/1", "book/2", "book/3", "marks", "marks/1", "statistics", "statistics?span=week", "statistics?span=year", "statistics?span=all"):  # fmt: skip
        twins.ask(path)


def test_the_library_is_the_same(twins: Twins) -> None:
    everything(twins)
    twins.ask("book/change", {"id": 1, "title": " The   Lighthouse ", "series": "Sea", "place": 2.456, "year": 1999})  # fmt: skip
    twins.ask("book/change", {"id": 3, "author": "", "series": "Sea", "place": 1, "year": 5000})
    twins.ask("book/judge", {"id": 1, "status": "reading", "rating": 4, "review": " Fine. "})
    twins.ask("book/judge", {"id": 2, "status": "finished"})
    twins.ask("book/judge", {"id": 2, "started": "2025-01-02", "finished": ["2025-02-03", "2025-01-05"]})
    twins.ask("book/judge", {"id": 3, "status": "want"})
    everything(twins)
    for path in ("books?view=series&of=Sea&sort=series", "books?search=light%20veil", "books?view=author&of=Retold%20from%20Aesop", "authors?search=aesop", "books?from=1&limit=1"):  # fmt: skip
        twins.ask(path)
    twins.ask("shelf/save", {"name": "  My  shelf ", "books": [3, 1]})
    twins.ask("shelf/put", {"id": 1, "books": [1, 2, 99]})
    twins.ask("shelf/save", {"name": "Another", "id": 0})
    for path in ("shelves", "book/1", "books?view=shelf&of=1&sort=own", "books?view=shelf&of=1"):
        twins.ask(path)
    twins.ask("shelf/take", {"id": 1, "books": [3]})
    twins.ask("shelf/save", {"name": "New name", "id": 1})
    twins.ask("shelf/delete", {"id": 2})
    twins.ask("shelves")
    twins.ask("book/change", {"id": 1, "title": "", "series": ""})
    everything(twins)


def test_reading_is_the_same(twins: Twins) -> None:
    said = twins.ask("open", {"id": 1})
    assert len(said["letters"]) == 4
    for section in range(4):
        twins.ask(f"section/1?at={section}")
    twins.ask("section/3?at=2")  # A table.
    for words in ("lighthouse", "MARA", "oranges and the post", "“the sea", "nowhere"):
        twins.ask(f"find/1?words={quote(words)}")
    for place in ({"section": 0, "letter": 200, "seconds": 30}, {"section": 2, "letter": 33, "seconds": 4000}, {"section": 1, "letter": 10**6, "seconds": 0}):  # fmt: skip
        twins.ask("place", {"id": 1, **place})
    twins.ask("place", {"id": 2, "section": 3, "letter": 10**6, "seconds": 61.5})
    twins.ask("goal", {"books": 24})
    everything(twins)
    twins.ask("open", {"id": 1})
    twins.ask("forget", {})
    twins.ask("goal", {"books": 0})
    everything(twins)


def test_marks_are_the_same(twins: Twins) -> None:
    passage = {"book": 1, "kind": "highlight", "section": 1, "start": 20, "finish": 60, "quote": "A *star*\nand more", "note": " Look [here] "}  # fmt: skip
    twins.ask("mark/save", {**passage, "colour": "blue"})
    twins.ask("mark/save", {**passage, "section": 0, "colour": "gold", "note": ""})
    twins.ask("mark/save", {"book": 1, "section": 2, "start": 7, "quote": "Then"})
    twins.ask("mark/save", {"book": 1, "section": 2, "start": 7, "quote": "Then"})
    twins.ask("mark/save", {"id": 3, "note": "Here", "colour": "pink"})
    twins.ask("mark/save", {**passage, "book": 2})
    for path in ("marks", "marks/1", "marks?search=STAR%20fables", "note/1", "book/1"):
        twins.ask(path)
    twins.ask("mark/delete", {"id": 1})
    twins.ask("marks/1")
    card = {"id": 2, "to": "cards", "front": "What?", "back": "That"}
    for data in (card, card, {**card, "back": "This"}):
        twins.ask("card", data)


WRONG: list[tuple[str, dict[str, Any] | None]] = [
    ("book/9", None), ("open", {"id": 9}), ("section/1?at=4", None), ("find/1?words=a", None), ("note/1", None), ("marks/9", None), ("books?view=shelf&of=9", None),
    ("book/judge", {"id": 1, "status": "lost"}), ("book/judge", {"id": 1, "started": "2025-02-30"}), ("book/judge", {"id": 1, "started": "1850-01-01"}), ("book/judge", {"id": 1, "finished": ["2999-01-01"]}),
    ("book/judge", {"id": 1, "finished": "no"}), ("book/remove", {"books": [1]}), ("book/remove", {"books": []}), ("book/forget", {"id": 1}), ("shelf/save", {"name": " "}), ("shelf/save", {"name": "A", "id": 9}),
    ("shelf/put", {"id": 9, "books": [1]}), ("shelf/delete", {"id": 9}), ("place", {"id": 1, "section": 9, "letter": 0}), ("place", {"id": 1, "section": 0, "letter": -1}),
    ("mark/save", {"book": 1, "kind": "highlight", "section": 0, "start": 5, "finish": 5}), ("mark/save", {"book": 1, "section": -1, "start": 5}), ("mark/save", {"id": 9}), ("mark/delete", {"id": 9}),
    ("goal", {"books": 1001}), ("goal", {"books": "5"}), ("card", {"id": 9, "to": "cards", "front": "a", "back": "b"}),
]  # fmt: skip


def test_both_refuse_the_same(twins: Twins) -> None:
    for path, data in WRONG:
        assert "error" in twins.ask(path, data), (path, data)
