# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Books: finding and opening them, shelves, marks, the place in each book, the goal and what people share."""

from __future__ import annotations

import contextlib
import os
import shutil
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.books import epub, fb2, zipped
from tests.files import picture
from tests.helpers import Browser, finish
from tests.household import invite
from veil.addons.books.about import AboutBooks
from veil.addons.books.addon import BooksAddon
from veil.addons.books.library import Choice
from veil.app import Application
from veil.core.backup.contents import Contents
from veil.core.errors import Problem

API = "/api/addons/books"


def books_of(person: Any) -> BooksAddon:
    addon = person.addons.addons["books"]
    assert isinstance(addon, BooksAddon)
    return addon


@pytest.fixture
def shelf(tmp_path: Path) -> Path:
    folder = tmp_path / "ebooks"
    folder.mkdir()
    (folder / "harbour.epub").write_bytes(epub())
    (folder / "Waters").mkdir()
    (folder / "Waters/lake.fb2").write_bytes(fb2())
    (folder / "Waters/plain story.txt").write_text("Chapter 1\n\nOnce upon a time.\n\nChapter 2\n\nThe end.")
    (folder / "comic.cbz").write_bytes(zipped({"1.png": picture(1, 20, 30), "2.png": picture(2, 20, 30)}))
    (folder / "photo.png").write_bytes(picture(1, 5, 5))
    return folder


@pytest.fixture
def books(veil: Application, shelf: Path) -> BooksAddon:
    addon = books_of(veil)
    addon.context.settings.set("folders", [str(shelf)])
    scan(addon)
    return addon


def scan(books: BooksAddon) -> dict[str, Any]:
    job = finish(books.context._jobs, books.start_scan()["id"])
    assert job.state == "succeeded", job.error
    return job.result


@pytest.mark.parametrize("backwards", [False, True])
def test_new_books_have_the_same_order_on_every_disk(
    veil: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backwards: bool
) -> None:
    """Some disks list a folder by name, others in any order."""
    real = os.scandir

    @contextlib.contextmanager
    def any_order(path: Any) -> Iterator[Any]:
        with real(path) as entries:
            yield iter(sorted(entries, key=lambda entry: entry.name, reverse=backwards))

    for name in ("one.txt", "three.txt", "two.txt"):
        (tmp_path / name).write_text(f"The story of {name}.")
    addon = books_of(veil)
    addon.context.settings.set("folders", [str(tmp_path)])
    monkeypatch.setattr("veil.core.folder_index.os.scandir", any_order)
    scan(addon)
    assert [number(addon, title) for title in ("one", "three", "two")] == [1, 2, 3]


def number(books: BooksAddon, title: str) -> int:
    return next(int(book["id"]) for book in books.library.books(Choice())[0] if book["title"] == title)


def opened(books: BooksAddon, browser: Browser, book: int) -> dict[str, Any]:
    reply = browser.post(f"{API}/open", {"id": book})
    assert reply.status == 200, reply.body
    if "job" in reply.json:
        job = finish(books.context._jobs, reply.json["job"]["id"])
        assert job.state == "succeeded", job.error
        reply = browser.post(f"{API}/open", {"id": book})
    return dict(reply.json)


# --- The library ---


def test_books_say_what_they_are(books: BooksAddon) -> None:
    found = {book["title"]: book for book in books.library.books(Choice())[0]}
    assert set(found) == {"The Harbour", "The Lake", "plain story", "comic"}
    assert (found["The Harbour"]["author"], found["The Harbour"]["kind"], found["The Harbour"]["cover"]) == ("Ada Example", "EPUB", True)  # fmt: skip
    assert (found["The Lake"]["series"], found["The Lake"]["place"]) == ("Waters", 2)
    assert (found["comic"]["pages"], found["comic"]["text"]) == (2, False)
    assert scan(books) == {"books": 4, "changed": 0, "read": 0}
    assert [book["title"] for book in books.library.books(Choice(search="LEO lake"))[0]] == ["The Lake"]
    assert [item["name"] for item in books.library.groups("author")[0]] == ["Ada Example", "Leo Sample"]
    assert books.library.groups("series")[0][0]["books"] == 1


def test_a_corrected_book_stays_corrected_and_its_file_never_changes(books: BooksAddon, browser: Browser, shelf: Path) -> None:  # fmt: skip
    book, before = number(books, "The Harbour"), (shelf / "harbour.epub").read_bytes()
    reply = browser.post(f"{API}/book/change", {"id": book, "title": "Harbor", "author": "", "series": "Coast", "place": 3})  # fmt: skip
    told = reply.json["book"]
    assert (told["title"], told["author"], told["series"], told["place"]) == (
        "Harbor",
        "Ada Example",
        "Coast",
        3,
    )
    os.utime(shelf / "harbour.epub", (1_700_000_000, 1_700_000_000))
    assert scan(books)["read"] == 1
    assert books.library.show(book)["title"] == "Harbor"
    browser.post(f"{API}/book/change", {"id": book, "title": "", "series": "", "place": 0})
    assert books.library.show(book)["title"] == "The Harbour" and books.library.show(book)["changed"] == []
    assert (shelf / "harbour.epub").read_bytes() == before


def test_what_somebody_did_with_a_book_moves_along_with_it(books: BooksAddon, browser: Browser, shelf: Path) -> None:  # fmt: skip
    book = number(books, "The Harbour")
    browser.post(f"{API}/book/judge", {"id": book, "rating": 4, "review": "Salty.", "status": "want"})
    shutil.move(shelf / "harbour.epub", shelf / "Waters/harbour.epub")
    scan(books)
    assert books.library.show(book)["review"] == "Salty." and not books.library.show(book)["away"]
    (shelf / "Waters/harbour.epub").rename(shelf.parent / "elsewhere.epub")
    scan(books)
    assert books.library.show(book)["away"], "it stays in the list, but cannot be opened"
    assert [one["id"] for one in books.library.books(Choice("status", "want"))[0]] == [book]
    assert browser.get(f"{API}/download/{book}").status == 404
    assert browser.post(f"{API}/book/forget", {"id": book}).status == 200
    assert browser.get(f"{API}/book/{book}").status == 404


def test_added_books_belong_to_veil_and_can_go_again(veil: Application, browser: Browser, tmp_path: Path) -> None:  # fmt: skip
    books = books_of(veil)
    (tmp_path / "The Lake.fb2.zip").write_bytes(zipped({"a.fb2": fb2()}))
    book = books.keep_copy("The Lake.fb2.zip", tmp_path / "The Lake.fb2.zip")
    assert books.library.show(book)["own"] and books.library.show(book)["kind"] == "FB2"
    [file] = books.own_store().iterdir()
    assert browser.post(f"{API}/book/remove", {"books": [book]}).json["removed"] == 1
    assert not file.exists() and (tmp_path / "The Lake.fb2.zip").exists()


def test_only_books_are_kept_as_books(books: BooksAddon, tmp_path: Path) -> None:
    (tmp_path / "program.exe").write_bytes(b"MZ")
    with pytest.raises(Problem, match="does not know this kind"):
        books.keep_copy("program.exe", tmp_path / "program.exe")
    assert list(books.own_store().iterdir()) == []


def test_books_in_the_folders_of_a_person_are_never_deleted(books: BooksAddon, browser: Browser, shelf: Path) -> None:  # fmt: skip
    reply = browser.post(f"{API}/book/remove", {"books": [number(books, "The Harbour")]})
    assert reply.status == 400 and "never deletes" in reply.json["error"]
    assert (shelf / "harbour.epub").exists()


def test_a_damaged_book_says_so_and_stops_nothing(books: BooksAddon, browser: Browser, shelf: Path) -> None:
    (shelf / "bad.epub").write_bytes(b"PK\x03\x04 nothing")
    scan(books)
    bad = books.library.show(number(books, "bad"))
    assert "damaged" in bad["broken"]
    job = finish(books.context._jobs, browser.post(f"{API}/open", {"id": bad["id"]}).json["job"]["id"])
    assert job.state == "failed" and "damaged" in job.error


# --- Reading ---


def test_a_book_is_prepared_once_and_then_opens_at_once(books: BooksAddon, browser: Browser) -> None:
    book = number(books, "The Harbour")
    assert "job" in browser.post(f"{API}/open", {"id": book}).json
    assert browser.get(f"{API}/section/{book}?at=0").status in {200, 409}
    told = opened(books, browser, book)
    assert told["text"] and [entry[1] for entry in told["contents"]] == ["The harbour", "The storm"]
    section = browser.get(f"{API}/section/{book}?at=0")
    assert section.json["content"][1]["r"][1] == {"x": "small", "i": 1}
    shown = browser.get(f"{API}/picture/{book}?key=1")
    assert shown.status == 200 and shown.body.startswith(b"\x89PNG")
    for bad in ("section/{}?at=2", "section/{}?at=-1", "picture/{}?key=../x", "picture/{}?key=9", "page/{}?at=0"):  # fmt: skip
        assert browser.get(f"{API}/{bad.format(book)}").status in {400, 404}, bad


def test_pages_of_a_comic_come_as_pictures(books: BooksAddon, browser: Browser) -> None:
    book = number(books, "comic")
    told = opened(books, browser, book)
    assert not told["text"] and told["sizes"] == [[20, 30], [20, 30]]
    assert browser.get(f"{API}/page/{book}?at=1&edge=900").status == 200
    assert browser.get(f"{API}/page/{book}?at=2&edge=900").status == 400


def test_the_place_is_remembered_and_the_time_counts(books: BooksAddon, browser: Browser) -> None:
    book = number(books, "The Harbour")
    told = opened(books, browser, book)
    letters = told["letters"]
    reply = browser.post(f"{API}/place", {"id": book, "section": 1, "letter": 10, "seconds": 60})
    assert reply.json == {
        "ok": True,
        "percent": round(100 * (letters[0] + 10) / sum(letters), 2),
        "status": "reading",
    }
    assert opened(books, browser, book)["at"] == {"section": 1, "letter": 10}
    # Nobody reads for a day at once, and no place is outside of the book.
    browser.post(f"{API}/place", {"id": book, "section": 1, "letter": 10, "seconds": 10**9})
    assert books.library.show(book)["seconds"] == 60 + 900
    for bad in ({"section": 2}, {"section": -1}, {"letter": -1}, {"section": True}, {"seconds": "x"}):
        assert browser.post(f"{API}/place", {"id": book, "section": 0, "letter": 0, "seconds": 0, **bad}).status == 400  # fmt: skip
    assert books.reading.streak() == 1 and books.reading.statistics("week")["seconds"] == 960
    browser.post(f"{API}/forget", {})
    assert books.reading.statistics("all")["seconds"] == 0
    assert opened(books, browser, book)["at"] == {"section": 1, "letter": 10}


def test_words_are_found_in_a_whole_book(books: BooksAddon, browser: Browser) -> None:
    book = number(books, "The Harbour")
    opened(books, browser, book)
    found = browser.get(f"{API}/find/{book}?words=BOAT").json
    assert [(hit["section"], hit["text"]) for hit in found["found"]] == [(0, "boat"), (1, "boat")]
    assert browser.get(f"{API}/find/{book}?words=b").status == 400


def test_status_days_and_the_goal_of_the_year(books: BooksAddon, browser: Browser) -> None:
    book, today = number(books, "The Lake"), books.library.today()
    browser.post(f"{API}/goal", {"books": 4})
    browser.post(f"{API}/book/judge", {"id": book, "status": "finished", "rating": 5})
    told = books.library.show(book)
    assert told["finished"] == [today.isoformat()] and books.reading.goal() == {"year": today.year, "goal": 4, "done": 1}  # fmt: skip
    # The same click twice is one time, and somebody can correct the days.
    browser.post(f"{API}/book/judge", {"id": book, "status": "finished"})
    assert books.reading.goal()["done"] == 1
    browser.post(f"{API}/book/judge", {"id": book, "finished": ["2020-02-03", "2020-02-03"], "started": "2020-01-01"})  # fmt: skip
    assert books.library.show(book)["finished"] == ["2020-02-03"] and books.reading.goal()["done"] == 0
    late = (today + timedelta(days=1)).isoformat()
    for bad in ({"finished": [late]}, {"started": "x"}, {"status": "burned"}, {"finished": "x"}):
        assert browser.post(f"{API}/book/judge", {"id": book, **bad}).status == 400
    assert books.library.show(book)["finished"] == ["2020-02-03"]
    assert browser.post(f"{API}/goal", {"books": -1}).status == 400


# --- Shelves and marks ---


def test_a_book_stands_on_many_shelves(books: BooksAddon, browser: Browser) -> None:
    harbour, lake = number(books, "The Harbour"), number(books, "The Lake")
    sea = browser.post(f"{API}/shelf/save", {"name": " By the  sea ", "books": [lake, harbour]}).json["id"]
    assert [book["id"] for book in browser.get(f"{API}/books?view=shelf&of={sea}&sort=own").json["books"]] == [lake, harbour]  # fmt: skip
    assert browser.get(f"{API}/books?view=shelf&of={sea}&sort=own&search=harb").json["total"] == 1
    assert browser.post(f"{API}/shelf/put", {"id": sea, "books": [lake]}).json["added"] == 0
    assert [one["name"] for one in books.library.show(lake)["shelves"]] == ["By the sea"]
    browser.post(f"{API}/shelf/take", {"id": sea, "books": [lake]})
    assert browser.get(f"{API}/shelves").json["shelves"][0]["books"] == 1
    browser.post(f"{API}/shelf/delete", {"id": sea})
    assert books.library.count() == 4 and browser.get(f"{API}/books?view=shelf&of={sea}").status == 404
    assert browser.post(f"{API}/shelf/save", {"name": "  "}).status == 400


def test_marks_become_a_note_and_a_card(books: BooksAddon, browser: Browser) -> None:
    book = number(books, "The Harbour")
    opened(books, browser, book)
    place = {"book": book, "section": 1, "start": 9, "finish": 13}
    mark = browser.post(f"{API}/mark/save", {**place, "kind": "highlight", "quote": "Wind *and* rain", "note": "Nice", "colour": "green"}).json["mark"]  # fmt: skip
    first = browser.post(f"{API}/mark/save", {"book": book, "kind": "bookmark", "section": 0, "start": 3}).json["mark"]  # fmt: skip
    again = browser.post(f"{API}/mark/save", {"book": book, "kind": "bookmark", "section": 0, "start": 3}).json["mark"]  # fmt: skip
    assert first["id"] == again["id"], "the same place is only marked once"
    changed = browser.post(f"{API}/mark/save", {"id": mark["id"], "note": "Very nice", "colour": "<b>"}).json["mark"]  # fmt: skip
    assert (changed["note"], changed["colour"], changed["quote"]) == (
        "Very nice",
        "yellow",
        "Wind *and* rain",
    )
    note = browser.get(f"{API}/note/{book}").json
    assert note["title"] == "The Harbour"
    assert "## The storm\n\n> Wind \\*and\\* rain\n\nVery nice" in note["text"]
    assert browser.get(f"{API}/marks?search=nice").json["total"] == 1
    cards = {"id": mark["id"], "to": "cards", "front": "What came?", "back": "Wind and rain"}
    assert browser.post(f"{API}/card", cards).json["added"] == 1
    assert browser.post(f"{API}/card", cards).json["same"] == 1
    assert browser.post(f"{API}/card", {**cards, "front": " "}).status == 400
    for bad in ({"start": 13}, {"section": -1}, {"finish": 10**6}, {"start": "0"}):
        assert browser.post(f"{API}/mark/save", {**place, "kind": "highlight", **bad}).status == 400, bad
    browser.post(f"{API}/mark/delete", {"id": mark["id"]})
    assert [one["id"] for one in browser.get(f"{API}/marks/{book}").json["marks"]] == [first["id"]]


# --- Other addons and people ---


def test_a_shared_shelf_brings_its_books_but_nothing_private(veil: Application, browser: Browser, books: BooksAddon) -> None:  # fmt: skip
    ben = invite(veil, browser, "Ben")
    lake = number(books, "The Lake")
    browser.post(f"{API}/book/judge", {"id": lake, "review": "My secret opinion"})
    sea = books.shelves.save(0, "By the sea")
    books.shelves.put(sea, [lake, number(books, "The Harbour")])
    given = {"addon": "books", "kind": "shelf", "item": str(sea), "people": {ben.id: "copy"}}
    assert browser.post("/api/shares/give", given).status == 200
    [offer] = ben.browser.get("/api/shares").json["got"]
    ben.browser.post("/api/shares/answer", {"id": offer["id"], "accept": True})
    shown = ben.browser.get(f"/api/shared/{offer['id']}")
    assert [file["name"] for file in shown.json["files"]] == ["Leo Sample – The Lake.fb2", "Ada Example – The Harbour.epub"]  # fmt: skip
    assert b"secret" not in shown.body
    assert ben.browser.get(f"{API}/book/{lake}").status == 404, "the Books of Ben has nothing"
    for _ in range(2):  # The second time, nothing is saved twice.
        job = finish(ben.space.jobs, ben.browser.post("/api/shared/keep", {"id": offer["id"]}).json["job"]["id"])  # fmt: skip
        assert job.state == "succeeded", job.error
        his = books_of(ben.space)
        assert his.library.count() == 2 and len(list(his.own_store().iterdir())) == 2
    assert his.library.show(number(his, "The Lake"))["review"] == ""


def test_books_can_be_used_elsewhere_and_found(books: BooksAddon, browser: Browser) -> None:
    listed = browser.get("/api/files?source=books&kinds=ebook&limit=10").json
    assert {item["name"] for item in listed["items"]} >= {"Ada Example – The Harbour.epub"}
    hits = browser.get("/api/search?text=harbour").json
    assert "book/" in str(hits)
    assert books.glance("reading") is None
    book = number(books, "The Harbour")
    opened(books, browser, book)
    browser.post(f"{API}/place", {"id": book, "section": 0, "letter": 20, "seconds": 120})
    glance = books.glance("reading")
    assert glance is not None and glance.path == f"read/{book}" and glance.part
    figures = books.figures()
    assert figures is not None and figures.media is not None and figures.media.files == 4


def test_added_books_can_go_into_a_backup(books: BooksAddon, tmp_path: Path) -> None:
    source = tmp_path / "new.epub"
    source.write_bytes(epub(title="Another one"))
    books.context.settings.set("folders", [])
    books.keep_copy("new.epub", source)
    storage = books.context.storage.parent
    files = Contents([AboutBooks], storage.parent, storage).files["books/books"]
    assert [name for name, _, _ in files.walk()] == ["files/books/books/new.epub"]
