# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What every format has in common: a document, its paper, and packed files in which nothing is trusted."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element

from veil.core.media.picture_worker import Refused
from veil.core.text.blocks import Block, Run
from veil.core.xml import BadXml, read_xml

MAX_ENTRIES = 10_000
MAX_PART = 64 * 1024**2
MAX_TEXT = 128 * 1024**2  # Bytes of all texts of a file, unpacked.
MAX_PICTURE = 32 * 1024**2
MAX_PICTURES = 500
MAX_DEPTH = 8  # Of lists.
MAX_COLUMNS = 100
PAPERS = {"a4": (595.28, 841.89), "letter": (612.0, 792.0), "a5": (419.53, 595.28)}  # Points.
MARGINS = {"narrow": 36.0, "normal": 68.0, "wide": 96.0}
FACES = ("serif", "sans", "mono")
SIZES = (9, 10, 11, 12, 14, 16)
MONOSPACE = re.compile(r"courier|consol|mono|menlo|typewriter", re.IGNORECASE)


@dataclass
class Look:
    """The paper and the letters of a whole document."""

    paper: str = "a4"
    margin: str = "normal"
    face: str = "sans"
    size: int = 11
    numbers: bool = False  # Of the pages.

    @classmethod
    def of(cls, given: dict[str, Any]) -> Look:
        """Take over what fits, and the usual for everything else."""
        look = cls()
        for name, known in (("paper", PAPERS), ("margin", MARGINS), ("face", FACES), ("size", SIZES)):
            if isinstance(given.get(name), str | int) and given[name] in known:
                setattr(look, name, given[name])
        look.numbers = given.get("numbers") is True
        return look

    def public(self) -> dict[str, Any]:
        return {"paper": self.paper, "margin": self.margin, "face": self.face, "size": self.size, "numbers": self.numbers}  # fmt: skip

    @property
    def page(self) -> tuple[float, float]:
        return PAPERS[self.paper]

    @property
    def edge(self) -> float:
        return MARGINS[self.margin]


@dataclass(frozen=True)
class Picture:
    """One that every program can show: ``kind`` is png, jpg or gif. The size is in points."""

    data: bytes
    kind: str
    width: float
    height: float

    def placed(self, block: Block, line: float, page: float) -> tuple[float, float]:
        """How large it is on paper: as somebody chose, or its own size, and never larger than the page."""
        wide = line * block["p"] / 100 if block.get("p") else min(self.width, line)
        return (wide, wide * self.height / self.width) if wide * self.height / self.width <= page else (page * self.width / self.height, page)  # fmt: skip


@dataclass
class Document:
    """``pictures`` has the bytes for the keys in the blocks."""

    blocks: list[Block] = field(default_factory=list)
    title: str = ""
    look: Look = field(default_factory=Look)
    pictures: dict[str, bytes] = field(default_factory=dict)


@dataclass
class Item:
    """A paragraph that belongs to a list, as Word writes it: with a depth instead of a list in a list."""

    kind: str
    depth: int
    blocks: list[Block]
    start: int = 1
    on: bool = False
    key: str = ""  # Of its list. Another one begins a new list.


def nest(items: Sequence[Item]) -> list[Block]:
    """Put items with a depth into lists inside of lists."""
    found: list[Block] = []
    path: list[tuple[int, str, str, Block]] = []  # Depth, kind, key and list.
    for item in items:
        while path and (path[-1][0] > item.depth or (path[-1][0] == item.depth and path[-1][1:3] != (item.kind, item.key))):  # fmt: skip
            path.pop()
        if not path or path[-1][0] < item.depth:
            block: Block = {"t": "list", "k": item.kind, "items": []}
            if item.kind == "ol" and item.start > 1:
                block["start"] = item.start
            if path and len(path) < MAX_DEPTH:
                path[-1][3]["items"][-1]["b"].append(block)
            else:
                path.clear()
                found.append(block)
            path.append((item.depth, item.kind, item.key, block))
        path[-1][3]["items"].append({"b": item.blocks, **({"on": 1} if item.on else {})})
    return found


def face_of(name: str) -> str:
    """Which of Veil's kinds of letters comes closest to a font."""
    if MONOSPACE.search(name):
        return "mono"
    serif = r"times|serif|georgia|garamond|cambria|palatino|bookman|century|antiqua|roman|baskerville|minion|mincho|song|ming"
    return "serif" if re.search(serif, name, re.IGNORECASE) and "sans" not in name.lower() else "sans"


def blank(runs: list[Run]) -> bool:
    return not any(run.strip() if isinstance(run, str) else run.get("x", "").strip() or run.get("img") for run in runs)  # fmt: skip


def lifted(block: Block) -> list[Block]:
    """Pictures stand between paragraphs in a document, and not inside of them."""
    pictures = [run for run in block.get("r", ()) if isinstance(run, dict) and "img" in run]
    if not pictures:
        return [block]
    words = [run for run in block["r"] if not (isinstance(run, dict) and "img" in run)]
    found: list[Block] = [] if blank(words) else [{**block, "r": words}]
    for run in pictures:
        new: Block = {"t": "img", "src": run["img"]}
        new |= {name: run[name] for name in ("alt", "p") if run.get(name)}
        if block.get("al") in {"center", "right"}:
            new["al"] = block["al"]
        found.append(new)
    return found


def tidy(blocks: list[Block]) -> list[Block]:
    """Lift the pictures out of every paragraph, also inside of lists and tables."""
    found: list[Block] = []
    for block in blocks:
        if "b" in block:
            block["b"] = tidy(block["b"])
        for item in block.get("items", ()):
            item["b"] = tidy(item["b"])
        for row in block.get("rows", ()):
            for cell in row:
                cell["b"] = tidy(cell["b"])
        found += lifted(block)
    return found


def grid(rows: list[list[Block]]) -> tuple[list[list[tuple[int, Block | None, int]]], int]:
    """Where the cells of a table really stand: for each row the column, the cell and how wide it is.

    A place that a cell above covers has no cell. The second value is the number of columns.
    """
    found: list[list[tuple[int, Block | None, int]]] = []
    covered: dict[int, tuple[int, int]] = {}  # Column: how many more rows, and how wide.
    columns = 1
    for row in rows:
        line: list[tuple[int, Block | None, int]] = []
        below: dict[int, tuple[int, int]] = {}
        cells = iter(row)
        cell = next(cells, None)
        column = 0
        while column < MAX_COLUMNS and (cell is not None or any(at >= column for at in covered)):
            if column in covered:
                left, wide = covered[column]
                line.append((column, None, wide))
                if left > 1:
                    below[column] = (left - 1, wide)
            else:
                here = cell if cell is not None else {"b": []}
                cell = next(cells, None)
                wide = min(here.get("cs", 1), MAX_COLUMNS - column)
                wide = next((at for at in range(1, wide) if column + at in covered), wide)
                line.append((column, here, wide))
                if here.get("rs", 1) > 1:
                    below[column] = (here["rs"] - 1, wide)
            column += wide
        covered = below
        columns = max(columns, column)
        found.append(line)
    return found, columns


def local(element: Element) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def child(element: Element | None, *names: str) -> Element | None:
    """Follow the names from one element to the one inside of it."""
    for name in names:
        element = (
            next((item for item in element if local(item) == name), None) if element is not None else None
        )
    return element


def value(element: Element | None, name: str = "val") -> str:
    """An attribute, whatever its namespace is."""
    if element is not None:
        for key, text in element.items():
            if key.rpartition("}")[2] == name:
                return text
    return ""


class Packed:
    """A document that is a ZIP file. Nothing is unpacked to the disk, and names inside of it are only texts."""

    def __init__(self, file: BinaryIO) -> None:
        try:
            self._archive = zipfile.ZipFile(file)
        except (zipfile.BadZipFile, ValueError) as exc:
            file.seek(0)
            # Word locks a file with a password by putting it into an older kind of container.
            raise Refused(
                "locked" if file.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" else "broken"
            ) from exc
        entries = self._archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise Refused("large")
        self._entries = {entry.filename.replace("\\", "/").lstrip("/"): entry for entry in entries}
        self._left = MAX_TEXT

    def read(self, name: str, most: int = MAX_PART) -> bytes | None:
        """Read one part. What it announces about its size is not trusted."""
        entry = self._entries.get(name)
        if entry is None:
            return None
        if entry.flag_bits & 1:
            raise Refused("locked")
        if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise Refused("broken")
        try:
            with self._archive.open(entry) as part:
                data = part.read(most + 1)
        except (zipfile.BadZipFile, EOFError, OSError, ValueError) as exc:
            raise Refused("broken") from exc
        if len(data) > most:
            raise Refused("large")
        return data

    def tree(self, name: str) -> Element | None:
        data = self.read(name, min(MAX_PART, max(0, self._left)))
        if data is None:
            return None
        self._left -= len(data)
        try:
            return read_xml(data)
        except BadXml as exc:
            raise Refused("broken") from exc


class Pictures:
    """Gives the pictures of a file their keys. ``take`` returns an empty text for one that is missing."""

    def __init__(self, load: Callable[[str], bytes | None]) -> None:
        self._load = load
        self._keys: dict[str, str] = {}
        self.found: dict[str, bytes] = {}
        self._left = 256 * 1024**2

    def take(self, name: str) -> str:
        if name not in self._keys:
            data = self._load(name) if len(self.found) < MAX_PICTURES else None
            if not data or len(data) > self._left:
                self._keys[name] = ""
            else:
                self._left -= len(data)
                self._keys[name] = str(len(self.found) + 1)
                self.found[self._keys[name]] = data
        return self._keys[name]
