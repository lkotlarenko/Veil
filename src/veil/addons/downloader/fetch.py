# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts runner.py and checks everything it answers."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.core.amounts import is_number
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job, Stopped
from veil.core.media.metadata import web_source
from veil.core.process import ProcessError
from veil.security.outbound import OutboundError, page_address
from veil.security.proxy import PublicProxy
from veil.security.trust import authority_file

MAX_ADDRESS = 2000
LOOK_BYTES = 128 * 1024**2
LOOK_TIMEOUT = 120.0
LOAD_TIMEOUT = 6 * 3600.0
MAX_BYTES = 8 * 1024**3
MAX_LINE = 1024 * 1024
MAX_ITEMS = 200  # Videos of one list.
MAX_CHAPTERS = 500
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8}){0,3}")
REASONS = {
    "nothing": N("Veil found no video on this page. Open the page of the video itself and copy its address."),
    "protected": N("This video is protected against copying. Veil does not get around such protection."),
    "country": N("This video is not offered in your country."),
    "live": N("This is a live broadcast. Try again when it is over."),
    "login": N("Only people who are logged in can see this video. Veil does not use your accounts."),
    "robot": N(
        "The website wants proof that a person is watching. Veil does not get around that. Try again later."
    ),
    "unreachable": N("The page did not answer correctly. Check the address, or try again later."),
    "large": N("This video is larger than {most} GB. Choose a smaller size.", most=MAX_BYTES // 1024**3),
    "other": N("This video could not be loaded. The website may have changed, or it does not allow it."),
}

NEWER_HELPS = {"robot", "other"}  # A newer yt-dlp often knows what a website changed.


def check_address(context: AddonContext, value: object) -> str:
    """Return a web address that points to the public internet. Everything else is refused here already."""
    if not isinstance(value, str) or not value.strip():
        raise Problem("Paste the address of a page with a video.")
    url = value.strip()
    if len(url) > MAX_ADDRESS:
        raise Problem("This address is too long.")
    if "://" not in url[:12] and "." in url.partition("/")[0] and ":" not in url.partition("/")[0]:
        url = f"https://{url}"  # People leave this out.
    try:
        context.outbound.public_addresses(page_address(url).host)
    except OutboundError as exc:
        raise Problem(str(exc)) from exc
    return url


class _Answers:
    """Reads lines of JSON. Everything in them may come from a website."""

    def __init__(self, hear: Callable[[dict[str, Any]], None]) -> None:
        self._hear = hear
        self._rest = b""
        self.last: dict[str, Any] = {}

    def read(self, chunk: bytes) -> None:
        *lines, self._rest = (self._rest + chunk).split(b"\n")
        self._rest = self._rest[:MAX_LINE]
        for line in lines:
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if isinstance(answer, dict):
                self.last = answer
                self._hear(answer)


def text(value: object, limit: int = 200) -> str:
    """Return one line without characters that change how text looks."""
    line = " ".join(value.split()) if isinstance(value, str) else ""
    return "".join(character for character in line if character.isprintable())[:limit]


def number(value: object) -> float:
    return float(value) if is_number(value) and 0 < value < 1e15 else 0.0


@dataclass(frozen=True)
class Wish:
    """What to load from a page."""

    url: str
    number: int = 0  # Which video of a list, if it has no address of its own.
    height: int = 0  # 0 is the best one.
    sound: bool = False
    words: Sequence[str] = ()  # Languages of subtitles.
    cover: bool = False


@dataclass(frozen=True)
class Loaded:
    title: str
    parts: list[Path]  # One or two files.
    details: Mapping[str, str] = field(default_factory=dict)
    chapters: Sequence[tuple[float, float, str]] = ()
    cover: Path | None = None
    words: Sequence[tuple[Path, str, str]] = ()  # File, language and ending.
    source: str = ""  # The page of the video.


def _chapters(value: object) -> list[tuple[float, float, str]]:
    """Return those that follow each other."""
    found: list[tuple[float, float, str]] = []
    for item in value[:MAX_CHAPTERS] if isinstance(value, list) else ():
        if isinstance(item, list) and len(item) == 3:
            start, end = number(item[0]), number(item[1])
            if end > start >= (found[-1][1] if found else 0.0) - 0.001:
                found.append((start, end, text(item[2])))
    return found


class Fetcher:
    def __init__(self, context: AddonContext) -> None:
        self._context = context

    def _run(self, job: Job, task: dict[str, Any], max_bytes: int, timeout: float,
             hear: Callable[[dict[str, Any]], None]) -> dict[str, Any]:  # fmt: skip
        def spend(count: int) -> None:
            try:
                job.check(count)
            except Stopped as exc:
                job.stop(str(exc))

        deno = self._context.find_binary("deno")
        libraries = self._context.program_files("yt-dlp")
        answers = _Answers(hear)
        with PublicProxy(self._context.outbound, max_bytes=max_bytes, spend=spend) as proxy:
            task = {**task, "proxy": proxy.url, "port": proxy.port, "max_bytes": max_bytes,
                    "deno": str(deno or ""), "authorities": str(authority_file()),
                    "libraries": [str(path) for path in libraries]}  # fmt: skip
            try:
                self._context.run_script(
                    job, "runner.py", json.dumps(task).encode(), timeout=timeout, watch=answers.read
                )
            except ProcessError as exc:
                job.check()
                raise Problem("The website took too long. Please try again later.") from exc
            if proxy.too_large:  # yt-dlp can mistake the cut for the end of the file.
                raise Problem(REASONS["large"])
            if "problem" in answers.last or not answers.last:
                if proxy.refused:
                    raise Problem(proxy.refused)
                reason = str(answers.last.get("problem"))
                if reason not in REASONS or reason in NEWER_HELPS:
                    job.result = {
                        **job.result,
                        "newer_helps": True,
                    }  # The page offers to look for a newer yt-dlp.
                raise Problem(REASONS.get(reason, REASONS["other"]))
        return answers.last

    def look(self, job: Job, url: str) -> dict[str, Any]:
        """Find out what a page offers: one video, or a list of them."""
        found = self._run(job, {"url": url}, LOOK_BYTES, LOOK_TIMEOUT, lambda answer: None)
        about = {
            "url": url, "title": text(found.get("title")) or t("Video"), "site": text(found.get("site"), 60),
            "by": text(found.get("by"), 100),
        }  # fmt: skip
        if items := self._items(found.get("items")):
            return {**about, "items": items, "more": found.get("more") is True}
        sizes = [
            {"height": int(number(item[0])), "bytes": int(number(item[1]))}
            for item in (found.get("sizes") or [])[:10]
            if isinstance(item, list) and len(item) == 2
        ]
        sound = found.get("sound")
        if not sizes and not sound:
            raise Problem(REASONS["nothing"])
        words = [
            {"code": item[0], "name": text(item[1], 60), "automatic": item[2] is True}
            for item in (found.get("words") or [])[:60]
            if isinstance(item, list) and len(item) == 3 and LANGUAGE.fullmatch(str(item[0]))
        ]
        return {
            **about, "duration": number(found.get("duration")), "sizes": sizes,
            "sound": {"bytes": int(number(sound[0]))} if isinstance(sound, list) and sound else None,
            "words": words, "chapters": int(number(found.get("chapters"))), "cover": found.get("cover") is True,
        }  # fmt: skip

    @staticmethod
    def _items(value: object) -> list[dict[str, Any]]:
        found = []
        for item in value[:MAX_ITEMS] if isinstance(value, list) else ():
            if isinstance(item, list) and len(item) == 5 and int(number(item[0])):
                url = item[1] if isinstance(item[1], str) and len(item[1]) <= MAX_ADDRESS else ""
                found.append({
                    "number": int(number(item[0])), "url": url, "duration": number(item[3]), "by": text(item[4], 100),
                    "title": text(item[2]) or t("Video {number}", number=int(number(item[0]))),
                })  # fmt: skip
        return found

    def load(self, job: Job, wish: Wish, check_room: Callable[[int], None],
             tell: Callable[[float], None]) -> Loaded:  # fmt: skip
        """Load a video into the folder of the job."""
        facts: dict[str, Any] = {"title": "", "files": 1}

        def hear(answer: dict[str, Any]) -> None:
            if "expected" in answer:
                facts["title"], facts["files"] = (
                    text(answer.get("title")),
                    2 if answer.get("files") == 2 else 1,
                )
                try:
                    check_room(int(number(answer["expected"])))
                except Problem as exc:
                    job.stop(str(exc))
            elif "part" in answer:
                tell((int(number(answer.get("file"))) + min(1.0, number(answer["part"]))) / facts["files"])

        task = {"url": wish.url, "number": wish.number, "load": True, "height": wish.height, "sound": wish.sound,
                "words": list(wish.words), "cover": wish.cover}  # fmt: skip
        last = self._run(job, task, MAX_BYTES, LOAD_TIMEOUT, hear)

        def there(name: str) -> Path | None:
            path = job.folder / name
            return path if path.is_file() and not path.is_symlink() else None

        parts = [there(f"part{index}") for index in range(facts["files"])]
        good = [part for part in parts if part is not None]
        if last.get("finished") is not True or len(good) != len(parts):
            raise Problem(REASONS["other"])
        words = []
        for item in (last.get("words") or [])[: len(wish.words)]:
            file = there(f"words{int(number(item[0]))}")
            if file and item[1] in wish.words and item[2] in {"vtt", "srt", "ass"}:
                words.append((file, str(item[1]), f".{item[2]}"))
        told = last.get("details") if isinstance(last.get("details"), dict) else {}
        about = {name: str(value) for name, value in (told or {}).items() if isinstance(value, (str, int))}
        return Loaded(
            facts["title"] or t("Video"), good, {name: line for name, value in about.items() if (line := text(value))},
            _chapters(last.get("chapters")), there("cover") if last.get("cover") is True else None, words,
            web_source((told or {}).get("source")) or web_source(wish.url),
        )  # fmt: skip
