# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sounds in notes and in shared texts: voice memos and files, with the text that was heard in them.

Nothing that a browser sends is kept as it is. FFmpeg reads every sound and writes a new file that all browsers can
play, without names, places and pictures inside. How long a sound stays is in ``attached.py``.
"""

from __future__ import annotations

import os
import secrets
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from veil.addons.notes.attached import AttachedStore, clean_name
from veil.core.database import Migration
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.jobs import Job
from veil.core.media.ffmpeg import Cut, TooLarge
from veil.core.media.listening import Listening
from veil.core.media_types import AUDIO, EXTENSIONS
from veil.security.files import private_folder
from veil.security.paths import new_file_flags

MIGRATION: Migration = (
    "CREATE TABLE notes_sounds (id TEXT PRIMARY KEY, name TEXT NOT NULL, ending TEXT NOT NULL, size INTEGER NOT NULL,"
    " seconds REAL NOT NULL, heard INTEGER NOT NULL, text TEXT NOT NULL, created REAL NOT NULL, loose REAL)",
    "CREATE TABLE notes_heard (note INTEGER NOT NULL REFERENCES notes_notes (id) ON DELETE CASCADE, sound TEXT NOT NULL,"
    " PRIMARY KEY (note, sound)) WITHOUT ROWID",
    "CREATE INDEX notes_heard_by_sound ON notes_heard (sound)",
    "ALTER TABLE notes_clips ADD COLUMN sound TEXT NOT NULL DEFAULT ''",
)
MAX_SOUNDS = 2000
MAX_IN_NOTE = 100
MAX_ALL = 4 * 1024**3
MAX_SOUND = 300 * 1000**2  # Bytes of one file, before and after.
LONGEST = 4 * 3600  # Seconds.
# What every browser plays stays as it is. Everything else becomes AAC.
_COPIED = {"aac": ".m4a", "mp3": ".mp3", "flac": ".flac"}
_CLEAN = ("-map", "0:a:0", "-vn", "-map_metadata", "-1", "-map_metadata:s:a", "-1", "-map_chapters", "-1",
          "-fflags", "+bitexact", "-flags:a", "+bitexact")  # fmt: skip
_COLUMNS = "id, name, ending, size, seconds, heard"


@dataclass(frozen=True)
class Sound:
    id: str
    name: str
    ending: str
    size: int
    seconds: float
    heard: bool  # Whether there is a text of it.

    @property
    def file_name(self) -> str:
        return f"{self.name}{self.ending}"


class SoundStore(AttachedStore):
    """Each sound is one file."""

    word = "sound"
    table = "notes_sounds"
    links = "notes_heard"
    missing = "This sound no longer exists."
    most_in_note = MAX_IN_NOTE

    # --- Reading ---

    def find(self, sound_id: str) -> Sound | None:
        rows = self._database.read(f"SELECT {_COLUMNS} FROM notes_sounds WHERE id = ?", sound_id)  # noqa: S608 - fixed text
        return Sound(**{**dict(rows[0]), "heard": bool(rows[0]["heard"])}) if rows else None

    def get(self, sound_id: str) -> Sound:
        sound = self.find(sound_id)
        if sound is None:
            raise Problem(self.missing, status=404, code="gone")
        return sound

    def file(self, sound: Sound) -> Path:
        return self._path(sound.id, f"sound{sound.ending}")

    def text(self, sound_id: str) -> str:
        """What was heard in a sound the last time."""
        rows = self._database.read("SELECT text FROM notes_sounds WHERE id = ?", self.get(sound_id).id)
        return str(rows[0]["text"]) if rows else ""

    def set_text(self, sound_id: str, text: str) -> None:
        self._database.write("UPDATE notes_sounds SET heard = 1, text = ? WHERE id = ?", text, sound_id)

    def search(self, search: str, start: int, limit: int) -> tuple[list[Sound], int]:
        """The newest first. Only sounds that a note or a shared text shows."""
        words = search.casefold().split()[:10]
        rows = self._database.read(
            f"SELECT {_COLUMNS} FROM notes_sounds WHERE {self._used} ORDER BY created DESC, id"  # noqa: S608 - fixed text
        )
        found = [
            Sound(**{**dict(row), "heard": bool(row["heard"])})
            for row in rows
            if all(word in row["name"].casefold() for word in words)
        ]
        return found[start : start + limit], len(found)

    # --- Adding ---

    def check_room(self, more: int) -> None:
        with self._lock:
            self.tidy()
            count, size = self._used_room()
        if count >= MAX_SOUNDS or size + more > MAX_ALL:
            raise Problem("There is no more room for sounds in Notes. Delete some of them first.", status=507)

    def add(self, job: Job, ffmpeg: Listening, name: str, path: Path, tell: Callable[[float], None]) -> Sound:
        """Keep a new version of a sound. Until something shows it, it is loose."""
        info = ffmpeg.look_at(path, job)
        if not info.sound:
            raise Problem("There is no sound in this file.")
        if info.duration > LONGEST:
            raise Problem(f"This sound is longer than {LONGEST // 3600} hours. Cut it into parts first.")
        ending = _COPIED.get(info.sound, ".m4a")
        made = job.folder / f"{secrets.token_hex(8)}{ending}"
        if info.sound == "flac":
            # Nothing is lost. A copy would keep a header that may not say how long it is.
            how = ["-c:a", "flac"]
        elif info.sound in _COPIED:
            how = ["-c:a", "copy"]
        else:
            how = ["-c:a", "aac", "-b:a", "96k" if info.channels == 1 else "160k", "-ac", str(min(2, max(1, info.channels)))]  # fmt: skip
        if ending == ".m4a":
            how += ["-movflags", "+faststart", "-f", "ipod"]
        try:
            # Recordings of a browser do not say how long they are, so the limit is also part of the work.
            ffmpeg.write(job, Cut(path, 0, LONGEST + 1), made, [*_CLEAN, *how], duration=info.duration, tell=tell, limit=MAX_SOUND)  # fmt: skip
        except TooLarge:
            raise Problem(f"This sound is larger than {MAX_SOUND // 1000**2} MB.") from None
        kept = ffmpeg.look_at(made, job)
        if kept.duration > LONGEST + 0.5:
            raise Problem(f"This sound is longer than {LONGEST // 3600} hours. Cut it into parts first.")
        if not kept.sound or kept.duration < 0.05:
            raise Problem("There is nothing to hear in this file.")
        if info.duration > 2 and kept.duration < info.duration * 0.9 - 1:
            raise Problem("Only a part of this file could be read. It may be damaged.")
        return self._keep(job, clean_name(name, AUDIO | EXTENSIONS, "Sound"), made, ending, kept.duration)

    def _keep(self, job: Job, name: str, made: Path, ending: str, seconds: float) -> Sound:
        size = made.stat().st_size
        self.check_room(size)
        if not has_room(self._folder, size):
            raise Problem("There is not enough free disk space.", status=507)
        sound = Sound(secrets.token_hex(16), name, ending, size, round(seconds, 2), heard=False)
        folder = private_folder(self._folder / sound.id)
        try:
            with (  # A busy disk may take seconds for this, so nobody else has to wait for it.
                made.open("rb") as source,
                os.fdopen(os.open(folder / f"sound{ending}", new_file_flags(), 0o600), "wb") as target,
            ):
                shutil.copyfileobj(source, target, 1024 * 1024)
                target.flush()
                os.fsync(target.fileno())
            job.check()
            with self._lock:
                self.check_room(size)  # Another sound may have come in between.
                now = time.time()
                self._database.write(
                    "INSERT INTO notes_sounds (id, name, ending, size, seconds, heard, text, created, loose) VALUES (?, ?, ?, ?, ?, 0, '', ?, ?)",
                    sound.id, sound.name, sound.ending, sound.size, sound.seconds, now, now,
                )  # fmt: skip
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        job.forget_bytes(size)
        made.unlink(missing_ok=True)
        return sound
