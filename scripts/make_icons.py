#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes the logo as the icon files that installers need: ``make_icons.py FOLDER [ico|icns|png|web]``."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from veil.desktop import logo  # noqa: E402 - needs the path above

ICO = (16, 24, 32, 48, 64, 128, 256)
PNG = (16, 24, 32, 48, 64, 128, 256, 512)
# The names that macOS gives to PNG pictures of these sizes. The second one is for sharp screens.
ICNS = ((b"ic11", 32), (b"ic12", 64), (b"ic07", 128), (b"ic08", 256), (b"ic13", 256), (b"ic09", 512), (b"ic14", 512), (b"ic10", 1024))  # fmt: skip
WEB = {
    "icon-192": (192, 0.0),
    "icon-512": (512, 0.0),
    "maskable-192": (192, 0.12),
    "maskable-512": (512, 0.12),
    "touch-180": (180, 0.12),
}
MAC_MARGIN = 0.1  # Icons in the Dock have some air around them.


def ico() -> bytes:
    pictures = [logo.png(size, logo.draw(size)) for size in ICO]
    place = 6 + 16 * len(pictures)
    header = struct.pack("<HHH", 0, 1, len(pictures))
    for size, picture in zip(ICO, pictures, strict=True):
        header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(picture), place)
        place += len(picture)
    return header + b"".join(pictures)


def icns() -> bytes:
    pictures = {
        size: logo.png(size, logo.draw(size, margin=MAC_MARGIN)) for size in {size for _, size in ICNS}
    }
    content = b"".join(
        name + struct.pack(">I", len(pictures[size]) + 8) + pictures[size] for name, size in ICNS
    )
    return b"icns" + struct.pack(">I", len(content) + 8) + content


def write(folder: Path, kinds: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if "ico" in kinds:
        (folder / "veil.ico").write_bytes(ico())
    if "icns" in kinds:
        (folder / "veil.icns").write_bytes(icns())
    if "png" in kinds:
        for size in PNG:
            (folder / f"veil-{size}.png").write_bytes(logo.png(size, logo.draw(size)))

    if "web" in kinds:  # They are part of the repository, in src/veil/web/static/icons.
        for name, (size, margin) in WEB.items():
            picture = logo.draw(size, margin=margin, full=margin > 0)
            (folder / f"{name}.png").write_bytes(logo.png(size, picture))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    write(Path(sys.argv[1]), sys.argv[2:] or ["ico", "icns", "png"])
