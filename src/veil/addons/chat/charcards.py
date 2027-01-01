# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads and writes character cards: the open formats V1, V2 and V3, as a picture with text inside or as JSON.

A card comes from a stranger. Every part of it has a limit and a type, nothing in it is ever run, and no address in it is opened.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.letters import visible
from veil.core.media.animated_files import PNG_START, png_chunk

MAX_FILE = 30 * 1024**2
MAX_CHUNKS = 20_000
MAX_CARD = 4 * 1024**2  # Bytes of JSON.
MAX_LONG, MAX_SHORT, MAX_NAME, MAX_TAG = 100_000, 300, 80, 40
MAX_GREETINGS, MAX_TAGS = 50, 50
MAX_EXTRA = 1024**2  # What Veil does not know, and gives back with the next export.
V2, V3 = b"chara", b"ccv3"
NO_CARD = N(
    "There is no character in this file. Veil reads character cards as PNG pictures and as JSON files."
)
DAMAGED = N("This character card is damaged, so Veil did not take it over.")
LARGE = N("This character card is too large.")
# How the fields are called in a card, and here.
LONG = {"description": "personality", "scenario": "scenario", "mes_example": "examples", "creator_notes": "notes",
        "system_prompt": "prompt", "post_history_instructions": "reminder"}  # fmt: skip
_KNOWN = {*LONG, "name", "personality", "first_mes", "alternate_greetings", "tags"}


@dataclass
class Card:
    """A character, without its picture. This is also what a page sends."""

    name: str
    tagline: str = ""
    personality: str = ""
    scenario: str = ""
    greetings: list[str] = field(default_factory=list)
    examples: str = ""
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    prompt: str = ""
    reminder: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def clean(value: object, most: int = MAX_LONG) -> str:
    """Return a text of several lines without what nobody sees. Another kind of value is a mistake."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Problem(DAMAGED)
    if len(value) > most:
        raise Problem(t("Use up to {most} characters.", most=f"{most:,}"), status=413)
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    # Without control characters, and without marks that turn the direction of a text around.
    return "".join(
        sign for sign in text if sign in "\n\t\u200c\u200d" or (unicodedata.category(sign) not in {"Cc", "Cs", "Co"} and sign not in _TURNS)
    ).strip()  # fmt: skip


_TURNS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"


def _texts(value: object, most: int, each: int) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise Problem(DAMAGED)
    if len(value) > most:
        raise Problem(LARGE, status=413)
    return [text for text in (clean(one, each) for one in value) if text]


def checked(given: Mapping[str, Any]) -> Card:
    """What a page sends for a character."""
    name = visible(given.get("name") if isinstance(given.get("name"), str) else "", MAX_NAME)
    if not name:
        raise Problem("Give the character a name.")
    tags = [visible(tag, MAX_TAG) for tag in _texts(given.get("tags"), MAX_TAGS, MAX_LONG)]
    extra = given.get("extra") or {}
    return Card(
        name=name,
        tagline=visible(clean(given.get("tagline")), MAX_SHORT),
        greetings=_texts(given.get("greetings"), MAX_GREETINGS, MAX_LONG),
        tags=list(dict.fromkeys(tag for tag in tags if tag)),
        extra=extra if isinstance(extra, dict) else {},
        **{key: clean(given.get(key)) for key in LONG.values()},
    )


# --- Reading ---


def read(data: bytes) -> Card:
    """Return the character in a file. Raise a Problem if there is none, or if something is wrong with it."""
    if len(data) > MAX_FILE:
        raise Problem(LARGE, status=413)
    return _from_json(_inside(data) if data.startswith(PNG_START) else data)


def is_picture(data: bytes) -> bool:
    return data.startswith(PNG_START)


def _inside(data: bytes) -> bytes:
    """The text of a card in a picture. The newest format wins."""
    found: dict[bytes, bytes] = {}
    at = len(PNG_START)
    for _ in range(MAX_CHUNKS):
        if at + 12 > len(data):
            break
        size, kind = int.from_bytes(data[at : at + 4], "big"), data[at + 4 : at + 8]
        if at + 12 + size > len(data):
            raise Problem(DAMAGED)
        if kind == b"IEND":
            break
        if kind == b"tEXt":
            # Only as much as a name needs is looked at before the size is checked.
            name, mark, _rest = data[at + 8 : at + 8 + min(size, 80)].partition(b"\0")
            if mark and name.lower() in (V2, V3):
                if size > MAX_CARD * 4 // 3 + 100:
                    raise Problem(LARGE, status=413)
                found[name.lower()] = data[at + 8 + len(name) + 1 : at + 8 + size]
        at += 12 + size
    else:
        raise Problem(DAMAGED)
    text = found.get(V3) or found.get(V2)
    if not text:
        raise Problem(NO_CARD)
    try:
        return base64.b64decode(re.sub(rb"[\r\n]", b"", text), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise Problem(DAMAGED) from exc


def _no_number(text: str) -> Any:
    raise ValueError(text)


def _from_json(data: bytes) -> Card:
    if len(data) > MAX_CARD:
        raise Problem(LARGE, status=413)
    try:
        found = json.loads(data.decode("utf-8-sig"), parse_constant=_no_number)
    except (ValueError, RecursionError) as exc:
        raise Problem(NO_CARD) from exc
    if not isinstance(found, dict):
        raise Problem(NO_CARD)
    spec = found.get("spec")
    inside = found.get("data") if isinstance(spec, str) and spec.startswith("chara_card_v") else found
    if not isinstance(inside, dict):
        raise Problem(DAMAGED)
    if not isinstance(inside.get("name"), str) or not {"description", "personality", "first_mes"} & set(inside):  # fmt: skip
        raise Problem(NO_CARD)
    values: dict[str, Any] = {own: clean(inside.get(theirs)) for theirs, own in LONG.items()}
    character = clean(inside.get("personality"))  # A short text next to the long description.
    if character:
        values["personality"] = "\n\n".join(filter(None, [values["personality"], character]))
    greetings = [clean(inside.get("first_mes")), *_texts(inside.get("alternate_greetings"), MAX_GREETINGS, MAX_LONG)]  # fmt: skip
    extra = {key: value for key, value in inside.items() if key not in _KNOWN and key != "assets"}
    try:
        if len(json.dumps(extra)) > MAX_EXTRA:
            extra = {}
    except RecursionError:
        extra = {}
    first = next((line for line in values["notes"].split("\n") if line.strip()), "")
    return checked({**values, "name": inside["name"], "greetings": [one for one in greetings if one][:MAX_GREETINGS],
                    "tags": _texts(inside.get("tags"), 1000, MAX_LONG)[:MAX_TAGS], "tagline": first[:MAX_SHORT], "extra": extra})  # fmt: skip


# --- Writing ---


def _data(card: Card) -> dict[str, Any]:
    first, *others = card.greetings or [""]
    return {
        "creator": "", "character_version": "", "extensions": {}, **card.extra, "name": card.name, "description": card.personality, "personality": "",
        "scenario": card.scenario, "first_mes": first, "mes_example": card.examples, "creator_notes": card.notes or card.tagline, "system_prompt": card.prompt,
        "post_history_instructions": card.reminder, "alternate_greetings": others, "tags": card.tags,
    }  # fmt: skip


def to_json(card: Card, version: int = 2) -> bytes:
    data = _data(card)
    if version == 3:
        data = {"group_only_greetings": [], **data}
    told = {"spec": f"chara_card_v{version}", "spec_version": f"{version}.0", "data": data}
    return json.dumps(told, ensure_ascii=False, indent=2 if version == 2 else None).encode("utf-8", "replace")


def to_png(card: Card, picture: bytes) -> bytes:
    """Put a character into a PNG, in both formats, so that older and newer programs can read it."""
    if not picture.startswith(PNG_START):
        raise ValueError("not a PNG")
    end = len(PNG_START) + 12 + int.from_bytes(picture[len(PNG_START) : len(PNG_START) + 4], "big")
    chunks = b"".join(
        png_chunk(b"tEXt", name + b"\0" + base64.b64encode(to_json(card, version)))
        for name, version in ((V2, 2), (V3, 3))
    )
    return picture[:end] + chunks + picture[end:]
