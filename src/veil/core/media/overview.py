# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes a short film out of moments from a whole video, small enough to have one of every video.

FFmpeg runs once and opens the video several times, each time at another moment. So it reads only what is shown, and a film of
two hours takes as long as one of two minutes.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.media.ffmpeg import UNREADABLE, Cut, FFmpeg, Info

LENGTH = 5.0  # Seconds of every preview, however long the video is.
MOST_PARTS = 6
SHORTEST_STEP = 2.0  # Seconds of the video for each part, so that short videos are not cut into pieces.
EDGES = 0.05  # Openings and credits at both ends say little. They are left out of longer videos.
LONG = 20.0
EDGE = 384  # Points of the longer side.
RATE = 20
FADE = 0.04  # Seconds. Without this, each jump in the sound makes a click.
TIMEOUT = 40.0
MOST_BYTES = 4 * 1024**2
# The first one that this FFmpeg has. All of them play in every browser that Veil supports.
_ENCODERS = (
    ("libx264", ("-c:v", "libx264", "-preset", "veryfast", "-crf", "28")),
    ("libopenh264", ("-c:v", "libopenh264", "-b:v", "320k", "-maxrate", "600k")),
    ("h264_videotoolbox", ("-c:v", "h264_videotoolbox", "-b:v", "320k")),
    ("h264_mf", ("-c:v", "h264_mf", "-b:v", "320k")),
)


def parts_of(duration: float) -> list[tuple[float, float]]:
    """Where the parts begin and how long they are, in seconds. They are spread evenly over the whole video."""
    if duration <= LENGTH * 1.1:
        return [(0.0, max(duration, 0.1))]
    number = max(1, min(MOST_PARTS, int(duration / SHORTEST_STEP)))
    length = LENGTH / number
    begin, end = (duration * EDGES, duration * (1 - EDGES)) if duration > LONG else (0.0, duration)
    step = (end - begin) / number
    return [(begin + step * part + (step - length) / 2, length) for part in range(number)]


def graph(parts: Sequence[tuple[float, float]], colours: Sequence[str], sound: bool) -> str:
    """The filters that make each part small and put them behind each other."""
    chains, order = [], ""
    scale = f"scale='if(gt(iw*sar,ih),{EDGE},-2)':'if(gt(iw*sar,ih),-2,{EDGE})':flags=bilinear"
    for number, (_, length) in enumerate(parts):
        steps = [f"fps={RATE}", f"trim=end={length:.3f}", *colours, scale, "setsar=1", "format=yuv420p"]
        chains.append(f"[{number}:V:0]{','.join(steps)}[v{number}]")
        order += f"[v{number}]"
        if sound:
            fades = f"afade=t=in:d={FADE},afade=t=out:st={max(0.0, length - FADE):.3f}:d={FADE}"
            chains.append(
                f"[{number}:a:0]aformat=sample_rates=48000:channel_layouts=mono,apad,atrim=end={length:.3f},{fades}[a{number}]"
            )
            order += f"[a{number}]"
    ends = "[v][a]" if sound else "[v]"
    return ";".join([*chains, f"{order}concat=n={len(parts)}:v=1:a={int(sound)}{ends}"])


class Overviews:
    def __init__(self, context: AddonContext, films: FFmpeg) -> None:
        self._context = context
        self._films = films
        self._known: tuple[str, tuple[str, ...] | None] = ("", None)

    def _encoder(self) -> tuple[str, ...]:
        """How this FFmpeg writes films. It is asked once."""
        identity = self._films.identity()
        if self._known[0] != identity:
            has = self._films.encoders()
            self._known = identity, next((options for name, options in _ENCODERS if name in has), None)
        if self._known[1] is None:
            raise Problem("This FFmpeg cannot make moving previews. Let Veil set up its own one.", code="no_encoder")  # fmt: skip
        return self._known[1]

    def make(self, path: Path, target: Path, *, sound: bool, job: Job | None = None) -> Info:
        """Write the preview of a video to a new file. Return what is in the video."""
        info = self._films.look_at(path, job)
        if info.picture is None or info.duration <= 0:
            raise Problem(UNREADABLE)
        sound = sound and bool(info.sound)
        parts = parts_of(info.duration)
        options = [
            "-filter_complex", graph(parts, self._films.normal_colours(info), sound), "-map", "[v]",
            *(["-map", "[a]", "-c:a", "aac", "-b:a", "48k"] if sound else []),
            # One whole picture at the beginning is enough, because nobody looks for a place in a preview.
            *self._encoder(), "-g", "99999", "-map_metadata", "-1", "-movflags", "+faststart", "-threads", "2", "-f", "mp4",
        ]  # fmt: skip
        cuts = [Cut(path, start, length) for start, length in parts]
        self._films.write_small(cuts, target, options, timeout=TIMEOUT, limit=MOST_BYTES, job=job)
        made = self._films.look_at(target, job)
        if made.picture is None or made.duration < min(LENGTH, info.duration) * 0.3:
            raise Problem(UNREADABLE)
        return info
