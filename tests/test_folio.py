# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The library of Folio and its own files. Catalogs and extensions have their own tests."""

from __future__ import annotations

import io
import os
import shutil
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.comics import API, UPRIGHT, WIDE, cbz, chapters, choose, folio_of, info, pdf, pictures, scan, works
from tests.files import picture
from tests.helpers import Browser, finish
from veil.addons.folio.addon import FolioAddon
from veil.addons.folio.names import parse, reading_order
from veil.app import Application
from veil.core.errors import Problem
from veil.core.jobs import DISK_RESERVE


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    return folio_of(veil)


@pytest.fixture
def shelf(tmp_path: Path) -> Path:
    folder = tmp_path / "comics"
    folder.mkdir()
    return folder


# --- Names ---


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Moon Garden v01", ("Moon Garden", 1, None, "")),
        ("Moon Garden Vol. 2 Ch. 10.5 - The Well (2020) [Group]", ("Moon Garden", 2, 10.5, "The Well")),
        ("Moon_Garden_c003", ("Moon Garden", None, 3, "")),
        ("Moon Garden #004 (of 12)", ("Moon Garden", None, 4, "")),
        ("Chapter 12", ("", None, 12, "")),
        ("Volume 3", ("", 3, None, "")),
        ("007", ("", None, 7, "")),
        ("Area 51 - 003", ("Area 51", None, 3, "")),
        ("The Long Walk", ("The Long Walk", None, None, "The Long Walk")),
        ("(2020)", ("(2020)", None, None, "(2020)")),
    ],
)
def test_names_say_which_part_a_file_is(
    name: str, expected: tuple[str, float | None, float | None, str]
) -> None:
    found = parse(name)
    assert (found.series, found.volume, found.number, found.title) == expected


def test_long_names_cost_no_time() -> None:
    for text in ("(" * 5000, "1 " * 5000, "vol " * 5000, "c-" * 5000):
        parse(text)


def test_the_order_for_reading() -> None:
    def order(*items: tuple[float | None, float | None, str]) -> list[str]:
        return [items[at][2] for at in reading_order(items)]

    assert order((None, 10, "a"), (None, 9, "b"), (None, 9.5, "c")) == ["b", "c", "a"]
    assert order((2, 1, "a"), (1, 2, "b"), (1, 1, "c")) == ["c", "b", "a"]  # Each volume starts again.
    assert order((2, None, "a"), (1, None, "b")) == ["b", "a"]
    assert order((None, None, "page 10"), (None, 3, "page 9")) == ["page 9", "page 10"]


# --- Finding files ---


def test_the_library_follows_the_folders(folio: FolioAddon, shelf: Path) -> None:
    cbz(shelf / "Moon Garden" / "Moon Garden 10.cbz")
    cbz(shelf / "Moon Garden" / "Moon Garden 9.cbz")
    cbz(shelf / "Star Road" / "Volume 1" / "Chapter 1.cbz")
    cbz(shelf / "Star Road" / "Volume 2" / "Chapter 1.cbz")
    pictures(shelf / "Old Photos")
    pictures(shelf / "Rain" / "Chapter 1")
    pictures(shelf / "Rain" / "Chapter 2")
    (shelf / "Rain" / "cover.png").write_bytes(picture(1))
    pdf(shelf / "Manual.pdf")
    cbz(shelf / "Loose v01.zip")
    cbz(shelf / "Loose v02.cbz")
    (shelf / "notes.txt").write_text("nothing to read")
    cbz(shelf / ".hidden" / "Secret.cbz")
    choose(folio, shelf)

    assert sorted(works(folio)) == ["Loose", "Manual", "Moon Garden", "Old Photos", "Rain", "Star Road"]
    assert [chapter["number"] for chapter in chapters(folio, "Moon Garden")] == [9, 10]
    assert [(c["volume"], c["number"]) for c in chapters(folio, "Star Road")] == [(1, 1), (2, 1)]
    assert [chapter["volume"] for chapter in chapters(folio, "Loose")] == [1, 2]
    assert [chapter["pages"] for chapter in chapters(folio, "Rain")] == [3, 3]
    assert [chapter["pages"] for chapter in chapters(folio, "Manual")] == [3]
    assert scan(folio)["changed"] == 0  # Nothing is written again.


def test_a_file_says_what_it_is(folio: FolioAddon, shelf: Path) -> None:
    details = info(
        Series="Moon &amp; Garden", Title="The Well", Number="3", Volume="2019", Writer="A. Writer, B. Writer",
        Penciller="C. Artist", Summary="A story.", Genre="Fantasy, Drama", Manga="YesAndRightToLeft",
        AgeRating="Teen", Web="https://books.example/moon", LanguageISO="en",
    )  # fmt: skip
    cbz(shelf / "mg" / "x.cbz", details=details)
    cbz(
        shelf / "evil" / "x.cbz",
        details=b'<!DOCTYPE a [<!ENTITY b "c">]><ComicInfo><Series>&b;</Series></ComicInfo>',
    )
    cbz(shelf / "broken" / "x.cbz", details=b"<ComicInfo><Series>")
    choose(folio, shelf)
    work = folio.desk.library.show(works(folio)["Moon & Garden"]["id"])
    assert work["people"] == ["A. Writer", "B. Writer", "C. Artist"]
    assert (work["tags"], work["about"], work["mode"]) == (["Fantasy", "Drama"], "A story.", "rtl")
    assert (work["link"], work["rating"]) == ("https://books.example/moon", 1)
    (chapter,) = work["list"]
    assert (chapter["title"], chapter["number"], chapter["volume"], chapter["language"]) == (
        "The Well",
        3,
        None,
        "en",
    )
    assert {"evil", "broken"} < set(works(folio))  # Their files can still be read.
    assert works(folio, search="fantasy writer") == works(folio, search="moon")


def test_a_moved_file_keeps_its_place(folio: FolioAddon, shelf: Path) -> None:
    file = cbz(shelf / "Moon" / "1.cbz")
    cbz(shelf / "Moon" / "2.cbz", [UPRIGHT] * 5)
    choose(folio, shelf)
    (first, _) = chapters(folio, "Moon")
    folio.desk.library.progress(first["id"], 1)
    folio.desk.library.mark(first["id"], 1, "here")
    (shelf / "Sun").mkdir()
    file.rename(shelf / "Sun" / "One.cbz")
    scan(folio)
    (moved,) = chapters(folio, "Sun")
    assert (moved["id"], moved["page"]) == (first["id"], 1)
    assert [mark["note"] for mark in folio.desk.library.all_marks()] == ["here"]
    assert len(chapters(folio, "Moon")) == 1


def test_what_was_read_is_remembered_when_a_file_comes_back(
    folio: FolioAddon, shelf: Path, tmp_path: Path
) -> None:
    cbz(shelf / "Moon" / "1.cbz")
    choose(folio, shelf)
    (chapter,) = chapters(folio, "Moon")
    folio.desk.library.progress(chapter["id"], 2)
    away = tmp_path / "away"
    shutil.move(shelf / "Moon", away)
    scan(folio)
    assert works(folio) == {}
    with pytest.raises(Problem, match="no longer there"):
        folio.desk.library.chapter(chapter["id"])
    shutil.move(away, shelf / "Moon")
    scan(folio)
    (back,) = chapters(folio, "Moon")
    assert (back["id"], back["read"]) == (chapter["id"], True)


def test_a_folder_that_is_not_chosen_any_more(folio: FolioAddon, shelf: Path, tmp_path: Path) -> None:
    cbz(shelf / "Moon" / "1.cbz")
    other = cbz(tmp_path / "other" / "Sun" / "1.cbz").parent.parent
    choose(folio, shelf, other)
    assert sorted(works(folio)) == ["Moon", "Sun"]
    choose(folio, other)
    assert sorted(works(folio)) == ["Sun"]


@pytest.mark.skipif(os.name == "nt", reason="needs rights on Windows")
def test_links_never_lead_out_of_the_folder(folio: FolioAddon, shelf: Path, tmp_path: Path) -> None:
    secret = cbz(tmp_path / "private" / "Secret" / "1.cbz")
    (shelf / "Linked").symlink_to(secret.parent, target_is_directory=True)
    (shelf / "Linked.cbz").symlink_to(secret)
    folder = pictures(shelf / "Photos", 2)
    (folder / "3.png").symlink_to(pictures(tmp_path / "private" / "own") / "1.png")
    choose(folio, shelf)
    assert list(works(folio)) == ["Photos"]
    assert chapters(folio, "Photos")[0]["pages"] == 2


# --- Reading ---


def opened(browser: Browser, chapter: int) -> dict[str, Any]:
    reply = browser.get(f"{API}open/{chapter}")
    assert reply.status == 200, reply.json
    return dict(reply.json)


def test_pages_arrive_in_order_and_as_they_are(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    cbz(shelf / "Moon" / "1.cbz", [UPRIGHT] * 9 + [WIDE] + [UPRIGHT] * 2)
    cbz(shelf / "Moon" / "2.cbz")
    choose(folio, shelf)
    first, second = chapters(folio, "Moon")
    book = opened(browser, first["id"])
    assert book["sizes"][9] == list(WIDE)
    assert book["sizes"][0] == list(UPRIGHT)
    assert book["previous"] is None
    assert book["next"]["id"] == second["id"]
    page = browser.get(f"{API}page/{first['id']}?at=9")
    assert page.body == picture(10, *WIDE)
    assert page.headers["Content-Type"] == "image/png"
    small = browser.get(f"{API}page/{first['id']}?at=0&edge=320")
    assert small.status == 200
    assert browser.get(f"{API}page/{first['id']}?at=12").status == 400
    assert browser.get(f"{API}page/{first['id']}?at=-1").status == 400
    assert browser.get(f"{API}page/999999?at=0").status == 404
    cover = browser.get(works(folio)["Moon"]["cover"])
    assert (cover.status, cover.headers["Content-Type"]) == (200, "image/webp")


def test_all_kinds_of_books(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    pdf(shelf / "Manual.pdf", title="The Manual")
    pictures(shelf / "Photos")
    choose(folio, shelf)
    (manual,) = chapters(folio, "The Manual")
    book = opened(browser, manual["id"])
    assert book["sizes"] == [[1650, 2200]] * 3
    page = browser.get(f"{API}page/{manual['id']}?at=2&edge=1200")
    assert page.headers["Content-Type"] == "image/jpeg"
    with Image.open(io.BytesIO(page.body)) as image:
        assert image.size == (900, 1200)
        red, _, blue = image.convert("RGB").getpixel((400, 900))  # type: ignore[misc]
        assert red < 100 < blue  # The rectangle was drawn.
    (photos,) = chapters(folio, "Photos")
    assert browser.get(f"{API}page/{photos['id']}?at=0").body == picture(1, *UPRIGHT)


def test_large_pages_are_made_smaller_on_request(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    cbz(shelf / "Big" / "1.cbz", [(1000, 1500)])
    choose(folio, shelf)
    (chapter,) = chapters(folio, "Big")
    page = browser.get(f"{API}page/{chapter['id']}?at=0&edge=1200")
    with Image.open(io.BytesIO(page.body)) as image:
        assert (image.format, image.size) == ("WEBP", (800, 1200))


def test_the_place_is_shared_by_all_devices(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    cbz(shelf / "Moon" / "1.cbz")
    cbz(shelf / "Moon" / "2.cbz")
    choose(folio, shelf)
    first, second = chapters(folio, "Moon")
    overview = browser.get(f"{API}overview").json
    assert (overview["unfinished"], overview["total"]) == ([], 1)
    assert browser.post(f"{API}progress", {"id": first["id"], "page": 1}).json == {
        "ok": True,
        "page": 1,
        "read": False,
    }
    (item,) = browser.get(f"{API}overview").json["unfinished"]
    assert (item["chapter"]["id"], item["chapter"]["page"], item["status"]) == (first["id"], 1, "reading")
    assert browser.post(f"{API}progress", {"id": first["id"], "page": 99}).json == {
        "ok": True,
        "page": 2,
        "read": True,
    }
    (item,) = browser.get(f"{API}overview").json["unfinished"]
    assert item["chapter"]["id"] == second["id"]  # The next one.
    assert works(folio)["Moon"]["unread"] == 1
    browser.post(f"{API}progress", {"id": second["id"], "page": 2})
    assert browser.get(f"{API}overview").json["unfinished"] == []
    assert works(folio, unread=True) == {}
    history = browser.get(f"{API}history").json["items"]
    assert [entry["chapter"]["id"] for entry in history] == [second["id"], first["id"]]
    browser.post(f"{API}read", {"ids": [first["id"], second["id"]], "read": False})
    assert works(folio)["Moon"]["unread"] == 2
    browser.post(f"{API}forget", {"ids": [second["id"]]})
    assert [entry["chapter"]["id"] for entry in browser.get(f"{API}history").json["items"]] == [first["id"]]
    browser.post(f"{API}forget", {"all": True})
    assert browser.get(f"{API}history").json["items"] == []


def test_shelves_statuses_and_notes(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    for name in ("Moon", "Sun", "Rain"):
        cbz(shelf / name / "1.cbz")
    choose(folio, shelf)
    moon = works(folio)["Moon"]["id"]
    best = browser.post(f"{API}shelf", {"name": "  The   best "}).json["id"]
    later = browser.post(f"{API}shelf", {"name": "Later"}).json["id"]
    assert browser.post(f"{API}shelf", {"name": "the BEST"}).status == 400
    assert browser.post(f"{API}shelf", {"name": " "}).status == 400
    change = {
        "id": moon,
        "status": "completed",
        "notes": "Read again!",
        "shelves": [best, 12345],
        "mode": "strip",
    }
    assert browser.post(f"{API}work", change).status == 200
    show = browser.get(f"{API}work/{moon}").json
    assert (show["status"], show["notes"], show["shelves"], show["mode"]) == (
        "completed", "Read again!", [best], "strip",
    )  # fmt: skip
    assert browser.post(f"{API}work", {"id": moon, "status": "nonsense"}).status == 400
    assert browser.post(f"{API}work", {"id": 999, "status": "reading"}).status == 404
    assert list(works(folio, shelf=best)) == list(works(folio, status="completed")) == ["Moon"]
    browser.post(f"{API}shelf-order", {"shelves": [later, best]})
    browser.post(f"{API}shelf", {"id": best, "name": "Favourites"})
    overview = browser.get(f"{API}overview").json
    assert [(item["name"], item["works"]) for item in overview["shelves"]] == [
        ("Later", 0),
        ("Favourites", 1),
    ]
    assert overview["statuses"] == {"completed": 1}
    browser.post(f"{API}shelf-remove", {"id": best})
    assert browser.get(f"{API}work/{moon}").json["shelves"] == []
    assert len(works(folio)) == 3


def test_bookmarks(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    cbz(shelf / "Moon" / "1.cbz")
    choose(folio, shelf)
    (chapter,) = chapters(folio, "Moon")
    assert browser.post(f"{API}mark", {"id": chapter["id"], "page": 1, "note": "Look"}).json["marks"] == [
        {"page": 1, "note": "Look"}
    ]
    browser.post(f"{API}mark", {"id": chapter["id"], "page": 1, "note": "Look again"})
    assert browser.post(f"{API}mark", {"id": chapter["id"], "page": 3, "note": ""}).status == 400
    (mark,) = browser.get(f"{API}marks").json["items"]
    assert (mark["title"], mark["mark"], mark["note"]) == ("Moon", 1, "Look again")
    assert browser.post(f"{API}mark", {"id": chapter["id"], "page": 1, "note": None}).json == {
        "ok": True,
        "marks": [],
    }


# --- Hostile and broken files ---


def zip_with(path: Path, name: str, data: bytes, **options: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED, **options)
    return path


def bomb(width: int, height: int) -> bytes:
    """A small PNG that says it is huge."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0" * 1000))
        + chunk(b"IEND", b"")
    )


def test_bad_files_are_named_and_hurt_nobody(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    (shelf / "text").mkdir()
    (shelf / "text" / "1.cbz").write_bytes(b"this is no archive")
    (shelf / "nopdf").mkdir()
    (shelf / "nopdf" / "1.pdf").write_bytes(b"%PDF-1.4 but nothing else")
    cut = cbz(shelf / "cut" / "1.cbz")
    cut.write_bytes(cut.read_bytes()[:-60])
    zip_with(shelf / "empty" / "1.cbz", "readme.txt", b"no pages")
    zip_with(shelf / "large" / "1.cbz", "1.png", picture(1) + b"\0" * (65 * 1024**2))
    zip_with(shelf / "huge" / "1.cbz", "1.png", bomb(60_000, 60_000))
    zip_with(shelf / "vector" / "1.cbz", "1.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>")
    cbz(shelf / "good" / "1.cbz")
    choose(folio, shelf)
    problems = {title: chapters(folio, title)[0]["problem"] for title in works(folio)}
    assert "damaged" in problems["text"]
    assert "damaged" in problems["nopdf"]
    assert "damaged" in problems["cut"]
    assert "no pages" in problems["empty"]
    assert problems["good"] == ""
    for title in ("large", "huge", "vector"):  # The book can be opened, but not this page.
        reply = browser.get(f"{API}page/{chapters(folio, title)[0]['id']}?at=0")
        assert reply.status == 400, title
        assert "PNG" not in reply.json["error"]
        assert browser.get(works(folio)[title]["cover"]).status in {400, 404}
    assert browser.get(f"{API}page/{chapters(folio, 'good')[0]['id']}?at=0").status == 200


def test_names_inside_of_a_book_are_never_used_as_paths(
    folio: FolioAddon, browser: Browser, shelf: Path
) -> None:
    outside = shelf.parent / "outside.png"
    names = ("../outside.png", "../../outside.png", str(outside), "C:\\outside.png", "\\\\host\\share\\1.png")
    cbz(shelf / "Slip" / "1.cbz", [], more={name: picture(at) for at, name in enumerate(names)})
    choose(folio, shelf)
    (chapter,) = chapters(folio, "Slip")
    assert chapter["pages"] == 3  # Names with ".." are not even listed.
    pages = {browser.get(f"{API}page/{chapter['id']}?at={at}").body for at in range(3)}
    assert pages == {picture(at) for at in (2, 3, 4)}
    assert not outside.exists()
    before = {path for path in shelf.parent.rglob("*") if path.suffix == ".png"}
    assert before == set()  # Nothing was unpacked anywhere.


def test_an_archive_with_far_too_many_files(folio: FolioAddon, shelf: Path) -> None:
    (shelf / "Many").mkdir()
    with zipfile.ZipFile(shelf / "Many" / "1.cbz", "w") as archive:
        for number in range(20_001):
            archive.writestr(f"{number}.txt", b"")
    choose(folio, shelf)
    assert "too many" in chapters(folio, "Many")[0]["problem"]


def test_a_locked_pdf_is_explained(folio: FolioAddon, shelf: Path) -> None:
    locked = pdf(shelf / "Locked.pdf").read_bytes()
    encryption = b"<< /Filter /Standard /V 1 /R 2 /P -44 /O <" + b"41" * 32 + b"> /U <" + b"42" * 32 + b"> >>"
    (shelf / "Locked.pdf").write_bytes(
        locked.replace(b"/Info 3 0 R", b"/Info 3 0 R /ID [<00><00>] /Encrypt " + encryption)
    )
    choose(folio, shelf)
    assert "password" in chapters(folio, "Locked")[0]["problem"]


# --- Files that are handed over ---


def send(browser: Browser, name: str, data: bytes) -> str:
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": name}
    reply = browser.send("POST", "/api/files/upload", data, headers)
    assert reply.status == 200, reply.json
    return str(reply.json["file"]["ref"])


def take(veil: Application, browser: Browser, *refs: str) -> Any:
    reply = browser.post(f"{API}take", {"files": refs})
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


def test_files_from_a_phone_get_a_place_in_folio(
    veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path
) -> None:
    first = cbz(tmp_path / "a.cbz", details=info(Series="Moon", Number="1")).read_bytes()
    second = cbz(tmp_path / "b.cbz", [UPRIGHT] * 4).read_bytes()
    job = take(veil, browser, send(browser, "Moon%201.cbz", first), send(browser, "Moon%202.cbz", second))
    assert (job.state, job.result["failed"]) == ("succeeded", 0)
    assert job.result["work"] == works(folio)["Moon"]["id"]
    one, two = chapters(folio, "Moon")
    assert (one["pages"], two["pages"]) == (3, 4)
    assert browser.get(f"{API}page/{two['id']}?at=3").body == picture(4, *UPRIGHT)
    stored = list(folio.context.storage.iterdir())
    assert len(stored) == 2
    assert all(len(path.name) == 32 for path in stored)  # Names of people's files are not on the disk.
    # The same name again replaces the file and keeps the place.
    folio.desk.library.progress(two["id"], 1)
    take(veil, browser, send(browser, "Moon%202.cbz", first))
    assert chapters(folio, "Moon")[1]["page"] == 1
    assert len(list(folio.context.storage.iterdir())) == 2
    assert browser.post(f"{API}delete", {"ids": [one["id"], two["id"]]}).json == {"ok": True, "count": 2}
    assert list(folio.context.storage.iterdir()) == []
    assert works(folio) == {}


def test_only_books_can_be_handed_over(veil: Application, folio: FolioAddon, browser: Browser) -> None:
    assert browser.post(f"{API}take", {"files": [send(browser, "a.txt", b"text")]}).status == 400
    job = take(veil, browser, send(browser, "a.cbz", b"no archive"))
    assert (job.state, "damaged" in job.error) == ("failed", True)
    assert list(folio.context.storage.iterdir()) == []


def test_a_full_disk_or_folio_takes_nothing(
    veil: Application, folio: FolioAddon, browser: Browser, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = cbz(tmp_path / "a.cbz").read_bytes()
    first, second = send(browser, "a.cbz", data), send(browser, "b.cbz", data)
    monkeypatch.setattr(folio.desk.store, "_capacity", lambda: 100)
    assert "not enough room left in Folio" in take(veil, browser, first).error
    monkeypatch.setattr(folio.desk.store, "_capacity", lambda: 10**12)
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(
        "veil.addons.folio.store.shutil.disk_usage",
        lambda path: usage._replace(free=DISK_RESERVE + 10),
    )
    folio.context._jobs._free_space = lambda path: 10**12
    assert "free disk space" in take(veil, browser, second).error
    assert list(folio.context.storage.iterdir()) == []


def test_files_in_the_folders_are_never_deleted(folio: FolioAddon, browser: Browser, shelf: Path) -> None:
    file = cbz(shelf / "Moon" / "1.cbz")
    before = file.read_bytes()
    choose(folio, shelf)
    (chapter,) = chapters(folio, "Moon")
    assert browser.post(f"{API}delete", {"ids": [chapter["id"]]}).json == {"ok": True, "count": 0}
    assert file.read_bytes() == before
    assert len(chapters(folio, "Moon")) == 1


def test_leftovers_are_cleaned_up(folio: FolioAddon, tmp_path: Path) -> None:
    store, storage = folio.desk.store, folio.context.storage
    file = store.add(cbz(tmp_path / "a.cbz"), "zip")
    folio.context.database.write("INSERT INTO folio_files VALUES ('ab', 'zip', 5, 'arriving', 0)")
    store.tidy()  # The first file is new: its chapter is about to be written.
    assert [path.name for path in storage.iterdir()] == [file]
    folio.context.database.write("UPDATE folio_files SET created = 0")
    store.tidy()
    assert list(storage.iterdir()) == []
    assert store.used() == 0


def test_every_address_needs_a_login(server: Browser) -> None:
    for path in ("overview", "works", "work/1", "open/1", "page/1", "cover/1", "marks", "history"):
        assert server.get(f"{API}{path}").status == 401, path
    for path in ("work", "read", "progress", "shelf", "mark", "forget", "scan", "take", "delete"):
        assert server.post(f"{API}{path}", {}).status in {401, 403}, path
