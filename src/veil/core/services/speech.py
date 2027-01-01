# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A service that reads texts aloud: a cloud, or a program at home or next to Veil that speaks the language of OpenAI."""

from __future__ import annotations

import json
import threading
from urllib.parse import urlsplit

from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.services.base import (
    BUSY,
    HERE,
    HOME,
    PLAIN,
    SHORT,
    SPEECH,
    Field,
    Preset,
    Service,
    ServiceProblem,
)
from veil.security.outbound import OutboundError

PATIENCE = 90.0
MAX_SOUND = 12 * 1024**2  # Bytes of one sentence.
MAX_VOICES = 60
# How the files begin that browsers can play. Whatever a service sends, nothing else goes to a page.
_KINDS = ((b"RIFF", "audio/wav"), (b"ID3", "audio/mpeg"), (b"OggS", "audio/ogg"), (b"fLaC", "audio/flac"))
_NO_SOUND = N("The service did not send a sound. Check the address, the model and the voice.")


def kind_of(sound: bytes) -> str:
    """Return the type of a sound file, or an empty text if it is none."""
    if len(sound) > 2 and sound[0] == 0xFF and sound[1] & 0xE0 == 0xE0:
        return "audio/mpeg"
    return next((kind for start, kind in _KINDS if sound.startswith(start)), "")


class SpeechService(Service):
    type = "speech"
    purpose = SPEECH
    name = N("Reading aloud")
    note = N("A program or a cloud with voices that reads texts aloud.")
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://api.example.com/v1"), help=N("It usually ends with /v1.")),
        Field("key", "secret", N("API key"), required=False, help=N("Leave it empty if the service needs none.")),
        Field("model", "text", N("Model"), help=N("The name of a model that can speak, exactly as the service writes it.")),
        Field("voices", "text", N("Voices"), help=N("The names of the voices, exactly as the service writes them, with commas in between.")),
        HERE, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "speech-here", N("Program on this computer"), N("For a program with voices that runs next to Veil."),
            {"here": True, "url": "http://localhost:8880/v1", "model": "kokoro"},
            helps={"url": N("The number is that of the program. You find it in its window or in its settings.")},
        ),
        Preset(
            "speech-home", N("Program on another computer at home"),
            N("For a program with voices. Allow access from the network in that program first."), {"home": True, "plain": True},
            helps={"url": N("Use the address of that computer in your network, for example http://192.168.1.20:8880/v1.")},
        ),
        Preset("speech-cloud", N("Cloud that reads aloud"), N("Every text that you have read aloud with it is sent there.")),
    )  # fmt: skip

    def voices(self) -> list[str]:
        return voices_in(str(self.values.get("voices") or ""))

    def test_connection(self) -> None:
        """Let it say one short word. That shows whether everything is right, and not every service has a list of its voices."""
        names = self.voices()
        if not names:
            raise ServiceProblem("Enter the name of at least one voice.")
        self._say("Hi.", names[0], 1.0, SHORT)

    def read(self, text: str, voice: str, speed: float, job: Job) -> bytes:
        """Return a sound file. Whoever stops the job does not wait for the answer."""
        if voice not in self.voices():
            raise ServiceProblem("The service no longer has this voice. Choose another one.")
        found: list[bytes | Exception] = []
        ready = threading.Event()

        def ask() -> None:
            try:
                found.append(self._say(text, voice, speed, PATIENCE))
            except Exception as exc:  # Whoever waits gets it.
                found.append(exc)
            ready.set()

        withdraw = job.on_stop(ready.set)
        try:
            threading.Thread(target=ask, name="speech", daemon=True).start()
            ready.wait()
        finally:
            withdraw()
        job.check()
        if isinstance(found[0], Exception):
            raise found[0]
        return found[0]

    def _say(self, text: str, voice: str, speed: float, timeout: float) -> bytes:
        question = {"model": self.values["model"], "input": text, "voice": voice, "response_format": "wav"}
        if speed != 1.0:  # Some services do not know the word.
            question["speed"] = round(speed, 2)
        body = json.dumps(question).encode()
        headers = {"Accept": "audio/*", "Content-Type": "application/json"}
        if key := str(self.values.get("key") or ""):
            headers["Authorization"] = f"Bearer {key}"
        target = f"{urlsplit(self.place.url).path}/audio/speech"
        try:
            with self._client.open(self.place, "POST", target, headers=headers, body=(body,), size=len(body),
                                   max_bytes=MAX_SOUND, total_timeout=timeout) as response:  # fmt: skip
                if response.status != 200:
                    raise _refused(response.status)
                sound = response.read_decoded(MAX_SOUND)
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None
        if not kind_of(sound):
            raise ServiceProblem(_NO_SOUND)
        return sound


def voices_in(text: str) -> list[str]:
    """The names in the form of a service, each once."""
    return list(dict.fromkeys(name.strip()[:80] for name in text.split(",") if name.strip()))[:MAX_VOICES]


def _refused(status: int) -> ServiceProblem:
    if status in {401, 403}:
        return ServiceProblem("The service refused the API key, or does not allow this.")
    if 300 <= status < 400:
        return ServiceProblem("The server sends Veil to another address. Enter the right address.")
    if status in BUSY:
        return ServiceProblem("The service is busy or out of order. Try again later.", later=True)
    if status in {400, 404, 405, 413, 415, 422}:
        return ServiceProblem(_NO_SOUND)
    return ServiceProblem(t("The service answered with an error ({status}).", status=status))
