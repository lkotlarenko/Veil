# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Going through the folders of the Gallery, making new ones, and moving files between them."""

from __future__ import annotations

import errno
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from veil.addons.gallery import changes, explorer, places
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.gallery.choice import SHOWN
from veil.addons.gallery.index import FROM_WEB, MediaIndex
from veil.addons.gallery.tables import INDEX, LIBRARY, PLACES, SAVED
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.job import FAILED, SUCCEEDED, Job
from veil.core.subtitles import neighbours as neighbours_of
from veil.security.paths import exact_folder, make_folder, portable_name

BASE = "/api/addons/gallery/"
needs_links = pytest.mark.skipif(os.name == "nt", reason="needs a special right on Windows")


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    """A folder with others inside: Trips/Porto/Night, Trips/Oslo, and the empty Later."""
    root = gallery.context.folders("folders")[0]
    for number, name in enumerate(
        ("a.png", "Trips/b.png", "Trips/Porto/c.png", "Trips/Porto/Night/d.png", "Trips/Porto/Night/film.mp4", "Trips/Oslo/e.png")
    ):  # fmt: skip
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(picture(number))
    (root / "Later").mkdir()
    (root / ".hidden").mkdir()
    (root / ".hidden" / "x.png").write_bytes(picture(9))
    scan(gallery)
    return root


def scan(gallery: GalleryAddon) -> dict[str, int]:
    return gallery.index.scan(lambda: None, lambda seen: None)


def place(gallery: GalleryAddon, directory: str) -> int:
    rows = gallery.context.database.read("SELECT id FROM gallery_places WHERE directory = ?", directory)
    return int(rows[0]["id"]) if rows else 0


def look(browser: Browser, at: int = 0, **more: Any) -> dict[str, Any]:
    """Open a folder like the page does, and add the names of what is in it."""
    reply = browser.post(f"{BASE}browse", {"place": at, "view": "folders", **more})
    if reply.status != 200:
        return {"status": reply.status, **reply.json}
    shown = reply.json
    items = browser.get(f"{BASE}items?list={shown['list']}").json["items"]
    folders = browser.get(
        f"{BASE}folders?place={shown['place']['id']}&covers=1&kind={more.get('kind', '')}"
    ).json["folders"]
    return {
        **shown, "files": sorted(item["name"] for item in items),
        "inside": {folder["name"]: folder["count"] for folder in folders} if shown["folders"] else {},
        "way": [crumb["name"] for crumb in shown["place"]["trail"]],
    }  # fmt: skip


def new(browser: Browser, at: int, name: Any) -> Any:
    return browser.post(f"{BASE}folders/new", {"place": at, "name": name})


def move(browser: Browser, gallery: GalleryAddon, ids: list[int], to: int, **more: Any) -> Job:
    reply = browser.post(f"{BASE}move", {"ids": ids, "place": to, **more})
    assert reply.status == 200, reply.json
    return finish(gallery.context._jobs, reply.json["job"]["id"])


def number(gallery: GalleryAddon, name: str) -> int:
    items = gallery.index.describe(gallery.index.find())
    return next(int(item["id"]) for item in items if item and item["name"] == name)


def names(folder: Path) -> list[str]:
    """Exactly as they are written, also where a system does not care."""
    return [path.name for path in folder.iterdir()]


def tree(root: Path) -> set[str]:
    """Everything below, but not what Veil keeps in its own folder for a while."""
    return {
        path.relative_to(root).as_posix() for path in root.rglob("*") if root / "veil" not in path.parents
    }


# --- Looking ---


def test_folders_are_shown_one_by_one(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    top = look(browser)  # A single folder is open at once.
    assert (top["files"], top["way"]) == (["a.png"], ["media"])
    assert top["inside"] == {"Later": 0, "Trips": 5}, "nothing hidden, and everything below is counted"
    trips = look(browser, place(gallery, "Trips"))
    assert (trips["files"], trips["inside"]) == (["b.png"], {"Oslo": 1, "Porto": 3})
    night = look(browser, place(gallery, "Trips/Porto/Night"))
    assert night["way"] == ["media", "Trips", "Porto", "Night"] and night["inside"] == {}
    assert night["files"] == ["d.png", "film.mp4"]
    # All items at once, below any folder.
    flat = look(browser, place(gallery, "Trips"), view="")
    assert flat["files"] == ["b.png", "c.png", "d.png", "e.png", "film.mp4"] and flat["folders"] == 0
    assert str(media.parent) not in str([top, trips, night, flat])


def test_going_back_finds_the_folder_again(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    for name, at in (("Trips/Oslo", 0), ("Trips/Porto", 1), ("Later", -1)):
        assert look(browser, place(gallery, "Trips"), **{"from": place(gallery, name)})["at"] == at


def test_a_search_covers_the_folders_inside(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    trips = place(gallery, "Trips")
    found = look(browser, trips, search="png")
    assert found["files"] == ["b.png", "c.png", "d.png", "e.png"] and found["deep"] and not found["folders"]
    assert look(browser, trips, kind="video")["inside"] == {"Oslo": 0, "Porto": 1}, "the cards count the same"
    browser.post(f"{BASE}mark", {"ids": [number(gallery, "d.png"), number(gallery, "a.png")], "stars": 4})
    assert look(browser, trips, stars=3)["files"] == ["d.png"]


def test_several_folders_and_links_have_a_page_above(browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    second = media.with_name("Phone")
    second.mkdir()
    gallery.context.settings.set("folders", [str(media), str(second)])
    gallery.context.database.write(
        "INSERT INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
        " VALUES (0, 'a.example/1/cat.png', 'a.example', 'cat', 'cat', 'image/png', 1, 1)"
    )
    top = look(browser)
    assert top["inside"] == {"media": 6, "Phone": 0, "From the web": 1} and top["files"] == []
    assert look(browser, FROM_WEB)["files"] == ["cat.png"]
    assert look(browser, place(gallery, "Trips"))["way"] == ["All folders", "media", "Trips"]


def test_cards_have_up_to_four_pictures(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    for count in range(5):
        (media / "Later" / f"{count}.png").write_bytes(picture(count))
    (media / "Trips/Oslo/broken.png").write_bytes(b"no")
    scan(gallery)
    broken = number(gallery, "broken.png")
    gallery.index.mark_broken(broken, gallery.index.content(broken))
    later, trips = browser.get(f"{BASE}folders?place={place(gallery, '')}&covers=1").json["folders"]
    assert len(later["covers"]) == places.COVERS and trips["inside"] and not later["inside"]
    assert browser.get(later["covers"][0]).status == 200
    (oslo, _porto) = browser.get(f"{BASE}folders?place={place(gallery, 'Trips')}&covers=1").json["folders"]
    assert len(oslo["covers"]) == 1, "a broken picture is no cover"
    assert "covers" not in browser.get(f"{BASE}folders").json["folders"][0], "the tree needs none"


def test_long_lists_of_folders_come_in_parts(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    for count in range(230):
        (media / "Later" / f"Day {count}").mkdir()
    scan(gallery)
    address = f"{BASE}folders?place={place(gallery, 'Later')}"
    first, rest = browser.get(f"{address}&limit=9999").json, browser.get(f"{address}&from=200").json
    assert first["count"] == 230 and len(first["folders"]) == explorer.MAX_PAGE and len(rest["folders"]) == 30
    assert [folder["name"] for folder in first["folders"][:11]][-2:] == ["Day 9", "Day 10"]


# --- What changes on the disk ---


def test_folders_come_and_go_with_the_next_search(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    porto = place(gallery, "Trips/Porto")
    (media / "Later").rmdir()
    (media / "New" / "Inside").mkdir(parents=True)
    assert scan(gallery) == {"files": 6, "changed": 0, "folders": 3}
    assert look(browser)["inside"] == {"New": 0, "Trips": 5}
    assert place(gallery, "Trips/Porto") == porto, "a folder keeps its number"
    assert scan(gallery)["folders"] == 0


def test_a_folder_that_vanished_is_explained(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    later = place(gallery, "Later")
    (media / "Later").rmdir()
    gone = look(browser, later)
    assert (gone["status"], gone["code"]) == (404, "folder_gone")
    # The next page looks at once, if a search is not running already.
    wait_for(lambda: "Later" not in look(browser)["inside"])
    assert look(browser, later)["status"] == 404


def test_a_drive_that_is_away_keeps_its_folders(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    trips = place(gallery, "Trips")
    away = media.with_name("away")
    media.rename(away)
    assert "drive" in look(browser, trips)["error"]
    scan(gallery)
    away.rename(media)
    assert look(browser, trips)["files"] == ["b.png"]


def test_a_file_in_a_folder_made_during_a_search_stays(gallery: GalleryAddon, media: Path) -> None:
    """The search has read the outer folder already when somebody makes one in it and moves a file there."""
    once: list[int] = []

    def progress(seen: int) -> None:
        if not once:
            once.append(seen)
            (media / "Fresh").mkdir()
            (media / "Fresh" / "new.png").write_bytes(b"x")
            gallery.index.add(media, [media / "Fresh" / "new.png"])

    gallery.index.scan(lambda: None, progress)
    assert number(gallery, "new.png") and place(gallery, "Fresh")


def test_very_many_folders_without_files_are_left_out(gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(places, "MAX_PLACES", 5)
    scan(gallery)
    known = {
        row["directory"] for row in gallery.context.database.read("SELECT directory FROM gallery_places")
    }
    assert known == {"", "Trips", "Trips/Porto", "Trips/Porto/Night", "Trips/Oslo"}


# --- New folders ---


def test_a_new_folder_is_there_at_once(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    trips = place(gallery, "Trips")
    made = new(browser, trips, "  Café 2024 ").json
    assert made["name"] == "Café 2024" and (media / "Trips" / "Café 2024").is_dir()
    assert look(browser, trips)["inside"] == {"Café 2024": 0, "Oslo": 1, "Porto": 3}
    assert look(browser, made["id"])["way"] == ["media", "Trips", "Café 2024"]
    # Taking it back only works while it is empty.
    assert browser.post(f"{BASE}folders/remove", {"place": made["id"]}).status == 200
    assert not (media / "Trips" / "Café 2024").exists()
    for full in (trips, place(gallery, ""), 0, -1, 10**8):
        assert browser.post(f"{BASE}folders/remove", {"place": full}).status in {400, 404}
    assert (media / "Trips" / "b.png").exists()


BAD = [
    "..", ".", "../x", "..\\x", "a/b", "a\\b", "/etc", "\\\\server\\share", "//server/share", "C:", "C:\\x", "c:x", "~/x", ".hidden",
    ".veil-deleted", "con", "NUL", "Aux.txt", "com1", "LPT9.x", "COM\u00b9", "CONIN$", "con .txt", "name.", "x:stream", "a?", "a*", "a<b", "a|b",
    'a"b', "a\nb", "a\x00b", "a\x1fb", "a\x7fb", "a\u0085b", "a\u202eb", "a" * 101, "", "   ", None, 7, ["x"],
]  # fmt: skip


@pytest.mark.parametrize("name", BAD)
def test_names_that_lead_elsewhere_or_break_a_system_are_refused(
    browser: Browser, gallery: GalleryAddon, media: Path, name: Any
) -> None:
    before = tree(media.parent)
    reply = new(browser, place(gallery, "Trips"), name)
    assert reply.status == 400
    if isinstance(name, str) and name.strip():
        assert reply.json["error"] == explorer.BAD_NAME, "people learn what is wrong with the name"
    assert tree(media.parent) == before


@pytest.mark.parametrize("name", ["name ", " name", "name.", "con", "a/b", "a\ud800b"])
def test_the_strict_check_stands_alone(tmp_path: Path, name: str) -> None:
    """Spaces at the ends are taken away before. Nobody else gets them through either."""
    assert not portable_name(name)
    with pytest.raises(OSError, match="not a folder for this"):
        make_folder(tmp_path, "", name)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["Trips", "trips", "TRIPS", "A.PNG", "CAFE\u0301"])
def test_a_name_that_some_system_takes_for_another_is_refused(
    browser: Browser, gallery: GalleryAddon, media: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (media / "caf\u00e9").mkdir()
    made: list[Path] = []
    real = Path.mkdir

    def mkdir(self: Path, *args: Any, **options: Any) -> None:
        made.append(self)
        real(self, *args, **options)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    before = tree(media)
    reply = new(browser, place(gallery, ""), name)
    assert (reply.status, reply.json["error"]) == (400, explorer.TAKEN) and tree(media) == before
    assert media / name not in made, "not even for a moment"


@pytest.mark.parametrize("at", ["../x", "Trips", "/etc", "\\\\server\\x", None, 0, -1, 10**8, 2**70, [1]])
def test_only_numbers_of_folders_are_understood(browser: Browser, gallery: GalleryAddon, media: Path, at: Any) -> None:  # fmt: skip
    before = tree(media.parent)
    assert browser.post(f"{BASE}folders/new", {"place": at, "name": "x"}).status in {400, 404}
    assert browser.post(f"{BASE}move", {"ids": [number(gallery, "a.png")], "place": at}).status in {400, 404}
    assert tree(media.parent) == before


@needs_links
@pytest.mark.parametrize("to", ["outside", "media/Later"])
def test_a_folder_that_became_a_link_is_never_used(
    browser: Browser, gallery: GalleryAddon, media: Path, to: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also a link to another place in the same folder: what the page shows would not be where files go."""
    monkeypatch.setattr(gallery, "start_scan", lambda **_: {})  # Nobody has noticed the change yet.
    oslo = place(gallery, "Trips/Oslo")
    (media.parent / "outside").mkdir()
    (media / "Trips/Oslo").rename(media.parent / "old")
    (media / "Trips/Oslo").symlink_to(media.parent / to, target_is_directory=True)
    before = tree(media.parent)
    assert new(browser, oslo, "x").status == 404 and look(browser, oslo)["status"] == 404
    assert browser.post(f"{BASE}move", {"ids": [number(gallery, "a.png")], "place": oslo}).status == 404
    assert browser.post(f"{BASE}folders/remove", {"place": oslo}).status == 404
    assert tree(media.parent) == before
    scan(gallery)
    assert place(gallery, "Trips/Oslo") == 0


@pytest.mark.parametrize("directory", ["..", "../outside", "Trips/../../outside", "/etc", "C:\\x", "\\\\server\\x"])  # fmt: skip
def test_a_place_that_somebody_wrote_into_the_database_leads_nowhere(
    browser: Browser, gallery: GalleryAddon, media: Path, directory: str
) -> None:
    """A backup can bring such rows."""
    (media.parent / "outside").mkdir()
    folder = next(iter(gallery.index.folders()))
    gallery.context.database.write(
        "INSERT INTO gallery_places (id, folder, directory, parent) VALUES (900, ?, ?, '')", folder, directory
    )
    before = tree(media.parent)
    assert exact_folder(media, directory) is None
    assert look(browser, 900)["status"] == 404 and new(browser, 900, "x").status == 404
    assert browser.post(f"{BASE}move", {"ids": [number(gallery, "a.png")], "place": 900}).status == 404
    assert tree(media.parent) == before


Swap = Callable[[], None]


@pytest.fixture
def swap(media: Path) -> Swap:
    """What another program could do at the worst moment: put a link in place of Trips/Oslo."""
    (media.parent / "outside").mkdir()

    def work() -> None:
        if not (media.parent / "old").exists():
            (media / "Trips/Oslo").rename(media.parent / "old")
            (media / "Trips/Oslo").symlink_to(media.parent / "outside", target_is_directory=True)

    return work


@needs_links
def test_a_link_that_appears_while_a_folder_is_made(browser: Browser, gallery: GalleryAddon, media: Path, swap: Swap,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    real = Path.mkdir

    def mkdir(self: Path, *args: Any, **options: Any) -> None:
        if self.name == "x":
            swap()
        real(self, *args, **options)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    assert new(browser, place(gallery, "Trips/Oslo"), "x").status == 400
    assert not list((media.parent / "outside").iterdir())


@pytest.mark.skipif(os.name == "nt", reason="there, both names are the same folder")
def test_two_programs_make_nearly_the_same_folder(browser: Browser, gallery: GalleryAddon, media: Path,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    real = Path.mkdir

    def mkdir(self: Path, *args: Any, **options: Any) -> None:
        if self.name == "Beach":
            real(self.with_name("beach"))
        real(self, *args, **options)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    assert new(browser, place(gallery, "Trips"), "Beach").json["error"] == explorer.TAKEN
    assert (media / "Trips/beach").is_dir() and "Beach" not in names(media / "Trips")


@needs_links
def test_a_link_that_appears_while_files_move(browser: Browser, gallery: GalleryAddon, media: Path, swap: Swap,
                                              monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    real = neighbours_of

    def neighbours(path: Path, root: Path) -> Any:
        swap()  # The folder was checked when the task began.
        return real(path, root)

    monkeypatch.setattr(changes, "neighbours", neighbours)
    job = move(browser, gallery, [number(gallery, "a.png")], place(gallery, "Trips/Oslo"))
    assert job.state == FAILED and "changed in the meantime" in job.error
    assert (media / "a.png").exists() and not list((media.parent / "outside").iterdir())


@needs_links
@pytest.mark.parametrize("inside", ["", "New"])
def test_a_link_that_appears_before_a_task_begins(
    gallery: GalleryAddon, media: Path, swap: Swap, inside: str
) -> None:
    """The request was checked, but the task had to wait."""
    oslo = place(gallery, "Trips/Oslo")
    swap()
    with pytest.raises(Problem, match="no longer exists"):
        gallery.changes.target(oslo, inside)
    assert not list((media.parent / "outside").iterdir())


def test_a_full_disk_gets_no_folder(browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(explorer, "has_room", lambda folder: False)
    assert "free space" in new(browser, place(gallery, ""), "x").json["error"] and not (media / "x").exists()


def test_the_number_of_folders_is_limited(browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(places, "MAX_PLACES", 6)
    assert new(browser, place(gallery, ""), "x").status == 400 and not (media / "x").exists()


@pytest.mark.skipif(os.name == "nt" or getattr(os, "geteuid", lambda: 0)() == 0, reason="needs plain permissions")  # fmt: skip
def test_a_folder_without_permission_is_explained(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    (media / "Later").chmod(0o500)
    try:
        assert new(browser, place(gallery, "Later"), "x").json["error"] == explorer.REFUSED
    finally:
        (media / "Later").chmod(0o700)


def test_strangers_change_no_folders(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    before, at = tree(media), place(gallery, "Later")
    browser.cookie = ""
    assert browser.get(f"{BASE}folders").status == 401
    for path in ("folders/new", "folders/remove", "move/undo"):
        assert browser.post(f"{BASE}{path}", {"place": at, "name": "x"}).status in {401, 403}
    assert tree(media) == before


# --- Moving between folders ---


def test_a_moved_file_keeps_everything_and_comes_back(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    (media / "Trips/Porto/Night/film.srt").write_text("words")
    (media / "Later/film.mp4").write_bytes(b"other")
    scan(gallery)
    film = next(i for i in gallery.index.find() if gallery.index.place_of(i)[1].endswith("Night/film.mp4"))
    picture_id, before = number(gallery, "a.png"), tree(media)
    album = browser.post(f"{BASE}albums/new", {"name": "Best"}).json["id"]
    browser.post(f"{BASE}mark", {"ids": [film], "add": ["sea"], "stars": 5, "album": album})
    browser.post(f"{BASE}saved/change", {"ids": [film], "saved": True})

    def marks() -> tuple[Any, ...]:
        about = browser.get(f"{BASE}about/{film}").json
        return about["item"]["stars"], about["item"]["saved"], about["tags"], about["albums"]

    job = move(browser, gallery, [film, picture_id], place(gallery, "Later"))
    assert (job.state, job.result["failed"]) == (SUCCEEDED, 0)
    assert {"Later/film (2).mp4", "Later/film (2).srt", "Later/a.png"} <= tree(media)
    assert (media / "Later/film.mp4").read_bytes() == b"other"
    assert marks() == (5, True, ["sea"], [album]) and look(browser)["inside"]["Later"] == 3

    undo = browser.post(f"{BASE}move/undo", {"job": job.result["undo"]}).json["job"]["id"]
    assert finish(gallery.context._jobs, undo).result["failed"] == 0
    assert tree(media) == before and marks() == (5, True, ["sea"], [album])
    assert browser.post(f"{BASE}move/undo", {"job": job.result["undo"]}).status == 400, "only once"
    assert "Later" in look(browser)["inside"] and str(media) not in str(job.result)


def test_an_undo_leaves_alone_what_changed_since(
    browser: Browser, gallery: GalleryAddon, media: Path
) -> None:
    ids = [number(gallery, "a.png"), number(gallery, "c.png")]
    job = move(browser, gallery, ids, place(gallery, "Later"))
    browser.post(f"{BASE}rename", {"id": ids[0], "name": "mine"})
    (media / "Trips/Porto/c.png").write_bytes(b"a new one")
    undo = browser.post(f"{BASE}move/undo", {"job": job.result["undo"]}).json["job"]["id"]
    assert finish(gallery.context._jobs, undo).result["failed"] == 1
    assert (media / "Later/mine.png").exists() and (media / "Trips/Porto/c.png").read_bytes() == b"a new one"
    assert (media / "Trips/Porto/c (2).png").exists()


def test_an_undo_makes_the_old_folder_again(browser: Browser, gallery: GalleryAddon, media: Path) -> None:
    job = move(browser, gallery, [number(gallery, "e.png")], place(gallery, "Later"))
    (media / "Trips/Oslo").rmdir()
    undo = browser.post(f"{BASE}move/undo", {"job": job.result["undo"]}).json["job"]["id"]
    assert finish(gallery.context._jobs, undo).state == SUCCEEDED and (media / "Trips/Oslo/e.png").exists()


def test_a_moved_file_gets_a_name_that_every_system_can_tell_apart(browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    (media / "Later/A.PNG").write_bytes(b"other")
    scan(gallery)
    move(browser, gallery, [number(gallery, "a.png")], place(gallery, "Later"), inside="")
    assert sorted(names(media / "Later")) == ["A.PNG", "a (2).png"]
    # "trips" means the folder "Trips" that is there.
    move(browser, gallery, [number(gallery, "a (2).png")], place(gallery, ""), inside="trips")
    assert (media / "Trips/a (2).png").exists() and "trips" not in names(media)


def test_moves_to_another_drive_can_be_undone(browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    real = Path.replace

    def replace(self: Path, target: Path) -> Path:
        if self.parent != Path(target).parent:
            raise OSError(errno.EXDEV, "other drive")
        return real(self, target)

    before = tree(media)
    monkeypatch.setattr(Path, "replace", replace)
    job = move(browser, gallery, [number(gallery, "a.png")], place(gallery, "Trips/Oslo"))
    assert (media / "Trips/Oslo/a.png").exists() and not (media / "a.png").exists()
    undo = browser.post(f"{BASE}move/undo", {"job": job.result["undo"]}).json["job"]["id"]
    assert finish(gallery.context._jobs, undo).state == SUCCEEDED and tree(media) == before


def test_only_the_newest_moves_are_remembered(gallery: GalleryAddon, media: Path) -> None:
    moved = [changes.Moved(1, 1, "a", 1, "b")]
    for count in range(changes.MAX_UNDO + 1):
        gallery.changes._remember(str(count), moved)
    with pytest.raises(Problem):
        gallery.changes.take_back("0")
    assert gallery.changes.take_back("1") == moved


# --- Libraries of older versions, and large ones ---


def fill(database: Database, count: int) -> None:
    with database.transaction():
        database.write("INSERT INTO gallery_folders VALUES (3, '/library')")
        for n in range(count):
            directory = f"Year {n % 20}/Month {n % 200}/Day {n % 5000}"
            database.write(
                "INSERT INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
                " VALUES (3, ?, ?, 'x', 'x', 'image/jpeg', 5, ?)", f"{directory}/{n}.jpg", directory, n,
            )  # fmt: skip
        for folder, directory in ((3, ""), (0, "a.example"), (9, "of a folder that is gone")):
            database.write(
                "INSERT INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified)"
                " VALUES (?, ?, ?, 'x', 'x', 'image/jpeg', 5, 1)", folder, f"{directory}/x.jpg".lstrip("/"), directory,
            )  # fmt: skip


def test_an_older_library_gets_its_folders_and_stays_quick(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    database.write("CREATE TABLE settings (owner TEXT, name TEXT, value TEXT)")
    database.migrate({"tool/gallery": (SAVED, INDEX, LIBRARY)})
    fill(database, 50_000)
    started = time.perf_counter()
    database.migrate({"tool/gallery": (SAVED, INDEX, LIBRARY, PLACES)})
    assert time.perf_counter() - started < 15, "also on a slow computer"
    rows = database.read("SELECT folder, directory, parent FROM gallery_places")
    known = {row["directory"]: row["parent"] for row in rows}
    assert len(rows) == len(known) == 1 + 20 + 200 + 5000 and {row["folder"] for row in rows} == {3}
    assert known[""] is None and known["Year 7"] == "" and known["Year 7/Month 27"] == "Year 7"
    assert known["Year 7/Month 27/Day 27"] == "Year 7/Month 27"
    folders = MediaIndex(database, lambda: [], lambda: False).places
    started = time.perf_counter()
    inside = folders.inside(3, "")
    described = [folders.describe(item, SHOWN) for item in inside]
    covers = [folders.covers(*folders.find(item), SHOWN) for item in inside]
    assert time.perf_counter() - started < 1, "a list of all folders, also on a slow computer"
    assert [item["name"] for item in described][:3] == ["Year 0", "Year 1", "Year 2"]
    assert sum(item["count"] for item in described) == 50_000 and all(len(item) == 4 for item in covers)
    database.close()


def test_the_longest_way_is_no_problem(gallery: GalleryAddon) -> None:
    deep = "/".join("a" * 2000)
    folder = next(iter(gallery.index.folders()))
    assert gallery.index.places.add(folder, deep) and len(gallery.index.places.trail(folder, deep)) == 2001


def test_names_with_signs_of_the_database_count_right(gallery: GalleryAddon) -> None:
    folder = next(iter(gallery.index.folders()))
    root = gallery.index.folders()[folder]
    for name in ("a%", "a%/b_", "a%b", "a%0", "a%!", "ä"):
        (root / name).mkdir(parents=True, exist_ok=True)
        (root / name / "x.png").write_bytes(b"x")
    scan(gallery)
    folders = gallery.index.places
    counts = {name: folders.count(folder, name, SHOWN) for name in ("a%", "a%/b_", "a%b", "a%0", "ä")}
    assert counts == {"a%": 2, "a%/b_": 1, "a%b": 1, "a%0": 1, "ä": 1}


def test_a_backup_of_an_older_version_knows_no_folders(browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    """It brings the files, but the table of the folders stays empty until the next search."""
    gallery.context.database.write("DELETE FROM gallery_places")
    before = look(browser, view="")
    assert len(before["files"]) == 6
    scan(gallery)
    assert look(browser)["inside"] == {"Later": 0, "Trips": 5}
    assert look(browser, place(gallery, "Trips/Porto/Night"))["files"] == ["d.png", "film.mp4"]
