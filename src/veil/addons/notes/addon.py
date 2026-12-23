# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes: texts that go from one device to another at once, and notes that stay."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from veil.addons.notes.clips import MAX_CLIP, ClipStore
from veil.addons.notes.store import MAX_BODY, MIGRATION, NoteStore
from veil.addons.notes.texts import decode, line
from veil.core.contract import Addon, AddonContext, Call, Reply, Route
from veil.core.errors import Problem
from veil.core.inputs import FilePage, OfferedFile
from veil.security.files import private_folder, write_private

HOUR = 3600.0
KEEP: dict[str, float | None] = {"Until I delete them": None, "1 hour": HOUR, "24 hours": 24 * HOUR}
MAX_REQUEST = 6 * MAX_BODY + 20_000  # Some characters need six bytes in JSON.
MAX_FILE = 4 * MAX_BODY
MAX_REMOVED = 1000
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class NotesAddon(Addon):
    migrations = (MIGRATION,)

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.notes = NoteStore(context.database, context.tell_pages)
        self.clips = ClipStore(
            context.database, lambda: KEEP[context.settings.get("keep")], context.tell_pages
        )
        context.settings.on_change.append(lambda name: self.clips.keep_changed())
        for old in self._offered.iterdir():  # Copies for other addons, from the last time.
            old.unlink(missing_ok=True)

    @property
    def _offered(self) -> Path:
        return private_folder(self.context.cache / "offered")

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "list", self.list),
            Route("GET", "note", lambda call: {"note": self.notes.get(call.number("id", -1))}),
            Route("POST", "save", self.save, max_body=MAX_REQUEST),
            Route("POST", "remove", self.remove),
            Route("POST", "import", self.bring_in),
            Route("GET", "clips", lambda call: self._clips()),
            Route("POST", "share", self.share, max_body=6 * MAX_CLIP + 1000),
            Route("POST", "pin", self.pin),
            Route("POST", "unshare", self.unshare),
        )

    def close(self) -> None:
        self.clips.close()

    # --- Notes ---

    def list(self, call: Call) -> Reply:
        found = self.notes.find(
            call.text("search", 200), call.text("folder", 100), call.text("tag", 100), call.number("start", 0)
        )
        return {**found, **self.notes.groups()}

    def save(self, call: Call) -> Reply:
        return {"note": self.notes.save(call.data)}

    def remove(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= MAX_REMOVED:
            raise Problem("Choose at least one note.")
        self.notes.remove(ids)
        for old in self._offered.iterdir():
            old.unlink(missing_ok=True)
        return {}

    def bring_in(self, call: Call) -> Reply:
        """Make a note from a text file."""
        (file,) = self.context.inputs.open_all([call.text("file", 200)], ("text",))
        if file.size > MAX_FILE:
            raise Problem(
                f"This file is too large. A note can have up to {MAX_BODY:,} characters.", status=413
            )
        return {
            "note": self.notes.save({"title": Path(file.name).stem, "body": decode(file.path.read_bytes())})
        }

    # --- Shared texts ---

    def _clips(self) -> dict[str, object]:
        return {"clips": self.clips.public(), "keep": self.context.settings.get("keep")}

    def share(self, call: Call) -> Reply:
        text = call.data.get("text")
        if not isinstance(text, str):
            raise Problem("There is no text yet.")
        self.clips.add(text)
        return self._clips()

    def pin(self, call: Call) -> Reply:
        self.clips.pin(call.number("id", -1), call.data.get("pinned") is True)
        return self._clips()

    def unshare(self, call: Call) -> Reply:
        self.clips.remove(None if call.data.get("all") is True else call.number("id", -1))
        return self._clips()

    # --- Other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if "text" not in kinds:
            return FilePage([], 0)
        found = self.notes.find(search, "", "", start, limit)
        items = [
            {"id": str(note["id"]), "name": _file_name(note["title"] or note["excerpt"]), "kind": "text", "size": note["size"], "thumb": ""}
            for note in found["notes"]
        ]  # fmt: skip
        return FilePage(items, found["total"])

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Write a copy of the note for the other addon. Only the newest one of each note is kept."""
        if not item_id.isascii() or not item_id.isdigit() or len(item_id) > 15:
            return None
        try:
            note = self.notes.get(int(item_id))
        except Problem:
            return None
        path = self._offered / f"{note['id']}-{note['version']}.md"
        if not path.is_file():
            for old in self._offered.glob(f"{note['id']}-*.md"):
                old.unlink(missing_ok=True)
            write_private(path, note["body"].encode())
        return OfferedFile(path, _file_name(note["title"] or line(note["body"][:200], 60)))


def _file_name(title: str) -> str:
    return f"{line(_UNSAFE.sub(' ', title), 80).strip(' .') or 'Note'}.md"
