# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Works with text. Everything happens in the browser: Veil only opens and saves text files, and keeps recipes."""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from pathlib import Path

from veil.addons.text.about import AboutText
from veil.addons.text.memory import Memory
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.media_types import kind_of
from veil.core.routes import Call, FileReply, Reply, Route
from veil.security.files import private_folder

KINDS = ("text",)
MAX_FILE = 8_000_000  # Bytes. The page works with up to 2,000,000 characters.
MAX_REQUEST = 13_000_000  # Some characters need six bytes in JSON.


class TextAddon(AboutText, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.memory = Memory(context.database)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "file", self.file),
            Route("POST", "save", self.save, max_body=MAX_REQUEST),
            Route("GET", "state", lambda call: self.memory.state()),
            Route("POST", "prefs", self.prefs),
            Route("GET", "patterns", lambda call: self.memory.patterns()),
            Route("POST", "pattern", self.keep_pattern),
            Route("POST", "pattern-delete", self.delete_pattern),
        )

    def file(self, call: Call) -> Reply:
        """The bytes of a text file. The browser reads them, as it does with files of its own device."""
        (file,) = self.context.inputs.open_all([call.text("ref", 200)], KINDS)
        if file.size > MAX_FILE:
            raise Problem("This file is too large. Text can have up to 2,000,000 characters.", status=413)
        return FileReply(file.path, "application/octet-stream", download_name=file.name)

    def prefs(self, call: Call) -> Reply:
        """Keep the pinned tools or the recipes."""
        self.memory.set_prefs(call.data.get("prefs"))
        self.context.tell_pages()
        return self.memory.state()

    def keep_pattern(self, call: Call) -> Reply:
        self.memory.keep_pattern(call.data)
        return self.memory.patterns()

    def delete_pattern(self, call: Call) -> Reply:
        self.memory.delete_pattern(call.data.get("id"))
        return self.memory.patterns()

    def save(self, call: Call) -> Reply:
        """Give a new text file to another addon."""
        text = call.data.get("text")
        if not isinstance(text, str) or not text:
            raise Problem("There is no text yet.")
        try:
            data = text.encode()
        except UnicodeEncodeError:  # Half of an emoji, which no file can hold.
            data = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace").encode()
        if len(data) > MAX_FILE:
            raise Problem("This text is too long for a file here.", status=413)
        name = call.text("name", 200).strip() or t("Text")
        if kind_of(name) != "text":
            name += ".txt"
        with tempfile.TemporaryDirectory(dir=private_folder(self.context.cache)) as folder:
            path = Path(folder) / "text"
            path.write_bytes(data)
            return {"name": self.context.inputs.keep(call.text("to", 50), name, path)}
