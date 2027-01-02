# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What files say about themselves: title, author, date and more. For videos and sound; pictures have picture_details.py.

FFmpeg gets every value as one argument that starts with a name from this file, so a value cannot become
an option, another tag or a file. Tags of a file are strange text: short, few and never trusted.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t

LINES = ("title", "artist", "album", "author", "copyright")
FIELDS = (*LINES, "description", "date")
PICTURE_FIELDS = ("title", "author", "description", "copyright", "date")
MAX_LINE = 200
MAX_TEXT = 2000  # The command line of Windows is short.
MAX_ROWS = 200
MAX_VALUE = 500
MAX_LABEL = 60
# How FFmpeg calls each field. All of them are emptied, and the first one gets the new value.
_NAMES = {
    "title": ("title",),
    "artist": ("artist", "album_artist", "performer"),
    "album": ("album",),
    "author": ("composer", "author", "writer"),
    "copyright": ("copyright",),
    "description": ("comment", "description", "synopsis", "summary"),
    "date": ("date", "year", "creation_time", "date_released", "originaldate"),
}
_MISSING = {"wav": ("author",), "mov": ("author",)}  # What a kind of file has no place for.
_AT_THE_SOUND = {"opus", "ogg", "oga"}
_KNOWN = {name: known for known, names in _NAMES.items() for name in names}
_WORDS = {
    "album_artist": N("Artist of the album"), "performer": N("Performer"), "composer": N("Author"), "writer": N("Writer"),
    "comment": N("Comment"), "synopsis": N("Long description"), "summary": N("Summary"), "creation_time": N("Made on"),
    "year": N("Year"), "genre": N("Genre"), "track": N("Track"), "disc": N("Disc"), "encoder": N("Program that made it"),
    "encoded_by": N("Encoded by"), "language": N("Language"), "lyrics": N("Lyrics"), "make": N("Maker of the camera"),
    "model": N("Camera"), "software": N("Program"), "location": N("Place"), "location-eng": N("Place"), "publisher": N("Publisher"),
    "tsrc": N("Recording number"), "isrc": N("Recording number"), "handler_name": N("Name of the track"), "rating": N("Rating"),
    "show": N("Series"), "episode_id": N("Episode"), "season_number": N("Season"), "major_brand": N("Kind of container"),
    "minor_version": N("Version of the container"), "compatible_brands": N("Plays like"), "vendor_id": N("Maker of the program"),
    "lyrics-eng": N("Lyrics"), "bpm": N("Beats per minute"), "tbpm": N("Beats per minute"),
    "com.apple.quicktime.make": N("Maker of the camera"), "com.apple.quicktime.model": N("Camera"),
    "com.apple.quicktime.software": N("Program"), "com.apple.quicktime.creationdate": N("Made on"),
    "com.apple.quicktime.location.iso6709": N("Place"), "com.android.version": N("Version of Android"),
    "com.android.manufacturer": N("Maker of the phone"), "com.android.model": N("Phone"),
}  # fmt: skip
_PLACES = ("location", "location-eng", "com.apple.quicktime.location.iso6709")
_PLACE = re.compile(r"([+-]\d{2}(?:\.\d+)?)([+-]\d{3}(?:\.\d+)?)", re.ASCII)
_WITH_LANGUAGE = re.compile(r"([a-z_]{4,12})-([a-z]{3})")
_DATE = re.compile(r"(\d{4})(?:-(\d\d)(?:-(\d\d)(?:[ T](\d\d):(\d\d)(?::(\d\d))?)?)?)?", re.ASCII)
_TURNS_TEXT = {*range(0x202A, 0x202F), *range(0x2066, 0x206A)}  # Signs that show a text in another order.


MAX_SOURCE = 2000
_SOURCE = re.compile(r"https?://[^\s\\<>\"'/@]+(?:[/?#][^\s\\<>\"]*)?")
SOURCE = "comment"  # Every kind of video and sound has a place for this one, and other programs show it.


def web_source(value: object) -> str:
    """Return the address of the page that a file came from, or nothing if this is another text. A name and a password are never kept."""
    text = value.strip() if isinstance(value, str) else ""
    return text if len(text) <= MAX_SOURCE and text.isprintable() and _SOURCE.fullmatch(text) else ""


def source_options(address: str, form: str) -> list[str]:
    """Return the options of FFmpeg that write this address into a new file."""
    value = f"{SOURCE}={address}"
    return ["-metadata", value, *(["-metadata:s:a:0", value] if form in _AT_THE_SOUND else [])] if address else []  # fmt: skip


@dataclass(frozen=True)
class Details:
    """What a new file says about itself: all of the old one or nothing, and then these fields."""

    keep: bool = False
    fields: Mapping[str, str] = field(default_factory=dict)  # An empty text takes a field away.


def plain_text(value: str, limit: int, lines: bool = False) -> str:
    """Return text without signs that confuse programs or people. With ``lines``, it may have several."""
    found = []
    for sign in value.replace("\r\n", "\n")[: limit * 4]:
        kind = unicodedata.category(sign)
        if ord(sign) in _TURNS_TEXT:
            continue
        if kind in {"Cc", "Cs", "Zl", "Zp"}:
            sign = "\n" if lines and sign in "\n\r\u2028\u2029" else " "
        found.append(sign)
    text = "".join(found)
    return "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()


def clean_line(value: object, what: str = "a field") -> str:
    if not isinstance(value, str):
        raise Problem("Veil does not understand these details. Please load the page again.")
    text = plain_text(value, MAX_LINE * 2)
    if len(text) > MAX_LINE:
        raise Problem(t("Use up to {most} characters for {what}.", most=MAX_LINE, what=what))
    return text


def _date(text: str, whole: bool) -> str:
    """Accept a year, a month, a day or a time, and return it in one way of writing."""
    if not text:
        return ""
    if (found := _DATE.fullmatch(text)) is None or (whole and not found[3]):
        example = "2026-07-31 or 2026-07-31 18:30" if whole else "2026, 2026-07-31 or 2026-07-31 18:30"
        raise Problem(t("Write the date like this: {example}.", example=example))
    parts = [int(part or default) for part, default in zip(found.groups(), (1, 1, 1, 0, 0, 0), strict=True)]
    try:
        date = datetime(parts[0], parts[1], parts[2], parts[3], parts[4], parts[5])
    except ValueError:
        raise Problem("There is no such date. Please check it.") from None
    if found[4]:
        return date.strftime("%Y-%m-%d %H:%M:%S").zfill(19)
    return "-".join(part for part in found.groups()[:3] if part)


def clean_fields(data: object, allowed: tuple[str, ...] = FIELDS) -> dict[str, str]:
    """Check the fields that somebody wrote. Anything unknown is refused."""
    if not isinstance(data, Mapping) or set(data) - set(allowed):
        raise Problem("Veil does not understand these details. Please load the page again.")
    found = {}
    for name in allowed:
        if name not in data:
            continue
        value = data[name]
        if name != "description":
            found[name] = clean_line(value, f"the {name}")
        elif not isinstance(value, str):
            raise Problem("Veil does not understand these details. Please load the page again.")
        else:
            found[name] = plain_text(value, MAX_TEXT * 2, lines=True)
            if len(found[name]) > MAX_TEXT:
                raise Problem(t("Use up to {most} characters for the description.", most=MAX_TEXT))
    if "date" in found:
        found["date"] = _date(found["date"], whole=allowed == PICTURE_FIELDS)
    return found


def fields_for(form: str) -> tuple[str, ...]:
    """The fields that a kind of video or sound has a place for."""
    return tuple(name for name in FIELDS if name not in _MISSING.get(form, ()))


# --- For FFmpeg ---


def _values(name: str, text: str, form: str) -> Iterator[tuple[str, str]]:
    for number, known in enumerate(_NAMES[name]):
        yield known, "" if number else text
    if name == "date" and len(text) >= 10 and form in {"mp4", "m4v", "mov", "m4a", "mkv", "webm"}:
        # Galleries sort by this one. Nobody said a time, so noon is the same day nearly everywhere.
        yield "creation_time", f"{text[:10]}T{text[11:] or '12:00:00'}Z"


def metadata_options(details: Details, form: str, source: int = 0, *, sound: bool = True,
                     tags: Mapping[str, str] | None = None) -> list[str]:  # fmt: skip
    """Return the options of FFmpeg for a new file.

    ``source`` is the number of the input that the details are kept from, and ``sound`` tells whether it has
    any. ``tags`` are the raw ones of that file: some of them name a language, such as ``comment-eng``.
    """
    at_the_sound = form in _AT_THE_SOUND
    possible = fields_for(form)
    if details.keep:
        options = ["-map_metadata", str(source)]
        if sound:  # Some kinds of files have their tags at the sound.
            options += ["-map_metadata:g", f"{source}:s:a:0"]
            if at_the_sound:
                options += ["-map_metadata:s:a:0", f"{source}:s:a:0"]
    else:
        # Bit-exact files do not name the program that made them.
        options = ["-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
                   "-flags:v", "+bitexact", "-flags:a", "+bitexact"]  # fmt: skip
    for name, text in details.fields.items():
        if name not in possible:
            continue
        values = list(_values(name, text, form))
        if details.keep:
            for known in tags or {}:
                found = _WITH_LANGUAGE.fullmatch(known.lower())
                if found and found[1] in _NAMES[name]:
                    values.insert(0, (found[0], ""))
        for known, value in values:
            if value or details.keep:
                options += ["-metadata", f"{known}={value}"]
                if at_the_sound:
                    options += ["-metadata:s:a:0", f"{known}={value}"]
    return options


def without_notes(codec: str) -> list[str]:
    """Take out what cameras and programs hide between the pictures of a video. No player needs it."""
    return ["-bsf:v", "filter_units=remove_types=6"] if codec == "h264" else []


# --- For people ---


def label_for(name: str) -> str:
    """Return a tag's name in plain words, or its own name in a readable way."""
    known = name.lower()
    if known in _WORDS:
        return _WORDS[known]
    if known in _KNOWN:
        return _KNOWN[known].capitalize()
    short = plain_text(name, MAX_LABEL).replace("_", " ").strip()[:MAX_LABEL]
    return short[:1].upper() + short[1:] if short else t("Unnamed")


def read_place(text: str) -> dict[str, float] | None:
    """Understand a place such as ``+48.8577+002.2950/``."""
    found = _PLACE.match(text)
    if not found:
        return None
    north, east = float(found[1]), float(found[2])
    return {"latitude": north, "longitude": east} if abs(north) <= 90 and abs(east) <= 180 else None


def _all(part: object) -> dict[str, str]:
    tags = part.get("tags") if isinstance(part, Mapping) else None
    return {str(name): str(value) for name, value in tags.items()} if isinstance(tags, Mapping) else {}


def describe(answer: Mapping[str, Any]) -> dict[str, Any]:
    """Turn what ffprobe found into groups for people, the known fields and the place of the recording."""
    streams = [item for item in answer.get("streams") or () if isinstance(item, Mapping)]
    chapters = [item for item in answer.get("chapters") or () if isinstance(item, Mapping)]
    groups: list[tuple[str, dict[str, str]]] = [(t("The file"), _all(answer.get("format")))]
    names = {"video": t("Picture"), "audio": t("Sound"), "subtitle": t("Subtitles"), "data": t("Other data")}
    groups += [(names.get(str(item.get("codec_type")), "Attachment"), _all(item)) for item in streams]
    groups += [(t("Chapter {number}", number=number), _all(item)) for number, item in enumerate(chapters, 1)]
    found: dict[str, list[dict[str, str]]] = {}
    raw: dict[str, str] = {}
    fields: dict[str, str] = {}
    place, count = None, 0
    for title, tags in groups:
        for name, value in tags.items():
            known = name.lower()
            if title in {"The file", "Sound"}:
                raw.setdefault(known, value)
            if known in _PLACES:
                place = place or read_place(value)
            if text := plain_text(value, MAX_VALUE):
                count += 1
                if count <= MAX_ROWS:
                    found.setdefault(title, []).append({"name": label_for(name), "value": text[:MAX_VALUE]})
    for field_name, known_names in _NAMES.items():
        for known in known_names:
            text = plain_text(raw.get(known, ""), MAX_TEXT, lines=field_name == "description")
            if field_name == "date" and text:
                text = readable_date(text)
            if text:
                fields[field_name] = text[: MAX_TEXT if field_name == "description" else MAX_LINE]
                break
    return {
        "groups": [{"name": name, "rows": rows} for name, rows in found.items()],
        "more": max(0, count - MAX_ROWS), "fields": fields, "place": place, "raw": raw,
    }  # fmt: skip


def readable_date(text: str) -> str:
    """Return a date the way people can write it here, or nothing if it is something else."""
    found = _DATE.match(text.replace(":", "-", 2) if text[4:5] == ":" else text)
    if not found:
        return ""
    try:
        return _date(found[0].replace("T", " "), whole=False)
    except Problem:
        return ""
