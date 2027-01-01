# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real FFmpeg, yt-dlp, Deno, Tesseract, whisper.cpp and llama.cpp for tests, see fetch_tools.py."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from veil.app import Application
from veil.core.binaries import Binaries
from veil.core.errors import Problem
from veil.core.job import Job
from veil.core.subtitles import Cue
from veil.core.transcription import Transcriber, Transcript
from veil.core.tts import wave
from veil.core.voice_catalog import VOICES
from veil.security.trusted_keys import TrustedKey

FOLDER = os.environ.get("VEIL_TEST_TOOLS", "")
needs_tools = pytest.mark.skipif(not FOLDER, reason="VEIL_TEST_TOOLS does not name a folder with FFmpeg")
# There is none for every kind of computer.
needs_tesseract = pytest.mark.skipif(
    not (Path(FOLDER) / "tesseract" / "veil.json").is_file(), reason="VEIL_TEST_TOOLS has no Tesseract"
)

needs_whisper = pytest.mark.skipif(
    not (Path(FOLDER) / "whisper-tiny" / "veil.json").is_file(), reason="VEIL_TEST_TOOLS has no whisper.cpp"
)
SPOKEN = Path(
    "/usr/share/sounds/alsa"
)  # A voice that says where a loudspeaker stands. Part of many Linux systems.


def _need_folder() -> None:
    """A test that forgets its mark is left out, too. Once, such a test stopped a finished release."""
    if not FOLDER:
        pytest.skip("VEIL_TEST_TOOLS does not name a folder with FFmpeg")


def use_tools(app: Application) -> None:
    """Let this Veil use the fetched programs, as if its owner had set them up."""
    _need_folder()
    folder = Path(FOLDER).resolve()
    app.binaries._folder = folder
    if (folder / "candidate.json").is_file():  # See candidate.py.
        key = json.loads((folder / "candidate.json").read_bytes())
        app.binaries._signed["yt-dlp"]._keys = {key["id"]: TrustedKey(key["public"])}


def program(name: str) -> str:
    """The path of one of the fetched programs."""
    _need_folder()
    return str(Path(FOLDER).resolve() / "ffmpeg" / f"{name}{'.exe' if os.name == 'nt' else ''}")


def film(path: Path, *options: str, seconds: float = 2, size: str = "320x240", sound: bool = True) -> Path:
    """Make a short test film with FFmpeg. ``options`` choose the formats."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [program("ffmpeg"), "-v", "error", "-y"]
    command += ["-f", "lavfi", "-i", f"testsrc2=duration={seconds}:size={size}:rate=25"]
    if sound:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    subprocess.run([*command, *options, str(path)], check=True, timeout=60)
    return path


def spoken(path: Path, *names: str, pause: float = 0.5) -> Path:
    """Make a recording in which somebody says such as “front left”, or skip the test without that voice."""
    files = [SPOKEN / f"{name}.wav" for name in names]
    if not all(file.is_file() for file in files):
        pytest.skip("This computer has no recording of a voice.")
    command = [program("ffmpeg"), "-v", "error", "-y"]
    for file in files:
        command += ["-i", str(file)]
    # The silence between them is not complete, as with every microphone.
    steps = [f"[{at}:a]aresample=16000,apad=pad_dur={pause}[p{at}]" for at in range(len(files))]
    steps.append("".join(f"[p{at}]" for at in range(len(files))) + f"concat=n={len(files)}:v=0:a=1[all]")
    subprocess.run(
        [*command, "-filter_complex", ";".join(steps), "-map", "[all]", str(path)], check=True, timeout=60
    )
    return path


class Listener:
    """A private server on this computer that nobody may reach."""

    def __init__(self, seen: list[str]) -> None:
        self._seen = seen
        self._socket = socket.create_server(("127.0.0.1", 0))
        self._thread = threading.Thread(target=self._accept, daemon=True)

    def _accept(self) -> None:
        try:
            while True:
                connection, address = self._socket.accept()
                connection.close()
                self._seen.append(str(address))
        except OSError:
            pass

    def __enter__(self) -> int:
        self._thread.start()
        return int(self._socket.getsockname()[1])

    def __exit__(self, *_: object) -> None:
        self._socket.close()


SAID = (Cue(0, 900, "Buy bread and milk."), Cue(3500, 4000, "Call Ana tomorrow."))


def pretend_speech(patch: pytest.MonkeyPatch, segments: tuple[Cue, ...] = SAID) -> None:
    """Let every sound say the same, as if a model was set up."""

    def write_down(
        self: Transcriber,
        job: Job,
        sound: Path,
        model: str,
        language: str,
        tell: Any,
        *,
        english: bool = False,
    ) -> Transcript:
        for _ in range(4):  # Pages hear of it a few times each second at most.
            tell(0.37)
            job.pause(0.3)
        return Transcript(segments, "en")

    options = {
        "models": [{"id": "whisper-tiny", "name": "Fast", "help": "Quick, with more mistakes."}, {"id": "whisper-base", "name": "Balanced", "help": "A good middle."}],
        "languages": [{"id": key, "name": name, "usual": key in {"en", "ja", "pt"}} for key, name in (("en", "English"), ("ja", "Japanese"), ("pt", "Portuguese"), ("de", "German"), ("fr", "French"))],
    }  # fmt: skip
    patch.setattr(Transcriber, "options", lambda self: options)
    patch.setattr(Transcriber, "check", lambda self, model, language: (str(model), str(language)))
    patch.setattr(Transcriber, "write_down", write_down)
    public = Binaries.public

    def ready(self: Binaries, needed_by: dict[str, list[str]]) -> list[dict[str, Any]]:
        return [{**package, "state": "own"} if str(package["id"]).startswith("whisper") else package for package in public(self, needed_by)]  # fmt: skip

    patch.setattr(Binaries, "public", ready)


def pretend_ears(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A computer that is set up, without the program itself."""
    told = SimpleNamespace(text="Hello  there.", go=threading.Event(), heard=[], short_of=set())
    told.go.set()
    there = veil.addons.transcriber

    def check(model: str, language: str) -> tuple[str, str]:
        if model in told.short_of:
            raise Problem("Too little memory.")
        return model, language

    def write_down(job: Job, sound: Path, model: str, language: str, tell: Any) -> Transcript:
        told.heard.append((sound.read_bytes(), model, language))
        while not told.go.wait(0.01):
            job.check()
        return Transcript((Cue(0, 900, told.text),) if told.text else (), "en")

    names = ("tiny", "base", "small")
    monkeypatch.setattr(there, "options", lambda: {"models": [{"id": f"whisper-{name}"} for name in names], "languages": [{"id": "en"}]})  # fmt: skip
    monkeypatch.setattr(there, "check", check)
    monkeypatch.setattr(there, "write_down", write_down)
    return told


def pretend_voices(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A computer whose voices are all set up, without the program itself. Each sentence is a short tone."""
    told = SimpleNamespace(go=threading.Event(), said=[], voices=list(VOICES), seconds=0.2)
    told.go.set()

    def say(job: Job, voice: str, text: str, speed: float) -> bytes:
        told.said.append((voice, text, speed))
        while not told.go.wait(0.01):
            job.check()
        tone = b"".join(
            (8000 if at % 50 < 25 else -8000).to_bytes(2, "little", signed=True)
            for at in range(int(24_000 * told.seconds))
        )
        return wave(tone, 24_000)

    mouth = veil.mouth()
    monkeypatch.setattr(mouth, "voices", lambda: told.voices)
    monkeypatch.setattr(mouth, "say", say)
    return told
