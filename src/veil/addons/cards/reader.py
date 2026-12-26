# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens a package of Anki in a process of its own. Packages can come from anybody.

It gets one line of JSON and works in the folder of the job, where it writes ``head.json``,
``notes.jsonl`` and the media as ``media-<number>``. Names from the package never become paths. What it
says on its output is one JSON object per line. Veil imports nothing from here, and this file imports
nothing of Veil, so that a broken database can only end this process.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import zipfile
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Any

MEMORY = 2 * 1024**3
CHUNK = 1024 * 1024
MAX_ENTRIES = 100_010
MAX_DATABASE = 2 * 1024**3
MAX_LIST = 32 * 1024**2  # The list of media, and the description of decks and kinds of notes.
MAX_MEDIA_FILE = 100 * 1000**2
MAX_NOTES = 500_000
MAX_CARDS = 1_000_000
MAX_REVIEWS = 2_000_000
MAX_FIELDS = 100
MAX_TEMPLATES = 50
MAX_TEXT = 1_000_000  # Characters of one note.
MAX_VALUE = 32 * 1024**2  # Bytes of one value in the database.
REPORT_EVERY = 8 * 1024**2
DATABASES = ("collection.anki21b", "collection.anki21", "collection.anki2")
BETWEEN_FIELDS = "\x1f"


class Unusable(Exception):
    """The text is a key of PROBLEMS in packages.py."""


def tell(**answer: Any) -> None:
    sys.stdout.write(json.dumps(answer) + "\n")
    sys.stdout.flush()


def limit_resources() -> None:
    """Let the system end this process if it needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    limits = (
        (resource.RLIMIT_AS, MEMORY),
        (resource.RLIMIT_FSIZE, MAX_DATABASE + CHUNK),
        (resource.RLIMIT_CORE, 0),
    )
    for kind, value in limits:
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


# --- The archive ---


class Room:
    """Counts every byte that is really written, whatever the package announced."""

    def __init__(self, most: int) -> None:
        self._left = most
        self._silent = 0

    def spend(self, count: int) -> None:
        self._left -= count
        self._silent += count
        if self._left < 0:
            raise Unusable("large")
        if self._silent >= REPORT_EVERY:
            tell(wrote=self._silent)
            self._silent = 0

    def finish(self) -> None:
        tell(wrote=self._silent)
        self._silent = 0


def open_package(path: str) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
    """Check the whole table of contents before anything is read. Real packages are flat."""
    archive = zipfile.ZipFile(path)
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise Unusable("many")
    found: dict[str, zipfile.ZipInfo] = {}
    for entry in entries:
        name = entry.orig_filename
        kind = entry.external_attr >> 16 & 0o170000
        if (
            name in found or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", name) or ".." in name
            or entry.flag_bits & 0x1 or kind not in {0, 0o100000} or entry.is_dir()
            or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
        ):  # fmt: skip
            raise Unusable("strange")
        found[name] = entry
    return archive, found


def pieces(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, packed: bool) -> Iterator[bytes]:
    """Return the content in small pieces, however strongly it was packed."""
    with archive.open(entry) as file:
        if not packed:
            while chunk := file.read(CHUNK):
                yield chunk
            return
        try:
            from compression import zstd  # type: ignore[import-not-found,unused-ignore]
        except ImportError:
            raise Unusable("modern") from None
        options = {zstd.DecompressionParameter.window_log_max: 27}
        try:
            unpacker = zstd.ZstdDecompressor(options=options)
            data = file.read(CHUNK)
            while not unpacker.eof:
                chunk = unpacker.decompress(data, max_length=CHUNK)
                if chunk:
                    yield chunk
                data = b"" if not unpacker.needs_input else file.read(CHUNK)
                if not data and unpacker.needs_input and not unpacker.eof:
                    raise Unusable("damaged")
        except zstd.ZstdError as exc:
            raise Unusable("damaged") from exc


def write_file(parts: Iterator[bytes], target: str, most: int, room: Room) -> int:
    size = 0
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(descriptor, "wb") as out:
        for part in parts:
            size += len(part)
            if size > most:
                raise Unusable("large")
            room.spend(len(part))
            out.write(part)
    return size


def read_small(parts: Iterator[bytes]) -> bytes:
    data = bytearray()
    for part in parts:
        data += part
        if len(data) > MAX_LIST:
            raise Unusable("large")
    return bytes(data)


# --- Protocol buffers, as far as packages use them ---


def messages(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """Read the fields of one message. Everything that does not fit is an error."""
    at = 0

    def number() -> int:
        nonlocal at
        value = shift = 0
        while True:
            if at >= len(data) or shift > 63:
                raise Unusable("damaged")
            byte = data[at]
            at += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return value

    while at < len(data):
        key = number()
        kind = key & 7
        if kind == 0:
            yield key >> 3, number()
            continue
        size = number() if kind == 2 else {1: 8, 5: 4}.get(kind, -1)
        if size < 0 or at + size > len(data):
            raise Unusable("damaged")
        yield key >> 3, data[at : at + size]
        at += size


def text_of(data: bytes, field: int) -> str:
    for number, value in messages(data):
        if number == field and isinstance(value, bytes):
            return value.decode("utf-8", "replace")
    return ""


def number_of(data: bytes, field: int) -> int:
    for number, value in messages(data):
        if number == field and isinstance(value, int):
            return value
    return 0


# --- The database ---


def whole(value: object, low: int = -(2**53), high: int = 2**53) -> int:
    """A column of SQLite can hold anything, whatever its type says."""
    if isinstance(value, float) and value == value and abs(value) < 2**53:
        value = int(value)
    return min(max(value, low), high) if isinstance(value, int) else 0


def words(value: object, limit: int = MAX_TEXT) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    text = (
        value[:limit]
        if isinstance(value, str)
        else str(value)[:100]
        if isinstance(value, int | float)
        else ""
    )
    return text.encode("utf-8", "replace").decode("utf-8")


def open_database(path: str) -> sqlite3.Connection:
    """Open it read-only, and allow nothing but reading plain tables."""
    address = f"file:{path}?mode=ro&immutable=1"  # The path is a fixed name in the current folder.
    base = sqlite3.connect(address, uri=True, isolation_level=None)
    base.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE)
    base.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    base.setlimit(sqlite3.SQLITE_LIMIT_TRIGGER_DEPTH, 0)
    base.text_factory = lambda data: data.decode("utf-8", "replace")
    base.create_collation(
        "unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold())
    )
    for pragma in ("trusted_schema = OFF", "query_only = ON", "cell_size_check = ON", "mmap_size = 0",
                   "temp_store = FILE", "cache_size = -65536"):  # fmt: skip
        base.execute(f"PRAGMA {pragma}")
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ}

    def permit(action: int, first: str | None, second: str | None, *_: Any) -> int:
        harmless = action == sqlite3.SQLITE_FUNCTION and second in {"length", "count"}
        return sqlite3.SQLITE_OK if action in allowed or harmless else sqlite3.SQLITE_DENY

    base.set_authorizer(permit)
    return base


def tables(base: sqlite3.Connection) -> set[str]:
    """Return the names of real tables. A view or virtual table could run code while it is read."""
    found = set()
    for kind, name, sql in base.execute("SELECT type, name, sql FROM sqlite_master LIMIT 1000"):
        if kind == "table" and re.match(r"\s*CREATE\s+TABLE\b", words(sql, 1000), re.IGNORECASE):
            found.add(words(name, 200))
    return found


def columns(base: sqlite3.Connection, sql: str) -> Iterator[tuple[Any, ...]]:
    return iter(base.execute(sql))


def make_model(name: str, gaps: bool, fields: list[str], templates: list[list[str]]) -> dict[str, Any] | None:
    """Return a kind of note, or nothing if Veil cannot show it."""
    if not 0 < len(fields) <= MAX_FIELDS or not 0 < len(templates) <= MAX_TEMPLATES:
        return None
    if any("image-occlusion" in side for template in templates for side in template[1:]):
        return None
    return {"name": name[:100] or "Imported", "gaps": gaps, "fields": fields, "templates": templates}


def old_head(base: sqlite3.Connection) -> tuple[dict[int, str], dict[int, Any]]:
    """Decks and kinds of notes as JSON, as older versions of Anki store them."""
    row = base.execute("SELECT decks, models FROM col LIMIT 1").fetchone()
    try:
        decks, models = json.loads(words(row[0], MAX_LIST)), json.loads(words(row[1], MAX_LIST))
        names = {whole(int(key)): words(value["name"], 1500) for key, value in decks.items()}
        found = {}
        for key, value in models.items():
            fields = [
                words(item["name"], 200)
                for item in sorted(value["flds"], key=lambda item: whole(item["ord"]))
            ]
            templates = [
                [words(item["name"], 200), words(item["qfmt"], 65536), words(item["afmt"], 65536)]
                for item in sorted(value["tmpls"], key=lambda item: whole(item["ord"]))
            ]
            found[whole(int(key))] = make_model(
                words(value["name"], 200), value.get("type") == 1, fields, templates
            )
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError) as exc:
        raise Unusable("damaged") from exc
    return names, found


def new_head(base: sqlite3.Connection) -> tuple[dict[int, str], dict[int, Any]]:
    """The same from the tables of newer versions."""
    names = {
        whole(key): words(name, 1500).replace(BETWEEN_FIELDS, "::")
        for key, name in columns(base, "SELECT id, name FROM decks LIMIT 100000")
    }
    fields: dict[int, list[str]] = {}
    for key, name in columns(base, "SELECT ntid, name FROM fields ORDER BY ntid, ord LIMIT 1000000"):
        fields.setdefault(whole(key), []).append(words(name, 200))
    templates: dict[int, list[list[str]]] = {}
    for key, name, config in columns(
        base, "SELECT ntid, name, config FROM templates ORDER BY ntid, ord LIMIT 500000"
    ):
        data = config if isinstance(config, bytes) else b""
        sides = [text_of(data, 1)[:65536], text_of(data, 2)[:65536]]
        templates.setdefault(whole(key), []).append([words(name, 200), *sides])
    models = {}
    for key, name, config in columns(base, "SELECT id, name, config FROM notetypes LIMIT 100000"):
        number = whole(key)
        gaps = number_of(config, 1) == 1 if isinstance(config, bytes) else False
        models[number] = make_model(words(name, 200), gaps, fields.get(number, []), templates.get(number, []))
    return names, models


def groups(rows: Iterator[tuple[Any, ...]]) -> Callable[[int], list[tuple[Any, ...]]]:
    """Take rows that are sorted by their first column, and return those for one number after another."""
    waiting: list[tuple[Any, ...]] = []

    def take(number: int) -> list[tuple[Any, ...]]:
        found: list[tuple[Any, ...]] = []
        while True:
            row = waiting.pop() if waiting else next(rows, None)
            if row is None:
                return found
            if whole(row[0]) > number:
                waiting.append(row)
                return found
            if whole(row[0]) == number and len(found) < 10_000:
                found.append(row)

    return take


def memory_of(data: object) -> list[float] | None:
    """Read what FSRS of Anki knows about a card: stability, difficulty and the last answer."""
    try:
        found = json.loads(words(data, 5000) or "{}")
        values = [float(found.get("s") or 0), float(found.get("d") or 0), float(found.get("lrt") or 0)]
    except (TypeError, ValueError, AttributeError, RecursionError):
        return None
    return values if all(value == value and 0 <= value < 1e12 for value in values) else None


def read_notes(base: sqlite3.Connection, out: IO[str], with_reviews: bool, room: Room) -> dict[str, int]:
    """Write one line for each note with its cards and their answers."""
    cards = groups(columns(
        base, "SELECT nid, id, did, ord, type, queue, due, ivl, factor, reps, lapses, odue, odid, flags, data"  # noqa: S608 - fixed texts
              f" FROM cards ORDER BY nid, ord LIMIT {MAX_CARDS + 1}",
    ))  # fmt: skip
    reviews = groups(columns(
        base, "SELECT cards.nid, cid, revlog.id, ease, revlog.ivl, lastIvl, time, revlog.type"  # noqa: S608 - fixed texts
              f" FROM revlog JOIN cards ON cards.id = cid ORDER BY cards.nid, cid, revlog.id LIMIT {MAX_REVIEWS}",
    )) if with_reviews else (lambda number: [])  # fmt: skip
    counts = {"notes": 0, "cards": 0, "damaged": 0}
    total = whole(base.execute("SELECT count(*) FROM notes").fetchone()[0])
    if total > MAX_NOTES or whole(base.execute("SELECT count(*) FROM cards").fetchone()[0]) > MAX_CARDS:
        raise Unusable("many")
    for key, guid, model, changed, tags, size, fields in columns(
        base, "SELECT id, guid, mid, mod, tags, length(flds), flds FROM notes ORDER BY id"
    ):
        number = whole(key)
        own, answers = cards(number), reviews(number)
        if whole(size) > MAX_TEXT or not own:
            counts["damaged"] += 1
            continue
        by_card: dict[int, list[list[int]]] = {}
        for row in answers:
            by_card.setdefault(whole(row[1]), []).append([whole(value) for value in row[2:]])
        line = json.dumps({
            "guid": words(guid, 200), "model": whole(model), "changed": whole(changed), "tags": words(tags, 10_000),
            "fields": words(fields).split(BETWEEN_FIELDS)[: MAX_FIELDS + 1],
            "cards": [
                [*(whole(value) for value in row[2:14]), memory_of(row[14]), by_card.get(whole(row[1]), [])]
                for row in own
            ],
        })  # fmt: skip
        room.spend(len(line))
        out.write(line + "\n")
        counts["notes"] += 1
        counts["cards"] += len(own)
        if counts["notes"] % 500 == 0:
            tell(notes=counts["notes"], total=total)
    return counts


# --- Media ---


def media_list(data: bytes, modern: bool) -> list[tuple[str, str]]:
    """Return pairs of the name in the archive and the name in the cards."""
    if modern:
        found: list[tuple[str, str]] = []
        for index, (field, value) in enumerate(messages(data)):
            if field == 1 and isinstance(value, bytes):
                found.append((str(number_of(value, 255) or index), text_of(value, 1)))
        return found
    try:
        listed = json.loads(data or b"{}")
        return [(str(key), words(name, 1000)) for key, name in listed.items()]
    except (ValueError, AttributeError, RecursionError) as exc:
        raise Unusable("damaged") from exc


def main() -> None:
    task = json.loads(sys.stdin.buffer.readline())
    limit_resources()
    room = Room(int(task["room"]))
    archive, entries = open_package(task["package"])
    name = next((item for item in DATABASES if item in entries), "")
    if not name:
        raise Unusable("other")
    modern = name.endswith("b")
    tell(needs=sum(entry.file_size for entry in entries.values()))
    write_file(pieces(archive, entries[name], modern), "package.db", MAX_DATABASE, room)
    base = open_database("package.db")
    present = tables(base)
    if not {"col", "notes", "cards"} <= present:
        raise Unusable("damaged")
    decks, models = new_head(base) if "notetypes" in present else old_head(base)
    created = whole(base.execute("SELECT crt FROM col LIMIT 1").fetchone()[0], 0, 2**33)
    with Path("notes.jsonl").open("x", encoding="utf-8") as out:
        counts = read_notes(base, out, bool(task["progress"]) and "revlog" in present, room)
    base.close()
    Path("package.db").unlink()
    listed = (
        media_list(read_small(pieces(archive, entries["media"], modern)), modern)
        if "media" in entries
        else []
    )
    media, missing = [], 0
    for index, (inside, called) in enumerate(listed):
        entry = entries.get(inside) if inside.isdigit() else None
        if entry is None or not called:
            missing += 1
            continue
        target = f"media-{index}"
        try:
            write_file(pieces(archive, entry, modern), target, MAX_MEDIA_FILE, room)
        except Unusable as exc:
            if str(exc) != "large" or Path(target).stat().st_size < MAX_MEDIA_FILE - CHUNK:
                raise
            Path(target).unlink()
            missing += 1
            continue
        media.append([index, called[:1000]])
        if index % 50 == 0:
            tell(media=index, total=len(listed))
    room.finish()
    with Path("head.json").open("x", encoding="utf-8") as out:
        json.dump({"decks": decks, "models": models, "created": created, "media": media,
                   "missing": missing, **counts}, out)  # fmt: skip
    tell(finished=True)


if __name__ == "__main__":
    try:
        main()
    except Unusable as problem:
        tell(problem=str(problem))
    except (sqlite3.Error, zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OverflowError,
            UnicodeError, ValueError, TypeError, IndexError):  # fmt: skip
        tell(problem="damaged")
    except MemoryError:
        tell(problem="large")
    except OSError:
        tell(problem="disk")
