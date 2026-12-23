# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Short texts that every device sees at once. They disappear by themselves, unless somebody pins them."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from veil.addons.notes.texts import tidy
from veil.core.database import Database
from veil.core.errors import Problem

MAX_CLIPS = 100
MAX_CLIP = 100_000  # Characters.
LONGEST_WAIT = 86400.0  # A computer may sleep in between.


class ClipStore:
    """All methods may be called by any thread. A timer only runs while there is something to delete later."""

    def __init__(
        self, database: Database, keep: Callable[[], float | None], changed: Callable[[], None]
    ) -> None:
        self._database = database
        self._keep = keep
        self._changed = changed
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self._tidy()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()

    def public(self) -> list[dict[str, Any]]:
        with self._lock:
            self._forget_old()
            rows = self._database.read(
                "SELECT id, text, pinned, created, expires FROM notes_clips ORDER BY pinned DESC, created DESC"
            )
            return [{**dict(row), "pinned": bool(row["pinned"])} for row in rows]

    def add(self, text: str) -> None:
        """Share a text. A text that is there already comes to the front instead of appearing twice."""
        if len(text) > MAX_CLIP:
            raise Problem(
                f"A shared text can have up to {MAX_CLIP:,} characters. Keep it as a note, or use Drop.",
                status=413,
            )
        text = tidy(text, MAX_CLIP).strip("\n")
        if not text.strip():
            raise Problem("There is no text yet.")
        with self._lock, self._database.transaction():
            (created,) = self._database.next_times("notes_clips")
            if not self._database.write(
                "UPDATE notes_clips SET created = ?, expires = CASE WHEN pinned THEN NULL ELSE ? END WHERE text = ?",
                created, self._expiry(), text,
            ):  # fmt: skip
                full = self._database.read("SELECT COUNT(*) AS n FROM notes_clips")[0]["n"] >= MAX_CLIPS
                if full and not self._database.write(
                    "DELETE FROM notes_clips WHERE id = (SELECT id FROM notes_clips WHERE NOT pinned ORDER BY created LIMIT 1)"
                ):
                    raise Problem(
                        f"All {MAX_CLIPS} places are pinned. Delete or unpin some of them first.", status=507
                    )
                self._database.write(
                    "INSERT INTO notes_clips (text, pinned, created, expires) VALUES (?, 0, ?, ?)",
                    text, created, self._expiry(),
                )  # fmt: skip
        self._schedule()
        self._changed()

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
            if clip_id is None:
                self._database.write("DELETE FROM notes_clips WHERE NOT pinned")
            else:
                self._database.write("DELETE FROM notes_clips WHERE id = ?", clip_id)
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
        return self._database.write("DELETE FROM notes_clips WHERE expires <= ?", time.time()) > 0

    def _schedule(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            first = self._database.read("SELECT MIN(expires) AS first FROM notes_clips")[0]["first"]
            if first is not None and not self._closed:
                wait = min(LONGEST_WAIT, max(1.0, first - time.time()))
                self._timer = threading.Timer(wait, self._tidy)
                self._timer.daemon = True
                self._timer.start()

    def _tidy(self) -> None:
        with self._lock:
            if self._closed:
                return
            gone = self._forget_old()
            self._schedule()
        if gone:
            self._changed()
