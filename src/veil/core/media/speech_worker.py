# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns speech into text with whisper.cpp, in a process of its own. See core/transcription.py.

The library is loaded with ``ctypes`` through its documented C interface. It never opens a file of a person: Veil sends
plain samples, which FFmpeg made. Once the model is loaded, this process locks itself: on Linux and macOS it cannot open
a file or a connection any more, and on Linux it cannot start anything.

It reads one line of JSON for each question. One with ``samples`` is followed by as many samples of 16 bits. The answer
is four bytes for the length, and then JSON: either ``at``, which says how much is done and waits for an empty line, or
``segments``. An empty answer means that it did not work.
This file is started alone and imports nothing of Veil and no installed package.
"""

from __future__ import annotations

import ctypes
import json
import math
import mmap
import os
import sys
from array import array
from pathlib import Path
from typing import Any

RATE = 16_000
MAX_SAMPLES = 600 * RATE  # The same as WINDOW in transcription.py.
SHORTEST = RATE * 3 // 2  # Shorter sounds are filled up with silence, because the library refuses them.
MAX_SEGMENTS = 5000  # Of one question.
WORK = 600  # Seconds that each processor may work until the next answer.
VERSIONS = (b"1.9.6", b"1.9.6-dev")  # The official file for Macs has the second name.
_Number, _Real, _Switch, _Text, _Thing = (
    ctypes.c_int,
    ctypes.c_float,
    ctypes.c_bool,
    ctypes.c_char_p,
    ctypes.c_void_p,
)
Told = ctypes.CFUNCTYPE(None, _Thing, _Thing, _Number, _Thing)


class ModelOptions(ctypes.Structure):
    """``whisper_context_params`` of whisper.h."""

    _fields_ = (
        ("use_gpu", _Switch), ("flash_attn", _Switch), ("gpu_device", _Number), ("dtw_token_timestamps", _Switch),
        ("dtw_aheads_preset", _Number), ("dtw_n_top", _Number), ("dtw_n_heads", ctypes.c_size_t), ("dtw_heads", _Thing),
        ("dtw_mem_size", ctypes.c_size_t),
    )  # fmt: skip


class Options(ctypes.Structure):
    """``whisper_full_params`` of whisper.h. ``check_layout`` makes sure that the library means the same."""

    _fields_ = (
        ("strategy", _Number), ("n_threads", _Number), ("n_max_text_ctx", _Number), ("offset_ms", _Number),
        ("duration_ms", _Number), ("translate", _Switch), ("no_context", _Switch), ("no_timestamps", _Switch),
        ("single_segment", _Switch), ("print_special", _Switch), ("print_progress", _Switch), ("print_realtime", _Switch),
        ("print_timestamps", _Switch), ("token_timestamps", _Switch), ("thold_pt", _Real), ("thold_ptsum", _Real),
        ("max_len", _Number), ("split_on_word", _Switch), ("max_tokens", _Number), ("debug_mode", _Switch),
        ("audio_ctx", _Number), ("tdrz_enable", _Switch), ("suppress_regex", _Text), ("initial_prompt", _Text),
        ("carry_initial_prompt", _Switch), ("prompt_tokens", _Thing), ("prompt_n_tokens", _Number), ("language", _Text),
        ("detect_language", _Switch), ("suppress_blank", _Switch), ("suppress_nst", _Switch), ("temperature", _Real),
        ("max_initial_ts", _Real), ("length_penalty", _Real), ("temperature_inc", _Real), ("entropy_thold", _Real),
        ("logprob_thold", _Real), ("no_speech_thold", _Real), ("best_of", _Number), ("beam_size", _Number),
        ("patience", _Real), ("new_segment_callback", _Thing), ("new_segment_data", _Thing),
        ("progress_callback", Told), ("progress_data", _Thing), ("encoder_begin_callback", _Thing),
        ("encoder_begin_data", _Thing), ("abort_callback", _Thing), ("abort_data", _Thing),
        ("logits_filter_callback", _Thing), ("logits_filter_data", _Thing), ("grammar_rules", _Thing),
        ("n_grammar_rules", ctypes.c_size_t), ("i_start_rule", ctypes.c_size_t), ("grammar_penalty", _Real),
        ("vad", _Switch), ("vad_model_path", _Text), ("vad_threshold", _Real), ("vad_min_speech", _Number),
        ("vad_min_silence", _Number), ("vad_max_speech", _Real), ("vad_pad", _Number), ("vad_overlap", _Real),
    )  # fmt: skip


# What the library itself wants, spread over the whole structure. Another layout would show other values here.
KNOWN = {
    "strategy": 0, "n_max_text_ctx": 16384, "offset_ms": 0, "duration_ms": 0, "translate": False, "no_context": True,
    "thold_pt": 0.01, "thold_ptsum": 0.01, "max_len": 0, "max_tokens": 0, "audio_ctx": 0, "prompt_tokens": None,
    "language": b"en", "detect_language": False, "suppress_blank": True, "temperature": 0.0, "max_initial_ts": 1.0,
    "length_penalty": -1.0, "temperature_inc": 0.2, "entropy_thold": 2.4, "logprob_thold": -1.0, "no_speech_thold": 0.6,
    "best_of": 5, "beam_size": -1, "patience": -1.0, "new_segment_callback": None, "abort_callback": None,
    "grammar_rules": None, "n_grammar_rules": 0, "grammar_penalty": 100.0, "vad": False, "vad_model_path": None,
    "vad_threshold": 0.5, "vad_overlap": 0.1,
}  # fmt: skip
# Name, result and arguments of each function. A name never starts anything that is not in this list.
FUNCTIONS: dict[str, tuple[Any, list[Any]]] = {
    "whisper_version": (_Text, []),
    "whisper_context_default_params_by_ref": (ctypes.POINTER(ModelOptions), []),
    "whisper_full_default_params_by_ref": (ctypes.POINTER(Options), [_Number]),
    "whisper_init_from_buffer_with_params": (_Thing, [_Thing, ctypes.c_size_t, ModelOptions]),
    "whisper_is_multilingual": (_Number, [_Thing]),
    "whisper_lang_id": (_Number, [_Text]),
    "whisper_lang_str": (_Text, [_Number]),
    "whisper_pcm_to_mel": (_Number, [_Thing, _Thing, _Number, _Number]),
    "whisper_full": (_Number, [_Thing, Options, _Thing, _Number]),
    "whisper_full_lang_id": (_Number, [_Thing]),
    "whisper_full_n_segments": (_Number, [_Thing]),
    "whisper_full_get_segment_t0": (ctypes.c_int64, [_Thing, _Number]),
    "whisper_full_get_segment_t1": (ctypes.c_int64, [_Thing, _Number]),
    "whisper_full_get_segment_text": (_Text, [_Thing, _Number]),
}


def load(path: str) -> Any:
    # It has a part for each kind of processor, and finds them in the present folder. So it never has to understand a path.
    folder = Path(path).parent
    if sys.platform == "win32":
        os.add_dll_directory(str(folder))
        # The program of an installed Veil takes the present folder out of the search, and the library looks nowhere else.
        ctypes.WinDLL("kernel32").SetDllDirectoryW(str(folder))
    os.chdir(folder)
    library = ctypes.CDLL(path)
    base = ctypes.CDLL(str(folder / "ggml.dll")) if sys.platform == "win32" else library
    base.ggml_backend_load_all_from_path.restype = None
    base.ggml_backend_load_all_from_path.argtypes = [_Text]
    base.ggml_backend_load_all_from_path(b".")
    base.ggml_backend_dev_count.restype = ctypes.c_size_t
    if not base.ggml_backend_dev_count():
        raise ValueError("No part of the library fits this processor.")
    for name, (result, arguments) in FUNCTIONS.items():
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    check_layout(library)
    return library


def check_layout(library: Any) -> None:
    """Refuse a library whose structures are not the ones above. Nothing is started with them before."""
    if library.whisper_version() not in VERSIONS:
        raise ValueError("This is another version of the library.")
    usual = library.whisper_full_default_params_by_ref(0).contents
    for name, value in KNOWN.items():
        found = getattr(usual, name)
        same = math.isclose(found, value, rel_tol=1e-5) if isinstance(value, float) else found == value
        if not same:
            raise ValueError(f"The library means something else with {name}.")
    model = library.whisper_context_default_params_by_ref().contents
    if (model.gpu_device, model.dtw_token_timestamps, model.dtw_n_top, model.dtw_mem_size) != (0, False, -1, 128 * 1024**2):  # fmt: skip
        raise ValueError("The library means something else with a model.")


def be_modest(memory: int) -> None:
    """Let the system end this process if it needs too much, and step back further than other helpers."""
    if sys.platform == "win32":  # Veil limits the memory from outside there.
        return
    import resource

    try:
        os.setpriority(os.PRIO_PROCESS, 0, 15)  # This work takes long and wants every core.
    except OSError:
        pass
    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def lock() -> None:
    """Give up the right to open files, connections and programs. Everything needed is open already."""
    if sys.platform == "win32":
        return
    import resource

    resource.setrlimit(resource.RLIMIT_NOFILE, (0, 0))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def allow_work(seconds: int) -> None:
    """Let the system end this process if one step keeps it busy for too long, also when Veil is gone."""
    if sys.platform == "win32":
        return
    import resource

    used = resource.getrusage(resource.RUSAGE_SELF)
    limit = int(used.ru_utime + used.ru_stime) + seconds
    resource.setrlimit(resource.RLIMIT_CPU, (limit, resource.getrlimit(resource.RLIMIT_CPU)[1]))


class Listener:
    def __init__(self, library: str, model: str, language: str, threads: int, english: bool = False) -> None:
        self._library = load(library)
        self._threads = threads
        self._english = english
        self._language = language.encode("ascii")
        if language != "auto" and self._library.whisper_lang_id(self._language) < 0:
            raise ValueError("The library does not know this language.")
        options = self._library.whisper_context_default_params_by_ref().contents
        options.use_gpu = False  # Drivers would need memory and files that this process must not have.
        with (
            Path(model).open("rb") as file,
            mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_COPY) as data,
        ):
            place = (ctypes.c_char * len(data)).from_buffer(data)
            self._context = self._library.whisper_init_from_buffer_with_params(ctypes.addressof(place), len(data), options)  # fmt: skip
            del place
        if not self._context or not self._library.whisper_is_multilingual(self._context):
            raise ValueError("The model could not be loaded.")
        # The first use starts the threads and takes the memory. Afterwards, nothing new is needed.
        self._work(array("f", bytes(4 * SHORTEST)), lambda percent: None, silence=True)

    def _work(self, samples: array[float], tell: Any, *, silence: bool = False) -> None:
        # Step by step instead of all at once: whisper_full would start new threads for the first step.
        address, count = samples.buffer_info()
        if self._library.whisper_pcm_to_mel(self._context, address, count, 1):
            raise ValueError("This sound could not be read.")
        options = self._library.whisper_full_default_params_by_ref(0).contents
        options.n_threads = self._threads
        options.best_of = 1  # Several attempts at once would need new threads, too.
        options.language = self._language
        options.translate = self._english
        options.suppress_nst = True  # No “[Music]” and the like.
        options.print_progress = options.print_timestamps = False
        if silence:
            options.language, options.max_tokens, options.temperature_inc = b"en", 1, 0.0
        callback = Told(lambda context, state, percent, data: tell(percent))
        options.progress_callback = callback
        if self._library.whisper_full(self._context, options, None, 0):
            raise ValueError("This sound could not be read.")

    def listen(self, data: bytes, tell: Any) -> dict[str, Any]:
        whole = array("h")
        whole.frombytes(data)
        if sys.byteorder == "big":
            whole.byteswap()
        samples = array("f", (value / 32768 for value in whole))
        if len(samples) < SHORTEST:
            samples.extend(array("f", bytes(4 * (SHORTEST - len(samples)))))
        self._work(samples, tell)
        library, context = self._library, self._context
        count = max(0, library.whisper_full_n_segments(context))
        segments = [
            [
                library.whisper_full_get_segment_t0(context, at) * 10,
                library.whisper_full_get_segment_t1(context, at) * 10,
                (library.whisper_full_get_segment_text(context, at) or b"").decode("utf-8", "replace"),
            ]
            for at in range(min(count, MAX_SEGMENTS))
        ]
        found = library.whisper_lang_str(library.whisper_full_lang_id(context)) or b""
        return {"segments": segments, "language": found.decode("ascii", "replace")}


def serve() -> None:
    # Whatever the library prints must not get between the answers.
    out = os.fdopen(os.dup(1), "wb")
    silence = os.open(os.devnull, os.O_WRONLY)
    os.dup2(silence, 1)
    be_modest(int(sys.argv[1]))
    listener: Listener | None = None
    threads = 1

    def answer(content: dict[str, Any] | None) -> None:
        data = b"" if content is None else json.dumps(content, separators=(",", ":")).encode()
        out.write(len(data).to_bytes(4, "big") + data)
        out.flush()

    def tell(percent: int) -> None:
        answer({"at": percent})
        if sys.stdin.buffer.readline() != b"\n":
            os._exit(0)  # Veil is gone, and nobody waits for the rest.
        allow_work(WORK * threads)

    while question := sys.stdin.buffer.readline():
        task = json.loads(question)
        try:
            if listener is None:
                threads = max(1, min(int(task["threads"]), 64))
                allow_work(WORK * threads)
                listener = Listener(
                    task["library"], task["model"], task["language"], threads, bool(task["english"])
                )
                lock()
                answer({})
                continue
            count = int(task["samples"])
            if not 0 < count <= MAX_SAMPLES:
                return
            data = sys.stdin.buffer.read(2 * count)
            if len(data) != 2 * count:
                return
            allow_work(WORK * threads)
            answer(listener.listen(data, tell))
        except (Exception, MemoryError):  # Veil only needs to know that it did not work.
            answer(None)
            if listener is None:
                return


if __name__ == "__main__":
    if sys.argv[1:2] == ["--try"]:
        print(load(sys.argv[2]).whisper_version().decode("ascii"))
    else:
        serve()
