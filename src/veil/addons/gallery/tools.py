# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with the pictures of somebody, if this person wants that. No file ever changes."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from veil.addons.gallery.choice import SHOWN, Choice
from veil.addons.gallery.given import SharedMedia
from veil.addons.gallery.marks import check_tags
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 50
MAX_FILES = 200
MAX_LISTED = 200
_FILES = {"type": "array", "description": "The ids of the files, as the tool for finding returned them.", "minItems": 1, "maxItems": MAX_FILES, "items": {"type": "integer", "minimum": 1}}  # fmt: skip
_TAGS = {"type": "array", "description": "One to three words each, in lower case.", "minItems": 1, "maxItems": 20, "items": {"type": "string", "minLength": 1, "maxLength": 40}}  # fmt: skip
TOOLS = (
    AgentTool("find", N("Look for pictures and videos"), "Find pictures and videos by words in their name, folder, tags or description, the newest ones first.",
              fields(words=text("One to five words. Without them, the newest files.", 200), album=whole("Only from the album with this number.", 1), start=whole("Where to go on, as told by the part before."))),
    AgentTool("albums", N("Look at albums and tags"), "All albums with their numbers, and the tags that are used most.", fields()),
    AgentTool("add_tags", N("Add tags to files"), "Add tags to pictures and videos. Tags that are there already stay.",
              fields("files", "tags", files=_FILES, tags=_TAGS), changes=True),
    AgentTool("create_album", N("Make an album"), "Make a new album with these files. The files themselves stay where they are.",
              fields("name", "files", name=text("What the album is called.", 80, minLength=1), files=_FILES), changes=True),
)  # fmt: skip


class GalleryTools(SharedMedia):
    def tool_find(self, job: Job, words: str = "", album: int = 0, start: int = 0) -> str:
        found = self.index.find(Choice(search=words, album=album, kinds=SHOWN))
        end = min(len(found), start + MAX_FOUND)
        lines = [self._line(item) for item in self.index.describe(list(found[start:end])) if item]
        more = f"\n\n[{len(found)} in all. Go on with start = {end}.]" if lines and end < len(found) else ""
        return "\n".join(lines) + more or "No pictures or videos were found."

    def _line(self, item: dict[str, Any]) -> str:
        day = datetime.fromtimestamp(item["modified"]).date().isoformat()
        tags = self.marks.tags_of(item["id"])
        place = f", in {item['place']}" if item.get("place") else ""
        return f"- id {item['id']}: {item['name']}, {item['kind']}, {day}{place}{', tags: ' + ', '.join(tags) if tags else ''}"  # fmt: skip

    def tool_albums(self, job: Job) -> str:
        albums = [f"- id {one['id']}: {one['name']}, {one['count']} files" for one in self.marks.albums()[:MAX_LISTED]]  # fmt: skip
        tags = sorted(self.marks.tags(), key=lambda tag: -int(tag["count"]))[:MAX_LISTED]
        return f"Albums:\n{chr(10).join(albums) or 'none'}\n\nTags: {', '.join(tag['tag'] for tag in tags) or 'none'}"  # fmt: skip

    def _there(self, files: list[int]) -> tuple[list[int], str]:
        wanted = list(dict.fromkeys(files))
        known = [number for number, item in zip(wanted, self.index.describe(wanted), strict=True) if item]
        missing = len(files) - len(known)
        return known, f" {missing} of the ids do not exist or were named twice." if missing else ""

    def tool_add_tags(self, job: Job, files: list[int], tags: list[str]) -> ToolAnswer:
        known, note = self._there(files)
        if not known:
            return ToolAnswer("None of these files exists. Look for files first. Nothing was changed.")
        self.marks.tag(known, check_tags(tags), [])
        self.context.tell_pages()
        return ToolAnswer(f"{len(known)} files have these tags now.{note}")

    def tool_create_album(self, job: Job, name: str, files: list[int]) -> ToolAnswer:
        known, note = self._there(files)
        if not known:
            return ToolAnswer("None of these files exists. Look for files first. No album was made.")
        album = self.marks.new_album(name)
        self.marks.fill_album(album, known, True)
        self.context.tell_pages()
        return ToolAnswer(f"The album has the number {album} and {len(known)} files.{note}", name, f"album/{album}")  # fmt: skip
