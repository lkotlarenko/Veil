# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes out of a PDF what nobody sees: names, dates, places, programs, attachments and scripts.

Copying pages into a new file is not enough. Photos keep the place where they were taken, comments keep
the name of their author, and programs leave notes about earlier versions.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter
from collections.abc import Iterator

from veil.addons.pdf.objects import Name, Objects, Ref, Value

MAX_UNPACKED = 256 * 1024**2
_NEXT_MARK = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
# Entries that say something about people, programs and earlier versions, or that do something by themselves.
HIDDEN = {
    b"Metadata": "notes", b"PieceInfo": "notes", b"LastModified": "notes", b"Thumb": "notes", b"Info": "notes",
    b"AA": "scripts", b"OpenAction": "scripts", b"JavaScript": "scripts",
    b"EmbeddedFiles": "attachments", b"AF": "attachments",
}  # fmt: skip
OF_COMMENTS = (b"T", b"M", b"CreationDate", b"NM")
ACTIVE = {b"JavaScript", b"Launch", b"SubmitForm", b"ImportData", b"ResetForm", b"Rendition", b"Movie", b"Sound", b"RichMediaExecute"}  # fmt: skip
CARRIERS = {b"FileAttachment": "attachments", b"Movie": "attachments", b"Sound": "attachments", b"Screen": "attachments",
            b"RichMedia": "attachments", b"3D": "attachments"}  # fmt: skip
# Below these, the keys are names that somebody chose, and mean nothing.
CHOSEN = {b"XObject", b"Font", b"ExtGState", b"ColorSpace", b"Pattern", b"Shading", b"Properties", b"CharProcs", b"Colorants",
          b"N", b"R", b"D"}  # fmt: skip


def clean(objects: Objects, *, comments: bool = True) -> Counter[str]:
    """Change the objects. Return how much of what was found. Without ``comments``, they are taken out too."""
    found: Counter[str] = Counter()
    chosen = {
        int(item[key]) for item in _dictionaries(objects) for key in CHOSEN if isinstance(item.get(key), Ref)
    }
    for number, value in objects.values.items():
        _drop(objects, value, number in chosen, found)
    for value in objects.values.values():
        if isinstance(value, dict) and b"Annots" in value:
            _clean_comments(objects, value, comments, found)
    for number, value in objects.values.items():
        if objects.is_stream(number) and _named(objects, value, b"Subtype") == b"Image":
            _clean_picture(objects, number, value, found)
    return found


def _dictionaries(objects: Objects) -> Iterator[dict[bytes, Value]]:
    waiting = list(objects.values.values())
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            yield item
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)


def _drop(objects: Objects, value: Value, chosen: bool, found: Counter[str]) -> None:
    waiting = [(value, chosen)]
    while waiting:
        item, chosen = waiting.pop()
        if isinstance(item, list):
            waiting.extend((part, False) for part in item)
        elif isinstance(item, dict):
            if not chosen:
                for key in HIDDEN.keys() & item.keys():
                    del item[key]
                    found[HIDDEN[key]] += 1
                if (
                    _named(objects, item, b"S") in ACTIVE
                ):  # An action may open a page or a website, and nothing else.
                    item.clear()
                    found["scripts"] += 1
            waiting.extend((part, key in CHOSEN and not chosen) for key, part in item.items())


def _named(objects: Objects, item: dict[bytes, Value], key: bytes) -> bytes:
    value = objects.resolve(item.get(key))
    return bytes(value) if isinstance(value, Name) else b""


def _clean_comments(objects: Objects, page: dict[bytes, Value], keep: bool, found: Counter[str]) -> None:
    notes = objects.resolve(page[b"Annots"])
    kept = []
    for entry in notes if isinstance(notes, list) else []:
        note = objects.resolve(entry)
        if not isinstance(note, dict):
            continue
        kind = _named(objects, note, b"Subtype")
        if carrier := CARRIERS.get(kind):
            found[carrier] += 1
            continue
        if kind != b"Link":
            found["comments"] += kind != b"Popup"
            if not keep:
                continue
        for key in OF_COMMENTS:
            if note.pop(key, None) is not None and key == b"T":
                found["authors"] += 1
        kept.append(entry)
    if kept:
        page[b"Annots"] = kept
    else:
        del page[b"Annots"]


# --- Pictures ---


def filters(objects: Objects, value: dict[bytes, Value]) -> list[bytes]:
    names = objects.resolve(value.get(b"Filter", []))
    return [bytes(objects.resolve(name) or b"") for name in (names if isinstance(names, list) else [names])]


def unpack(data: bytes) -> bytes:
    """Unpack a part, with a limit."""
    unpacker = zlib.decompressobj()
    result = unpacker.decompress(data, MAX_UNPACKED)
    if unpacker.unconsumed_tail:
        raise ValueError("too large")
    return result


def _clean_picture(objects: Objects, number: int, value: dict[bytes, Value], found: Counter[str]) -> None:
    names = filters(objects, value)
    if not names or names[-1] not in (b"DCTDecode", b"JPXDecode") or names[:-1] not in ([], [b"FlateDecode"]):
        return
    data = objects.stream(number)
    if len(names) == 2:
        try:
            data = unpack(data)
        except (ValueError, zlib.error):
            return  # It cannot be shown either.
        parameters = objects.resolve(value.get(b"DecodeParms"))
        last = parameters[-1] if isinstance(parameters, list) and parameters else None
        value.pop(b"DecodeParms", None)
        if isinstance(last, dict | Ref):
            value[b"DecodeParms"] = last
        value[b"Filter"] = Name(names[-1])
    cleaned = clean_jpeg(data) if names[-1] == b"DCTDecode" else clean_jpeg2000(data)
    if cleaned != data:
        found["pictures"] += 1
    if cleaned != data or len(names) == 2:
        objects.replace(number, cleaned)


def clean_jpeg(data: bytes) -> bytes:
    """Take the details of the camera, small previews and remarks out of a JPEG. Its picture stays the same.

    What lies behind the end goes too: phones put a second picture or a short film there.
    """
    if data[:2] != b"\xff\xd8":
        return data
    parts, at = [data[:2]], 2
    while at + 2 <= len(data) and data[at] == 0xFF:
        mark = data[at + 1]
        if mark == 0xFF:  # Filling.
            at += 1
            continue
        if mark == 0xD9:
            return b"".join([*parts, data[at : at + 2]])
        end = at + 2 + int.from_bytes(data[at + 2 : at + 4], "big")
        if mark == 0xDA and (after := _NEXT_MARK.search(data, end)):  # The picture itself has no length.
            end = after.start()
        part = data[at:end]
        # The colours need the profile (2) and the note of one program (14). A JFIF head (0) may hold a small picture.
        profile = mark == 0xE2 and part[4:16] == b"ICC_PROFILE\0"
        colours = mark == 0xEE and part[4:9] == b"Adobe"
        if mark == 0xE0 and part[4:9] == b"JFIF\0" and len(part) >= 18:
            parts.append(b"\xff\xe0\0\x10" + part[4:16] + b"\0\0")
        elif not (0xE0 <= mark <= 0xEF or mark == 0xFE) or profile or colours:
            parts.append(part)
        at = end
    return b"".join(parts)  # It was cut off. What is there can still be shown.


def clean_jpeg2000(data: bytes) -> bytes:
    """Take the notes out of a JPEG 2000, which is a row of boxes."""
    if data[4:8] != b"jP  ":
        return data
    parts, at = [], 0
    while at + 8 <= len(data):
        length = int.from_bytes(data[at : at + 4], "big")
        if length == 1:
            length = int.from_bytes(data[at + 8 : at + 16], "big")
        length = length or len(data) - at
        if length < 8:
            return data
        if data[at + 4 : at + 8] not in (b"xml ", b"uuid", b"uinf"):
            parts.append(data[at : at + length])
        at += length
    return b"".join(parts)
