# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks how good a video looks after compressing, before the whole video is written.

Three short parts are compressed with the chosen settings, and each picture is compared with the original: with VMAF,
or with SSIM and PSNR if this FFmpeg has no VMAF. The parts are deleted right away. Only a few pictures stay for an hour.
"""

from __future__ import annotations

import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.addons.compressor.filming import Film, Filmer, picture_of
from veil.addons.compressor.judging import (
    SSIM,
    VMAF,
    Marks,
    advise,
    like_vmaf,
    rating,
    read_psnr,
    read_ssim,
    read_vmaf,
    summary,
)
from veil.addons.compressor.plan import MEGABYTE, Wishes
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.media.ffmpeg import Cut, FFmpeg, Info
from veil.core.media.work import MAX_BYTES, TIMEOUT
from veil.security.files import private_folder

SHORT = 24.0  # Seconds. A video up to here is checked as a whole.
PART = 5.0
PLACES = (0.15, 0.50, 0.85)
MOST_COMPARED = 3000  # Pictures of a whole video.
EDGE = 1920  # Of the pictures to look at.
KEPT = 3600.0
FAR = 1500  # From this picture on, it is found by its time.
SHARE = 0.6  # Of the progress: compressing. The rest is comparing.
MAX_REPORT = 64 * 1024 * 1024
LARGE = 1800  # The shorter side of a video for which VMAF has its own model.
COMPARISON = "Comparison.zip"


@dataclass(frozen=True)
class Part:
    """A compressed part of a video, next to what it was made from."""

    source: Path | Cut
    start: float
    length: float
    film: Film
    marks: Marks
    seconds: float  # That compressing took.


class Checker:
    def __init__(self, context: AddonContext, ffmpeg: FFmpeg, filmer: Filmer) -> None:
        self._context = context
        self._ffmpeg = ffmpeg
        self._filmer = filmer

    def handler(self) -> JobHandler:
        return JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES, keep=KEPT)

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        file = self._context.inputs.open(params["file"])
        info = self._ffmpeg.look_at(file.path, job)
        if picture_of(info) and info.duration <= 0:
            raise Problem("The length of this file is unknown, so its quality cannot be checked.")
        wishes = Wishes(**params["wishes"])
        job.progress(done=0, total=1, current=file.name)
        job.told = True  # The page that asked shows the result.
        work = private_folder(job.folder / "work")
        metric = VMAF if self._ffmpeg.has_filter("libvmaf") else SSIM
        parts: list[Part] = []
        places = cuts(file.path, info.duration, bool(params["full"]))
        psnr: list[float] = []
        for number, (source, start, length) in enumerate(places):

            def tell(part: float, before: int = number) -> None:
                job.progress(done=0, part=(before + part) / len(places))

            target = round(wishes.target * MEGABYTE * length / info.duration)
            started = time.monotonic()
            film = self._filmer.write(job, source, info, work / f"part{number}", wishes, lambda part: tell(part * SHARE),
                                      target=target)  # fmt: skip
            seconds = time.monotonic() - started
            compare = _Comparison(self._ffmpeg, job, info, self._filmer.reference(info, wishes), wishes)
            step = steps(length * compare.rate, len(places) > 1)
            marks = None
            if metric == VMAF:
                marks = compare.vmaf(
                    film.path, source, length, step, lambda part: tell(SHARE + part * (1 - SHARE))
                )
            if marks is None:  # Some FFmpegs have the filter, but not its models.
                if metric == VMAF and parts:
                    raise Problem("The quality could not be measured.")
                metric = SSIM
                marks, more = compare.ssim(
                    film.path, source, length, lambda part: tell(SHARE + part * (1 - SHARE))
                )
                psnr += more
            parts.append(Part(source, start, length, film, marks, seconds))
        return self._result(job, file, info, wishes, parts, metric, psnr, work)

    def _result(self, job: Job, file: InputFile, info: Info, wishes: Wishes, parts: list[Part], metric: str,
                psnr: list[float], work: Path) -> dict[str, Any]:  # fmt: skip
        values = [value for part in parts for value in part.marks.values]
        marks = summary(values)
        scores = marks if metric == VMAF else {name: like_vmaf(value) for name, value in marks.items()}
        length = sum(part.length for part in parts)
        after = round(sum(part.film.path.stat().st_size for part in parts) * info.duration / length)
        compare = _Comparison(self._ffmpeg, job, info, self._filmer.reference(info, wishes), wishes)
        worst = min(parts, key=lambda part: min(part.marks.values))
        low = worst.marks.numbers[worst.marks.values.index(min(worst.marks.values))]
        middle = parts[len(parts) // 2]
        usual = _usual(middle.marks)
        shown = [("worst", worst, low)] + (
            [("usual", middle, usual)] if (middle, usual) != (worst, low) else []
        )
        pictures: list[dict[str, Any]] = []
        entries: list[str] = []
        archive = job.folder / COMPARISON
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_STORED) as file_of_all:
            for kind, part, number in shown:
                pair = compare.pictures(part.film.path, part.source, number, work)
                for side, path in zip(("before", "after"), pair, strict=True):
                    entries.append(f"{kind}-{side}.jpg")
                    file_of_all.write(path, entries[-1])
                    path.unlink()
                pictures.append({"kind": kind, "at": round(part.start + number / compare.rate, 2)})
        for part in parts:
            part.film.path.unlink(missing_ok=True)
        job.forget_bytes(job.size - archive.stat().st_size)
        job.file = COMPARISON
        job.progress(done=1)
        spent = sum(part.seconds for part in parts)
        used = parts[-1].film
        return {
            "name": file.name, "metric": metric, **{name: round(value, 4) for name, value in marks.items()},
            "score": round(scores["mean"], 1), "score_lowest": round(scores["lowest"], 1),
            "psnr": round(sum(psnr) / len(psnr), 1) if psnr else 0, "rating": rating(scores["mean"]),
            "before": file.size, "after": after, "exact": length >= info.duration, "compared": len(values),
            "speed": round(length / spent, 2) if spent else 0, "codec": wishes.codec, "graphics": bool(used.encoder and used.encoder.family),
            "quality": 0 if wishes.target else wishes.quality, "target": wishes.target,
            "size": [used.size.width, used.size.height] if used.size else [], "note": next((part.film.note for part in parts if part.film.note), ""),
            "advice": advise(scores["mean"], scores["lowest"], file.size, after, wishes), "pictures": pictures, "entries": entries,
            "seen": True,
        }  # fmt: skip


def cuts(path: Path, duration: float, full: bool) -> list[tuple[Path | Cut, float, float]]:
    """The parts to check, each with its beginning and its length."""
    if full or duration <= SHORT:
        return [(path, 0.0, duration)]
    starts = [min(duration * place, duration - PART) for place in PLACES]
    return [(Cut(path, start, PART), start, PART) for start in starts]


def steps(pictures: float, short: bool) -> int:
    """Compare only each second, third or later picture of a long video."""
    return 1 if short else max(1, round(pictures / MOST_COMPARED + 0.49))


def _usual(marks: Marks) -> int:
    """The picture whose number is in the middle of all."""
    ordered = sorted(zip(marks.values, marks.numbers, strict=True))
    return ordered[len(ordered) // 2][1]


class _Comparison:
    """Compares a compressed part with the original, always the compressed one first."""

    def __init__(self, ffmpeg: FFmpeg, job: Job, info: Info, original: list[str], wishes: Wishes) -> None:
        self._ffmpeg = ffmpeg
        self._job = job
        self._picture = picture_of(info)
        self._original = original
        self.rate = min(self._picture.rate, wishes.max_rate or self._picture.rate) or 30.0

    def _sides(self) -> str:
        """Both videos in the size and with the times of the original.

        Containers round their times differently. So the pictures get new ones, by their number.
        """
        width, height = self._picture.width // 2 * 2 or 2, self._picture.height // 2 * 2 or 2
        last = f"scale={width}:{height}:flags=bicubic,setsar=1,format=yuv420p,settb=AVTB,setpts=N/({self.rate:.6f}*TB)"
        return f"[0:v:0]{last}[made];[1:v:0]{','.join([*self._original, last])}[original]"

    def _run(
        self, made: Path, source: Path | Cut, length: float, graph: str, tell: Callable[[float], None]
    ) -> None:
        self._ffmpeg.write(
            self._job, [made, source], None,
            ["-filter_complex_threads", self._job.threads(), "-lavfi", graph, "-map", "[out]", "-an"],
            duration=length, tell=tell,
        )  # fmt: skip

    def _report(self, name: str) -> bytes:
        """FFmpeg works inside the folder of the job, so the filters get plain names. They cannot stand other paths."""
        path = self._job.folder / name
        try:
            with path.open("rb") as file:
                return file.read(MAX_REPORT)
        except OSError:
            return b""
        finally:
            path.unlink(missing_ok=True)

    def vmaf(self, made: Path, source: Path | Cut, length: float, step: int,
             tell: Callable[[float], None]) -> Marks | None:  # fmt: skip
        model = "vmaf_4k_v0.6.1" if min(self._picture.width, self._picture.height) >= LARGE else "vmaf_v0.6.1"
        graph = (
            f"{self._sides()};[made][original]libvmaf=model=version={model}:log_fmt=json:log_path=vmaf.json"
            f":n_threads={self._job.threads()}:n_subsample={step}:shortest=1:repeatlast=0[out]"
        )
        try:
            self._run(made, source, length, graph, tell)
            return read_vmaf(self._report("vmaf.json"))
        except (Problem, ValueError):
            self._job.check()
            return None

    def ssim(self, made: Path, source: Path | Cut, length: float,
             tell: Callable[[float], None]) -> tuple[Marks, tuple[float, ...]]:  # fmt: skip
        graph = (
            f"{self._sides()};[made]split[made1][made2];[original]split[original1][original2]"
            ";[made1][original1]ssim=stats_file=ssim.log:shortest=1:repeatlast=0,nullsink"
            ";[made2][original2]psnr=stats_file=psnr.log:shortest=1:repeatlast=0[out]"
        )
        self._run(made, source, length, graph, tell)
        try:
            return read_ssim(self._report("ssim.log")), read_psnr(self._report("psnr.log")).values
        except ValueError as exc:
            raise Problem("The quality could not be measured.") from exc

    def pictures(self, made: Path, source: Path | Cut, number: int, folder: Path) -> tuple[Path, Path]:
        """Return the same picture of the original and of the result, in the same size."""
        scale = min(1.0, EDGE / max(self._picture.width, self._picture.height))
        width, height = (
            max(2, round(side * scale / 2) * 2) for side in (self._picture.width, self._picture.height)
        )
        paths = folder / "before.jpg", folder / "after.jpg"
        for path, item, first in ((paths[0], source, self._original), (paths[1], made, [])):
            if number >= FAR:
                start = item.start if isinstance(item, Cut) else 0.0
                file = item.path if isinstance(item, Cut) else item
                place: Path | Cut = Cut(file, start + (number - 0.5) / self.rate, 5)
                chosen = []
            else:
                place, chosen = item, [f"select=eq(n\\,{number})"]
            filters = [
                *first,
                *chosen,
                f"scale={width}:{height}:flags=bicubic",
                "setsar=1",
                "format=yuvj420p",
            ]
            self._ffmpeg.write(
                self._job, place, path,
                ["-map", "0:V:0", "-an", "-frames:v", "1", "-vf", ",".join(filters), "-c:v", "mjpeg", "-q:v", "2",
                 "-f", "image2", "-update", "1"],
                duration=1, tell=lambda part: None,
            )  # fmt: skip
        return paths
