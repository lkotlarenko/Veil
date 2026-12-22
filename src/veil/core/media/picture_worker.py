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
from typing import Any

from PIL import Image, ImageOps

FORMATS = ["JPEG", "PNG", "GIF", "WEBP", "BMP", "AVIF"]
MAX_PIXELS = 120_000_000
MAX_PROFILE = 16 * 1024
MAX_KEPT_PROFILE = 1024 * 1024
SMALLEST_EDGE = 320
# Name, whether it can be see-through, and the longest side.
WRITERS = {"jpg": ("JPEG", False, 65500), "png": ("PNG", True, 65500), "webp": ("WEBP", True, 16383),
           "avif": ("AVIF", True, 16383)}  # fmt: skip


def limit_resources(memory: int) -> None:
    """Let the system end this process if a picture needs too much. Windows does this from outside."""
    if sys.platform == "win32":
        return
    import resource

    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(kind, (value, value))
        except (OSError, ValueError):
            pass  # macOS does not support every limit.


def shrink(path: str, edge: int, square: bool) -> bytes:
    """Return a WebP. ``edge`` is the shorter side for tiles and the longer one for viewing."""
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as file, Image.open(file, formats=FORMATS) as image:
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


def write(path: str, name: str, quality: int, edge: int, limit: int, details: bool) -> bytes:
    """Return the picture in another format or size, turned the right way up."""
    form, may_see_through, longest = WRITERS[name]
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as file, Image.open(file, formats=FORMATS) as image:
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise Refused("large")
        if getattr(image, "n_frames", 1) > 1 and image.format != "HEIF":
            raise Refused("moving")
        profile = image.info.get("icc_profile") or b""
        turned = ImageOps.exif_transpose(image)
        extra: dict[str, Any] = {}
        if 0 < len(profile) <= MAX_KEPT_PROFILE and turned.mode != "CMYK":
            extra["icc_profile"] = profile
        exif = turned.getexif() if details else None
        if exif:
            extra["exif"] = exif.tobytes()
        if turned.mode.startswith("I;16"):
            turned = turned.point(lambda value: value / 256).convert("L")
        see_through = turned.mode in {"RGBA", "LA", "PA", "La", "RGBa"} or "transparency" in turned.info
        picture = turned.convert("RGBA" if see_through else "RGB")
        if see_through and not may_see_through:
            paper = Image.new("RGB", picture.size, "white")
            paper.paste(picture, mask=picture.getchannel("A"))
            picture = paper
    picture.info.clear()  # Nothing else goes into the new file.
    picture = fit(picture, edge)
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


def do(task: dict[str, Any]) -> bytes:
    if task.get("do") == "write":
        return write(task["path"], task["format"], int(task["quality"]), int(task["edge"]),
                     int(task["limit"]), bool(task["details"]))  # fmt: skip
    return shrink(task["path"], int(task["edge"]), bool(task["square"]))


def main() -> None:
    try:
        import pillow_heif

        pillow_heif.register_heif_opener(thumbnails=False)
        FORMATS.append("HEIF")
    except ImportError:
        pass
    limit_resources(int(sys.argv[1]))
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
        sys.stdout.buffer.write(len(answer).to_bytes(4, "big") + answer)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
