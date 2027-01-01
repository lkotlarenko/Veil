# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads texts aloud: with a voice on this computer, or with a service that the owner connected.

A page asks for one sentence after the other, so that the first one is heard while the others are still made. Texts and sounds are only in
the memory, in no file, no database and no list of tasks, and each sound is given out once. Voices of the browser are not known here:
pages use them alone, see ``kit/voices.js``.

``Mouth`` is there once for the whole Veil. Its helper, ``core/media/voice_worker.py``, keeps the last voice for a moment, and ends by
itself when nobody has said anything for a while.
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.binaries import Binaries
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.memory import free_memory
from veil.core.packaged import part_command, part_folder
from veil.core.process import RunningProcess, passed_environment
from veil.core.turns import Turns
from veil.core.voice_catalog import KOKORO, LEXICONS, LIBRARY, RULES, SAID_AS, VOICES, Voice

if TYPE_CHECKING:
    from veil.core.services.registry import Services

OWNER = "speech"
KIND = "say"
SCRIPT = Path(__file__).resolve().parent / "media" / "voice_worker.py"
SERVICE = "service:"
MAX_TEXT = 600  # Characters that are said at once. Pages send sentences.
SLOWEST, FASTEST = 70, 160  # Percent of the usual speed.
MEMORY = 3 * 1024**3  # The most that the helper can ever get.
MAX_ANSWER = 120 * 48_000 * 2  # Two minutes of sound.
MAX_THREADS = 6
OPEN_TIMEOUT, SAY_TIMEOUT = 90.0, 90.0
IDLE = 45.0  # Somebody who talks with Veil usually needs the voice again within this time.
MOST_WAITING = 8  # Sentences of one person that wait for their turn.
MOST_SOUNDS = 8
KEEP = 60.0
SAMPLE_TEXTS = {
    "en": "Hello! This is how I sound when I read something to you.",
    "es": "¡Hola! Así sueno cuando te leo algo.",
    "pt": "Olá! É assim que eu soo quando leio algo para você.",
    "fr": "Bonjour ! Voilà ma voix quand je vous lis quelque chose.",
    "it": "Ciao! Questa è la mia voce quando ti leggo qualcosa.",
    "hi": "नमस्ते! जब मैं आपको कुछ पढ़कर सुनाता हूँ, तो मेरी आवाज़ ऐसी होती है।",
}
_BROKEN = N("This could not be read aloud. Try again, or choose another voice.")
_KNOWN = {voice.id: voice for voice in VOICES}


def wave(samples: bytes, rate: int) -> bytes:
    """Put a head in front of plain samples of 16 bits, so that every browser can play them."""
    head = b"".join((
        b"RIFF", (36 + len(samples)).to_bytes(4, "little"), b"WAVEfmt ", (16).to_bytes(4, "little"), (1).to_bytes(2, "little"),
        (1).to_bytes(2, "little"), rate.to_bytes(4, "little"), (2 * rate).to_bytes(4, "little"), (2).to_bytes(2, "little"),
        (16).to_bytes(2, "little"), b"data", len(samples).to_bytes(4, "little"),
    ))  # fmt: skip
    return head + samples


class Mouth:
    """The voices of this computer. Only one sentence is made at a time, for all people together."""

    def __init__(self, binaries: Binaries, free: Callable[[], int | None] = free_memory) -> None:
        self._binaries = binaries
        self._free = free
        self._turns = Turns()
        self._lock = threading.Lock()
        self._helper: _Helper | None = None
        self._timer: threading.Timer | None = None
        self._closed = False

    def voices(self) -> list[Voice]:
        """The voices that are set up."""
        if self._binaries.find(LIBRARY) is None:
            return []
        packs = {part.id for part in self._binaries.parts(LIBRARY)}
        return [voice for voice in VOICES if voice.pack in packs]

    def say(self, job: Job, voice_id: str, text: str, speed: float) -> bytes:
        """Return a sound file. The voice has to be set up."""
        voice = next((voice for voice in self.voices() if voice.id == voice_id), None)
        if voice is None:
            raise Problem("This voice is not set up on this computer.", code="no_voice")
        with self._turns.take(job, "Waiting for another voice"):
            helper = self._helper_for(job, voice)
            withdraw = job.on_stop(helper.stop)
            answer = b""
            try:
                answer = helper.say(text, voice.number, speed)
            finally:
                withdraw()
                self._rest(helper, good=bool(answer))
            job.check()
            if not answer:
                raise Problem(_BROKEN)
            return wave(answer, helper.rate)

    def _helper_for(self, job: Job, voice: Voice) -> _Helper:
        with self._lock:
            if self._closed:
                raise Problem("Veil is closing.", status=503)
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            helper, self._helper = self._helper, None
        key = (voice.pack, voice.language)
        if helper is not None and helper.key == key:
            return helper
        if helper is not None:
            helper.stop()
        memory = next((part.memory for part in self._binaries.parts(LIBRARY) if part.id == voice.pack), 0)
        free = self._free()
        if free is not None and free < memory:
            raise Problem("This computer has too little free memory for this voice. Close other programs or choose a fast voice.")  # fmt: skip
        return _Helper(key, self._task(voice, job))

    def _task(self, voice: Voice, job: Job) -> dict[str, Any]:
        library = self._binaries.find(LIBRARY)
        if library is None:
            raise Problem("This voice is not set up on this computer.", code="no_voice")
        if voice.pack == KOKORO:
            folder = self._binaries.folder_of(KOKORO)
            if folder is None:
                raise Problem("This voice is incomplete. Set it up again in the settings.", code="no_voice")
            files = {name: str(folder / file) for name, file in (("model", "model.onnx"), ("voices", "voices.bin"), ("tokens", "tokens.txt"))}  # fmt: skip
            if voice.language in LEXICONS:
                files["lexicon"] = str(folder / LEXICONS[voice.language])
        else:
            model, about = self._binaries.files(voice.pack, again=False)
            files = {"model": str(model), "about": str(about)}
        return {
            "library": str(library), "rules": str(library.parent / RULES), "kind": "kokoro" if voice.pack == KOKORO else "piper",
            "files": files, "language": SAID_AS.get(voice.language, ""),
            "threads": max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads()))),
        }  # fmt: skip

    def _rest(self, helper: _Helper, *, good: bool) -> None:
        """Keep a helper for the next sentence, but not for long."""
        with self._lock:
            keep = good and not self._closed
            if keep:
                self._helper = helper
                self._timer = threading.Timer(IDLE, self.forget)
                self._timer.daemon = True
                self._timer.start()
        if not keep:
            helper.stop()

    def forget(self) -> None:
        """End the helper now, if nobody uses it."""
        with self._lock:
            helper, self._helper = self._helper, None
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        if helper is not None:
            helper.stop()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self.forget()


class _Helper:
    """One helper process with its voices."""

    def __init__(self, key: tuple[str, str], task: dict[str, Any]) -> None:
        self.key = key
        self.rate = 0
        command = [*part_command(SCRIPT, ["-I", "-S"]), str(MEMORY)]
        self._process = RunningProcess(command, part_folder(SCRIPT), passed_environment({}), talk=True, memory=MEMORY)  # fmt: skip
        try:
            # Some models have to be written anew before they can be loaded. The folder is gone right after that.
            with tempfile.TemporaryDirectory(prefix="veil-voice-", ignore_cleanup_errors=True) as folder:
                said = json.loads(self._process.ask(json.dumps({**task, "folder": folder}).encode() + b"\n", 1000, OPEN_TIMEOUT))  # fmt: skip
            self.rate = int(said["rate"])
            if not 8000 <= self.rate <= 48_000:
                raise ValueError
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.stop()
            raise Problem("The voice could not be started. Set it up again in the settings, or choose another one.") from exc  # fmt: skip
        except BaseException:
            self.stop()
            raise

    def say(self, text: str, number: int, speed: float) -> bytes:
        question = json.dumps({"text": text, "voice": number, "speed": speed}).encode() + b"\n"
        try:
            answer = self._process.ask(question, MAX_ANSWER, SAY_TIMEOUT)
        except (OSError, ValueError):
            return b""
        return answer if len(answer) % 2 == 0 else b""

    def stop(self) -> None:
        self._process.close()


class Speech:
    """What one person can have read aloud."""

    def __init__(self, jobs: JobEngine, mouth: Mouth, services: Services) -> None:
        self._jobs, self._mouth, self._services = jobs, mouth, services
        self._lock = threading.Lock()
        self._wanted: OrderedDict[str, tuple[str, str, float]] = OrderedDict()
        self._tasks: dict[str, str] = {}  # Which task belongs to a text.
        self._sounds: OrderedDict[str, bytes] = OrderedDict()
        jobs.register(OWNER, {KIND: JobHandler(run=self._run, timeout=OPEN_TIMEOUT + SAY_TIMEOUT, keep=KEEP, aside=True)})  # fmt: skip

    def options(self) -> dict[str, Any]:
        """All voices that Veil knows, and which of them can be used now."""
        ready = {voice.id for voice in self._mouth.voices()}
        here = [
            {"id": voice.id, "name": voice.name, "language": voice.language, "gender": voice.gender, "pack": voice.pack,
             "engine": "kokoro" if voice.pack == KOKORO else "piper", "ready": voice.id in ready}
            for voice in VOICES
        ]  # fmt: skip
        return {
            "voices": here,
            "services": self._services.readers(),
            "slowest": SLOWEST,
            "fastest": FASTEST,
            "samples": SAMPLE_TEXTS,
        }

    def begin(self, voice: str, text: str, speed: int = 100) -> Job:
        """Make the sound of one sentence. An empty text means a few words to try the voice."""
        if not SLOWEST <= speed <= FASTEST:
            raise Problem("Choose a speed from the list.")
        text = " ".join(text.split())
        if not text:
            language = _KNOWN[voice].language[:2] if voice in _KNOWN else "en"
            text = SAMPLE_TEXTS.get(language, SAMPLE_TEXTS["en"])
        if len(text) > MAX_TEXT:
            raise Problem(t("Veil reads up to {most} characters at once.", most=MAX_TEXT))
        if not voice.startswith(SERVICE) and voice not in _KNOWN:
            raise Problem("Choose a voice from the list.")
        known = secrets.token_hex(8)
        self._forget_stopped()
        with self._lock:
            if len(self._wanted) >= MOST_WAITING:
                raise Problem("Veil still reads something else. Wait a moment.", status=429)
            self._wanted[known] = voice, text, speed / 100
        try:
            job = self._jobs.submit(OWNER, KIND, {"text": known}, title="Reading aloud")
        except BaseException:
            self._take(known)
            raise
        with self._lock:
            self._tasks[known] = job.id
        return job

    def _forget_stopped(self) -> None:
        """Somebody may stop a task before it has begun."""
        with self._lock:
            tasks = dict(self._tasks)
        for known, number in tasks.items():
            if known not in self._wanted or (job := self._jobs.get(number)) is None or job.finished:
                with self._lock:
                    self._tasks.pop(known, None)
                    self._wanted.pop(known, None)

    def _take(self, known: str) -> tuple[str, str, float] | None:
        with self._lock:
            return self._wanted.pop(known, None)

    def _run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        wanted = self._take(str(params["text"]))
        if wanted is None:
            raise Problem("This text is gone, because Veil was restarted. Please try again.")
        voice, text, speed = wanted
        if voice.startswith(SERVICE):
            service, _, name = voice[len(SERVICE) :].partition(":")
            sound = self._services.reader(service).read(text, name, speed, job)
        else:
            sound = self._mouth.say(job, voice, text, speed)
        with self._lock:
            self._sounds[job.id] = sound
            while len(self._sounds) > MOST_SOUNDS:
                self._sounds.popitem(last=False)
        return {}

    def sound(self, job: str) -> bytes:
        """Give out a finished sound, once."""
        with self._lock:
            found = self._sounds.pop(job, None)
        if found is None:
            raise Problem("This sound is gone. Please try again.", status=404)
        return found
