# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens tables of other programs in a separate process. See core/workers.py for the protocol.

A file of a stranger can be broken or made to attack the program that opens it. This process gets little memory and time, and
writes nothing. Its answer only has texts.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from veil.core.media.picture_worker import Refused, serve
from veil.core.sheets.cells import MAX_BYTES, from_csv
from veil.core.sheets.xlsx_reader import XlsxReader


def do(task: dict[str, Any]) -> bytes:
    with Path(task["path"]).open("rb") as file:
        if os.fstat(file.fileno()).st_size > MAX_BYTES:
            raise Refused("large")
        packed = file.read(4) in {
            b"PK\x03\x04",
            b"\xd0\xcf\x11\xe0",
        }  # What is in a file counts, not its name.
        file.seek(0)
        sheets = XlsxReader(file).read() if packed else [("", from_csv(file.read()))]
    return json.dumps([{"name": name, "rows": rows} for name, rows in sheets], ensure_ascii=False).encode(
        "utf-8", "replace"
    )


if __name__ == "__main__":
    serve(do)
