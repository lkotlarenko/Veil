# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addresses and jobs for editing sound."""

from __future__ import annotations

import io
import math
import sys
from array import array
from collections import Counter, OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil.addons.editor.film_desk import INSIDE
from veil.addons.editor.sound_recipe import FORMATS, LONGEST, Piece, Song, clean_song
from veil.addons.editor.sounds import (
    COPIED,
    MOST_POINTS,
    QUIET,
    WAVE_RATE,
    WAVE_STEP,
    Plan,
    guess,
    make_plan,
    make_song,
    sources_of,
)  # fmt: skip
from veil.core.contract import AddonContext, Call, FileReply, Reply, Route, StreamReply
from veil.core.errors import Problem
from veil.core.inputs import MAX_FILES, InputFile
from veil.core.jobs import SUCCEEDED, Job, JobHandler
from veil.core.media.ffmpeg import Info
from veil.core.media.listening import Listening
from veil.core.media.work import MAX_BYTES, TIMEOUT, Delivery, attempt, check_folder, conclude, new_row
from veil.core.media_types import local_type

KINDS = ("audio",)
KEPT_WAVES = 12
MAX_SOUND_BODY = 256 * 1024  # 500 parts.
HEARD = 15.0  # Seconds that can be heard before anything is made.
_WANTED = ("parts", "look", "format", "together", "keep_tags", "tags")
_HELP = {
    "mp3": "Plays everywhere.", "m4a": "Good on phones.", "opus": "Small files with a good sound.",
    "flac": "Loses nothing. Large.", "wav": "Not compressed. Very large.",
}  # fmt: skip


def step_of(seconds: float) -> float:
    """How much time each point of the picture of a sound stands for."""
    return max(WAVE_STEP, math.ceil(seconds / MOST_POINTS * 1000) / 1000)


class _Points:
    """Turns samples into the loudest one of every step, as a byte: 0 is silence, 255 as loud as possible."""

    def __init__(self, job: Job, seconds: float) -> None:
        self._job, self._seconds = job, max(seconds, 0.01)
        self._width = 2 * round(WAVE_RATE * step_of(seconds))
        self._rest = b""
        self.points = bytearray()

    def take(self, chunk: bytes) -> None:
        data = self._rest + chunk
        whole = len(data) // self._width * self._width
        self._rest = data[whole:]
        samples = array("h", data[:whole])
        if sys.byteorder == "big":
            samples.byteswap()
        width = self._width // 2
        for at in range(0, len(samples), width):
            piece = samples[at : at + width]
            loudest = max(max(piece), -min(piece))
            level = 20 * math.log10(loudest / 32768) if loudest else QUIET
            self.points.append(max(0, min(255, round((level - QUIET) / -QUIET * 255))))
        done = len(self.points) * self._width / 2 / WAVE_RATE / self._seconds
        self._job.progress(done=min(99, int(done * 100)))


class SoundDesk:
    def __init__(self, context: AddonContext) -> None:
        self.context = context
        self.ffmpeg = Listening(context)
        self._waves: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "sounds/options", self.options),
            Route("GET", "sounds/media", self.media),
            Route("POST", "sounds/look", self.look),
            Route("GET", "sounds/wave", self.wave),
            Route("POST", "sounds/measure", self.measure),
            Route("POST", "sounds/check", self.check, max_body=MAX_SOUND_BODY),
            Route("POST", "sounds/start", self.start, max_body=MAX_SOUND_BODY),
            Route("POST", "sounds/try", self.try_out, max_body=MAX_SOUND_BODY),
            Route("GET", "sounds/heard", self.heard),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "sound": JobHandler(run=self.run, timeout=TIMEOUT, max_bytes=MAX_BYTES),
            "wave": JobHandler(run=self.run_wave, timeout=1800.0, keep=60.0),
            "try": JobHandler(run=self.run_try, timeout=300.0, keep=300.0),
        }

    def _file(self, call: Call) -> InputFile:
        return self.context.inputs.open_all([call.text("file", 200)], KINDS)[0]

    def _look(self, file: InputFile, job: Job | None = None) -> Info:
        info = self.ffmpeg.look_at(file.path, job)
        if not info.sound:
            raise Problem(f"There is no sound in “{file.name}”.")
        if not info.duration:
            raise Problem(f"The length of “{file.name}” is unknown, so it cannot be cut.")
        if info.duration > LONGEST:
            raise Problem(f"“{file.name}” is longer than a day. Veil cannot edit it.")
        return info

    # --- For the page ---

    def options(self, call: Call) -> Reply:
        formats = [{"id": key, "name": name, "help": _HELP[key]} for key, name in FORMATS.items()]
        return {"ready": self.ffmpeg.ready, "formats": formats}

    def media(self, call: Call) -> Reply:
        """The sound itself, for the player of the browser."""
        file = self._file(call)
        return FileReply(file.path, local_type(file.name) or "application/octet-stream")

    def look(self, call: Call) -> Reply:
        info = self._look(self._file(call))
        return {
            "seconds": round(info.duration, 3), "step": step_of(info.duration), "rate": info.sound_rate,
            "channels": info.channels, "codec": info.sound, "tags": dict(info.tags),
        }  # fmt: skip

    @staticmethod
    def _key(file: InputFile) -> tuple[str, int, int]:
        stat = file.path.stat()
        return str(file.path), stat.st_mtime_ns, stat.st_size

    def wave(self, call: Call) -> Reply:
        """The picture of a sound, one byte for each step. It has to be measured before."""
        points = self._waves.get(self._key(self._file(call)))
        if points is None:
            raise Problem("This sound was not measured yet.", status=404)
        return StreamReply(
            200,
            "application/octet-stream",
            io.BytesIO(points).read,
            lambda: None,
            lambda: None,
            length=len(points),
        )

    def measure(self, call: Call) -> Reply:
        file = self._file(call)
        self._look(file)
        if self._key(file) in self._waves:
            return {"job": None}
        title = f"Reading “{file.name}”"
        return {"job": self.context.submit("wave", {"file": file.ref}, title=title, total=100).snapshot()}

    def run_wave(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        (file,) = self.context.inputs.open_all([params["file"]], KINDS)
        points = _Points(job, self._look(file, job).duration)
        self.ffmpeg.samples(job, file.path, WAVE_RATE, LONGEST, points.take)
        if not points.points:
            raise Problem(f"There is no sound in “{file.name}”.")
        self._waves[self._key(file)] = bytes(points.points)
        while len(self._waves) > KEPT_WAVES:
            self._waves.popitem(last=False)
        return {"points": len(points.points)}

    # --- Making sounds ---

    def _plans(self, song: Song, job: Job | None = None) -> list[tuple[Song, Plan]]:
        """Work out what to do: one plan for each file that is made."""
        refs = list(dict.fromkeys(piece.ref for piece in song.pieces))
        if len(refs) > MAX_FILES:
            raise Problem(f"Choose up to {MAX_FILES} files at once.")
        files = {
            file.ref: (file, self._look(file, job)) for file in self.context.inputs.open_all(refs, KINDS)
        }
        songs = [song] if song.together else [replace(song, pieces=(piece,)) for piece in song.pieces]
        return [(one, make_plan(one, sources_of(one, files))) for one in songs]

    def check(self, call: Call) -> Reply:
        """Tell what would happen, before anything is made."""
        plans = [plan for _song, plan in self._plans(clean_song(call.data))]
        return {
            "seconds": round(sum(plan.length for plan in plans), 2), "bytes": sum(guess(plan)[0] for plan in plans),
            "copied": all(plan.copied for plan in plans), "files": len(plans),
        }  # fmt: skip

    def start(self, call: Call) -> Reply:
        song = clean_song(call.data)
        plans = [plan for _song, plan in self._plans(song)]
        folder = call.text("folder", 64)
        # What one file needs on the way is free again before the next one.
        check_folder(
            self.context,
            folder,
            sum(guess(plan)[0] for plan in plans) + max(guess(plan)[1] for plan in plans),
        )
        params = {"song": {key: call.data[key] for key in _WANTED if key in call.data}, "folder": folder}
        name = plans[0].sources[0].file.name
        files = len({piece.ref for piece in song.pieces})
        title = f"Editing “{name}”" if files == 1 else f"Editing {files} sounds"
        return {"job": self.context.submit("sound", params, title=title, total=len(plans)).snapshot()}

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        song = clean_song(params["song"])
        delivery = Delivery.open(self.context, job, params["folder"], INSIDE)
        songs = [song] if song.together else [replace(song, pieces=(piece,)) for piece in song.pieces]
        often = Counter(piece.ref for piece in song.pieces)
        rows = []
        for number, one in enumerate(songs):
            job.check()
            row = new_row()
            with attempt(job, row) as work:
                ((_, plan),) = self._plans(replace(one, together=True), job)
                name = Path(plan.sources[0].file.name).stem
                if not song.together and often[one.pieces[0].ref] > 1:
                    name += f", part {number + 1}"
                row["name"] = name
                job.progress(done=number, current=name)
                delivery.check_room(guess(plan)[1])
                made = make_song(self.ffmpeg, job, one, plan, work,
                                 lambda part, number=number: job.progress(done=number, part=part))  # type: ignore[misc]  # fmt: skip
                job.check()
                size = made.stat().st_size
                name = delivery.add(made, f"{name}{made.suffix}")
                row |= {"name": name, "state": "done", "after": size, "note": COPIED if plan.copied else ""}
            rows.append(row)
        return conclude(delivery, rows, INSIDE)

    # --- Hearing the changes before ---

    def try_out(self, call: Call) -> Reply:
        """Make a few seconds with all changes. ``at`` is a time of the edited sound, before its speed changes."""
        song = clean_song({**{key: call.data[key] for key in _WANTED if key in call.data}, "format": "wav"})
        at = call.data.get("at", 0)
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= LONGEST:
            raise Problem("Choose a place in the sound first.")
        short = replace(song, pieces=_window(song.pieces, float(at), HEARD), together=True)
        ((_, plan),) = self._plans(short)
        check_folder(self.context, "", guess(plan)[1])
        parts = [{"ref": piece.ref, "from": piece.start, "to": piece.end} for piece in short.pieces]
        params = {"song": {"look": call.data.get("look", {}), "format": "wav", "parts": parts}}
        return {
            "job": self.context.submit("try", params, title="Preparing a few seconds", total=1).snapshot()
        }

    def run_try(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        song = clean_song(params["song"])
        # A few seconds in the middle neither begin nor end the sound.
        song = replace(song, look=replace(song.look, fade_in=0.0, fade_out=0.0))
        delivery = Delivery.open(self.context, job, "", INSIDE)
        row = new_row()
        with attempt(job, row) as work:
            ((_, plan),) = self._plans(song, job)
            made = make_song(self.ffmpeg, job, song, plan, work, lambda part: job.progress(done=0, part=part))
            delivery.add(made, "heard.wav")
            row["state"] = "done"
        return conclude(delivery, [row], INSIDE)

    def heard(self, call: Call) -> Reply:
        job = self.context.job(call.text("job", 64))
        if job is None or job.kind != "try" or job.state != SUCCEEDED or not job.file:
            raise Problem("This is not there any more. Try it again.", status=404)
        return FileReply(job.folder / job.file, "audio/wav")


def _window(pieces: Sequence[Piece], at: float, length: float) -> tuple[Piece, ...]:
    """The pieces of the next seconds."""
    total = sum(piece.length for piece in pieces)
    at = max(0.0, min(at, total - 1.0))
    found, before = [], 0.0
    for piece in pieces:
        start, end = max(0.0, at - before), min(piece.length, at + length - before)
        if end - start >= 0.05:
            found.append(Piece(piece.ref, piece.start + start, piece.start + end))
        before += piece.length
    return tuple(found)
