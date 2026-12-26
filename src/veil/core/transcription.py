# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes down what is said in a sound, with whisper.cpp, on this computer.

FFmpeg turns the file of a person into plain samples first, see ``Listening.write_down`` in core/media/listening.py.
``core/media/speech_worker.py`` only gets those samples, and locks itself before the first one. What it answers is
checked here like anything else that comes from outside. In the whole Veil, only one sound is written down at a time.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from array import array
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.binaries import Binaries
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.letters import is_dense, visible
from veil.core.memory import free_memory
from veil.core.packaged import part_command, part_folder
from veil.core.process import RunningProcess, passed_environment

if TYPE_CHECKING:
    from veil.core.subtitles import Cue

LIBRARY = "whisper"
SCRIPT = Path(__file__).resolve().parent / "media" / "speech_worker.py"
RATE = 16_000
SAMPLE = 2  # Bytes.
LONGEST = 4 * 3600  # Seconds of one sound.
WINDOW = 600  # Seconds that the helper gets at once.
TIMEOUT = 12 * 3600.0  # For a whole sound, together with waiting for others.
OPEN_TIMEOUT = 120.0
STEP_TIMEOUT = 300.0  # For half a minute of sound.
MEMORY = 3 * 1024**3  # The most that the helper can ever get.
MAX_THREADS = 8
MAX_ANSWER = 8 * 1024**2
MAX_SEGMENTS = 20_000  # Of one sound.
MAX_SEGMENT = 1000  # Characters.
MAX_TEXT = 400_000  # Characters of one sound.
MAX_REPEATS = 4  # The model sometimes says one sentence again and again when there is only noise.
SILENCE = 64  # Of 32768. Nobody can say anything as quietly as this.
PARAGRAPH = 2000  # Thousandths of a second without speech.
AUTOMATIC = "auto"
USUAL = ("en", "ja", "pt")  # At the top of the list.
NAMES = {
    "af": N("Afrikaans"), "sq": N("Albanian"), "am": N("Amharic"), "ar": N("Arabic"), "hy": N("Armenian"), "as": N("Assamese"),
    "az": N("Azerbaijani"), "ba": N("Bashkir"), "eu": N("Basque"), "be": N("Belarusian"), "bn": N("Bengali"), "bs": N("Bosnian"),
    "br": N("Breton"), "bg": N("Bulgarian"), "ca": N("Catalan"), "zh": N("Chinese"), "hr": N("Croatian"), "cs": N("Czech"), "da": N("Danish"),
    "nl": N("Dutch"), "en": N("English"), "et": N("Estonian"), "fo": N("Faroese"), "fi": N("Finnish"), "fr": N("French"), "gl": N("Galician"),
    "ka": N("Georgian"), "de": N("German"), "el": N("Greek"), "gu": N("Gujarati"), "ht": N("Haitian Creole"), "ha": N("Hausa"),
    "haw": N("Hawaiian"), "he": N("Hebrew"), "hi": N("Hindi"), "hu": N("Hungarian"), "is": N("Icelandic"), "id": N("Indonesian"),
    "it": N("Italian"), "ja": N("Japanese"), "jw": N("Javanese"), "kn": N("Kannada"), "kk": N("Kazakh"), "km": N("Khmer"), "ko": N("Korean"),
    "lo": N("Lao"), "la": N("Latin"), "lv": N("Latvian"), "ln": N("Lingala"), "lt": N("Lithuanian"), "lb": N("Luxembourgish"),
    "mk": N("Macedonian"), "mg": N("Malagasy"), "ms": N("Malay"), "ml": N("Malayalam"), "mt": N("Maltese"), "mi": N("Maori"),
    "mr": N("Marathi"), "mn": N("Mongolian"), "my": N("Burmese"), "ne": N("Nepali"), "no": N("Norwegian"), "nn": N("Norwegian Nynorsk"),
    "oc": N("Occitan"), "ps": N("Pashto"), "fa": N("Persian"), "pl": N("Polish"), "pt": N("Portuguese"), "pa": N("Punjabi"),
    "ro": N("Romanian"), "ru": N("Russian"), "sa": N("Sanskrit"), "sr": N("Serbian"), "sn": N("Shona"), "sd": N("Sindhi"), "si": N("Sinhala"),
    "sk": N("Slovak"), "sl": N("Slovenian"), "so": N("Somali"), "es": N("Spanish"), "su": N("Sundanese"), "sw": N("Swahili"),
    "sv": N("Swedish"), "tl": N("Tagalog"), "tg": N("Tajik"), "ta": N("Tamil"), "tt": N("Tatar"), "te": N("Telugu"), "th": N("Thai"),
    "bo": N("Tibetan"), "tr": N("Turkish"), "tk": N("Turkmen"), "uk": N("Ukrainian"), "ur": N("Urdu"), "uz": N("Uzbek"),
    "vi": N("Vietnamese"), "cy": N("Welsh"), "yi": N("Yiddish"), "yo": N("Yoruba"),
}  # fmt: skip
_NOT_UNDERSTOOD = N("The speech could not be written down. Try again, or choose another model.")


@dataclass(frozen=True)
class Transcript:
    """What was said: ``segments`` with their times, and the code of the language."""

    segments: tuple[Cue, ...]
    language: str

    @property
    def text(self) -> str:
        """Plain text, with an empty line where nobody spoke for a while."""
        parts: list[str] = []
        for at, segment in enumerate(self.segments):
            if at:
                before = self.segments[at - 1]
                if segment.start - before.end >= PARAGRAPH:
                    parts.append("\n\n")
                elif not (is_dense(before.text[-1]) and is_dense(segment.text[0])):
                    parts.append(" ")
            parts.append(segment.text)
        return "".join(parts)

    @property
    def cues(self) -> list[Cue]:
        """The same as subtitles, each short enough to be read."""
        from veil.core.subtitles import split_text

        return [cue for segment in self.segments for cue in split_text(segment)]


class Transcriber:
    """What writes down speech, once for the whole Veil."""

    def __init__(self, binaries: Binaries, free: Callable[[], int | None] = free_memory) -> None:
        self._binaries = binaries
        self._free = free
        self._change = threading.Condition()
        self._busy = False

    def options(self) -> dict[str, Any]:
        """Return the models that can be used now, and all languages with the usual ones first."""
        ready = self._binaries.find(LIBRARY) is not None
        parts = self._binaries.parts(LIBRARY) if ready else []
        return {
            "models": [{"id": part.id, "name": part.name, "help": part.purpose} for part in parts],
            "languages": [{"id": key, "name": NAMES[key], "usual": True} for key in USUAL]
            + [
                {"id": key, "name": name, "usual": False}
                for key, name in sorted(NAMES.items(), key=lambda entry: entry[1])
                if key not in USUAL
            ],
        }

    def check(self, model: object, language: object) -> tuple[str, str]:
        """Return a choice that comes from a page, or explain what is wrong with it."""
        parts = {part.id: part for part in self._binaries.parts(LIBRARY)}
        if self._binaries.find(LIBRARY) is None or not parts:
            raise Problem("Writing down speech is not set up yet.")
        if not isinstance(model, str) or model not in parts:
            raise Problem("Choose a model that is set up.")
        if not isinstance(language, str) or (language != AUTOMATIC and language not in NAMES):
            raise Problem("Choose a language from the list.")
        free = self._free()
        if free is not None and free < parts[model].memory:
            raise Problem(
                t(
                    "This computer has too little free memory for the model “{name}”. Close other programs or choose a smaller model.",
                    name=parts[model].name,
                )
            )
        return model, language

    @contextmanager
    def turn(self, job: Job) -> Iterator[None]:
        """Wait until nobody else needs the processors for this. It costs nothing while it waits."""

        def wake() -> None:
            with self._change:
                self._change.notify_all()

        withdraw = job.on_stop(wake)
        try:
            with self._change:
                if self._busy:
                    job.progress(current="Waiting for another recording")
                self._change.wait_for(lambda: not self._busy or job.stopping)
                job.check()
                self._busy = True
        finally:
            withdraw()
        try:
            yield
        finally:
            with self._change:
                self._busy = False
                self._change.notify_all()

    def write_down(self, job: Job, sound: Path, model: str, language: str, tell: Callable[[float], None]) -> Transcript:  # fmt: skip
        """Return what is said in a file of plain samples. ``tell`` hears how much is done, from 0 to 1."""
        model, language = self.check(model, language)
        library = self._binaries.find(LIBRARY)
        (file,) = self._binaries.files(model)  # Compared with its checksum now.
        total = sound.stat().st_size // SAMPLE
        if total > (LONGEST + 1) * RATE:
            raise Problem(_too_long())
        job.check()
        threads = max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2, int(job.threads())))
        start = {"library": str(library), "model": str(file), "language": language, "threads": threads}
        with _Listening(job, start) as listening:
            return _Writing(listening, language).all(sound, total, tell)


def _too_long() -> str:
    return t("This is longer than {longest} hours. Cut it into parts first.", longest=LONGEST // 3600)


def check_length(seconds: float) -> None:
    if seconds > LONGEST:
        raise Problem(_too_long())


class _Listening:
    """One helper process with its model."""

    def __init__(self, job: Job, start: dict[str, Any]) -> None:
        self._job = job
        command = [*part_command(SCRIPT, ["-I", "-S"]), str(MEMORY)]
        # Without the variable, the library would start a debugger when it gives up.
        environment = passed_environment({"GGML_NO_BACKTRACE": "1"})
        self._process = RunningProcess(
            command, part_folder(SCRIPT), environment, talk=True, memory=MEMORY, polite=True
        )
        self._withdraw = job.on_stop(self._process.stop)
        try:
            if self._ask(json.dumps(start).encode() + b"\n", OPEN_TIMEOUT) != {}:
                raise Problem(
                    "The model could not be started. This computer may have too little memory for it. Choose a smaller"
                    " one, or set it up again in the settings."
                )
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> _Listening:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._withdraw()
        self._process.close()

    def _ask(self, question: bytes, timeout: float) -> Any:
        """Return what the helper says, or None if it ended, took too long or sent nonsense."""
        try:
            answer = json.loads(self._process.ask(question, MAX_ANSWER, timeout))
        except (OSError, ValueError, RecursionError):
            answer = None
        self._job.check()
        return answer

    def hear(self, samples: bytes, tell: Callable[[float], None]) -> tuple[list[Cue], str]:
        question = json.dumps({"samples": len(samples) // SAMPLE}).encode() + b"\n" + samples
        answer = self._ask(question, STEP_TIMEOUT)
        try:
            for _ in range(1000):
                if "at" not in answer:
                    break
                tell(min(100, max(0, int(answer["at"]))) / 100)
                answer = self._ask(b"\n", STEP_TIMEOUT)
            return _checked(answer["segments"], len(samples) * 1000 // (SAMPLE * RATE)), str(
                answer["language"]
            )
        except (ValueError, TypeError, KeyError, OverflowError):
            raise Problem(_NOT_UNDERSTOOD) from None


class _Writing:
    """Puts the parts of a long sound together."""

    def __init__(self, listening: _Listening, language: str) -> None:
        self._listening = listening
        self._language = "" if language == AUTOMATIC else language
        self._segments: list[Cue] = []
        self._size = 0

    def all(self, sound: Path, total: int, tell: Callable[[float], None]) -> Transcript:
        at = 0
        with sound.open("rb") as file:
            while at < total:
                file.seek(at * SAMPLE)
                samples = file.read(WINDOW * RATE * SAMPLE)
                count = len(samples) // SAMPLE
                if not count:
                    break
                found, language = self._listening.hear(
                    samples[: count * SAMPLE],
                    lambda part, at=at, count=count: tell((at + part * count) / total),  # type: ignore[misc]
                )
                after = at + count
                if after < total and len(found) > 1 and found[-1].start * RATE // 1000 > count // 2:
                    # The last sentence may be cut in the middle, so the next part begins with it.
                    after = at + found.pop().start * RATE // 1000
                self._keep(found, samples, at * 1000 // RATE)
                if found and not self._language and language in NAMES:
                    self._language = language
                at = after
        tell(1.0)
        return Transcript(tuple(self._segments), self._language)

    def _keep(self, found: Sequence[Cue], samples: bytes, begins: int) -> None:
        from veil.core.subtitles import Cue

        for cue in found:
            text = cue.text
            if _silent(samples, cue) or not any(sign.isalnum() for sign in text):
                continue
            if [old.text for old in self._segments[-MAX_REPEATS:]] == [text] * MAX_REPEATS:
                continue
            self._size += len(text) + 2
            if len(self._segments) >= MAX_SEGMENTS or self._size > MAX_TEXT:
                raise Problem("There is too much text in this sound. Cut it into parts first.")
            self._segments.append(Cue(begins + cue.start, begins + cue.end, text))


def _checked(answer: Any, length: int) -> list[Cue]:
    """Build the segments anew: times inside the sound and in their order, and plain words."""
    from veil.core.subtitles import Cue

    cues: list[Cue] = []
    before = 0
    if not isinstance(answer, list) or len(answer) > MAX_SEGMENTS:
        raise ValueError
    for start, end, text in answer:
        start, end = min(length, max(before, int(start))), min(length, max(0, int(end)))
        plain = visible(text, MAX_SEGMENT)
        if plain and end > start:
            cues.append(Cue(start, end, plain))
            before = start
    return cues


def _silent(samples: bytes, cue: Cue) -> bool:
    """Whether there is nothing to hear at this place. The model likes to say something anyway."""
    piece = array("h")
    piece.frombytes(samples[cue.start * RATE // 1000 * SAMPLE : cue.end * RATE // 1000 * SAMPLE])
    if sys.byteorder == "big":
        piece.byteswap()
    return not piece or max(max(piece), -min(piece)) < SILENCE
