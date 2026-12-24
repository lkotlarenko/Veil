# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens and writes moving pictures in a separate process. See core/workers.py for the protocol.

Such a file can be tiny and still unpack to gigabytes. So ``scan`` looks at the sizes first, then one frame at a time
is opened, drawn and written, and never more than a few are in the memory. The helper of an addon can use ``make``
with a function of its own that changes every frame.
"""

from __future__ import annotations

import io
import itertools
import json
import shutil
import sys
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

# This file is started alone, without anything of Veil. Let it find the rest of the source.
sys.path.append(str(Path(__file__).resolve().parents[3]))

from PIL import Image

from veil.core.media.animated_files import (
    CLEAR,
    RESTORE,
    Animation,
    Frame,
    Unusable,
    check_size,
    scan,
)
from veil.core.media.animated_painting import PAINTERS, Painter, alpha_of
from veil.core.media.animated_writing import WRITERS as FILES
from veil.core.media.animated_writing import still
from veil.core.media.frame_plan import Shape
from veil.core.media.picture_worker import (
    WRITERS,
    Refused,
    encode,
    fit,
    on_paper,
    open_plain,
    open_upright,
    serve,
)

MAX_WRITTEN = 4 * 1024**3
RESERVE = 1024**3  # The same as DISK_RESERVE in core/jobs.py.
LOOK_AT_DISK = 16 * 1024**2
EMPTY_FRAMES = 60  # So many at the beginning may show nothing.
TELL_EVERY = 0.25
SHEET_HEIGHT = 16383
Change = Callable[[Image.Image], Image.Image]


# --- Reading ---


class Film:
    """The frames of one file as they are shown, one after the other. Going back starts at the last complete one."""

    def __init__(self, animation: Animation) -> None:
        self.animation = animation
        self.canvas: Image.Image | None = None
        self._at = -1
        self._before: Image.Image | None = None

    def _is_complete(self, at: int) -> bool:
        """Whether nothing of the frames before can be seen."""
        frames, whole = self.animation.frames, (0, 0, self.animation.width, self.animation.height)
        see_through = frames[at].over and (self.animation.kind != "gif" or frames[at].clear >= 0)
        return at == 0 or (
            (frames[at].place == whole and not see_through)
            or (frames[at - 1].after == CLEAR and frames[at - 1].place == whole)
        )

    def get(self, file: BinaryIO, at: int) -> Image.Image:
        """Return a frame. It is only borrowed: the next question draws over it."""
        animation = self.animation
        if not 0 <= at < len(animation.frames):
            raise Refused("missing")
        if animation.kind == "avif":
            return self._film_frame(file, at)
        if self.canvas is not None and at == self._at:
            return self.canvas
        first = next(
            place for place in range(at, -1, -1) if place == self._at + 1 or self._is_complete(place)
        )
        if self.canvas is not None and first == self._at + 1:
            self._leave(animation.frames[self._at])
        else:
            self.canvas, self._before = Image.new("RGBA", (animation.width, animation.height)), None
        for number in range(first, at + 1):
            self._draw(file, animation.frames[number])
            self._at = number
            if number < at:
                self._leave(animation.frames[number])
        return self.canvas

    def _draw(self, file: BinaryIO, frame: Frame) -> None:
        canvas = self.canvas
        assert canvas is not None  # noqa: S101
        self._before = canvas.crop(frame.place) if frame.after == RESTORE else None
        with Image.open(
            io.BytesIO(still(file, self.animation, frame)), formats=["GIF", "PNG", "WEBP"]
        ) as image:
            if image.size != (frame.width, frame.height):
                raise Refused("broken")
            picture: Image.Image = image
            if image.mode.startswith("I"):
                picture = image.point(lambda value: value / 256).convert("L")
            picture = picture.convert("RGBA")
        # Parts outside of the picture are cut off, as browsers do.
        room = (min(frame.width, canvas.width - frame.x), min(frame.height, canvas.height - frame.y))
        if min(room) < 1:
            return
        if room != picture.size:
            picture = picture.crop((0, 0, *room))
        if frame.over:
            canvas.alpha_composite(picture, (frame.x, frame.y))
        else:
            canvas.paste(picture, (frame.x, frame.y))

    def _leave(self, frame: Frame) -> None:
        assert self.canvas is not None  # noqa: S101
        if frame.after == CLEAR:
            self.canvas.paste((0, 0, 0, 0), frame.place)
        elif frame.after == RESTORE and self._before is not None:
            self.canvas.paste(self._before, (frame.x, frame.y))

    def _film_frame(self, file: BinaryIO, at: int) -> Image.Image:
        """AVIF finds its frames itself. Its reader stays open while the same file is used."""
        if self.canvas is None or getattr(self, "_source", None) is not file:
            file.seek(0)
            image = Image.open(file, formats=["AVIF"])
            if image.size != (self.animation.width, self.animation.height) or getattr(image, "n_frames", 1) != len(self.animation.frames):  # fmt: skip
                raise Refused("broken")
            self._source, self._image = file, image
        self._image.seek(at)
        self.canvas = self._image.convert("RGBA")
        return self.canvas


def look(file: BinaryIO) -> Animation | None:
    try:
        return scan(file)
    except Unusable as exc:
        raise Refused(str(exc)) from exc


def describe(path: str) -> bytes:
    """Return the facts about a moving picture as JSON, or an empty list of facts for any other file."""
    with open_plain(path) as file:
        found = look(file)
    if found is None:
        return b"{}"
    return json.dumps({
        "kind": found.kind, "width": found.width, "height": found.height, "plays": found.plays,
        "see_through": found.see_through, "delays": [frame.delay for frame in found.frames],
    }).encode()  # fmt: skip


@contextmanager
def opened(path: str) -> Iterator[tuple[BinaryIO, Film | None]]:
    """Open a file. Without a film, it is an ordinary picture."""
    with open_plain(path) as file:
        found = look(file)
        yield file, Film(found) if found else None


def is_empty(picture: Image.Image) -> bool:
    return picture.mode == "RGBA" and alpha_of(picture)[1] == 0


def one_frame(path: str, at: int, form: str, quality: int, edge: int) -> bytes:
    """Return one frame as an ordinary picture. -1 is the first one on which something can be seen."""
    name, may_see_through, longest = WRITERS[form]
    with opened(path) as (file, film):
        if film is None:
            picture = open_upright(path)[0]
        else:
            count = len(film.animation.frames)
            places = range(min(count, EMPTY_FRAMES)) if at < 0 else [at]
            picture = film.get(file, places[0])
            for place in places:
                if at >= 0 or not is_empty(film.get(file, place)):
                    picture = film.get(file, place)
                    break
            picture = picture.copy()
    if picture.mode == "RGBA" and alpha_of(picture)[0] == 255:
        picture = picture.convert("RGB")
    picture = fit(picture if may_see_through else on_paper(picture), edge)
    if max(picture.size) > longest:
        raise Refused("large")
    return encode(picture, name, quality, {})


class Sheets:
    """The page asks for one sheet after the other. Remembering where the last one ended saves starting again."""

    def __init__(self) -> None:
        self._key: tuple[str, int, int] | None = None
        self._film: Film | None = None

    def make(self, path: str, first: int, count: int, edge: int) -> bytes:
        """Return some frames below each other as one still WebP."""
        with open_plain(path) as file:
            state = Path(path).stat()
            key = (path, state.st_mtime_ns, state.st_size)
            film, self._film = self._film if self._key == key else None, None
            if film is None:
                found = look(file)
                if found is None:
                    raise Refused("still")
                film = Film(found)
            width, height = Shape(edge=edge).size(film.animation.width, film.animation.height)
            last = min(first + count, len(film.animation.frames))
            if first < 0 or last <= first or height * (last - first) > SHEET_HEIGHT:
                raise Refused("missing")
            result = Image.new("RGBA", (width, height * (last - first)))
            for place in range(first, last):
                picture = film.get(file, place)
                if picture.size != (width, height):
                    picture = picture.resize((width, height), Image.Resampling.BILINEAR)
                result.paste(picture, (0, height * (place - first)))
            if film.animation.kind != "avif":  # That one keeps the file open.
                self._key, self._film = key, film
        if alpha_of(result)[0] == 255:
            result = result.convert("RGB")
        output = io.BytesIO()
        result.save(output, "WEBP", quality=82, method=2)
        return output.getvalue()


# --- Changing ---


def shaped(picture: Image.Image, shape: Shape, size: tuple[int, int], paper: str) -> Image.Image:
    """Crop, turn and resize a frame, and put it on paper if the result cannot be see-through."""
    cut = shape.cut(*picture.size)
    if cut != (0, 0, *picture.size):
        picture = picture.crop(cut)
    if shape.turn:
        turns = {
            90: Image.Transpose.ROTATE_270,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90,
        }
        picture = picture.transpose(turns[shape.turn])
    if shape.mirror:
        picture = picture.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if shape.flip:
        picture = picture.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if picture.size != size:
        picture = placed(picture, size)
    if paper:
        ground = Image.new("RGBA", size, paper)
        ground.alpha_composite(picture.convert("RGBA"))
        picture = ground
    return picture if picture.mode == "RGBA" else picture.convert("RGBA")


def placed(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Fit a picture into a size. One line too many is cut off, so that the rest stays sharp."""
    width, height = picture.size
    if 0 <= width - size[0] <= 1 and 0 <= height - size[1] <= 1:
        return picture.crop((0, 0, *size))
    scale = min(size[0] / width, size[1] / height)
    wide, high = (
        max(1, min(round(side * scale), most)) for side, most in zip(picture.size, size, strict=True)
    )
    # A difference of a point is only rounding.
    wide, high = (most if most - side <= 1 else side for side, most in zip((wide, high), size, strict=True))
    if (wide, high) != picture.size:
        picture = picture.convert("RGBA").resize((wide, high), Image.Resampling.LANCZOS)
    if (wide, high) == size:
        return picture
    ground = Image.new("RGBA", size)
    ground.paste(picture, ((size[0] - wide) // 2, (size[1] - high) // 2))
    return ground


# --- A new moving picture ---


class Shelf:
    """Finished frames on the disk, for plans that do not go through their files from the beginning to the end."""

    def __init__(self, path: str, size: tuple[int, int]) -> None:
        self._file = Path(path).open("x+b")  # noqa: SIM115 - closed by ``close``
        self._size = size
        self._places: dict[tuple[int, int], tuple[int, int]] = {}
        self.written = 0

    def put(self, key: tuple[int, int], picture: Image.Image) -> None:
        data = zlib.compress(picture.tobytes(), 1)
        self._places[key] = self.written, len(data)
        self._file.write(data)
        self.written += len(data)

    def get(self, key: tuple[int, int]) -> Image.Image:
        place, length = self._places[key]
        self._file.seek(place)
        return Image.frombytes("RGBA", self._size, zlib.decompress(self._file.read(length)))

    def close(self) -> None:
        self._file.close()


class _Teller:
    """Says how far the work is. The parent waits for the answer and hears this in between."""

    def __init__(self, total: int) -> None:
        self._total, self._done, self._next = max(1, total), 0, time.monotonic() + TELL_EVERY

    def one_more(self) -> None:
        self._done += 1
        if time.monotonic() >= self._next:
            self._next = time.monotonic() + TELL_EVERY
            part = min(1000, self._done * 1000 // self._total)
            sys.stdout.buffer.write(b"\xff\xff\xff\xff" + part.to_bytes(4, "big"))
            sys.stdout.buffer.flush()


class _Disk:
    """Ends the work before the disk of the computer is full."""

    def __init__(self, folder: Path) -> None:
        self._folder, self._next = folder, 0

    def check(self, written: int) -> None:
        if written >= self._next:
            self._next = written + LOOK_AT_DISK
            if (
                shutil.disk_usage(self._folder).free < RESERVE + LOOK_AT_DISK
                or written > MAX_WRITTEN - LOOK_AT_DISK
            ):
                raise Refused("disk")


def frames_of(
    paths: list[str], wanted: list[tuple[int, int]]
) -> Iterator[tuple[tuple[int, int], Image.Image]]:
    """Open the wanted frames in the order in which they are asked for. Every picture is only borrowed."""
    at = 0
    while at < len(wanted):
        source = wanted[at][0]
        with opened(paths[source]) as (file, film):
            picture = open_upright(paths[source])[0].convert("RGBA") if film is None else None
            while at < len(wanted) and wanted[at][0] == source:
                yield wanted[at], picture if film is None else film.get(file, wanted[at][1])  # type: ignore[misc]
                at += 1


def make(task: dict[str, Any], change: Change | None = None) -> bytes:
    """Write a new moving picture and return its facts.

    ``change`` gets every frame before it is cropped and resized. All frames have to have the same size afterwards.
    """
    steps = [(int(source), int(frame), int(delay)) for source, frame, delay in task["steps"]]
    shape = Shape(**{**task["shape"], "crop": tuple(task["shape"]["crop"])})
    keys = [(source, frame) for source, frame, _delay in steps]
    in_order = all(b >= a for a, b in itertools.pairwise(keys))
    wanted = list(dict.fromkeys(keys)) if in_order else sorted(set(keys))
    teller = _Teller(len(wanted) + (0 if in_order else len(steps)))
    out, disk = Path(task["out"]), _Disk(Path(task["out"]).parent)
    size: tuple[int, int] | None = None
    shelf: Shelf | None = None
    painter: Painter | None = None

    def ready() -> Iterator[tuple[tuple[int, int], Image.Image]]:
        nonlocal size
        for key, borrowed in frames_of(task["sources"], wanted):
            picture = change(borrowed.copy()) if change else borrowed
            if size is None:
                size = shape.size(*picture.size)
                check_size(*size, len(steps))
            result = shaped(picture, shape, size, task["paper"])
            yield key, result.copy() if result is borrowed else result
            teller.one_more()

    try:
        with out.open("x+b") as file:

            def paint(picture: Image.Image, delay: int) -> None:
                nonlocal painter
                if painter is None:
                    assert size is not None  # noqa: S101
                    writer = FILES[task["form"]](file, *size, int(task["plays"]))
                    painter = PAINTERS[task["form"]](writer, task)
                painter.add(picture, delay)
                disk.check(painter.writer.size + (shelf.written if shelf else 0))
                if task["limit"] and painter.writer.size > task["limit"]:
                    raise Refused("target")

            if in_order:
                at = 0
                for key, picture in ready():
                    while at < len(steps) and keys[at] == key:
                        paint(picture, steps[at][2])
                        at += 1
            else:
                for key, picture in ready():
                    if shelf is None:
                        shelf = Shelf(task["shelf"], picture.size)
                    shelf.put(key, picture)
                    disk.check(shelf.written)
                assert shelf is not None  # noqa: S101
                for _source, _frame, delay in steps:
                    paint(shelf.get((_source, _frame)), delay)
                    teller.one_more()
            assert painter is not None  # noqa: S101
            painter.end()
            file.flush()
            if task["limit"] and painter.writer.size > task["limit"]:
                raise Refused("target")
            return _checked(file, [delay for _, _, delay in steps])
    except Unusable as exc:
        raise Refused(str(exc)) from exc
    finally:
        if shelf is not None:
            shelf.close()


def _checked(file: BinaryIO, delays: list[int]) -> bytes:
    """Read the new file again. It only counts if it has every frame, each for its time."""
    found = look(file)
    if len(delays) > 1 and (found is None or [frame.delay for frame in found.frames] != delays):
        raise Refused("unlike")
    facts = {"size": file.seek(0, io.SEEK_END)}
    if found:
        facts |= {"width": found.width, "height": found.height, "frames": len(found.frames)}
    return json.dumps(facts).encode()


class Work:
    """What the program can do, see animated.py for the tasks."""

    def __init__(self) -> None:
        self._sheets = Sheets()

    def do(self, task: dict[str, Any]) -> bytes:
        work: dict[str, Callable[[], bytes]] = {
            "look": lambda: describe(task["path"]),
            "frame": lambda: one_frame(task["path"], int(task["at"]), task["format"], int(task["quality"]), int(task["edge"])),
            "sheet": lambda: self._sheets.make(task["path"], int(task["first"]), int(task["count"]), int(task["edge"])),
            "make": lambda: make(task),
        }  # fmt: skip
        return work[task["do"]]()


if __name__ == "__main__":
    serve(Work().do, MAX_WRITTEN)
