# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small songs for tests. All of them are silent, and made here."""

from __future__ import annotations

import io
import os
import struct
import wave
from pathlib import Path
from typing import Any

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, CHAP, ID3, SYLT, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TRCK, USLT, Encoding
from mutagen.mp3 import MP3

from tests.files import picture

FRAME = b"\xff\xfb\x90\x64" + bytes(413)  # A silent piece of 1152 samples.
MOMENT = 1_700_000_000


def mp3(path: Path, seconds: float = 200, *, cover: int = 0, lyrics: str = "", synced: list[tuple[str, int]] | None = None,
        chapters: list[tuple[str, int]] | None = None, **tags: Any) -> Path:  # fmt: skip
    """Write a song. ``tags`` are title, artist, album, album_artist, genre, year and track."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(FRAME * max(4, round(seconds * 44100 / 1152)))
    kinds: dict[str, Any] = {"title": TIT2, "artist": TPE1, "album": TALB, "album_artist": TPE2, "genre": TCON, "year": TDRC, "track": TRCK}  # fmt: skip
    found: Any = ID3()
    for name, value in tags.items():
        found.add(kinds[name](encoding=Encoding.UTF8, text=[str(value)]))
    if cover:
        found.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=picture(cover)))
    if lyrics:
        found.add(USLT(encoding=3, lang="eng", desc="", text=lyrics))
    if synced:
        found.add(SYLT(encoding=3, lang="eng", format=2, type=1, desc="", text=synced))
    for number, (title, at) in enumerate(chapters or []):
        found.add(CHAP(element_id=f"c{number}", start_time=at, end_time=at + 1000, sub_frames=[TIT2(encoding=3, text=[title])]))  # fmt: skip
    if tags or cover or lyrics or synced or chapters:
        found.save(path)
    os.utime(path, (MOMENT, MOMENT))
    return path


def flac(path: Path, seconds: int = 100, *, cover: int = 0, **tags: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 44100
    info = struct.pack(">HH", 4096, 4096) + bytes(6) + ((rate << 44) | (1 << 41) | (15 << 36) | (rate * seconds)).to_bytes(8, "big") + bytes(16)  # fmt: skip
    path.write_bytes(b"fLaC" + b"\x80" + len(info).to_bytes(3, "big") + info)
    file: Any = FLAC(path)
    for name, value in tags.items():
        file[name] = value
    if cover:
        front: Any = Picture()
        front.type, front.mime, front.data = 3, "image/png", picture(cover)
        file.add_picture(front)
    file.save()
    os.utime(path, (MOMENT, MOMENT))
    return path


def wav(path: Path, seconds: int = 1) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    made = io.BytesIO()
    with wave.open(made, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(1)
        file.setframerate(8000)
        file.writeframes(b"\x80" * 8000 * seconds)
    path.write_bytes(made.getvalue())
    return path


def length_of(data: bytes) -> float:
    song: Any = MP3(io.BytesIO(data))
    return float(song.info.length)
