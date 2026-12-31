# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens pictures in a separate process. See core/workers.py for the protocol.

Pictures can be broken or made to attack the program that opens them. This file
only imports what it needs, limits itself and never writes a file.
"""

from __future__ import annotations

import io
import json
import os
import sys
import warnings
from collections.abc import Callable
from typing import Any, BinaryIO

from PIL import ExifTags, Image, ImageOps

FORMATS = ["JPEG", "PNG", "GIF", "WEBP", "BMP", "AVIF"]
STILL = {
    "HEIF",
    "MPO",
}  # They may have more pictures, but only the first one is shown. MPO is a JPEG of a phone.
MAX_PIXELS = 120_000_000
MAX_ANSWER = 256 * 1024**2
MAX_PROFILE = 16 * 1024
MAX_KEPT_PROFILE = 1024 * 1024
SMALLEST_EDGE = 320
EMPTY_FRAMES = 30  # So many at the beginning of a moving picture may show nothing.
# Name, whether it can be see-through, and the longest side.
WRITERS = {"jpg": ("JPEG", False, 65500), "png": ("PNG", True, 65500), "webp": ("WEBP", True, 16383),
           "avif": ("AVIF", True, 16383)}  # fmt: skip


def limit_resources(memory: int, file: int = 0) -> None:
    """Let the system end this process if a picture needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    for kind, value in (
        (resource.RLIMIT_AS, memory),
        (resource.RLIMIT_FSIZE, file),
        (resource.RLIMIT_CORE, 0),
    ):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def open_plain(path: str) -> BinaryIO:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    return os.fdopen(descriptor, "rb")


def read_whole(file: BinaryIO, most: int) -> bytes:
    """Read a file that has to fit into the memory. ``read(most)`` would set aside room for the largest one each time."""
    size = file.seek(0, os.SEEK_END)
    file.seek(0)
    if size > most:
        raise Refused("large")
    return file.read(size)


def skip_empty_frames(image: Image.Image) -> None:
    """Many moving pictures begin with nothing. Go to the first frame that shows something, if there is one soon."""
    if image.format not in {"GIF", "PNG", "WEBP", "AVIF"} or not getattr(image, "is_animated", False):
        return
    for number in range(min(getattr(image, "n_frames", 1), EMPTY_FRAMES)):
        image.seek(number)
        if image.convert("RGBA").getchannel("A").getextrema()[1]:
            return
    image.seek(0)


def shrink(source: BinaryIO, edge: int, square: bool) -> bytes:
    """Return a WebP. ``edge`` is the shorter side for tiles and the longer one for viewing."""
    with Image.open(source, formats=FORMATS) as image:
        width, height = image.size
        if width * height > MAX_PIXELS and image.format != "JPEG":
            raise ValueError("too large")
        scale = min(1.0, edge / (min(width, height) if square else max(width, height)))
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        if square:  # A panorama must not become a very long tile.
            size = (min(size[0], edge * 2), min(size[1], edge * 2))
        image.draft("RGB", (size[0] * 2, size[1] * 2))  # JPEG can be opened smaller, which is much faster.
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise ValueError("too large")
        skip_empty_frames(image)
        profile = image.info.get("icc_profile") or b""
        turned = ImageOps.exif_transpose(image)
        if turned.size != image.size and turned.size == image.size[::-1]:
            size = size[::-1]
        see_through = turned.mode in {"RGBA", "LA", "PA"} or "transparency" in turned.info
        picture = turned.convert("RGBA" if see_through else "RGB")
        if square:
            picture = ImageOps.fit(picture, size, Image.Resampling.LANCZOS)
        else:
            picture.thumbnail(size, Image.Resampling.LANCZOS)
        result = io.BytesIO()
        extra: dict[str, Any] = {"icc_profile": profile} if 0 < len(profile) <= MAX_PROFILE else {}
        picture.save(result, "WEBP", quality=74 if square else 86, method=3, **extra)
        return result.getvalue()


class Refused(Exception):
    """The picture is fine, but this cannot be done. The text is a code for pictures.py."""


def encode(picture: Image.Image, form: str, quality: int, extra: dict[str, Any]) -> bytes:
    options: dict[str, Any] = {
        "JPEG": {"quality": quality, "optimize": True, "progressive": True},
        "PNG": {"compress_level": 6},
        "WEBP": {"quality": quality, "method": 4},
        "AVIF": {"quality": quality, "speed": 7, "max_threads": 2},
    }[form]
    picture.info.pop("comment", None)  # Pillow would write it again, and nobody sees that it is there.
    result = io.BytesIO()
    try:
        picture.save(result, form, **options, **extra)
    except (OSError, ValueError):
        if "exif" not in extra:
            raise
        extra.pop("exif")  # Some cameras write more details than the format allows.
        result = io.BytesIO()
        picture.save(result, form, **options, **extra)
    return result.getvalue()


def fit(picture: Image.Image, edge: int) -> Image.Image:
    if not edge or max(picture.size) <= edge:
        return picture
    scale = edge / max(picture.size)
    size = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
    return picture.resize(size, Image.Resampling.LANCZOS)


def on_paper(picture: Image.Image) -> Image.Image:
    """Put a see-through picture on white, for formats that cannot be see-through."""
    if picture.mode != "RGBA":
        return picture
    paper = Image.new("RGB", picture.size, "white")
    paper.paste(picture, mask=picture.getchannel("A"))
    return paper


def details_of(picture: Image.Image) -> bytes:
    """Return the EXIF details of a picture that stays as it is. Changed ones need picture_details.py."""
    exif = picture.getexif()
    return exif.tobytes() if exif else b""


def open_upright(path: str, edge: int = 0, *, details: bool = False
                 ) -> tuple[Image.Image, tuple[int, int], dict[str, Any]]:  # fmt: skip
    """Open a picture the right way up, as RGB or RGBA.

    With ``edge``, the longer side gets at most that long. Return the picture, its full
    size and what belongs into the new file: the colour profile and the details.
    """
    with open_plain(path) as file, Image.open(file, formats=FORMATS) as image:
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise Refused("large")
        if getattr(image, "n_frames", 1) > 1 and image.format not in STILL:
            raise Refused("moving")
        full = image.size
        if edge:
            scale = min(1.0, edge / max(full))
            image.draft("RGB", (round(full[0] * scale) * 2, round(full[1] * scale) * 2))
        profile = image.info.get("icc_profile") or b""
        turned = ImageOps.exif_transpose(image)
        extra: dict[str, Any] = {}
        if 0 < len(profile) <= MAX_KEPT_PROFILE and turned.mode != "CMYK":
            extra["icc_profile"] = profile
        if turned.size != image.size and turned.size == image.size[::-1]:
            full = full[::-1]
        if details and (kept := details_of(turned)):
            extra["exif"] = kept
        if turned.mode.startswith("I;16"):
            turned = turned.point(lambda value: value / 256).convert("L")
        see_through = turned.mode in {"RGBA", "LA", "PA", "La", "RGBa"} or "transparency" in turned.info
        picture = turned.convert("RGBA" if see_through else "RGB")
    picture.info.clear()  # Nothing else goes into the new file.
    return fit(picture, edge), full, extra


def write(
    path: str, name: str, quality: int, edge: int, limit: int, details: bool, square: bool = False
) -> bytes:
    """Return the picture in another format or size, turned the right way up."""
    form, may_see_through, longest = WRITERS[name]
    picture, _full, extra = open_upright(path, details=details)
    if square:  # The middle, as for the cover of a song.
        side = min(picture.size)
        left, top = (picture.width - side) // 2, (picture.height - side) // 2
        picture = picture.crop((left, top, left + side, top + side))
    picture = fit(picture if may_see_through else on_paper(picture), edge)
    if max(picture.size) > longest:
        raise Refused("large")
    data = encode(picture, form, quality, extra)
    while limit and len(data) > limit:
        if quality > 45:
            quality -= 10
        elif max(picture.size) * 0.8 >= SMALLEST_EDGE:
            picture = fit(picture, round(max(picture.size) * 0.8))
        elif extra:
            extra = {}
        else:
            raise Refused("target")
        data = encode(picture, form, quality, extra)
    return data


def grey(path: str, edge: int) -> bytes:
    """Return the width, the height and one byte for each pixel, for a program that must not open files itself."""
    picture, _full, _extra = open_upright(path, edge)
    plain = on_paper(picture).convert("L")
    return plain.width.to_bytes(4, "big") + plain.height.to_bytes(4, "big") + plain.tobytes()


def still(path: str, edge: int) -> bytes:
    """Return one picture as a plain JPG, also of a moving one, for a program that must not open files of strangers."""
    with open_plain(path) as file, Image.open(io.BytesIO(shrink(file, edge, square=False))) as image:
        result = io.BytesIO()
        on_paper(image.convert("RGBA")).save(result, "JPEG", quality=90)
        return result.getvalue()


def _plain(value: object, limit: int = 60) -> str:
    text = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value or "")
    return " ".join("".join(letter if letter.isprintable() else " " for letter in text[:500]).split())[:limit]


def _amount(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return 0.0
    return round(number, 6) if 0 < number < 1e9 else 0.0


def measure(path: str) -> bytes:
    """Return the size of a picture and a few of its details as JSON. The place where it was taken is only a yes."""
    base = ExifTags.Base
    with open_plain(path) as file, Image.open(file, formats=FORMATS) as image:
        width, height = image.size
        exif = image.getexif()
        if exif.get(base.Orientation) in {5, 6, 7, 8} and image.format != "HEIF":
            width, height = height, width
        inner = exif.get_ifd(ExifTags.IFD.Exif)
        speed = inner.get(base.ISOSpeedRatings)
        found = {
            "width": width, "height": height, "format": image.format, "moving": getattr(image, "n_frames", 1) > 1 and image.format not in STILL,
            "taken": _plain(inner.get(base.DateTimeOriginal) or exif.get(base.DateTime), 19),
            "camera": _plain(exif.get(base.Model)), "maker": _plain(exif.get(base.Make)),
            "lens": _plain(inner.get(base.LensModel)), "exposure": _amount(inner.get(base.ExposureTime)),
            "aperture": _amount(inner.get(base.FNumber)), "focal": _amount(inner.get(base.FocalLength)),
            "speed": _amount(speed[0] if isinstance(speed, tuple) and speed else speed),
            "place": bool(exif.get_ifd(ExifTags.IFD.GPSInfo)),
        }  # fmt: skip
    return json.dumps(found).encode()


def do(task: dict[str, Any]) -> bytes:
    if task.get("do") == "measure":
        return measure(task["path"])
    if task.get("do") == "grey":
        return grey(task["path"], int(task["edge"]))
    if task.get("do") == "still":
        return still(task["path"], int(task["edge"]))
    if task.get("do") == "write":
        return write(task["path"], task["format"], int(task["quality"]), int(task["edge"]),
                     int(task["limit"]), bool(task["details"]), bool(task.get("square")))  # fmt: skip
    with open_plain(task["path"]) as file:
        return shrink(file, int(task["edge"]), bool(task["square"]))


def serve(do: Callable[[dict[str, Any]], bytes], file: int = 0) -> None:
    """Answer questions until there are no more. ``file`` is how large a file may be that this process writes."""
    try:
        import pillow_heif

        pillow_heif.register_heif_opener(thumbnails=False)
        FORMATS.append("HEIF")
    except ImportError:
        pass
    limit_resources(int(sys.argv[1]), file)
    Image.MAX_IMAGE_PIXELS = None  # Checked above.
    warnings.simplefilter("ignore")
    for line in sys.stdin.buffer:
        task = json.loads(line)
        try:
            answer = do(task)
        except Refused as exc:
            answer = f"?{exc}".encode()
        except (Exception, MemoryError):  # The file is broken. The parent only needs to know that.
            answer = b""
        if len(answer) > MAX_ANSWER:
            answer = b"?large"
        sys.stdout.buffer.write(len(answer).to_bytes(4, "big") + answer)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    serve(do)
