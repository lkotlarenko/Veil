# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saves videos from web pages, once the user has switched it on."""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from typing import Any

from veil.addons.downloader.about import TOPIC, AboutDownloader
from veil.addons.downloader.fetch import MAX_BYTES, Fetcher, check_address
from veil.core.contract import Addon, AddonContext, Call, Reply, Route
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.jobs import Job, JobHandler
from veil.core.media.ffmpeg import FFmpeg, Info
from veil.core.media.work import Delivery
from veil.core.notifications.notes import Note
from veil.security.files import private_folder
from veil.security.outbound import page_address

INSIDE = "Downloads"
SOUNDS = {"m4a": ["-c:a", "aac", "-b:a", "192k"], "mp3": ["-c:a", "libmp3lame", "-q:a", "2"]}
IN_MP4 = {"h264", "hevc", "av1", "vp9"}
IN_WEBM = {"vp8", "vp9", "av1"}


class DownloaderAddon(AboutDownloader, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.ffmpeg = FFmpeg(context)
        self.fetcher = Fetcher(context)

    @property
    def routes(self) -> Sequence[Route]:
        return Route("POST", "look", self.look), Route("POST", "start", self.start)

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "look": JobHandler(run=self._look, parallel=2, timeout=180.0, keep=3600.0),
            # The parts and the finished file exist at the same time.
            "load": JobHandler(run=self._load, parallel=2, timeout=8 * 3600.0, max_bytes=2 * MAX_BYTES),
        }

    def _checked(self, call: Call) -> str:
        if self.context.settings.get("enabled") is not True:
            raise Problem("The Media Downloader is switched off.", status=403)
        return check_address(self.context, call.data.get("url"))

    def look(self, call: Call) -> Reply:
        url = self._checked(call)
        return {
            "job": self._submit("look", {"url": url}, t("Looking at {name}", name=page_address(url).name))
        }

    def start(self, call: Call) -> Reply:
        url = self._checked(call)
        sound, height, folder = call.text("sound", 10), call.number("height", 0), call.text("folder", 64)
        if (sound and sound not in SOUNDS) or not 0 <= height <= 10_000:
            raise Problem("Choose what to save.")
        if folder:
            self.context.shared.find(folder)
        title = call.text("title", 200).strip() or page_address(url).name
        params = {"url": url, "height": height, "sound": sound, "folder": folder}
        return {"job": self._submit("load", params, t("Saving “{title}”", title=title))}

    def _submit(self, kind: str, params: dict[str, Any], title: str) -> dict[str, Any]:
        for name in self.capabilities.required_binaries:
            if name != "yt-dlp" and self.context.find_binary(name) is None:
                raise Problem("Set up the helper programs first.")
        self.context.program_files("yt-dlp")
        return self.context.submit(kind, params, title=title).snapshot()

    def _look(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return self.fetcher.look(job, params["url"])

    def _load(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Save it, and tell whoever does not wait in front of it."""
        job.told = True  # Not also by Veil itself, as one of the long tasks.
        try:
            result = self._save(job, params)
        except Exception:
            if not job.stopping:
                self.context.notify(
                    Note(TOPIC.id, t("A download did not work"), private=job.title, key=job.id)
                )
            raise
        self.context.notify(
            Note(TOPIC.id, t("A download is finished"), private=result["files"][0]["name"], key=job.id)
        )
        return result

    def _save(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        title, parts = self.fetcher.load(
            job, params["url"], params["height"], bool(params["sound"]),
            lambda expected: delivery.check_room(expected * 2), lambda part: job.progress(part=part * 0.9),
        )  # fmt: skip
        job.progress(current="Almost done", part=0.9)
        infos = [self.ffmpeg.look_at(path, job) for path in parts]
        ending, options = self._join(infos, params["sound"])
        result = private_folder(job.folder / "work") / f"result.{ending}"
        duration = max(info.duration for info in infos)
        self.ffmpeg.write(
            job, parts, result, [*options, "-map_metadata", "-1"], duration=duration,
            tell=lambda part: job.progress(part=0.9 + part * 0.1),
        )  # fmt: skip
        self.ffmpeg.check_result(job, result, duration)
        for path in parts:
            job.forget_bytes(path.stat().st_size)
            path.unlink()
        size = result.stat().st_size
        name = delivery.add(result, f"{title}.{ending}")
        shutil.rmtree(result.parent, ignore_errors=True)
        delivery.finish(f"{INSIDE}.zip")
        return {
            "files": [{"name": name, "state": "done", "before": 0, "after": size, "note": ""}],
            "folder": delivery.folder.name if delivery.folder else "", "inside": INSIDE,
        }  # fmt: skip

    @staticmethod
    def _join(infos: list[Info], sound: str) -> tuple[str, list[str]]:
        """Return the ending and how to put the parts into one file, without loss where possible."""
        last = infos[-1]
        if sound:
            if not last.sound:
                raise Problem("This video has no sound.")
            same = last.sound == {"m4a": "aac", "mp3": "mp3"}[sound]
            return sound, ["-map", "0:a:0", "-vn", *(["-c:a", "copy"] if same else SOUNDS[sound])]
        picture = infos[0].picture
        if picture is None:
            raise Problem("There is no video on this page, only sound. Choose sound instead.")
        maps = ["-map", "0:V:0", "-map", f"{len(infos) - 1}:a:0?", "-c", "copy"]
        if picture.codec in IN_MP4 and last.sound in {"", "aac", "mp3"}:
            tag = ["-tag:v", "hvc1"] if picture.codec == "hevc" else []
            return "mp4", [*maps, *tag, "-movflags", "+faststart"]
        if picture.codec in IN_WEBM and last.sound in {"", "opus", "vorbis"}:
            return "webm", maps
        return "mkv", maps
