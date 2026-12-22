# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs yt-dlp. This file is started as its own process and never imported by Veil.

It gets one JSON object as input and answers with lines of JSON. yt-dlp works with
whatever a website sends, so ``lock`` first takes away what it does not need: it can
only talk to Veil's proxy, only write into its folder, only read Python's own files
and only start Deno. yt-dlp is used as a library, so there are no options to smuggle in.
"""

from __future__ import annotations

import json
import mimetypes
import os
import socket  # noqa: F401 - loaded before the lock
import ssl  # noqa: F401
import subprocess  # noqa: F401
import sys
from typing import Any

PROTOCOLS = {"http", "https", "m3u8", "m3u8_native", "http_dash_segments", "http_dash_segments_generator"}
STEPS = (144, 240, 360, 480, 720, 1080, 1440, 2160, 4320)
_WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_CHANGES = {
    "os.mkdir": 1, "os.remove": 1, "os.rename": 2, "os.rmdir": 1, "os.truncate": 1, "os.utime": 1, "os.chmod": 1,
}  # fmt: skip
_NEVER = {
    "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile", "os.startfile/2", "os.symlink", "os.link", "os.chown",
    "os.fork", "os.forkpty", "pty.spawn", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.gethostbyname",
    "socket.gethostbyaddr", "sqlite3.connect", "webbrowser.open", "winreg.OpenKey", "winreg.CreateKey", "winreg.SetValue",
    "ftplib.connect", "smtplib.connect", "telnetlib.Telnet.open", "sys.remote_exec",
}  # fmt: skip


def lock(folder: str, readable: list[str], port: int, deno: str) -> None:
    """Take away everything that is not needed. Python cannot undo this."""
    folder = os.path.realpath(folder)
    roots = [os.path.realpath(path) for path in readable if path] + [folder]
    real, separator, null = os.path.realpath, os.sep, os.path.normcase(os.devnull)

    def inside(path: Any, places: list[str]) -> bool:
        if isinstance(path, int):
            return True  # Already open.
        path = real(os.fsdecode(path))
        return any(path == place or path.startswith(place.rstrip(separator) + separator) for place in places)

    def guard(event: str, args: tuple[Any, ...]) -> None:
        if event == "open":
            path, mode, flags = args
            writes = bool(set(mode or "") & set("wax+")) or bool((flags or 0) & _WRITING)
            if (
                not inside(path, [folder] if writes else roots)
                and os.path.normcase(os.fsdecode(path)) != null
            ):
                raise PermissionError("Veil does not allow this file.")
        elif event == "socket.connect":
            if not isinstance(args[1], tuple) or args[1][:2] != ("127.0.0.1", port):
                raise PermissionError("Veil only allows connections to its proxy.")
        elif event == "socket.getaddrinfo":
            if args[0] not in {"127.0.0.1", b"127.0.0.1"}:
                raise PermissionError("Veil only allows connections to its proxy.")
        elif event == "subprocess.Popen":
            command = args[1] if isinstance(args[1], str) else [os.fsdecode(part) for part in args[1]]
            program = args[0] or (command[0] if isinstance(command, list) else "")
            allowed = (
                " --allow" in command or " -A" in command
                if isinstance(command, str)
                else any(part.startswith(("--allow", "-A")) for part in command)
            )
            if not deno or os.path.normcase(os.fsdecode(program or "")) != os.path.normcase(deno) or allowed:
                raise PermissionError("Veil does not allow this program.")
        elif event in _NEVER:
            raise PermissionError(f"Veil does not allow {event}.")
        elif event in _CHANGES and not all(inside(path, [folder]) for path in args[: _CHANGES[event]]):
            raise PermissionError("Veil does not allow this change.")

    sys.addaudithook(guard)


class Quiet:
    """yt-dlp's messages can contain addresses and paths, so nobody gets them."""

    encrypted = False

    def debug(self, message: str) -> None: ...

    info = error = debug

    def warning(self, message: str) -> None:
        # yt-dlp would now ask FFmpeg to try it. That is not wanted here.
        self.encrypted |= "Unsupported features" in message


class Unusable(Exception):
    """The text is one of the reasons that Veil knows, see REASONS in fetch.py."""


def why(problem: BaseException) -> str:
    """Return a reason that Veil knows."""
    if isinstance(problem, Unusable):
        return str(problem)
    details = getattr(problem, "exc_info", None)
    inner = details[1] if details and details[1] else problem
    names, texts = set(), []
    for _ in range(6):
        if inner is None:
            break
        names.add(type(inner).__name__)
        texts.append(str(inner).lower())
        inner = getattr(inner, "cause", None) or inner.__cause__
    text = " ".join(texts)
    if "not a bot" in text or "captcha" in text:
        return "robot"
    if "drm" in text or "sample-aes" in text or "unsupported features" in text:
        return "protected"
    if "UnsupportedError" in names or "no video formats" in text:
        return "nothing"
    if "GeoRestrictedError" in names:
        return "country"
    if "UserNotLive" in names or "premieres in" in text or "live event will begin" in text:
        return "live"
    if any(
        part in text
        for part in (
            "sign in",
            "log in",
            "login",
            "cookies",
            "private video",
            "members-only",
            "registered users",
        )
    ):
        return "login"
    if names & {
        "HTTPError",
        "TransportError",
        "ProxyError",
        "SSLError",
        "CertificateVerifyError",
        "IncompleteRead",
    }:
        return "unreachable"
    return "other"


def tell(**facts: Any) -> None:
    ANSWERS.write(json.dumps(facts) + "\n")
    ANSWERS.flush()


def usable(item: dict[str, Any]) -> bool:
    return (
        not item.get("has_drm") and item.get("protocol") in PROTOCOLS and item.get("ext") != "mhtml"
        and str(item.get("url") or "http").startswith(("http://", "https://"))
        and not (item.get("vcodec") == "none" and item.get("acodec") == "none")
    )  # fmt: skip


def lines(item: dict[str, Any]) -> int:
    """Return the size as people know it. 1080 is also right for an upright video."""
    sides = [side for side in (item.get("width"), item.get("height")) if side]
    return int(min(sides)) if sides else 0


def step(size: int) -> int:
    return next((known for known in STEPS if size <= known * 1.05), STEPS[-1])


def expected(items: list[dict[str, Any]], duration: float) -> int:
    """Return the probable bytes, or 0 if one of them is unknown."""
    sizes = [
        item.get("filesize") or item.get("filesize_approx") or (item.get("tbr") or 0) * 125 * duration
        for item in items
    ]
    return int(sum(sizes)) if all(sizes) else 0


def choose(formats: list[dict[str, Any]], height: int, sound: bool) -> list[dict[str, Any]]:
    """Pick what to load: one file, or a picture and its sound. yt-dlp puts the best ones last."""
    sounds = [item for item in formats if item.get("vcodec") == "none"]
    videos = [item for item in formats if item.get("vcodec") != "none"]
    if sound:
        return sounds[-1:] or [item for item in videos if item.get("acodec") != "none"][:1]
    fitting = [item for item in videos if not height or step(lines(item)) <= height] or videos[:1]
    if not fitting:
        return []
    best = fitting[-1]
    return [best, *sounds[-1:]] if best.get("acodec") == "none" else [best]


def main() -> None:
    task = json.loads(sys.stdin.buffer.read())
    folder = os.getcwd()  # noqa: PTH109 - yt-dlp works with texts
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_FSIZE, (task["max_bytes"], task["max_bytes"]))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    mimetypes.init([])  # Otherwise it would look for lists on this computer later.
    # An installed Veil keeps the modules of Python inside its own program file.
    own = [*sys.path, *task["libraries"], sys.executable if getattr(sys, "frozen", False) else ""]
    sys.path[:0] = task["libraries"]
    os.environ["YTDLP_NO_PLUGINS"] = "1"
    lock(folder, own, int(task["port"]), task["deno"])
    try:
        work(task, folder)
    except BaseException as exc:
        tell(problem=why(exc))


def work(task: dict[str, Any], folder: str) -> None:
    from yt_dlp import YoutubeDL  # type: ignore[import-not-found,import-untyped,unused-ignore]

    limit, quiet = task["max_bytes"], Quiet()
    options: dict[str, Any] = {
        "proxy": task["proxy"], "logger": quiet, "quiet": True, "no_warnings": False, "noprogress": True,
        "cachedir": False, "enable_file_urls": False, "allow_unplayable_formats": False, "geo_bypass": False,
        "noplaylist": True, "playlist_items": "1", "format": "bv*/ba*/b", "check_formats": False,
        "format_sort": ["lang", "res", "fps", "vcodec:h264", "acodec:aac"],
        "js_runtimes": {"deno": {"path": task["deno"]}}, "remote_components": [],
        "external_downloader": "native", "hls_prefer_native": True, "skip_unavailable_fragments": False,
        "nopart": True, "continuedl": False, "updatetime": False, "max_filesize": limit,
        "retries": 3, "fragment_retries": 3, "extractor_retries": 1, "socket_timeout": 30,
        "outtmpl": {"default": "unused"}, "paths": {"home": folder}, "compat_opts": {"no-certifi"},
    }  # fmt: skip
    with YoutubeDL(options) as loader:
        info = loader.extract_info(task["url"], download=False)
        several = False
        if info and info.get("_type") in {"playlist", "multi_video"}:
            entries = [entry for entry in info.get("entries") or () if entry]
            several = (info.get("playlist_count") or len(entries)) != 1
            info = entries[0] if entries else None
        if not info:
            raise Unusable("nothing")
        if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming"}:
            raise Unusable("live")
        if not several and str(info.get("id")).endswith("-1"):
            info["title"] = str(info.get("title") or "").removesuffix(" (1)")  # There is nothing to number.
        found = info.get("formats") or [info]
        formats = [item for item in found if usable(item)]
        if not formats:
            raise Unusable("protected" if any(item.get("has_drm") for item in found) else "nothing")
        duration = float(info.get("duration") or 0)
        if not task.get("load"):
            videos = [item for item in formats if item.get("vcodec") != "none"]
            sizes = sorted({step(lines(item)) if lines(item) else 0 for item in videos}, reverse=True)
            tell(
                title=info.get("title"), site=info.get("extractor_key"), by=info.get("uploader"), duration=duration, several=several,
                sizes=[[size, expected(choose(formats, size, False), duration)] for size in sizes],
                sound=[expected(choose(formats, 0, True), duration)] if choose(formats, 0, True) else [],
            )  # fmt: skip
            return
        chosen = choose(formats, int(task["height"]), bool(task["sound"]))
        if not chosen:
            raise Unusable("nothing")
        tell(title=info.get("title"), files=len(chosen), expected=expected(chosen, duration))
        for number, item in enumerate(chosen):

            def hook(state: dict[str, Any], number: int = number) -> None:
                done, total = (
                    state.get("downloaded_bytes") or 0,
                    state.get("total_bytes") or state.get("total_bytes_estimate") or 0,
                )
                if done > limit:
                    raise Unusable("large")
                tell(file=number, part=min(1.0, done / total) if total else 0.0)

            loader._progress_hooks[:] = [hook]
            details = {
                key: value for key, value in info.items() if key not in {"formats", "requested_formats"}
            }
            try:
                good, _ = loader.dl(f"{folder}{os.sep}part{number}", {**details, **item})
            except Exception:
                if quiet.encrypted:
                    raise Unusable("protected") from None
                raise
            if not good:
                raise Unusable("protected" if quiet.encrypted else "other")
        tell(finished=True)


if __name__ == "__main__":
    # Nothing that a library prints may be mistaken for an answer.
    ANSWERS = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    main()
