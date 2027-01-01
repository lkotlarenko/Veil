# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data of every published version can be used by this one. What was published once never changes."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

import pytest

from veil import app
from veil.core.captions.spoken import SpeechStore
from veil.core.captions.store import CaptionStore
from veil.core.database import Database, Migration
from veil.core.folders import Folders
from veil.core.subtitles import Cue
from veil.core.transcription import Transcript

# How many steps the data of a version had already taken.
VERSIONS: dict[str, dict[str, int]] = {
    "0.11.0": {"jobs": 1, "secrets": 1, "settings": 1, "tool/booru": 1},
    "0.16.0": {"jobs": 2, "secrets": 1, "settings": 1, "tool/booru": 2, "tool/editor": 1, "tool/gallery": 2},
    "0.20.0": {"jobs": 2, "secrets": 1, "settings": 1, "tool/booru": 2, "tool/cards": 1, "tool/drop": 1,
               "tool/editor": 1, "tool/folio": 1, "tool/gallery": 2},
    "0.21.0": {"jobs": 2, "secrets": 1, "settings": 1, "themes": 1, "tool/booru": 2, "tool/cards": 1, "tool/drop": 1,
               "tool/editor": 1, "tool/folio": 1, "tool/gallery": 3},
    "0.24.0": {"community": 1, "jobs": 2, "secrets": 1, "settings": 1, "themes": 1, "tool/booru": 2, "tool/cards": 2,
               "tool/drop": 1, "tool/editor": 1, "tool/folio": 1, "tool/gallery": 3, "tool/kana": 1, "tool/math": 1},
    "1.0.0": {"community": 1, "jobs": 2, "secrets": 1, "settings": 1, "themes": 1, "tool/booru": 2, "tool/cards": 2,
               "tool/drop": 1, "tool/editor": 1, "tool/folio": 1, "tool/gallery": 3, "tool/kana": 1, "tool/math": 1},
    "1.1.0": {"backup": 1, "community": 1, "jobs": 2, "navigation": 1, "secrets": 1, "services": 1, "settings": 1, "themes": 1,
              "tool/booru": 2, "tool/cards": 2, "tool/drop": 2, "tool/editor": 1, "tool/folio": 1, "tool/gallery": 3, "tool/kana": 1,
              "tool/math": 1, "tool/notes": 1, "tool/scan": 1},
    "1.2.0": {"backup": 1, "community": 1, "jobs": 2, "navigation": 1, "secrets": 1, "services": 1, "settings": 1, "themes": 1,
              "tool/booru": 2, "tool/cards": 2, "tool/drop": 2, "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 3,
              "tool/kana": 1, "tool/math": 1, "tool/notes": 2, "tool/scan": 1, "tool/text": 1},
    "1.3.0": {"backup": 1, "community": 2, "home": 1, "jobs": 2, "navigation": 1, "secrets": 1, "services": 1, "settings": 1, "themes": 1,
              "tool/booru": 2, "tool/cards": 2, "tool/drop": 2, "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 3,
              "tool/kana": 1, "tool/math": 1, "tool/notes": 2, "tool/scan": 1, "tool/text": 1},
    "1.4.0": {"backup": 1, "community": 2, "home": 1, "jobs": 2, "navigation": 1, "notifications": 1, "secrets": 1, "services": 1, "settings": 1,
              "themes": 1, "tool/booru": 2, "tool/cards": 2, "tool/drop": 2, "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 5,
              "tool/kana": 1, "tool/math": 1, "tool/notes": 4, "tool/scan": 2, "tool/text": 1},
    "1.5.0": {"backup": 1, "community": 2, "home": 1, "jobs": 2, "navigation": 1, "notifications": 1, "secrets": 1, "services": 1, "settings": 1,
              "themes": 1, "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/drop": 2, "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1,
              "tool/gallery": 5, "tool/kana": 1, "tool/math": 1, "tool/meds": 1, "tool/notes": 4, "tool/scan": 2, "tool/text": 1},
    "1.6.0": {"backup": 1, "community": 2, "home": 1, "household": 1, "jobs": 2, "navigation": 1, "notifications": 1, "secrets": 1, "services": 1,
              "settings": 1, "themes": 1, "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1,
              "tool/folio": 1, "tool/gallery": 5, "tool/kana": 1, "tool/math": 1, "tool/meds": 1, "tool/notes": 4, "tool/scan": 2, "tool/text": 1},
    "1.7.0": {"backup": 1, "community": 2, "home": 1, "household": 2, "jobs": 3, "navigation": 1, "notifications": 2, "secrets": 1, "services": 1,
              "settings": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/drop": 3,
              "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 5, "tool/kana": 1, "tool/math": 1, "tool/meds": 1, "tool/notes": 4,
              "tool/scan": 2, "tool/text": 1},
    "1.8.0": {"activity": 1, "backup": 1, "community": 2, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1,
              "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/booru": 2, "tool/calendar": 1,
              "tool/cards": 2, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 5, "tool/kana": 2,
              "tool/math": 1, "tool/meds": 1, "tool/notes": 4, "tool/scan": 2, "tool/text": 1},
    "1.9.0": {"activity": 1, "backup": 1, "community": 2, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
              "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 1,
              "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1,
              "tool/fetch": 1, "tool/folio": 1, "tool/gallery": 5, "tool/kana": 2, "tool/math": 1, "tool/meds": 1, "tool/notes": 4,
              "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "1.10.0": {"activity": 1, "backup": 1, "community": 2, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
               "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2,
               "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3,
               "tool/editor": 1, "tool/fetch": 1, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 5, "tool/health": 1,
               "tool/kana": 3, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "1.11.0": {"activity": 1, "backup": 1, "community": 3, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
               "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1,
               "tool/books": 2, "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/docs": 1,
               "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1, "tool/finances": 1,
               "tool/folio": 1, "tool/gallery": 5, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2,
               "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.0.0": {"activity": 1, "backup": 1, "community": 3, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
               "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1,
               "tool/books": 2, "tool/booru": 2, "tool/calendar": 1, "tool/cards": 2, "tool/docs": 1,
               "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1, "tool/finances": 1,
               "tool/folio": 1, "tool/gallery": 6, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2,
               "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.1.0": {"activity": 1, "backup": 1, "captions": 1, "community": 3, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
               "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1,
               "tool/books": 2, "tool/booru": 2, "tool/calendar": 1, "tool/caption": 1, "tool/cards": 2, "tool/docs": 1,
               "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1, "tool/finances": 1,
               "tool/folio": 1, "tool/gallery": 6, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2,
               "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.1.1": {"activity": 1, "backup": 1, "captions": 1, "community": 3, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3,
               "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1,
               "tool/books": 2, "tool/booru": 2, "tool/calendar": 1, "tool/caption": 1, "tool/cards": 2, "tool/docs": 1,
               "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 1, "tool/finances": 1,
               "tool/folio": 1, "tool/gallery": 6, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2,
               "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.2.1": {"activity": 1, "backup": 1, "captions": 2, "community": 3, "folder_book": 1, "home": 1, "household": 3,
               "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1,
               "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 4, "tool/calendar": 1,
               "tool/caption": 2, "tool/cards": 3, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1,
               "tool/fetch": 2, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 8, "tool/health": 2, "tool/kana": 3,
               "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.3.0": {"activity": 1, "backup": 1, "captions": 2, "community": 3, "folder_book": 1, "home": 1, "household": 3,
               "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1,
               "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 4, "tool/calendar": 2,
               "tool/caption": 2, "tool/cards": 3, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1,
               "tool/fetch": 3, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 8, "tool/health": 2, "tool/kana": 3,
               "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.4.0": {"activity": 1, "backup": 1, "captions": 2, "community": 4, "folder_book": 1, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 4, "tool/calendar": 2, "tool/caption": 2, "tool/cards": 3, "tool/chat": 1, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 3, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 8, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.5.0": {"activity": 1, "backup": 1, "captions": 2, "community": 4, "folder_book": 1, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 4, "tool/calendar": 2, "tool/caption": 2, "tool/cards": 3, "tool/chat": 1, "tool/creator": 1, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 3, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 8, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.6.0": {"activity": 1, "backup": 1, "captions": 2, "community": 4, "faults": 1, "folder_book": 1, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 5, "tool/calendar": 2, "tool/caption": 2, "tool/cards": 3, "tool/chat": 2, "tool/creator": 1, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/fetch": 4, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 9, "tool/health": 2, "tool/kana": 3, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 1, "tool/tunes": 1},
    "2.7.0": {"activity": 1, "backup": 1, "captions": 2, "community": 4, "faults": 1, "folder_book": 1, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 5, "tool/calendar": 2, "tool/caption": 2, "tool/cards": 3, "tool/chat": 2, "tool/creator": 1, "tool/docs": 1, "tool/downloader": 1, "tool/drop": 3, "tool/editor": 1, "tool/feeds": 1, "tool/fetch": 4, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 10, "tool/health": 2, "tool/kana": 4, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 2, "tool/tunes": 1},
    "2.8.0": {"activity": 1, "backup": 1, "captions": 2, "community": 4, "faults": 1, "folder_book": 1, "home": 1, "household": 3, "jobs": 3, "navigation": 1, "notifications": 3, "secrets": 1, "services": 1, "settings": 1, "sharing": 1, "stands": 1, "statistics": 1, "themes": 1, "tool/books": 2, "tool/booru": 5, "tool/calendar": 2, "tool/caption": 2, "tool/cards": 3, "tool/chat": 3, "tool/creator": 1, "tool/docs": 1, "tool/downloader": 2, "tool/drop": 3, "tool/editor": 1, "tool/feeds": 1, "tool/fetch": 4, "tool/finances": 1, "tool/folio": 1, "tool/gallery": 10, "tool/health": 2, "tool/kana": 4, "tool/math": 1, "tool/meds": 2, "tool/notes": 4, "tool/scan": 2, "tool/text": 2, "tool/tunes": 1},
}  # fmt: skip
# A step that was published once is never edited. A new step gets a new line here.
PUBLISHED: dict[str, tuple[str, ...]] = {
    "web_search": ("3ea14b7a02b87014",), "tool/seek": ("da9f1008b3fd781a",),
    "household": ("62cbe70a90899c79", "7dbbd69f71998396", "2d0d6fc73e69377a"),
    "secrets": ("f12fe6fbf5f7a5f6",), "settings": ("f83bef268f94e862",), "themes": ("d50a3a5c149bc356",),
    "jobs": ("ff9738f120e4ca96", "1188ec8a7356ff54", "3c17463f4e5e64b1"), "community": ("543e90edbc062a0e", "e119d585bcadc85a", "69d1104dacebb2e8", "6a358265abb6d8d3"),
    "tool/gallery": ("785e57acfa5b9488", "4d0ffe77e440153c", "25b3905203cd5a4f", "50ed3957a35de7d2", "77fc019fe6590d1e", "de4d3c5d38aa4b65", "e845e7959256cd83", "b358f969a6afc374", "72e2beeb32901ba5", "aad19f7c8080a9bd"),
    "tool/booru": ("f059dd35808af27d", "767c0ea9ec55ab21", "65fc8cc55c829582", "603b3ebb7e0dfd79", "d8cfe9d49e0a0a47"), "tool/drop": ("1791c54fe10356ae", "eb34e7f5e64ba5f7", "5cb96c801c09be8b"),
    "tool/folio": ("de4ca921d6371a38",), "tool/feeds": ("b2a6832a88a966af",), "tool/cards": ("63f60baa81757312", "ca1b3fdc5f0d9adb", "10b0d900d8d8e636"),
    "tool/kana": ("47007ad28b79ce14", "06da486a657bfb52", "285fb0dc27723c02", "5f3aabe6919b46f4"), "tool/math": ("ba7c52bf9be96602",), "tool/editor": ("e184e70a109352c7",),
    "services": ("489249855fe7df2c",), "backup": ("3089f9e230552bef",),
    "navigation": ("fd6be7cde3359142",), "tool/notes": ("82a390811acdb8a6", "57b511548fc863eb", "cd81b0d04792842c", "a038ff1c93ed2d6a"), "tool/scan": ("8ce8c763776424b2", "b80ae8f919c33bf5"),
    "tool/fetch": ("bd3408e349cb4c8e", "71864562c2a7d42b", "0f5a697abd178933", "e114626aa324203c"), "tool/text": ("5c5ed0585e5f155f", "b269ff5bee184990"),
    "home": ("79638f0cac887367",), "folder_book": ("30446bc24a4ecbad",),
    "notifications": ("1f2966b0cd6f0c5c", "41fd13ece24d761d", "ba2bd89cfb645d11"),
    "tool/calendar": ("d498ea77b11cc6b0", "54f9242f75702e98"), "tool/meds": ("9a6a5172553264ae", "2d1dfe2f50778fb8"),
    "stands": ("f8d1a876dec2b535",), "statistics": ("4c36032ee105fdb2",),
    "activity": ("f2eb48447c9a4bd3",), "sharing": ("78e00103685f3513",),
    "tool/tunes": ("69af24c45fa6c45f",), "tool/books": ("9c1af151b139982e", "93b5badc8e89c728"),
    "tool/downloader": ("0f4d7503229777b7", "7019902e134198b4"), "tool/docs": ("b3a10a24aeec3294",),
    "tool/finances": ("c8cbdbd4d901ed79",), "tool/health": ("57ab813da0cbcc75", "80d76204208cfffb"),
    "captions": ("6db22e594c69de9d", "dcf04c882676f298"), "tool/chat": ("43b3089213cd253c", "75fa8e579ebbc58b", "4e8b8097d682201e"), "tool/creator": ("14aa024cab1fe32c",), "tool/caption": ("d5f4f77367f8d830", "b6ac14848bfd91cd"),
    "faults": ("11f7702730c14492",),
}  # fmt: skip

Steps = dict[str, Sequence[Migration]]


@pytest.fixture
def steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Steps:
    """The steps that Veil itself takes when it starts."""
    seen: Steps = {}
    monkeypatch.setenv("VEIL_KEY_STORE", "file")
    original = Database.migrate

    def note(self: Database, components: Steps) -> None:
        seen.update(components)
        original(self, components)

    with monkeypatch.context() as patch:
        patch.setattr(Database, "migrate", note)
        base = tmp_path / "empty"
        app.Application(
            Folders(base, base / "cache", base / "logs", base), announce=lambda code: None
        ).close()
    return seen


def layout(path: Path) -> set[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as database:
        return set(database.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"))


def test_published_steps_never_change(steps: Steps) -> None:
    now = {
        name: tuple(hashlib.sha256("\n".join(step).encode()).hexdigest()[:16] for step in all_steps)
        for name, all_steps in steps.items()
        if all_steps
    }
    assert now == PUBLISHED


@pytest.mark.parametrize("version", VERSIONS)
def test_everything_of_an_old_version_is_kept(steps: Steps, tmp_path: Path, version: str) -> None:
    path = tmp_path / "old" / "veil.db"
    old = Database(path)
    old.migrate({name: steps[name][:count] for name, count in VERSIONS[version].items()})
    old.write("INSERT INTO settings VALUES ('gallery', 'folders', '[]')")
    old.write(
        "INSERT INTO booru_sources (id, alias, source_url, source_img_path)"
        " VALUES ('one', 'One', 'https://a.example/', 'https://a.example/i/')"
    )
    before = {table: [dict(row) for row in old.read(f"SELECT * FROM {table}")] for table in ("settings", "booru_sources")}  # noqa: S608  # fmt: skip
    old.close()

    new = Database(path)
    new.migrate(steps)
    assert new.read("PRAGMA integrity_check")[0][0] == "ok" and not new.read("PRAGMA foreign_key_check")
    for table, rows in before.items():
        after = [dict(row) for row in new.read(f"SELECT * FROM {table}")]  # noqa: S608
        assert [{key: value for key, value in row.items() if key in rows[0]} for row in after] == rows
    new.close()
    fresh = Database(tmp_path / "fresh" / "veil.db")
    fresh.migrate(steps)
    fresh.close()
    assert layout(path) == layout(fresh.path)  # An old installation ends up exactly like a new one.


@pytest.mark.parametrize("version", ["2.1.0", "2.1.1"])
def test_descriptions_of_the_first_caption_are_kept(steps: Steps, tmp_path: Path, version: str) -> None:
    """Subtitles came with 2.2.0, in steps of their own. What people had written before is still there."""
    database = Database(tmp_path / "veil.db")
    database.migrate({name: steps[name][:count] for name, count in VERSIONS[version].items()})
    database.write("INSERT INTO captions VALUES ('p1', 'note', '', 'My sea', 'my sea', '', 1, 5.0)")
    database.write("INSERT INTO caption_files VALUES ('gallery', '7', 'p1', 's')")
    database.write("INSERT INTO caption_pictures (print, name, size, added) VALUES ('p1', 'sea.png', 9, 5.0)")
    assert not database.read("SELECT name FROM sqlite_master WHERE name = 'caption_speech'")
    database.migrate(steps)
    assert CaptionStore(database).all("p1")[0]["text"] == "My sea"
    assert [tuple(row) for row in database.read("SELECT name, film FROM caption_pictures")] == [
        ("sea.png", "")
    ]
    speech = SpeechStore(database)
    assert speech.is_empty() and speech.write("p1", Transcript((Cue(0, 5, "Hi"),), "en"), "Usual")
    database.migrate(steps)  # A second start changes nothing.
    assert [one.said.text for one in speech.all("p1")] == ["Hi"]
    database.close()
