# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Subtitles for videos. A page never gets the file, only times and plain text.

Everything else that such a file can contain, such as styles, tags, links and drawings, is left out here.
"""

from __future__ import annotations

import hashlib
import html
import os
import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import InputFile, InputFiles
from veil.core.letters import is_dense
from veil.core.media_types import SUBTITLES
from veil.security.paths import open_regular, resolve_inside

if TYPE_CHECKING:
    from veil.core.captions.spoken import Spoken

OWN = "veil"  # The track that Veil wrote itself.
MAX_SIZE = 8 * 1024 * 1024
MAX_CUES = 20_000
MAX_TEXT = 1000
MAX_LINES = 8
MAX_TIME = 100 * 3600 * 1000
MAX_TRACKS = 50
MAX_NEIGHBOURS = 200_000  # Files in one folder that are looked at.
MAX_LABEL = 60
LINE = 42  # Letters that can be read in a line at once, and half as many signs of Japanese or Chinese.

_TIME = r"(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})[.,:](\d{1,3})"
_TIMES = re.compile(rf"^[ \t]*{_TIME}[ \t]*-->[ \t]*{_TIME}(?![\d:])(.{{0,200}})")
_ASS_TIME = re.compile(rf"^[ \t]*{_TIME}[ \t]*$")
# Only what looks like a tag. "a < b" and "<3" stay.
_TAG = re.compile(r"</?[A-Za-z][^<>]{0,300}>|<\d[\d:.]{0,20}>|</>")
_CODES = re.compile(r"\{[^{}]{0,2000}\}")
_SRT_CODES = re.compile(r"\{\\[^{}]{0,300}\}")
_AT_TOP = re.compile(r"\\an?(?:[789])(?!\d)")
_DRAWING = re.compile(r"\\p[1-9]")
_LINE_AT_TOP = re.compile(r"(?:^|[ \t])line:(?:[0-4]|[0-3]?\d(?:\.\d{1,3})?%)(?=$|[ \t,])")


@dataclass(frozen=True)
class Cue:
    """What is shown from one time to another, in thousandths of a second."""

    start: int
    end: int
    text: str
    top: bool = False


def decode(data: bytes) -> str:
    """Old subtitle files do not say how their letters are stored."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _time(parts: tuple[str | None, ...]) -> int:
    hours, minutes, seconds, rest = (part or "0" for part in parts)
    return (int(hours) * 3600 + int(minutes) * 60 + int(seconds)) * 1000 + int(rest.ljust(3, "0"))


def _plain(text: str) -> str:
    """Keep only what people can read."""
    lines = []
    for line in text[: MAX_TEXT * 4].split("\n"):
        kept = "".join(
            " " if letter in "\t\u00a0" else letter
            for letter in line
            if letter in "\t\u00a0"
            or unicodedata.category(letter) not in {"Cc", "Cs", "Co", "Cn", "Zl", "Zp"}
        ).strip()
        if kept:
            lines.append(kept)
    return "\n".join(lines[:MAX_LINES])[:MAX_TEXT].strip()


def _blocks(lines: list[str]) -> Iterator[Cue]:
    """Read SubRip and WebVTT. Blocks without a time, such as styles and notes, are skipped."""
    position = 0
    while position < len(lines):
        found = _TIMES.match(lines[position])
        position += 1
        if found is None:
            continue
        texts = []
        while position < len(lines) and lines[position].strip() and not _TIMES.match(lines[position]):
            texts.append(lines[position][: MAX_TEXT * 4])
            position += 1
        if position < len(lines) and _TIMES.match(lines[position]) and texts and texts[-1].strip().isdigit():
            texts.pop()  # The number of the next one, without an empty line before it.
        text = "\n".join(texts[: MAX_LINES * 2])
        top = bool(_LINE_AT_TOP.search(found[9])) or any(
            _AT_TOP.search(code) for code in _SRT_CODES.findall(text)
        )
        text = html.unescape(_TAG.sub("", _SRT_CODES.sub("", text)))
        yield Cue(_time(found.groups()[:4]), _time(found.groups()[4:8]), text, top)


def _events(lines: list[str]) -> Iterator[Cue]:
    """Read (Advanced) SubStation Alpha."""
    columns: list[str] = []
    inside = False
    for line in lines:
        head, _, rest = line.partition(":")
        head = head.strip().casefold()
        if line.lstrip().startswith("["):
            inside = line.strip().casefold() == "[events]"
        elif inside and head == "format":
            columns = [name.strip().casefold() for name in rest.split(",")[:50]]
        elif inside and head == "dialogue" and {"start", "end", "text"} <= set(columns):
            values = dict(zip(columns, rest.split(",", len(columns) - 1), strict=False))
            start, end = (_ASS_TIME.match(values.get(name, "")) for name in ("start", "end"))
            text = values.get("text", "")[: MAX_TEXT * 8]
            codes = _CODES.findall(text)
            if start is None or end is None or any(_DRAWING.search(code) for code in codes):
                continue
            top = any(_AT_TOP.search(code) for code in codes)
            text = re.sub(r"\\[Nn]", "\n", _CODES.sub("", text)).replace("\\h", " ")
            yield Cue(_time(start.groups()), _time(end.groups()), text, top)


def parse(data: bytes, ending: str) -> list[Cue]:
    """Return the subtitles of a file in their order."""
    if len(data) > MAX_SIZE:
        raise Problem(t("A subtitle file can have up to {most} MB.", most=MAX_SIZE // 1024**2))
    # Some programs write a line end of Windows as if it was only half of one, which doubles the first sign.
    lines = re.split(r"\r{0,2}\n|\r", decode(data))
    found = _events(lines) if ending.lower() in {".ass", ".ssa"} else _blocks(lines)
    cues = []
    for cue in found:
        text = _plain(cue.text)
        if text and 0 <= cue.start < cue.end <= MAX_TIME:
            cues.append(Cue(cue.start, cue.end, text, cue.top))
            if len(cues) > MAX_CUES:
                raise Problem("There are too many subtitles in this file.")
    if not cues:
        raise Problem("Veil found no subtitles in this file.")
    return sorted(cues, key=lambda cue: cue.start)


# --- Writing ---


def split_text(cue: Cue) -> list[Cue]:
    """Return a long text as several ones, each with up to two lines. Each gets time for its share of the letters."""
    dense = sum(map(is_dense, cue.text)) * 2 > len(cue.text)
    line = LINE // 2 if dense else LINE
    pieces, rest = [], " ".join(cue.text.split())
    while rest:
        piece = rest if len(rest) <= 2 * line else rest[: _break(rest, line, 2 * line, dense)]
        pieces.append(piece.strip())
        rest = rest[len(piece) :].strip()
    whole, before, found = sum(map(len, pieces)) or 1, 0, []
    for piece in pieces:
        start = cue.start + (cue.end - cue.start) * before // whole
        before += len(piece)
        end = cue.start + (cue.end - cue.start) * before // whole
        if len(piece) > line:
            middle = _break(piece, max(1, len(piece) - line), min(line, len(piece) * 2 // 3), dense)
            piece = f"{piece[:middle].strip()}\n{piece[middle:].strip()}"
        if end > start:
            found.append(Cue(start, end, piece, cue.top))
    return found


def wrap(text: str) -> str:
    """Return a text in lines that can be read, without touching its times. A translation may need more lines than what was said."""
    rest = " ".join(text.split())
    lines: list[str] = []
    dense = sum(map(is_dense, rest)) * 2 > len(rest)
    line = LINE // 2 if dense else LINE
    while len(rest) > line and len(lines) < MAX_LINES - 1:
        # Two lines of about the same length look better than a long and a tiny one.
        most = min(line, max(line // 2, len(rest) * 2 // 3)) if len(rest) <= 2 * line else line
        at = _break(rest, max(1, len(rest) - line) if len(rest) <= 2 * line else line // 2, most, dense)
        lines.append(rest[:at].strip())
        rest = rest[at:].strip()
    return "\n".join([*lines, rest])


def _break(text: str, first: int, last: int, dense: bool) -> int:
    """Return where a line can end, between two places: best after a sentence, otherwise between two words."""
    for signs in (".!?。！？", ",;:、，"):
        for at in range(last, first - 1, -1):
            if text[at - 1] in signs and (dense or text[at : at + 1] in ("", " ")):
                return at
    return next((at for at in range(last, 0, -1) if text[at : at + 1] == " "), last)


def _stamp(time: int, sign: str) -> str:
    return f"{time // 3600000:02}:{time // 60000 % 60:02}:{time // 1000 % 60:02}{sign}{time % 1000:03}"


def _without_codes(text: str, web: bool) -> str:
    """Take away what a player could understand as a code. SubRip has no other way to write such signs."""
    while (less := _SRT_CODES.sub("", text) if web else html.unescape(_TAG.sub("", _SRT_CODES.sub("", text)))) != text:  # fmt: skip
        text = less
    return text


def write(cues: Iterable[Cue], ending: str) -> str:
    """Return subtitles as WebVTT or SubRip. ``parse`` finds the same times and texts in it."""
    web = ending == ".vtt"
    if not web and ending != ".srt":
        raise ValueError("Veil writes WebVTT and SubRip.")
    blocks: list[str] = []
    for cue in cues:
        text = _plain(_without_codes(_plain(cue.text), web).replace("-->", "→"))
        text = html.escape(text, quote=False) if web else text
        if text and 0 <= cue.start < cue.end <= MAX_TIME:
            times = " --> ".join(_stamp(time, "." if web else ",") for time in (cue.start, cue.end))
            blocks.append(f"{len(blocks) + 1}\n{times}{' line:0' if web and cue.top else ''}\n{text}\n")
        if len(blocks) > MAX_CUES:
            raise Problem("There are too many subtitles.")
    return ("WEBVTT\n\n" if web else "") + "\n".join(blocks)


def neighbours(video: Path, root: Path) -> dict[str, tuple[Path, str]]:
    """Return the subtitle files next to a video, such as ``clip.en.srt`` for ``clip.mp4``.

    Each gets an id that says nothing about its place, and the part of its name that tells it apart.
    """
    stem = video.stem.casefold()
    found: dict[str, tuple[Path, str]] = {}
    try:
        folder = video.parent.relative_to(root.resolve(strict=True))
        with os.scandir(video.parent) as entries:
            names = [
                entry.name
                for entry in islice(entries, MAX_NEIGHBOURS)
                if PurePath(entry.name).suffix.lower() in SUBTITLES and entry.is_file(follow_symlinks=False)
            ]
    except (OSError, ValueError, RuntimeError):
        return {}
    for name in sorted(names, key=lambda name: (len(name), name)):
        own = PurePath(name).stem
        if own.casefold() != stem and not own.casefold().startswith(f"{stem}."):
            continue
        path = resolve_inside(root, (folder / name).as_posix())
        if path is not None and len(found) < MAX_TRACKS:
            key = hashlib.sha256(os.fsencode(name)).hexdigest()[:16]
            found[key] = path, _plain(own[len(video.stem) + 1 :])[:MAX_LABEL]
    return found


def read_beside(file: InputFile, track: str) -> list[Cue]:
    """Return the subtitles of a file next to a video. ``track`` is an id from ``neighbours``."""
    found = neighbours(file.path, file.root).get(track) if file.root is not None else None
    if found is None:
        raise Problem("These subtitles are no longer available.", status=404)
    return _read(found[0], found[0].suffix)


def _read(path: Path, ending: str) -> list[Cue]:
    try:
        stream, _info = open_regular(path)
        with stream:
            data = stream.read(MAX_SIZE + 1)
    except OSError as exc:
        raise Problem("These subtitles are no longer available.", status=404) from exc
    return parse(data, ending)


class Subtitles:
    """Finds and reads the subtitles of files that the user can open."""

    def __init__(self, inputs: InputFiles, own: Callable[[str, Path], list[Spoken]]) -> None:
        self._inputs = inputs
        self._own = own  # Subtitles that Veil wrote itself, in all languages.

    def tracks(self, ref: str) -> list[dict[str, str]]:
        file = self._inputs.open(ref)
        if file.kind != "video":
            return []
        made = [
            {"id": f"{OWN}:{one.track}" if one.track else OWN, "label": one.said.language, "type": "Veil"}
            for one in self._own(ref, file.path) if one.said.segments
        ]  # fmt: skip
        if file.root is None:
            return made
        return made + [
            {"id": key, "label": label, "type": path.suffix[1:].upper()}
            for key, (path, label) in neighbours(file.path, file.root).items()
        ]

    def cues(self, ref: str, track: str = "") -> list[list[Any]]:
        """Return the content of a subtitle file, or of a track that belongs to a video."""
        file = self._inputs.open(ref)
        cues: Iterable[Cue]
        if track == OWN or track.startswith(f"{OWN}:"):
            wanted = track.partition(":")[2]
            own = next((one for one in self._own(ref, file.path) if one.track == wanted), None)
            if own is None:
                raise Problem("These subtitles are no longer available.", status=404)
            cues = own.cues
        elif track:
            cues = read_beside(file, track)
        elif file.kind == "subtitle":
            cues = _read(file.path, PurePath(file.name).suffix)
        else:
            raise Problem(t("“{name}” is not a subtitle file.", name=file.name))
        return [[cue.start, cue.end, cue.text, int(cue.top)] for cue in cues]
