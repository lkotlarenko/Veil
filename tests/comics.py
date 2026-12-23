# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example comics and books, all made here."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tests.files import picture
from tests.helpers import finish
from veil.addons.folio.addon import FolioAddon
from veil.app import Application

API = "/api/addons/folio/"
UPRIGHT, WIDE = (60, 90), (120, 90)


def folio_of(app: Application) -> FolioAddon:
    addon = app.addons.addons["folio"]
    assert isinstance(addon, FolioAddon)
    return addon


def info(**texts: str) -> bytes:
    """A ComicInfo.xml."""
    parts = "".join(f"<{name}>{text}</{name}>" for name, text in texts.items())
    return f'<?xml version="1.0" encoding="utf-8"?><ComicInfo>{parts}</ComicInfo>'.encode()


def cbz(
    path: Path,
    pages: Sequence[tuple[int, int]] = (UPRIGHT,) * 3,
    details: bytes = b"",
    more: Mapping[str, bytes] | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for number, size in enumerate(pages, start=1):  # Without zeros, to see whether 10 comes after 9.
            archive.writestr(f"pages/{number}.png", picture(number, *size))
        if details:
            archive.writestr("ComicInfo.xml", details)
        for name, data in (more or {}).items():
            archive.writestr(name, data)
    return path


def pdf(path: Path, pages: int = 3, title: str = "") -> Path:
    """A plain PDF with a rectangle on each page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kids = " ".join(f"{4 + 2 * number} 0 R" for number in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        f"<< /Title ({title}) /Author (A. Writer) >>".encode(),
    ]
    for number in range(pages):
        drawing = f"0.{number + 1} 0.2 0.7 rg 50 50 200 {100 + number * 50} re f".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents {5 + 2 * number} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(drawing), drawing))
    out = io.BytesIO(b"%PDF-1.4\n")
    out.seek(0, io.SEEK_END)
    places = []
    for number, body in enumerate(objects, start=1):
        places.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % place for place in places))
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R /Info 3 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, start)
    )
    path.write_bytes(out.getvalue())
    return path


def pictures(folder: Path, count: int = 3) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, count + 1):
        (folder / f"{number}.png").write_bytes(picture(number, *UPRIGHT))
    return folder


def choose(folio: FolioAddon, *folders: Path) -> dict[str, Any]:
    """Let Folio use these folders and wait until it knows everything in them."""
    folio.context.settings.set("folders", [str(folder) for folder in folders])
    return scan(folio)


def scan(folio: FolioAddon) -> dict[str, Any]:
    job = finish(folio.context._jobs, folio.desk.start_scan()["id"])
    assert job.state == "succeeded", job.error
    return job.result


def works(folio: FolioAddon, **options: Any) -> dict[str, dict[str, Any]]:
    """The library by title."""
    return {item["title"]: item for item in folio.desk.library.find(**options)["items"]}


def chapters(folio: FolioAddon, title: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = folio.desk.library.show(works(folio)[title]["id"])["list"]
    return found
