# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Somebody speaks instead of typing, and this computer writes it down.

The page records, makes plain samples of it and sends them, so nothing else has to read the recording. Sound and words are only in the
memory: they are in no file, no database and no list of tasks, apart from the samples that the helper reads, which are in the folder of the
task until it has read them. The words are given out once.
"""

from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.job import Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.transcription import AUTOMATIC, NAMES, RATE, SAMPLE, Transcriber

OWNER = "dictation"
KIND = "listen"
LONGEST = 60  # Seconds.
MOST_BYTES = (LONGEST + 1) * RATE * SAMPLE
LEAST_BYTES = RATE * SAMPLE // 5  # Nobody says a word in less.
MOST_WAITING = 2  # Recordings of one person that wait for their turn.
MOST_TEXTS = 4
KEEP = 60.0
TIMEOUT = 300.0
ORDER = (
    "whisper-base",
    "whisper-small",
    "whisper-tiny",
)  # Somebody waits, so the best one comes after the one in the middle.
NOTHING = N("Veil heard no words. Speak a little louder or closer to the microphone.")

BROKEN = N("The recording did not arrive completely. Please say it again.")


class Dictation:
    def __init__(self, jobs: JobEngine, transcriber: Transcriber) -> None:
        self._jobs = jobs
        self._transcriber = transcriber
        self._lock = threading.Lock()
        self._sounds: dict[str, bytes] = {}
        self._waiting: dict[str, str] = {}  # Which task belongs to a sound.
        self._texts: OrderedDict[str, str] = OrderedDict()
        jobs.register(OWNER, {KIND: JobHandler(run=self._run, timeout=TIMEOUT, keep=KEEP, needs_space=MOST_BYTES, aside=True)})  # fmt: skip

    def options(self) -> dict[str, Any]:
        """Whether this computer can listen, and the languages."""
        known = self._transcriber.options()
        return {"ready": bool(known["models"]), "languages": known["languages"], "seconds": LONGEST}

    def receive(self, length: int, language: str) -> Recording:
        """Take a recording while it arrives. ``language`` is the code of a language, or empty."""
        if length < LEAST_BYTES:
            raise Problem(NOTHING)
        if length > MOST_BYTES:
            raise Problem("This recording is too long.", status=413)
        if length % SAMPLE:
            raise Problem(BROKEN)
        if language and language not in NAMES:
            raise Problem("Choose a language from the list.")
        models = self._transcriber.options()["models"]
        if not models:
            raise Problem("Writing down speech is not set up yet.", code="not_set_up")
        self._forget_stopped()
        with self._lock:
            if len(self._sounds) >= MOST_WAITING:
                raise Problem("Veil still listens to your last recording. Wait a moment.", status=429)
        return Recording(self, length, language)

    def begin(self, sound: bytes, language: str) -> Job:
        """Write down what is said. The page asks for the words when the task is done."""
        known = secrets.token_hex(8)
        with self._lock:
            self._sounds[known] = sound
        try:
            job = self._jobs.submit(OWNER, KIND, {"sound": known, "language": language or AUTOMATIC}, title="Listening")  # fmt: skip
        except BaseException:
            self._take(known)
            raise
        with self._lock:
            self._waiting[known] = job.id
        return job

    def _forget_stopped(self) -> None:
        """Somebody may stop a task before it has begun to listen."""
        with self._lock:
            waiting = dict(self._waiting)
        for known, number in waiting.items():
            if known not in self._sounds or (job := self._jobs.get(number)) is None or job.finished:
                with self._lock:
                    self._waiting.pop(known, None)
                    self._sounds.pop(known, None)

    def _take(self, known: str) -> bytes:
        with self._lock:
            return self._sounds.pop(known, b"")

    def _model(self) -> str:
        """The first one that is set up and for which there is room now."""
        there = {model["id"] for model in self._transcriber.options()["models"]}
        problem: Problem | None = None
        for model in (*(name for name in ORDER if name in there), *sorted(there.difference(ORDER))):
            try:
                return self._transcriber.check(model, AUTOMATIC)[0]
            except Problem as exc:
                problem = exc
        raise problem or Problem("Writing down speech is not set up yet.", code="not_set_up")

    def _run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        sound = self._take(str(params["sound"]))
        if not sound:
            raise Problem("The recording is gone, because Veil was restarted. Please say it again.")
        with self._transcriber.turn(job):
            path = job.folder / "speech.pcm"
            path.write_bytes(sound)
            try:
                found = self._transcriber.write_down(job, path, self._model(), str(params["language"]), lambda part: job.progress(part=part))  # fmt: skip
            finally:
                path.unlink(missing_ok=True)
        if not (text := " ".join(found.text.split())):
            raise Problem(NOTHING)
        with self._lock:
            self._texts[job.id] = text
            while len(self._texts) > MOST_TEXTS:
                self._texts.popitem(last=False)
        return {}

    def text(self, job: str) -> str:
        """Give out the words of a finished recording, once."""
        with self._lock:
            found = self._texts.pop(job, None)
        if found is None:
            raise Problem("These words are gone. Please say it again.", status=404)
        return found


class Recording:
    """A ``Receiver`` for the samples of one recording."""

    def __init__(self, dictation: Dictation, length: int, language: str) -> None:
        self._dictation = dictation
        self._length = length
        self._language = language
        self._data = bytearray()

    def write(self, data: bytes) -> None:
        if len(self._data) + len(data) > self._length:
            raise Problem("This recording is too long.", status=413)
        self._data += data

    def finish(self) -> dict[str, Any]:
        if len(self._data) != self._length:
            raise Problem(BROKEN)
        return {"job": self._dictation.begin(bytes(self._data), self._language).snapshot()}

    def close(self) -> None:
        self._data = bytearray()
