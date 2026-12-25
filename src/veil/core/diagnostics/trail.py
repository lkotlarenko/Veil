# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The last warnings, on disk, so that they are still there after a crash.

The texts are those in the code of Veil. What a line of the log puts into them, such as a name or an address, is left out.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from veil.core.diagnostics.frames import of_error

LARGEST = 128 * 1024
MOST_SHOWN = 60


class Trail(logging.Handler):
    def __init__(self, file: Path) -> None:
        super().__init__(logging.WARNING)
        self.file = file
        self._writing = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        # The text before anything is put into it. Whoever logs something else than a text gets no line.
        text = record.msg if isinstance(record.msg, str) else "(no text)"
        error = record.exc_info[1] if record.exc_info else None
        self.add(record.levelname.lower(), text, of_error(error) if error else [])

    def add(self, level: str, text: str, trace: list[str]) -> None:
        line = json.dumps({"at": round(time.time()), "level": level, "text": text[:300], "trace": trace[-15:]}).encode() + b"\n"  # fmt: skip
        try:
            with self._writing:
                if self.file.exists() and self.file.stat().st_size + len(line) > LARGEST:
                    kept = self.file.read_bytes()[-LARGEST // 2 :].partition(b"\n")[2]
                    fresh = self.file.with_suffix(".new")
                    fresh.write_bytes(kept)
                    fresh.replace(self.file)
                with self.file.open("ab") as file:
                    file.write(line)
        except OSError:
            pass  # A full disk must not turn a warning into an error.

    def read(self) -> list[dict[str, Any]]:
        """The newest lines, the oldest of them first."""
        try:
            lines = self.file.read_bytes().splitlines()[-MOST_SHOWN:]
        except OSError:
            return []
        found = []
        for line in lines:
            try:
                item = json.loads(line)
                found.append({"at": float(item["at"]), "level": str(item["level"]), "text": str(item["text"]), "trace": [str(part) for part in item["trace"]]})  # fmt: skip
            except (ValueError, KeyError, TypeError):
                continue
        return found
