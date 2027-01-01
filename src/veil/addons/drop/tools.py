# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with the files in Drop, if the person wants that. It never sees the Drop of the household."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from veil.addons.drop.given import SharedDropFiles
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.errors import Problem
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 100
MAX_WORDS = 15_000
MAX_TEXT = 2 * 1024**2  # Bytes. Larger files are no texts that somebody wants to talk about.
TOOLS = (
    AgentTool("files", N("Look at the files in Drop"), "The files that this person dropped, the newest ones first.", fields(words=text("Words in the name.", 200))),
    AgentTool("read", N("Read a text file in Drop"), "What is in a small text file in Drop, such as notes, tables or code.",
              fields("id", id=text("The id of the file.", 32, minLength=1), start=whole("Where to go on, as told by the part before."))),
    AgentTool("add_text", N("Put a text file into Drop"), "Save a text as a new file in Drop, so that the person can open it on every device.",
              fields("name", "text", name=text("What the file is called, such as list.txt or table.csv.", 200, minLength=1), text=text("What is in the file.", 200_000, minLength=1)), changes=True),
)  # fmt: skip


class DropTools(SharedDropFiles):
    def tool_files(self, job: Job, words: str = "") -> str:
        wanted = words.casefold().split()
        files = [one for one in self.store.public()["files"] if all(word in one["name"].casefold() for word in wanted)]  # fmt: skip
        return "\n".join(f"- id {one['id']}: {one['name']}, {one['size']} bytes" for one in files[:MAX_FOUND]) or "There are no such files in Drop."  # fmt: skip

    def tool_read(self, job: Job, id: str, start: int = 0) -> ToolAnswer:
        file = self.store.find(id)
        if file is None:
            raise Problem("This file is not in Drop on this computer.")
        with file.path.open("rb") as source:
            data = source.read(MAX_TEXT + 1)
        try:
            if len(data) > MAX_TEXT or b"\0" in data:
                raise ValueError
            words = data.decode("utf-8-sig")
        except ValueError:
            raise Problem("This is not a text file, or it is too large to read here.") from None
        end = start + MAX_WORDS
        more = f"\n\n[Go on with start = {end}.]" if end < len(words) else ""
        return ToolAnswer((words[start:end] or "There is nothing more.") + more, file.name, f"file/{id}")

    def tool_add_text(self, job: Job, name: str, text: str) -> ToolAnswer:
        with tempfile.TemporaryDirectory(dir=job.folder) as folder:
            path = Path(folder) / "text"
            path.write_text(text, "utf-8")
            file = self.store.add(name if "." in name else f"{name}.txt", path)
        self.context.tell_pages()
        return ToolAnswer(f"{file['name']} is in Drop now, with the id {file['id']}.", file["name"], f"file/{file['id']}")  # fmt: skip
