# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can read about pictures and videos, if the person wants that."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.caption.about import AboutCaption
from veil.addons.caption.store import CaptionPictures
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.contract import Addon
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.captions.store import CaptionStore
    from veil.core.job import Job

MAX_FOUND = 20
MAX_WORDS = 15_000
TOOLS = (
    AgentTool("find", N("Look for descriptions"), "Find pictures and videos in Caption by words in their descriptions and subtitles. Without words, the newest ones.",
              fields(words=text("One to five words.", 200))),
    AgentTool("read", N("Read descriptions and subtitles"), "All descriptions of one picture, or what is said in one video, with the times.",
              fields("id", id=whole("The number of the picture or video.", 1), start=whole("Where to go on, as told by the part before."))),
)  # fmt: skip


class CaptionTools(AboutCaption, Addon):
    pictures: CaptionPictures
    texts: CaptionStore

    def tool_find(self, job: Job, words: str = "") -> str:
        rows, _ = self.pictures.list(words.casefold().split()[:8], lambda word: self.texts.items_with("caption", word), 0, MAX_FOUND)  # fmt: skip
        return "\n".join(f"- id {row['id']}: {row['name']} ({'video' if row['film'] else 'picture'})" for row in rows) or "Nothing was found."  # fmt: skip

    def tool_read(self, job: Job, id: int, start: int = 0) -> ToolAnswer:
        row = self.pictures.get(id)
        parts = [f"{one['style']}: {one['text']}" for one in self.texts.all(row["print"])]
        for spoken in self.context.captions.spoken.all(row["print"]) if row["film"] else ():
            lines = [f"[{int(cue.start) // 60}:{int(cue.start) % 60:02}] {cue.text}" for cue in spoken.said.segments]  # fmt: skip
            parts.append(f"Subtitles ({spoken.track or spoken.said.language}):\n" + "\n".join(lines))
        words = "\n\n".join(parts) or "There is no text about it yet."
        end = start + MAX_WORDS
        more = f"\n\n[Go on with start = {end}.]" if end < len(words) else ""
        return ToolAnswer(f"{words[start:end]}{more}", row["name"], f"picture/{id}")
