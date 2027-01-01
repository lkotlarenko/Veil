# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns text into speech with sherpa-onnx, in a process of its own. See core/tts.py.

The library is loaded with ``ctypes`` through its documented C interface. It gets a model and short texts, and never a file of a person.
On Linux and macOS it cannot write a file any more once the model is loaded, and on Linux it cannot start anything.

It reads one line of JSON for each question: first the model, then one text after the other. The answer is four bytes for the length, and
then plain samples of 16 bits. An empty answer means that it did not work.
This file is started alone and imports nothing of Veil and no installed package.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from array import array
from pathlib import Path
from typing import Any

MAX_TEXT = 1000  # Characters of one question.
MAX_SECONDS = 120  # Of one answer.
WORK = 240  # Seconds that each processor may work on one text.
VERSION = b"1.13.8"
_Number, _Real, _Text, _Thing = ctypes.c_int32, ctypes.c_float, ctypes.c_char_p, ctypes.c_void_p


def _structure(name: str, texts: str, *more: tuple[str, Any]) -> Any:
    return type(name, (ctypes.Structure,), {"_fields_": [*((text, _Text) for text in texts.split()), *more]})


# The structures of c-api.h. All of them have to be there, as the library looks at each place.
Vits = _structure("Vits", "model lexicon tokens data_dir", ("noise_scale", _Real), ("noise_scale_w", _Real), ("length_scale", _Real), ("dict_dir", _Text))  # fmt: skip
Matcha = _structure("Matcha", "acoustic_model vocoder lexicon tokens data_dir", ("noise_scale", _Real), ("length_scale", _Real), ("dict_dir", _Text))  # fmt: skip
Kokoro = _structure("Kokoro", "model voices tokens data_dir", ("length_scale", _Real), ("dict_dir", _Text), ("lexicon", _Text), ("lang", _Text))  # fmt: skip
Kitten = _structure("Kitten", "model voices tokens data_dir", ("length_scale", _Real))
Zipvoice = _structure("Zipvoice", "tokens encoder decoder vocoder data_dir lexicon", ("feat_scale", _Real), ("t_shift", _Real), ("target_rms", _Real), ("guidance_scale", _Real))  # fmt: skip
Pocket = _structure("Pocket", "lm_flow lm_main encoder decoder text_conditioner vocab_json token_scores_json", ("cache", _Number))  # fmt: skip
Supertonic = _structure("Supertonic", "duration_predictor text_encoder vector_estimator vocoder tts_json unicode_indexer voice_style")  # fmt: skip


class Model(ctypes.Structure):
    _fields_ = (
        ("vits", Vits), ("num_threads", _Number), ("debug", _Number), ("provider", _Text), ("matcha", Matcha), ("kokoro", Kokoro),
        ("kitten", Kitten), ("zipvoice", Zipvoice), ("pocket", Pocket), ("supertonic", Supertonic),
    )  # fmt: skip


class Config(ctypes.Structure):
    _fields_ = (("model", Model), ("rule_fsts", _Text), ("max_num_sentences", _Number), ("rule_fars", _Text), ("silence_scale", _Real))  # fmt: skip


class Sound(ctypes.Structure):
    _fields_ = (("samples", ctypes.POINTER(_Real)), ("n", _Number), ("sample_rate", _Number))


FUNCTIONS: dict[str, tuple[Any, list[Any]]] = {
    "SherpaOnnxGetVersionStr": (_Text, []),
    "SherpaOnnxCreateOfflineTts": (_Thing, [ctypes.POINTER(Config)]),
    "SherpaOnnxOfflineTtsSampleRate": (_Number, [_Thing]),
    "SherpaOnnxOfflineTtsNumSpeakers": (_Number, [_Thing]),
    "SherpaOnnxOfflineTtsGenerate": (ctypes.POINTER(Sound), [_Thing, _Text, _Number, _Real]),
    "SherpaOnnxDestroyOfflineTtsGeneratedAudio": (None, [ctypes.POINTER(Sound)]),
}


def load(path: str) -> Any:
    folder = Path(path).parent
    if sys.platform == "win32":
        os.add_dll_directory(str(folder))
        ctypes.WinDLL("kernel32").SetDllDirectoryW(str(folder))
    os.chdir(folder)
    for name in ("libonnxruntime.so", "onnxruntime.dll", "libonnxruntime.dylib"):
        if (folder / name).is_file():
            ctypes.CDLL(str(folder / name), mode=ctypes.RTLD_GLOBAL)
    library = ctypes.CDLL(path)
    for name, (result, arguments) in FUNCTIONS.items():
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    if library.SherpaOnnxGetVersionStr() != VERSION:
        raise ValueError("This is another version of the library.")
    return library


def _field(number: int, data: bytes) -> bytes:
    """One entry of a protocol buffer."""
    size, head = len(data), bytearray([number << 3 | 2])
    while size > 127:
        head.append(size & 127 | 128)
        size >>= 7
    return bytes([*head, size]) + data


def prepare(model: Path, about: Path, folder: Path) -> tuple[Path, Path, dict[str, float]]:
    """Piper describes its model in a second file. The library wants the same inside the model and in a list, so they are written here."""
    told = json.loads(about.read_text("utf-8"))
    facts = {
        "model_type": "vits", "comment": "piper", "has_espeak": "1", "language": told["language"]["name_english"],
        "voice": told["espeak"]["voice"], "n_speakers": str(int(told["num_speakers"])),
        "sample_rate": str(int(told["audio"]["sample_rate"])),
    }  # fmt: skip
    whole, tokens = folder / "model.onnx", folder / "tokens.txt"
    with model.open("rb") as source, whole.open("xb") as target:
        while part := source.read(1024 * 1024):
            target.write(part)
        for name, value in facts.items():
            target.write(_field(14, _field(1, name.encode()) + _field(2, str(value).encode())))
    signs = [(sign, ids[0]) for sign, ids in told["phoneme_id_map"].items() if len(sign) == 1]
    tokens.write_text("".join(f"{sign} {number}\n" for sign, number in signs), "utf-8", newline="\n")
    wanted = told["inference"]
    return whole, tokens, {"noise_scale": wanted["noise_scale"], "noise_scale_w": wanted["noise_w"]}


def be_modest(memory: int) -> None:
    """Let the system end this process if it needs too much. Somebody waits for it, so it stays only a little behind the rest."""
    if sys.platform == "win32":  # Veil limits the memory from outside there.
        return
    import resource

    try:
        os.setpriority(os.PRIO_PROCESS, 0, 5)
    except OSError:
        pass
    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def lock() -> None:
    """Give up the right to write files and to start programs. The rules of pronunciation are still read for each text."""
    if sys.platform == "win32":
        return
    import resource

    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def allow_work(seconds: int) -> None:
    """Let the system end this process if one text keeps it busy for too long, also when Veil is gone."""
    if sys.platform == "win32":
        return
    import resource

    used = resource.getrusage(resource.RUSAGE_SELF)
    limit = int(used.ru_utime + used.ru_stime) + seconds
    resource.setrlimit(resource.RLIMIT_CPU, (limit, resource.getrlimit(resource.RLIMIT_CPU)[1]))


class Speaker:
    def __init__(self, task: dict[str, Any]) -> None:
        self._library = library = load(task["library"])
        config = Config()
        config.model.num_threads, config.model.provider = int(task["threads"]), b"cpu"
        config.max_num_sentences, config.silence_scale = 1, 0.2
        rules, folder = os.fsencode(task["rules"]), Path(task["folder"])
        made: list[Path] = []
        if task["kind"] == "kokoro":
            kokoro = config.model.kokoro
            for name in ("model", "voices", "tokens", "lexicon"):
                setattr(kokoro, name, os.fsencode(task["files"].get(name, "")))
            kokoro.data_dir, kokoro.lang, kokoro.length_scale = rules, task["language"].encode("ascii"), 1.0
        else:
            whole, tokens, wanted = prepare(
                Path(task["files"]["model"]), Path(task["files"]["about"]), folder
            )
            made, vits = [whole, tokens], config.model.vits
            vits.model, vits.tokens, vits.data_dir = os.fsencode(whole), os.fsencode(tokens), rules
            vits.length_scale = 1.0
            for name, value in wanted.items():
                setattr(vits, name, float(value))
        try:
            self._speaker = library.SherpaOnnxCreateOfflineTts(ctypes.byref(config))
        finally:
            for path in made:
                path.unlink(missing_ok=True)
        if not self._speaker:
            raise ValueError("The voice could not be loaded.")
        self.rate = int(library.SherpaOnnxOfflineTtsSampleRate(self._speaker))
        self.voices = int(library.SherpaOnnxOfflineTtsNumSpeakers(self._speaker))
        # The first use starts the threads and takes the memory. Afterwards, nothing new is needed.
        self.say("a", 0, 1.0)

    def say(self, text: str, voice: int, speed: float) -> bytes:
        if not 0 <= voice < max(1, self.voices) or len(text) > MAX_TEXT:
            raise ValueError("This cannot be said.")
        found = self._library.SherpaOnnxOfflineTtsGenerate(self._speaker, text.encode(), voice, speed)
        if not found:
            return b""
        try:
            sound = found.contents
            count = min(max(0, sound.n), MAX_SECONDS * self.rate)
            samples = array("h", (int(max(-1.0, min(1.0, value)) * 32767) for value in sound.samples[:count]))
        finally:
            self._library.SherpaOnnxDestroyOfflineTtsGeneratedAudio(found)
        if sys.byteorder == "big":
            samples.byteswap()
        return samples.tobytes()


def serve() -> None:
    # Whatever the library prints must not get between the answers.
    out = os.fdopen(os.dup(1), "wb")
    silence = os.open(os.devnull, os.O_WRONLY)
    os.dup2(silence, 1)
    os.dup2(silence, 2)
    be_modest(int(sys.argv[1]))
    speaker: Speaker | None = None
    threads = 1

    def answer(data: bytes) -> None:
        out.write(len(data).to_bytes(4, "big") + data)
        out.flush()

    while question := sys.stdin.buffer.readline():
        task = json.loads(question)
        try:
            if speaker is None:
                threads = max(1, min(int(task["threads"]), 64))
                allow_work(WORK * threads)
                speaker = Speaker(task)
                lock()
                answer(json.dumps({"rate": speaker.rate, "voices": speaker.voices}).encode())
                continue
            allow_work(WORK * threads)
            answer(
                speaker.say(str(task["text"]), int(task["voice"]), max(0.5, min(2.0, float(task["speed"]))))
            )
        except (Exception, MemoryError):  # Veil only needs to know that it did not work.
            answer(b"")
            if speaker is None:
                return


if __name__ == "__main__":
    if sys.argv[1:2] == ["--try"]:
        print(load(sys.argv[2]).SherpaOnnxGetVersionStr().decode("ascii"))
    else:
        serve()
