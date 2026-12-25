# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pictures: GIF, WebP, APNG and AVIF, and the way from and to films.

``look`` says what a file is, ``write`` makes a new one from a plan, see frame_plan.py. Everything that opens a file
of the user happens in animated_worker.py. FFmpeg only gets a copy that this helper made, except for films.
"""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N, number_text
from veil.core.jobs import Job
from veil.core.media.animated_files import (
    FOREVER,
    MAX_CANVAS,
    MAX_FILE,
    MAX_FRAMES,
    MAX_LENGTH,
    MAX_POINTS,
    check_size,
)
from veil.core.media.animated_files import Unusable as _Unusable
from veil.core.media.encoding import FILM
from veil.core.media.ffmpeg import Cut, FFmpeg, TooLarge
from veil.core.media.frame_plan import FramePlan, PlanError, Shape, Step, check, in_hundredths, storable
from veil.core.media.pictures import PICTURE_FORMATS, ask_for_picture
from veil.core.workers import WorkerPool

SCRIPT = Path(__file__).resolve().with_name("animated_worker.py")
MEMORY = 1536 * 1024**2
LOOK_TIMEOUT = 20.0
FRAME_TIMEOUT = 60.0
MAKE_TIMEOUT = 3600.0
MAX_REMEMBERED = 100
ALL_SOURCES = 2 * MAX_POINTS  # Points of all files that one result is made from.
# Endings of files that can move. Whether one really does, only ``look`` can say.
ENDINGS = frozenset({".gif", ".webp", ".png", ".apng", ".avif"})
NAMES = {"gif": "GIF", "webp": "WebP", "png": "APNG", "avif": "AVIF"}
DITHERS = {
    "fine": "sierra2_4a",  # Best for photos and films.
    "pattern": "bayer:bayer_scale=3",  # Smaller files, with a visible pattern.
    "none": "none",  # Best for drawings with few colours.
}
FILM_LENGTH = 60.0  # Seconds of a film that become a moving picture.
FILM_RATE = 30.0
FILM_EDGE = 1920
_PAPER = re.compile(r"#[0-9a-fA-F]{6}")
_SMALLER = N("Make it smaller first, or use a part of it.")
DAMAGED = N("This moving picture could not be read. It may be damaged.")
PROBLEMS: Mapping[bytes, str] = {
    b"": DAMAGED,
    b"?broken": DAMAGED,
    b"?large": N(
        "This moving picture is too large. Up to {most} megapixels are possible.", most=MAX_CANVAS // 10**6
    ),
    b"?many": N(
        "This moving picture has too many frames. Up to {most} are possible.", most=number_text(MAX_FRAMES)
    ),
    b"?much": N(
        "This moving picture is too large and too long at the same time. {smaller}", smaller=_SMALLER
    ),
    b"?long": N(
        "This moving picture takes too long. Up to {most} minutes are possible.", most=MAX_LENGTH // 60000
    ),
    b"?file": N("This moving picture is larger than {most} MB.", most=MAX_FILE // 1000**2),
    b"?disk": N("There is not enough free disk space."),
    b"?missing": N("This frame does not exist."),
    b"?still": N("This picture does not move."),
    b"?unlike": N(
        "The new moving picture was not complete, so Veil did not keep it. Please try another format."
    ),
    b"?target": N("This moving picture cannot be made that small."),
}


@dataclass(frozen=True)
class Moving:
    """What is known about a moving picture without opening it."""

    kind: str  # A key of NAMES.
    width: int
    height: int
    delays: tuple[int, ...]  # Milliseconds of each frame, as browsers show them.
    plays: int  # How often it is shown. 0 is for ever.
    see_through: bool  # Whether it can have see-through parts.
    size: int  # Bytes.

    @property
    def frames(self) -> int:
        return len(self.delays)

    @property
    def length(self) -> int:
        """Milliseconds for one round."""
        return sum(self.delays)

    @property
    def name(self) -> str:
        return NAMES[self.kind]

    def plan(self, source: int = 0) -> FramePlan:
        return FramePlan(tuple(Step(source, at, delay) for at, delay in enumerate(self.delays)), self.plays)

    def public(self) -> dict[str, Any]:
        """The same for a page."""
        return {
            "kind": self.kind, "name": self.name, "width": self.width, "height": self.height, "frames": self.frames,
            "delays": list(self.delays), "length": self.length, "plays": self.plays,
        }  # fmt: skip


@dataclass(frozen=True)
class Output:
    """A kind of result. ``ending`` is without a dot."""

    name: str
    help: str
    ending: str
    needs_ffmpeg: bool = False


# What Veil can make of a moving picture.
OUTPUTS = {
    "gif": Output("GIF", N("Moves everywhere, also in old programs. Up to 256 colours."), "gif"),
    "webp": Output("WebP", N("Much smaller than GIF, with all colours. Moves in every browser."), "webp"),
    "apng": Output(
        "APNG", N("Keeps every detail and soft edges. Large files. Moves in every browser."), "png"
    ),
    "mp4": Output("MP4", N("A film without sound. Small, and right for phones and messages."), "mp4", True),
    "webm": Output(
        "WebM", N("A free film format for websites. Small, but takes longer to make."), "webm", True
    ),
}


@dataclass(frozen=True)
class Options:
    """How a result is written. ``form`` is a key of OUTPUTS.

    ``colours`` and ``dither`` are for GIF, ``quality`` for WebP from 1 to 100. If ``lossless`` is None, whatever is
    smaller. ``paper`` is the colour behind see-through parts; films always need one. ``limit`` is the most bytes.
    """

    form: str = "gif"
    quality: int = 82
    lossless: bool | None = None
    colours: int = 256
    dither: str = "fine"
    paper: str = ""
    limit: int = 0

    def check(self) -> None:
        good = self.form in OUTPUTS and self.dither in DITHERS and 4 <= self.colours <= 256
        if not good or not 1 <= self.quality <= 100 or (self.paper and not _PAPER.fullmatch(self.paper)):
            raise Problem("Choose a format.")


class AnimatedPictures:
    """Looks at moving pictures and makes new ones. An addon that has one closes it at its end.

    ``ffmpeg`` is needed for films. GIFs get better colours with it, but do not need it. ``script`` is a helper of an
    addon that calls ``make`` of animated_worker.py with an own function. It gets ``extra`` of ``write`` in its task.
    It can have more tasks, see ``ask``, and ``problems`` are the texts for what it refuses.
    """

    def __init__(self, ffmpeg: FFmpeg | None = None, *, parallel: int = 1, script: Path = SCRIPT,
                 problems: Mapping[bytes, str] = PROBLEMS) -> None:  # fmt: skip
        self._ffmpeg = ffmpeg
        self._problems = problems
        self._pool = WorkerPool(script, parallel=parallel, memory=MEMORY)
        self._known: OrderedDict[tuple[str, int, int], Moving | None] = OrderedDict()

    def close(self) -> None:
        self._pool.close()

    @property
    def has_ffmpeg(self) -> bool:
        return self._ffmpeg is not None and self._ffmpeg.ready

    # --- Looking ---

    def look(self, path: Path, job: Job | None = None) -> Moving | None:
        """Return the facts, or None if the file is an ordinary picture. The newest answers are remembered."""
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        try:  # Another thread may forget it at any moment.
            return self._known[key]
        except KeyError:
            pass
        answer = self._ask({"do": "look", "path": str(path)}, job, LOOK_TIMEOUT)
        facts = json.loads(answer)
        found = None
        if facts:
            found = Moving(
                facts["kind"], facts["width"], facts["height"], tuple(facts["delays"]), facts["plays"],
                facts["see_through"], stat.st_size,
            )  # fmt: skip
        self._known[key] = found
        while len(self._known) > MAX_REMEMBERED:
            self._known.popitem(last=False)
        return found

    @staticmethod
    def can_move(name: str) -> bool:
        """Whether a file with this name may be a moving picture, so that it is worth to look."""
        return Path(name).suffix.lower() in ENDINGS

    def moves(self, path: Path, name: str) -> Moving | None:
        """Like ``look``, but only opens files whose name says that they can move, and takes damaged ones for still."""
        if not self.can_move(name):
            return None
        try:
            return self.look(path)
        except Problem:
            return None

    def frame(self, path: Path, at: int = -1, *, form: str = "png", edge: int = 0, job: Job | None = None) -> bytes:  # fmt: skip
        """Return one frame as an ordinary picture. -1 is the first one on which something can be seen."""
        quality = PICTURE_FORMATS[form].quality
        task = {"do": "frame", "path": str(path), "at": at, "format": form, "quality": quality, "edge": edge}
        return self._ask(task, job, FRAME_TIMEOUT)

    def sheet(self, path: Path, first: int, count: int, edge: int) -> bytes:
        """Return some frames below each other as one WebP, for browsers that cannot take a file apart."""
        task = {"do": "sheet", "path": str(path), "first": first, "count": count, "edge": edge}
        return self._ask(task, None, FRAME_TIMEOUT)

    def ask(self, task: dict[str, Any], job: Job | None = None) -> bytes:
        """Give an own task to the helper of an addon."""
        return self._ask(task, job, FRAME_TIMEOUT)

    # --- Making ---

    def write(self, job: Job | None, sources: Sequence[Path], plan: FramePlan, options: Options, folder: Path, *,
              tell: Callable[[float], None] = lambda part: None, extra: Mapping[str, Any] | None = None,
              timeout: float = MAKE_TIMEOUT) -> Path:  # fmt: skip
        """Make a new file in ``folder``, which must be private and empty, and return it.

        Ordinary pictures can be sources, too: they have one frame. Films need a job. Raises TooLarge once there are
        more than ``options.limit`` bytes.
        """
        options.check()
        output, plan = OUTPUTS[options.form], storable(plan)
        looks = [self.look(path, job) for path in sources]
        try:
            check(plan, [found.frames if found else 1 for found in looks])
        except PlanError as exc:
            raise Problem(str(exc)) from exc
        if sum(found.width * found.height * found.frames for found in looks if found) > ALL_SOURCES:
            raise Problem(PROBLEMS[b"?much"])
        if output.needs_ffmpeg:
            plan = replace(plan, shape=replace(plan.shape, even=True))
        elif options.form == "gif":
            plan = in_hundredths(plan)
        self._check_room(plan, looks, folder)
        solid = bool(options.paper) or all(found and not found.see_through for found in looks)
        target = folder / f"result.{output.ending}"
        # A GIF that keeps its size keeps its exact colours, too. Everything else needs new ones, which FFmpeg finds best.
        exact = options.colours == 256 and not extra and all(
            found and found.kind == "gif" and plan.shape.size(found.width, found.height) == (found.width, found.height)
            for found in looks
        )  # fmt: skip
        reel = output.needs_ffmpeg or (
            options.form == "gif" and self.has_ffmpeg and job is not None and not exact
        )
        task: dict[str, Any] = {
            **(extra or {}), **plan.task(), "do": "make", "sources": [str(path) for path in sources],
            "out": str(target), "form": {"apng": "png"}.get(options.form, options.form), "quality": options.quality,
            "lossless": options.lossless, "solid": solid and not extra, "paper": options.paper, "limit": options.limit,
            "colours": options.colours, "dither": options.dither, "shelf": str(folder / "shelf"),
        }  # fmt: skip
        if options.form == "apng":
            task["quality"] = 6
        if not reel:
            self._make(task, job, tell, timeout)
            return target
        if job is None or self._ffmpeg is None or not self._ffmpeg.ready:
            raise Problem("Films need FFmpeg. Set it up first.")
        copy = folder / "reel.png"
        paper = options.paper or ("#ffffff" if output.needs_ffmpeg else "")
        first = {**task, "out": str(copy), "form": "png", "quality": 1, "limit": 0, "paper": paper, "solid": bool(paper) or task["solid"]}  # fmt: skip
        self._make(first, job, lambda part: tell(part * 0.5), timeout)
        after = lambda part: tell(0.5 + part * 0.5)  # noqa: E731
        try:
            if options.form == "gif":
                self._gif(job, copy, target, plan, options, after)
                if not self._is_complete(target, plan, job):
                    target.unlink()
                    self._make(task, job, after, timeout)
            else:
                self._film(job, copy, target, plan, options, after)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        finally:
            copy.unlink(missing_ok=True)
        return target

    def film_reel(self, job: Job, film: Path | Cut, folder: Path, *, edge: int, rate: float,
                  tell: Callable[[float], None] = lambda part: None) -> Path:  # fmt: skip
        """Take a part of a film as a moving picture without loss. It is a source for ``write`` like any other.

        At most FILM_LENGTH seconds are used. ``rate`` is how many frames there are each second.
        """
        if self._ffmpeg is None:
            raise Problem("Videos and sound need FFmpeg. Set it up first.")
        cut = film if isinstance(film, Cut) else Cut(film, 0.0, FILM_LENGTH)
        info = self._ffmpeg.look_at(cut.path, job)
        if info.picture is None:
            raise Problem("This file has no picture.")
        length = min(cut.length, FILM_LENGTH, max(0.0, info.duration - cut.start) or FILM_LENGTH)
        edge, rate = max(16, min(edge, FILM_EDGE)), max(1.0, min(rate, FILM_RATE, info.picture.rate))
        width, height = Shape(edge=edge).size(info.picture.width, info.picture.height)
        frames = int(length * rate) + 1
        try:
            check_size(width, height, frames)
        except _Unusable as exc:
            raise Problem(PROBLEMS.get(f"?{exc}".encode(), DAMAGED)) from exc
        if not has_room(folder, width * height * frames * 2):
            raise Problem(PROBLEMS[b"?disk"])
        target = folder / "film.png"
        steps = [*self._ffmpeg.normal_colours(info), f"fps={rate:.4f}", f"scale={width}:{height}:flags=lanczos", "setsar=1", "format=rgb24"]  # fmt: skip
        self._ffmpeg.write(
            job, Cut(cut.path, cut.start, length), target,
            ["-map", "0:V:0", "-an", "-map_metadata", "-1", "-vf", ",".join(steps), "-c:v", "apng", "-pred", "up",
             "-threads", job.threads(), "-plays", "0", "-f", "apng"],
            duration=length, tell=tell,
        )  # fmt: skip
        return target

    # --- Parts of the work ---

    def _ask(self, task: dict[str, Any], job: Job | None, timeout: float, tell: Callable[[float], None] | None = None) -> bytes:  # fmt: skip
        return ask_for_picture(self._pool, task, job, timeout, self._problems, tell)

    @staticmethod
    def _check_room(plan: FramePlan, looks: Sequence[Moving | None], folder: Path) -> None:
        """Refuse a result that would be too large, or that the disk may not have room for."""
        first = looks[plan.steps[0].source]
        points = 0
        if first:
            width, height = plan.shape.size(first.width, first.height)
            try:
                check_size(width, height, len(plan.steps))
            except _Unusable as exc:
                raise Problem(PROBLEMS.get(f"?{exc}".encode(), DAMAGED)) from exc
            points = width * height * len(plan.steps)
        if not has_room(folder, points * 2):
            raise Problem(PROBLEMS[b"?disk"], status=507)

    def _make(self, task: dict[str, Any], job: Job | None, tell: Callable[[float], None], timeout: float) -> None:  # fmt: skip
        if job is not None:
            job.check()
        target, shelf = Path(task["out"]), Path(task["shelf"])
        try:
            self._ask(task, job, timeout, tell)
        except Problem as exc:
            target.unlink(missing_ok=True)
            if exc.args[0] == PROBLEMS[b"?target"]:
                raise TooLarge from exc
            raise
        finally:
            shelf.unlink(missing_ok=True)

    def _gif(self, job: Job, reel: Path, target: Path, plan: FramePlan, options: Options,
             tell: Callable[[float], None]) -> None:  # fmt: skip
        """Look for the best colours for the whole picture first, then draw it with them."""
        assert self._ffmpeg is not None  # noqa: S101
        colours, seconds = target.with_name("colours.png"), plan.length / 1000
        self._ffmpeg.draw(
            job, reel, colours,
            ["-vf", f"palettegen=max_colors={options.colours}:reserve_transparent=1:stats_mode=full", "-frames:v", "1", "-update", "1", "-f", "image2"],
            duration=seconds, tell=lambda part: tell(part * 0.4),
        )  # fmt: skip
        again = {FOREVER: 0, 1: -1}.get(plan.plays, plan.plays - 1)
        try:
            self._ffmpeg.draw(
                job, reel, target,
                ["-lavfi", f"[0:v][1:v]paletteuse=dither={DITHERS[options.dither]}:diff_mode=rectangle:alpha_threshold=128",
                 "-fps_mode", "passthrough", "-map_metadata", "-1", "-loop", str(again), "-final_delay", str(plan.steps[-1].delay // 10), "-f", "gif"],
                duration=seconds, tell=lambda part: tell(0.4 + part * 0.6), limit=options.limit, colours=colours,
            )  # fmt: skip
        finally:
            colours.unlink(missing_ok=True)

    def _film(self, job: Job, reel: Path, target: Path, plan: FramePlan, options: Options,
              tell: Callable[[float], None]) -> None:  # fmt: skip
        assert self._ffmpeg is not None  # noqa: S101
        colours = "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,setsar=1,format=yuv420p"
        # Pictures that refer to later ones would make an MP4 with uneven times end too early.
        extra = ["-bf", "0", "-movflags", "+faststart"] if options.form == "mp4" else []
        self._ffmpeg.draw(
            job, reel, target,
            ["-map", "0:v:0", "-an", *FILM[options.form], "-vf", colours, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-color_range", "tv", "-fps_mode", "vfr", "-enc_time_base", "1:1000", "-map_metadata", "-1", "-threads", job.threads(), *extra],
            duration=plan.length / 1000, tell=tell, limit=options.limit,
        )  # fmt: skip
        self._ffmpeg.check_result(job, target, plan.length / 1000)

    def _is_complete(self, target: Path, plan: FramePlan, job: Job) -> bool:
        """Whether FFmpeg wrote every frame, each for its time. Some versions leave out frames that look the same."""
        made = self.look(target, job)
        delays = tuple(step.delay for step in plan.steps)
        return len(delays) == 1 or (made is not None and made.delays == delays)
