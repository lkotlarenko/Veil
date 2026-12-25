# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Short texts, pictures and sounds that every device sees at once. They disappear by themselves, unless somebody pins them."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from typing import Any

from veil.addons.notes.texts import tidy
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import number_text, t

MAX_CLIPS = 100
MAX_CLIP = 100_000  # Characters.


class ClipStore:
    """All methods may be called by any thread. Nothing runs while something waits to be deleted."""

    def __init__(
        self,
        database: Database,
        keep: Callable[[], float | None],
        changed: Callable[[], None],
        released: Callable[[Iterable[str]], None],
        wake_at: Callable[[float | None], None],
    ) -> None:
        """``released`` learns which pictures and sounds belonged to deleted entries, and ``wake_at`` when the next one is too old."""
        self._database = database
        self._keep = keep
        self._changed = changed
        self._released = released
        self._lock = threading.RLock()
        self._wake_at = wake_at
        self._closed = False
        self.time_has_come()

    def close(self) -> None:
        with self._lock:
            self._closed = True

    def public(self) -> list[dict[str, Any]]:
        with self._lock:
            self._forget_old()
            rows = self._database.read(
                "SELECT id, text, image, sound, pinned, created, expires FROM notes_clips ORDER BY pinned DESC, created DESC"
            )
            return [{**dict(row), "pinned": bool(row["pinned"])} for row in rows]

    def newest_pinned(self) -> tuple[str, float] | None:
        """The newest pinned text, and when it was shared."""
        rows = self._database.read(
            "SELECT substr(text, 1, 400) AS text, created FROM notes_clips WHERE pinned = 1 AND text != '' ORDER BY created DESC LIMIT 1"
        )
        return (rows[0]["text"], rows[0]["created"]) if rows else None

    def add(self, text: str) -> None:
        """Share a text. A text that is there already comes to the front instead of appearing twice."""
        if len(text) > MAX_CLIP:
            raise Problem(
                t(
                    "A shared text can have up to {most} characters. Keep it as a note, or use Drop.",
                    most=number_text(MAX_CLIP),
                ),
                status=413,
            )
        text = tidy(text, MAX_CLIP).strip("\n")
        if not text.strip():
            raise Problem("There is no text yet.")
        self._add(text)

    def add_image(self, image: str) -> None:
        self._add(image=image)

    def add_sound(self, sound: str) -> None:
        self._add(sound=sound)

    def _add(self, text: str = "", image: str = "", sound: str = "") -> None:
        gone: list[str] = []
        with self._lock, self._database.transaction():
            (created,) = self._database.next_times("notes_clips")
            if not self._database.write(
                "UPDATE notes_clips SET created = ?, expires = CASE WHEN pinned THEN NULL ELSE ? END WHERE text = ? AND image = ? AND sound = ?",
                created, self._expiry(), text, image, sound,
            ):  # fmt: skip
                full = self._database.read("SELECT COUNT(*) AS n FROM notes_clips")[0]["n"] >= MAX_CLIPS
                if full and not (
                    gone := self._delete(
                        "id = (SELECT id FROM notes_clips WHERE NOT pinned ORDER BY created LIMIT 1)"
                    )
                ):
                    raise Problem(
                        t(
                            "All {most} places are pinned. Delete or unpin some of them first.",
                            most=MAX_CLIPS,
                        ),
                        status=507,
                    )
                self._database.write(
                    "INSERT INTO notes_clips (text, image, sound, pinned, created, expires) VALUES (?, ?, ?, 0, ?, ?)",
                    text, image, sound, created, self._expiry(),
                )  # fmt: skip
        self._released(gone)
        self._schedule()
        self._changed()

    def _delete(self, which: str, *values: object) -> list[str]:
        """Delete entries, and return their pictures and sounds."""
        rows = self._database.read(f"DELETE FROM notes_clips WHERE {which} RETURNING image, sound", *values)  # noqa: S608 - fixed texts
        return [name for row in rows for name in (row["image"], row["sound"])]

    def pin(self, clip_id: int, pinned: bool) -> None:
        with self._lock:
            expires = None if pinned else self._expiry()
            self._database.write(
                "UPDATE notes_clips SET pinned = ?, expires = ? WHERE id = ?", pinned, expires, clip_id
            )
            self._schedule()
        self._changed()

    def remove(self, clip_id: int | None) -> None:
        """Delete one text, or all that are not pinned."""
        with self._lock:
            self._released(self._delete("NOT pinned") if clip_id is None else self._delete("id = ?", clip_id))
            self._schedule()
        self._changed()

    def keep_changed(self) -> None:
        with self._lock:
            self._database.write("UPDATE notes_clips SET expires = ? WHERE NOT pinned", self._expiry())
            self._schedule()
        self._changed()

    # --- Time ---

    def _expiry(self) -> float | None:
        keep = self._keep()
        return None if keep is None else time.time() + keep

    def _forget_old(self) -> bool:
        gone = self._delete("expires <= ?", time.time())
        self._released(gone)
        return len(gone) > 0

    def _schedule(self) -> None:
        with self._lock:
            if not self._closed:
                self._wake_at(
                    self._database.read("SELECT MIN(expires) AS first FROM notes_clips")[0]["first"]
                )

    def time_has_come(self) -> None:
        with self._lock:
            if self._closed:
                return
            gone = self._forget_old()
            self._schedule()
        if gone:
            self._changed()
