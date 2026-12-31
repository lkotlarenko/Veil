# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Made-up extensions for Folio, and the made-up site that they read.

The programs are written in C, in ``extension/``. After a change there, run ``python -m tests.extensions``.
It needs clang. The tests only use the finished files, and check that they belong to their source.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from tests.files import picture
from tests.helpers import Answer, FakeWeb, Seen

FOLDER = Path(__file__).parent / "extension"
HOST = "comics.example"
REPO = "https://repo.example/index.min.json"
SECRET = "moon-7"
OPTIONS = (
    "--target=wasm32", "-Os", "-nostdlib", "-ffreestanding", "-fno-builtin", "-Wall", "-Wextra", "-Werror",
    "-Wno-missing-field-initializers", "-Wl,--no-entry", "-Wl,--strip-all",
)  # fmt: skip


def source_mark(name: str) -> bytes:
    """What a finished file remembers about its source."""
    texts = [(FOLDER / part).read_text(encoding="utf-8") for part in ("aidoku.h", f"{name}.c")]
    return hashlib.sha256("\n".join(texts).encode()).hexdigest().encode()


def build(name: str) -> None:
    target = FOLDER / f"{name}.wasm"
    subprocess.run(["clang", *OPTIONS, "-o", str(target), str(FOLDER / f"{name}.c")], check=True)
    part = b"\x06source" + source_mark(name)  # A section with a name, which nothing reads.
    with target.open("ab") as file:
        file.write(b"\x00" + bytes([len(part)]) + part)


def program(name: str) -> bytes:
    return (FOLDER / f"{name}.wasm").read_bytes()


def foreign_program(group: str, name: str) -> bytes:
    """A program that wants a function which extensions do not have."""

    def section(number: int, data: bytes) -> bytes:
        return bytes([number, len(data)]) + data

    wanted = bytes([1, len(group)]) + group.encode() + bytes([len(name)]) + name.encode() + b"\x00\x00"
    return b"\x00asm\x01\x00\x00\x00" + section(1, b"\x01\x60\x00\x00") + section(2, wanted)


FILTERS: list[dict[str, Any]] = [
    {"type": "select", "id": "genre", "title": "Genre", "isGenre": True, "options": ["All", "Adventure", "Moon"],
     "ids": ["", "adventure", "moon"]},
    {"type": "sort", "id": "sort", "title": "Sort", "options": ["Name", "Newest"], "canAscend": True,
     "default": {"index": 1, "ascending": False}},
    {"type": "multi-select", "id": "tags", "title": "Tags", "canExclude": True, "options": ["Quiet", "Loud"]},
    {"type": "check", "id": "done", "title": "Finished", "name": "Only finished ones", "canExclude": True},
    {"type": "range", "id": "chapters", "title": "Chapters", "min": 1, "max": 500},
    {"type": "text", "id": "author", "title": "Author", "placeholder": "Name"},
]  # fmt: skip
SETTINGS: list[dict[str, Any]] = [
    {"type": "group", "title": "Reading", "footer": "These are only for this extension.", "items": [
        {"type": "select", "key": "quality", "title": "Quality", "values": ["low", "high"],
         "titles": ["Smaller", "Best"], "default": "high"},
        {"type": "switch", "key": "mature", "title": "Show everything", "default": False, "refreshes": ["content"]},
        {"type": "text", "key": "nick", "title": "Nickname", "placeholder": "Any name"},
        {"type": "stepper", "key": "speed", "title": "Speed", "minimumValue": 1, "maximumValue": 5, "default": 2},
        {"type": "multi-select", "key": "groups", "title": "Groups", "values": ["a", "b"], "titles": ["Alpha", "Beta"]},
        {"type": "editable-list", "key": "hidden", "title": "Hidden words", "placeholder": "Word"},
        {"type": "button", "key": "clean", "title": "Clean up", "notification": "clean"},
    ]},
    {"type": "group", "title": "Account", "items": [
        {"type": "login", "key": "account", "title": "Log in", "method": "basic"},
    ]},
]  # fmt: skip


def source(identity: str = "en.shelf", version: int = 1, **more: Any) -> dict[str, Any]:
    info = {
        "id": identity, "name": "Test Shelf", "version": version, "url": f"https://{HOST}",
        "languages": ["en", "de"], "contentRating": 0, "minAppVersion": "0.8",
    }  # fmt: skip
    return {
        "info": {**info, **more.pop("info", {})},
        "listings": [{"id": "new", "name": "New"}, {"id": "popular", "name": "Popular"}],
        "config": {"languageSelectType": "single", **more.pop("config", {})},
        **more,
    }


def package(
    about: Mapping[str, Any] | None = None, wasm: bytes | None = None, more: Mapping[str, bytes] | None = None
) -> bytes:
    """An ``.aix`` file."""
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        parts = {
            "Payload/main.wasm": program("shelf") if wasm is None else wasm,
            "Payload/source.json": json.dumps(about or source()).encode(),
            "Payload/icon.png": picture(7, 128, 128),
            "Payload/filters.json": json.dumps(FILTERS).encode(),
            "Payload/settings.json": json.dumps(SETTINGS).encode(),
            **(more or {}),
        }
        for name, data in parts.items():
            archive.writestr(name, data)
    return result.getvalue()


def mixed_up(data: bytes) -> bytes:
    """Swap the halves of a picture, as some sites do."""
    with Image.open(io.BytesIO(data)) as image:
        half, result = image.height // 2, Image.new("RGB", image.size)
        result.paste(image.crop((0, half, image.width, image.height)), (0, 0))
        result.paste(image.crop((0, 0, image.width, half)), (0, half))
    file = io.BytesIO()
    result.save(file, "PNG")
    return file.getvalue()


def two_halves(size: tuple[int, int] = (60, 90)) -> bytes:
    """Red above blue."""
    image = Image.new("RGB", size, "red")
    image.paste("blue", (0, size[1] // 2, size[0], size[1]))
    file = io.BytesIO()
    image.save(file, "PNG")
    return file.getvalue()


class ComicSite:
    """The site of the harmless extension. Set the fields to change what it does."""

    def __init__(self, web: FakeWeb) -> None:
        self.web = web
        self.asked: list[Seen] = []
        self.chapters = 3
        self.prefix = "/work"
        self.members_only = False
        self.guarded = False  # Whether it first wants to check the browser.
        self.token = "passed=yes"  # The cookie of whoever passed.
        self.turned_away: Answer | None = None  # What it says to everybody.
        self.repo: list[dict[str, Any]] = []
        self.files: dict[str, bytes] = {}
        web.pages[HOST] = self.answer
        web.pages["repo.example"] = self.repository

    def offer(self, about: Mapping[str, Any], data: bytes | None = None, **more: Any) -> None:
        """Put an extension, or its new version, into the repository."""
        info = about["info"]
        name = f"/sources/{info['id']}-v{info['version']}.aix"
        self.files[name] = package(about) if data is None else data
        self.files[f"/icons/{info['id']}.png"] = picture(7, 128, 128)
        entry = {
            "id": info["id"], "name": info["name"], "version": info["version"], "languages": info["languages"],
            "contentRating": info["contentRating"], "iconURL": f"icons/{info['id']}.png",
            "downloadURL": name.lstrip("/"), "minAppVersion": "0.8", **more,
        }  # fmt: skip
        self.repo = [item for item in self.repo if item["id"] != info["id"]] + [entry]

    def repository(self, seen: Seen) -> Answer:
        self.asked.append(seen)
        if seen.path == "/index.min.json":
            return Answer(body=json.dumps({"name": "Test Repository", "sources": self.repo}).encode())
        data = self.files.get(seen.path)
        return Answer(404) if data is None else Answer(body=data)

    def answer(self, seen: Seen) -> Answer:
        self.asked.append(seen)
        parts = urlsplit(seen.path)
        page = parse_qs(parts.query)
        path = parts.path
        if self.turned_away is not None:
            return self.turned_away
        if self.guarded and self.token not in seen.headers.get("Cookie", ""):
            return Answer(403, {"cf-mitigated": "challenge"}, b"<title>Just a moment...</title>")
        if path in {"/search", "/list/new", "/list/popular"}:
            number, words = int(page.get("page", ["1"])[0]), page.get("q", [""])[0].lower()
            works = [at for at in range(number * 4 - 3, number * 4 + 1) if words in f"moon garden {at}"]
            return self._html(
                '<div class="card advert"><a class="title" href="/buy">Buy this</a></div>'
                + "".join(self._card(at) for at in works)
                + (f'<nav><a href="?page={number + 1}">Next page</a></nav>' if number < 3 and works else "")
            )
        if path == "/login":
            good = seen.body == b"user=reader&word=pass"
            return Answer(200 if good else 403, {"Set-Cookie": "member=yes; Path=/"} if good else {})
        if path.startswith("/art/"):
            if seen.headers.get("Referer") != f"https://{HOST}/":
                return Answer(403)
            if path.startswith("/art/page/") and seen.headers.get("X-Key") != SECRET:
                return Answer(403)
            whole = two_halves()
            return Answer(200, {"Content-Type": "image/png"}, mixed_up(whole) if "mixed" in path else whole)
        if path.startswith(f"{self.prefix}/") and "/chapter/" in path:
            if self.members_only and "member=yes" not in seen.headers.get("Cookie", ""):
                return self._html('<form id="login"></form>')
            return self._html(
                """<div id="pages" data-code="['moon', 3 + 4].join('-')">"""
                '<img data-src="/art/page/1.png"><img data-src="/art/page/2-mixed.png" data-mixed="1">'
                '<img data-src="/art/page/3.png"></div><p id="note">Thank you for <b>reading</b>.</p>'
            )
        if path.startswith(f"{self.prefix}/"):
            number = int(path.rpartition("/")[2])
            return self._work(number) if 0 < number < 13 else Answer(404)
        return Answer(404)

    def _card(self, number: int) -> str:
        return (
            f'<div class="card"><img data-src="/art/cover/{number}.png">'
            f'<a class="title" href="{self.prefix}/{number}">Moon Garden {number}</a></div>'
        )

    def _work(self, number: int) -> Answer:
        rows = "".join(
            f'<li data-number="{at}"><a href="{self.prefix}/{number}/chapter/{at}" title="Night {at}">Go</a>'
            f"<time>March {at}, 2024</time></li>"
            for at in range(self.chapters, 0, -1)
        )
        return self._html(
            f'<h1>Moon Garden {number}</h1><img class="cover" src="/art/cover/{number}.png">'
            "<div id=about>A garden &amp; its moon.</div><dl><dt>Author</dt><dd>A. Writer</dd>"
            f"<dt>Status</dt><dd>Ongoing</dd></dl><ul id=chapters><li>Chapters</li>{rows}</ul>"
        )

    @staticmethod
    def _html(body: str) -> Answer:
        page = f"<!doctype html><html><head><title>Comics</title></head><body>{body}</body></html>"
        return Answer(200, {"Content-Type": "text/html; charset=utf-8"}, page.encode())


if __name__ == "__main__":
    for each in ("shelf", "probe", "older"):
        build(each)
