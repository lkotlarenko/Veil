# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads the text in one picture after another with Tesseract, in a process of its own. See core/recognition.py.

The library is loaded with ``ctypes`` through its documented C interface. It never opens a picture: Veil sends plain
grey pixels, which another process made. Once the languages are loaded, this process locks itself: on Linux and macOS
it cannot open a file or a connection any more, and on Linux it cannot start anything.

It reads one line of JSON for each question. A question with ``width`` and ``height`` is followed by as many bytes.
The answer is four bytes for the length, and then JSON. An empty answer means that it did not work.
This file is started alone and imports nothing of Veil and no installed package.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path
from typing import Any

MEMORY = 1536 * 1024**2  # The same as in recognition.py.
WORK = 240  # Seconds of processor time for one page.
MAX_WORDS = 20_000
MAX_PIXELS = 20_000_000
# Dots for each inch, whatever a picture really has. Guesses from its size made it miss signs of large letters.
DOTS = 300
WHOLE_PAGE, SPARSE = 3, 11  # How Tesseract looks for text: a page with columns, or as much as possible.
BLOCK, PARAGRAPH, LINE, WORD = range(4)
_Number = ctypes.c_int
_Numbers = ctypes.POINTER(ctypes.c_int)
_Thing = ctypes.c_void_p
# Name, result and arguments of each function. A name never starts anything that is not in this list.
FUNCTIONS: dict[str, tuple[Any, list[Any]]] = {
    "TessVersion": (ctypes.c_char_p, []),
    "TessDeleteText": (None, [_Thing]),
    "TessBaseAPICreate": (_Thing, []),
    "TessBaseAPIInit3": (_Number, [_Thing, ctypes.c_char_p, ctypes.c_char_p]),
    "TessBaseAPISetPageSegMode": (None, [_Thing, _Number]),
    "TessBaseAPISetImage": (None, [_Thing, ctypes.c_char_p, _Number, _Number, _Number, _Number]),
    "TessBaseAPISetSourceResolution": (None, [_Thing, _Number]),
    "TessBaseAPIRecognize": (_Number, [_Thing, _Thing]),
    "TessBaseAPIGetIterator": (_Thing, [_Thing]),
    "TessBaseAPIClear": (None, [_Thing]),
    "TessResultIteratorGetPageIterator": (_Thing, [_Thing]),
    "TessResultIteratorNext": (_Number, [_Thing, _Number]),
    "TessResultIteratorGetUTF8Text": (_Thing, [_Thing, _Number]),
    "TessResultIteratorConfidence": (ctypes.c_float, [_Thing, _Number]),
    "TessResultIteratorDelete": (None, [_Thing]),
    "TessPageIteratorIsAtBeginningOf": (_Number, [_Thing, _Number]),
    "TessPageIteratorBoundingBox": (_Number, [_Thing, _Number, *[_Numbers] * 4]),
    "TessPageIteratorBaseline": (_Number, [_Thing, _Number, *[_Numbers] * 4]),
    "TessPageIteratorOrientation": (None, [_Thing, *[_Numbers] * 3, ctypes.POINTER(ctypes.c_float)]),
}


def load(path: str) -> Any:
    if sys.platform == "win32":
        os.add_dll_directory(str(Path(path).parent))
    library = ctypes.CDLL(path)
    for name, (result, arguments) in FUNCTIONS.items():
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    return library


def be_modest(memory: int) -> None:
    """Leave the computer to others, and let the system end this process if it needs too much."""
    if sys.platform == "win32":  # Veil limits the memory from outside there.
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = _Thing
        kernel.SetPriorityClass.argtypes = [_Thing, ctypes.c_ulong]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)  # Below normal.
        return
    import resource

    os.nice(10)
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
    """Let the system end this process if one page keeps it busy for too long, also when Veil is gone."""
    if sys.platform == "win32":
        return
    import resource

    used = resource.getrusage(resource.RUSAGE_SELF)
    limit = int(used.ru_utime + used.ru_stime) + seconds
    resource.setrlimit(resource.RLIMIT_CPU, (limit, resource.getrlimit(resource.RLIMIT_CPU)[1]))


class Reader:
    def __init__(self, library: str, languages: str, data: str) -> None:
        self._library = load(library)
        self._engine = self._library.TessBaseAPICreate()
        # Tesseract only knows narrow names of folders on Windows, so it never sees a real one.
        os.chdir(data)
        if self._library.TessBaseAPIInit3(self._engine, b"./", languages.encode("ascii")):
            raise ValueError("The languages could not be loaded.")

    def read(self, pixels: bytes, width: int, height: int) -> dict[str, Any]:
        for way in (WHOLE_PAGE, SPARSE):
            self._library.TessBaseAPISetPageSegMode(self._engine, way)
            self._library.TessBaseAPISetImage(self._engine, pixels, width, height, 1, width)
            self._library.TessBaseAPISetSourceResolution(self._engine, DOTS)
            if self._library.TessBaseAPIRecognize(self._engine, None):
                raise ValueError("This page could not be read.")
            lines, cut = self._lines()
            self._library.TessBaseAPIClear(self._engine)
            if lines:
                break
        return {"lines": lines, "cut": cut}

    def _lines(self) -> tuple[list[Any], bool]:
        """Return the lines: how each begins, its direction, its base line, and its words with place and confidence."""
        walk = self._library.TessBaseAPIGetIterator(self._engine)
        if not walk:
            return [], False
        place = self._library.TessResultIteratorGetPageIterator(walk)
        lines: list[Any] = []
        count, start = 0, 2
        try:
            while True:
                if self._library.TessPageIteratorIsAtBeginningOf(place, LINE):
                    if self._library.TessPageIteratorIsAtBeginningOf(place, BLOCK):
                        start = 2
                    elif self._library.TessPageIteratorIsAtBeginningOf(place, PARAGRAPH):
                        start = max(start, 1)
                    lines.append([start, self._direction(place), self._four("Baseline", place, LINE), []])
                if (text := self._text(walk)) and lines:
                    confidence = round(self._library.TessResultIteratorConfidence(walk, WORD))
                    lines[-1][3].append([*self._four("BoundingBox", place, WORD), confidence, text])
                    count += 1
                    start = 0
                if count >= MAX_WORDS or not self._library.TessResultIteratorNext(walk, WORD):
                    break
        finally:
            self._library.TessResultIteratorDelete(walk)
        return [line for line in lines if line[3]], count >= MAX_WORDS

    def _text(self, walk: int) -> str:
        found = self._library.TessResultIteratorGetUTF8Text(walk, WORD)
        if not found:
            return ""
        try:
            return ctypes.string_at(found).decode("utf-8", "replace").strip()
        finally:
            self._library.TessDeleteText(found)

    def _four(self, what: str, place: int, level: int) -> list[int]:
        values = [ctypes.c_int() for _ in range(4)]
        getattr(self._library, f"TessPageIterator{what}")(place, level, *[ctypes.byref(value) for value in values])  # fmt: skip
        return [value.value for value in values]

    def _direction(self, place: int) -> int:
        """0 is from left to right, 1 from right to left, 2 from top to bottom."""
        turned, direction, order, angle = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_float()
        self._library.TessPageIteratorOrientation(
            place, ctypes.byref(turned), ctypes.byref(direction), ctypes.byref(order), ctypes.byref(angle)
        )
        return direction.value


def serve() -> None:
    # Whatever the library prints must not get between the answers.
    out = os.fdopen(os.dup(1), "wb")
    silence = os.open(os.devnull, os.O_WRONLY)
    os.dup2(silence, 1)
    be_modest(int(sys.argv[1]))
    reader: Reader | None = None
    while question := sys.stdin.buffer.readline():
        task = json.loads(question)
        answer: dict[str, Any] | None = None
        try:
            if reader is None:
                reader = Reader(task["library"], task["languages"], task["data"])
                lock()
                answer = {}
            else:
                width, height = int(task["width"]), int(task["height"])
                if min(width, height) < 1 or width * height > MAX_PIXELS:
                    return
                pixels = sys.stdin.buffer.read(width * height)
                if len(pixels) != width * height:
                    return
                allow_work(WORK)
                answer = reader.read(pixels, width, height)
        except (Exception, MemoryError):  # Veil only needs to know that it did not work.
            answer = None
        data = b"" if answer is None else json.dumps(answer, separators=(",", ":")).encode()
        out.write(len(data).to_bytes(4, "big") + data)
        out.flush()
        if reader is None:
            return


if __name__ == "__main__":
    if sys.argv[1:2] == ["--try"]:
        print(load(sys.argv[2]).TessVersion().decode("ascii"))
    else:
        serve()
