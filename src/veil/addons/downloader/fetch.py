# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts runner.py and checks everything it answers."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.jobs import Job, Stopped
from veil.core.process import ProcessError
from veil.security.outbound import OutboundError, page_address
from veil.security.proxy import PublicProxy

MAX_ADDRESS = 2000
LOOK_BYTES = 128 * 1024**2
LOOK_TIMEOUT = 120.0
LOAD_TIMEOUT = 6 * 3600.0
MAX_BYTES = 8 * 1024**3
MAX_LINE = 64 * 1024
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
    good = isinstance(value, (int, float)) and math.isfinite(value) and 0 < value < 1e15
    return float(value) if good else 0.0  # type: ignore[arg-type]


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
                    "deno": str(deno or ""), "libraries": [str(path) for path in libraries]}  # fmt: skip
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
                raise Problem(REASONS.get(str(answers.last.get("problem")), REASONS["other"]))
        return answers.last

    def look(self, job: Job, url: str) -> dict[str, Any]:
        """Find out what a page offers."""
        found = self._run(job, {"url": url}, LOOK_BYTES, LOOK_TIMEOUT, lambda answer: None)
        sizes = [
            {"height": int(number(item[0])), "bytes": int(number(item[1]))}
            for item in (found.get("sizes") or [])[:10]
            if isinstance(item, list) and len(item) == 2
        ]
        sound = found.get("sound")
        if not sizes and not sound:
            raise Problem(REASONS["nothing"])
        return {
            "url": url, "title": text(found.get("title")) or t("Video"), "site": text(found.get("site"), 60),
            "by": text(found.get("by"), 100), "duration": number(found.get("duration")),
            "several": found.get("several") is True, "sizes": sizes,
            "sound": {"bytes": int(number(sound[0]))} if isinstance(sound, list) and sound else None,
        }  # fmt: skip

    def load(self, job: Job, url: str, height: int, sound: bool, check_room: Callable[[int], None],
             tell: Callable[[float], None]) -> tuple[str, list[Path]]:  # fmt: skip
        """Load a video into the job's folder. Return its title and one or two files."""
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

        task = {"url": url, "load": True, "height": height, "sound": sound}
        last = self._run(job, task, MAX_BYTES, LOAD_TIMEOUT, hear)
        paths = [job.folder / f"part{index}" for index in range(facts["files"])]
        if last.get("finished") is not True or not all(
            path.is_file() and not path.is_symlink() for path in paths
        ):
            raise Problem(REASONS["other"])
        return facts["title"] or t("Video"), paths
