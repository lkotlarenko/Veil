# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cards from a table: a text file in which each line has a front and a back, such as from a spreadsheet.

Files that Anki writes as text say in their first lines how they are made, such as ``#separator:tab``.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import itertools
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from veil.addons.cards.decks import BETWEEN, Decks, clean_deck_name
from veil.addons.cards.receiving import Receiver
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t
from veil.core.job import Job

ENDINGS = (".csv", ".tsv", ".txt")
MAX_BYTES = 64 * 1024**2
MAX_ROWS = 100_000
MAX_COLUMNS = 100
AT_ONCE = 200  # Rows that are saved together. Whoever learns meanwhile never waits for the whole file.
SAMPLE = 64 * 1024
MAX_HEAD = 20
_SEPARATORS = {"tab": "\t", "comma": ",", "semicolon": ";", "pipe": "|", "colon": ":", "space": " "}
FRONT = {"front", "question", "term", "word", "frente", "pergunta", "palavra", "termo", "anverso", "pregunta", "palabra", "término", "text", "side 1"}  # fmt: skip
BACK = {"back", "answer", "definition", "meaning", "translation", "verso", "resposta", "definição", "significado", "tradução", "reverso", "respuesta", "definición", "traducción", "side 2"}  # fmt: skip
TAGS = {"tags", "tag", "etiquetas", "marcadores"}
DECK = {"deck", "mazo", "baralho"}
DAMAGED = N("This table could not be read. Save it again as CSV with the encoding UTF-8.")
_SPACES = re.compile(r"[\s_]+")


@dataclass
class Shape:
    """What the columns of a file mean."""

    separator: str = ""
    html: bool = False
    deck: str = ""
    tags_everywhere: str = ""
    front: int = 0
    tags: int = -1
    decks: int = -1
    ignored: set[int] = field(default_factory=set)


def encoding_of(path: Path) -> str:
    """Find out how a text is written. Older programs for tables still use the letters of Western Europe only."""
    with path.open("rb") as file:
        head = file.read(4)
        if head.startswith(codecs.BOM_UTF8):
            return "utf-8-sig"
        if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return "utf-16"
        file.seek(0)
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while part := file.read(1024**2):
                decoder.decode(part)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    return "utf-8"


def separator_of(sample: str, name: str) -> str:
    """Return the sign that splits the most lines. A comma can also be a part of the text."""
    if name.lower().endswith(".tsv"):
        return "\t"
    lines = sample.splitlines()[:200]
    split = {sign: sum(len(row) > 1 for row in csv.reader(lines, delimiter=sign)) for sign in "\t;,|"}
    return max(split, key=lambda sign: split[sign]) if any(split.values()) else ","


def _read_head(file: TextIO, shape: Shape) -> None:
    """Read the first lines that say something about the file, and go back to the first line of the table."""
    for _ in range(MAX_HEAD):
        place = file.tell()
        line = file.readline(1000)
        name, colon, value = line.rstrip("\r\n").partition(":")
        if not line.startswith("#") or not colon:
            file.seek(place)
            return
        value = value.strip()
        match name[1:].strip().casefold():
            case "separator":
                shape.separator = _SEPARATORS.get(value.casefold(), value[:1])
            case "html":
                shape.html = value.casefold() == "true"
            case "deck":
                shape.deck = value
            case "tags":
                shape.tags_everywhere = value
            case "tags column":
                shape.tags = _column(value)
            case "deck column":
                shape.decks = _column(value)
            case "notetype column" | "guid column":
                shape.ignored.add(_column(value))


def _column(value: str) -> int:
    return int(value) - 1 if value.isascii() and value.isdigit() and 0 < int(value[:4]) <= MAX_COLUMNS else -1


def _has_titles(row: list[str], shape: Shape) -> bool:
    """Tell whether the first row names the columns, and learn from it."""
    names = [cell.strip().casefold() for cell in row]
    fronts, backs = ([at for at, name in enumerate(names) if name in known] for known in (FRONT, BACK))
    if not fronts or not backs or fronts[0] == backs[0]:
        return False
    shape.front = fronts[0]
    for at, name in enumerate(names):
        if name in TAGS:
            shape.tags = at
        elif name in DECK:
            shape.decks = at
    return True


def rows_of(path: Path, name: str) -> Iterator[tuple[Shape, str, str, str, str]]:
    """Return the front, the back, the tags and the deck of each row. An empty front or back means a useless row."""
    if path.stat().st_size > MAX_BYTES:
        raise Problem(t("This table is larger than {most} MB.", most=MAX_BYTES // 1024**2))
    try:
        with path.open(encoding=encoding_of(path), newline="") as file:
            shape = Shape()
            _read_head(file, shape)
            place = file.tell()
            sample = file.read(SAMPLE)
            file.seek(place)
            rows = csv.reader(file, delimiter=shape.separator or separator_of(sample, name))
            first = next(rows, None)
            if first is None:
                return
            for row in rows if _has_titles(first, shape) else itertools.chain([first], rows):
                if not any(cell.strip() for cell in row):
                    continue
                cells = [cell.strip() for cell in row[:MAX_COLUMNS]]
                special = {shape.tags, shape.decks, *shape.ignored}
                texts = [cell for at, cell in enumerate(cells) if at not in special and at != shape.front]
                front = cells[shape.front] if shape.front < len(cells) and shape.front not in special else ""
                if shape.front in special and texts:
                    front = texts.pop(0)
                between = "<br><br>" if shape.html else "\n\n"
                yield shape, front, between.join(text for text in texts if text), _cell(cells, shape.tags), _cell(cells, shape.decks)  # fmt: skip
    except (csv.Error, UnicodeError) as exc:
        raise Problem(DAMAGED) from exc


def _cell(cells: list[str], at: int) -> str:
    return cells[at] if 0 <= at < len(cells) else ""


def deck_for(name: str) -> str:
    """The name of a file as the name of a deck."""
    stem = _SPACES.sub(" ", Path(name).stem).replace(BETWEEN, " ").strip()
    try:
        return clean_deck_name(stem)
    except Problem:
        return t("Imported")


class Tables:
    def __init__(self, receiver: Receiver, decks: Decks, database: Database) -> None:
        self._receiver = receiver
        self._decks = decks
        self._database = database

    def take(self, job: Job, path: Path, name: str) -> dict[str, Any]:
        """Add a card for each row. A file that comes again only brings what is new or changed in it."""
        before = {deck.id for deck in self._decks.all()}
        added: list[str] = []
        try:
            return self._take(job, path, name, added)
        except BaseException:  # Such as a wrong line in the middle, or somebody who presses Stop.
            for start in range(0, len(added), AT_ONCE):
                with self._database.transaction():
                    for guid in added[start : start + AT_ONCE]:
                        self._database.write("DELETE FROM cards_notes WHERE guid = ?", guid)
            for deck in reversed(self._decks.all()):
                if deck.id not in before and not self._database.read("SELECT 1 FROM cards_cards WHERE deck = ?", deck.id):  # fmt: skip
                    self._database.write("DELETE FROM cards_decks WHERE id = ?", deck.id)
            raise

    def _take(self, job: Job, path: Path, name: str, added: list[str]) -> dict[str, Any]:
        size = max(1, path.stat().st_size)
        count: Counter[str] = Counter()
        fronts: Counter[str] = Counter()
        decks: dict[str, int] = {}
        read = 0
        rows = enumerate(rows_of(path, name), 1)
        while batch := list(itertools.islice(rows, AT_ONCE)):
            job.check()
            if batch[-1][0] > MAX_ROWS:
                raise Problem(t("This table has too many rows. Veil takes up to {most} at once.", most=number_text(MAX_ROWS)))  # fmt: skip
            with self._receiver.saving(len(batch)):
                for _, (shape, front, back, tags, own_deck) in batch:
                    read += len(front) + len(back)
                    if not front or not back:
                        count["skipped"] += 1
                        continue
                    deck = own_deck or shape.deck or deck_for(name)
                    if deck not in decks:
                        decks[deck] = self._decks.ensure(deck)
                    fronts[key := f"{decks[deck]}:{front}"] += (
                        1  # A word can be there twice, with another meaning.
                    )
                    mark = hashlib.sha256(f"{key}:{fronts[key]}".encode("utf-8", "replace")).hexdigest()[:32]
                    try:
                        what = self._receiver.one(f"table:{mark}", decks[deck], (front, back), [*shape.tags_everywhere.split(), *tags.split()], html=shape.html)  # fmt: skip
                    except Problem:
                        what = "skipped"
                    count[what] += 1
                    if what == "added":
                        added.append(f"table:{mark}")
            job.progress(done=min(99, 100 * read // size), total=100, current=N("Reading the cards"))
        if not count.total() - count["skipped"]:
            raise Problem("Veil found no cards in this table. Each line needs a front and a back.")
        job.progress(done=100, total=100)
        return {
            "added": count["added"], "updated": count["changed"], "same": count["same"] + count["own"], "skipped": count["skipped"],
            "cards": count["added"], "media": 0, "left_out": 0, "decks": list(decks)[:20], "deck_count": len(decks),
        }  # fmt: skip
