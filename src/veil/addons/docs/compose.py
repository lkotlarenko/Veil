# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts texts, pictures, drawings and shapes onto the pages of a PDF, and fills in its forms. Only the locked-in helper uses this.

A thing on a page has a box with its left upper corner, its size and how far it is turned to the right, in points and as
somebody sees the page. The page itself may be turned and may begin anywhere, so each one has a matrix from there.
"""

from __future__ import annotations

import ctypes
import io
import math
from itertools import pairwise
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

from veil.addons.docs.letters import RIGHT, STRONG, Face, Matrix, Pen, colour, ellipse
from veil.core.media.picture_worker import FORMATS, MAX_PIXELS, Refused, open_plain

LEADING = 1.25
_KINDS = {
    raw.FPDF_FORMFIELD_TEXTFIELD: "text", raw.FPDF_FORMFIELD_CHECKBOX: "check", raw.FPDF_FORMFIELD_RADIOBUTTON: "radio",
    raw.FPDF_FORMFIELD_COMBOBOX: "choice", raw.FPDF_FORMFIELD_LISTBOX: "list",
}  # fmt: skip
_READ_ONLY, _MULTILINE, _PASSWORD = 1, 1 << 12, 1 << 13
MAX_FIELDS = 5000
MAX_VALUE = 20_000


# --- Things on pages ---


def view(page: pdfium.PdfPage) -> Matrix:
    """From a place as somebody sees it, counted from the upper left corner with y upwards, to one of the page."""
    left, bottom, right, top = page.get_cropbox()
    return {
        0: (1.0, 0.0, 0.0, 1.0, left, top),
        90: (0.0, 1.0, -1.0, 0.0, left, bottom),
        180: (-1.0, 0.0, 0.0, -1.0, right, bottom),
        270: (0.0, -1.0, 1.0, 0.0, right, top),
    }[page.get_rotation() % 360]


def times(first: Matrix, then: Matrix) -> Matrix:
    a, b, c, d, e, f = first
    p, q, r, s, t, u = then
    return a * p + b * r, a * q + b * s, c * p + d * r, c * q + d * s, e * p + f * r + t, e * q + f * s + u


def put(pen: Pen, page: pdfium.PdfPage, items: list[dict[str, Any]], pictures: dict[str, str]) -> None:
    seen = view(page)
    for item in items:
        wide, high = float(item["w"]), float(item["h"])
        angle = math.radians(-float(item.get("r", 0)))
        # The middle of the box stays where it is. Inside, the origin is the lower left corner.
        turn = (math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle), item["x"] + wide / 2, -(item["y"] + high / 2))  # fmt: skip
        at = times(times((1, 0, 0, 1, -wide / 2, -high / 2), turn), seen)
        _DRAW[item["k"]](pen, page, item, wide, high, at, pictures)
    page.gen_content()


def _text(pen: Pen, page: pdfium.PdfPage, item: dict[str, Any], wide: float, high: float, at: Matrix, _pictures: dict[str, str]) -> None:  # fmt: skip
    face = Face(item.get("face", "sans"), bool(item.get("b")), bool(item.get("i")))
    size, ink = float(item["size"]), colour(item["c"], float(item.get("o", 1)))
    if item.get("fill"):
        pen.shape(page, _corners(wide, high), colour(item["fill"]), at=at)
    first = STRONG.search(item["text"])
    usual = "right" if first and RIGHT.match(first[0]) else "left"
    top = high - size * 0.98
    for line in item["text"].split("\n"):
        for words in broken(pen, line, face, size, wide):
            left = (wide - pen.width(words, face, size)) * {"center": 0.5, "right": 1.0}.get(
                item.get("al") or usual, 0.0
            )
            pen.text(page, words, left, top, size, face, ink, at)
            top -= size * LEADING


def broken(pen: Pen, line: str, face: Face, size: float, wide: float) -> list[str]:
    """Divide a line at its spaces, and a long word anywhere."""
    lines, now = [], ""
    for word in line.split(" "):
        longer = f"{now} {word}" if now else word
        if pen.width(longer, face, size) <= wide + 0.01:
            now = longer
            continue
        if now:
            lines.append(now)
        now = word
        while len(now) > 1 and pen.width(now, face, size) > wide + 0.01:
            fits = 1
            while fits < len(now) and pen.width(now[: fits + 1], face, size) <= wide:
                fits += 1
            lines.append(now[:fits])
            now = now[fits:]
    return [*lines, now]


def _picture(pen: Pen, page: pdfium.PdfPage, item: dict[str, Any], wide: float, high: float, at: Matrix, pictures: dict[str, str]) -> None:  # fmt: skip
    if (place := pictures.get(item["src"])) is None:
        return
    with open_plain(place) as file:
        data = file.read()
    with Image.open(io.BytesIO(data), formats=FORMATS) as image:
        if image.width * image.height > MAX_PIXELS:
            raise Refused("large")
        opacity = float(item.get("o", 1))
        if image.format == "JPEG" and image.mode in {"L", "RGB"} and opacity == 1:
            pen.picture(page, data, 0, 0, wide, high, at)
            return
        content = image.convert("RGBA")
    if opacity < 1:
        content.putalpha(content.getchannel("A").point(lambda value: round(value * opacity)))
    pen.picture(page, content, 0, 0, wide, high, at)


def _ink(pen: Pen, page: pdfium.PdfPage, item: dict[str, Any], wide: float, high: float, at: Matrix, _pictures: dict[str, str]) -> None:  # fmt: skip
    """Lines that somebody drew. Their points are parts of the box."""
    line, width = colour(item["c"], float(item.get("o", 1))), float(item["width"])
    for stroke in item["lines"]:
        points = [(x * wide, (1 - y) * high) for x, y in stroke]
        if len(points) == 1:
            points.append((points[0][0] + 0.01, points[0][1]))
        pen.shape(page, smooth(points), None, line, width, False, at)


def smooth(points: list[tuple[float, float]]) -> list[tuple[float, ...]]:
    """Round curves through the middles between the points, as the page draws them too."""
    if len(points) < 3:
        return list(points)
    found: list[tuple[float, ...]] = [points[0]]
    before = points[0]
    for (x, y), (after_x, after_y) in pairwise(points[1:]):
        end = (x + after_x) / 2, (y + after_y) / 2
        # A curve with one handle, written with two of them.
        found.append((before[0] + (x - before[0]) * 2 / 3, before[1] + (y - before[1]) * 2 / 3, end[0] + (x - end[0]) * 2 / 3, end[1] + (y - end[1]) * 2 / 3, *end))  # fmt: skip
        before = end
    return [*found, points[-1]]


def _mark(pen: Pen, page: pdfium.PdfPage, item: dict[str, Any], wide: float, high: float, at: Matrix, _pictures: dict[str, str]) -> None:  # fmt: skip
    pen.shape(page, _corners(wide, high), colour(item["c"]), at=at, over=True)


def _corners(wide: float, high: float) -> list[tuple[float, float]]:
    return [(0, 0), (wide, 0), (wide, high), (0, high)]


def _shape(pen: Pen, page: pdfium.PdfPage, item: dict[str, Any], wide: float, high: float, at: Matrix, _pictures: dict[str, str]) -> None:  # fmt: skip
    opacity, width = float(item.get("o", 1)), float(item.get("width", 0))
    line = colour(item["c"], opacity) if width else None
    fill = colour(item["fill"], opacity) if item.get("fill") else None
    if item["f"] in {"line", "arrow"}:
        middle = high / 2
        shaft = wide - (width * 2 if item["f"] == "arrow" else 0)
        pen.shape(page, [(0, middle), (max(0.0, shaft), middle)], None, line, width, False, at)
        if item["f"] == "arrow":
            head = max(6.0, width * 4)
            pen.shape(page, [(wide, middle), (wide - head, middle + head * 0.45), (wide - head, middle - head * 0.45)], line, None, at=at)  # fmt: skip
        return
    if fill is None and line is None:
        return
    points = _corners(wide, high) if item["f"] == "rect" else ellipse(0, 0, wide, high)
    pen.shape(page, points, fill, line, width, True, at)


_DRAW = {"text": _text, "image": _picture, "ink": _ink, "mark": _mark, "shape": _shape}


# --- Forms ---


def fields(document: pdfium.PdfDocument) -> list[dict[str, Any]]:
    """The fields that somebody can fill in, with their places as somebody sees the page."""
    if document.get_formtype() not in {raw.FORMTYPE_ACRO_FORM, raw.FORMTYPE_XFA_FOREGROUND}:
        return []
    document.init_forms()
    form = document.formenv
    found: list[dict[str, Any]] = []
    for at in range(len(document)):
        page = document[at]
        a, b, c, d, e, f = view(page)
        for number in range(raw.FPDFPage_GetAnnotCount(page)):
            note = raw.FPDFPage_GetAnnot(page, number)
            try:
                kind = _KINDS.get(raw.FPDFAnnot_GetFormFieldType(form, note))
                flags = raw.FPDFAnnot_GetFormFieldFlags(form, note)
                if kind is None or flags & _READ_ONLY or len(found) >= MAX_FIELDS:
                    continue
                box = raw.FS_RECTF()
                raw.FPDFAnnot_GetRect(note, box)
                # The way back: the matrix only turns and moves, so its transpose undoes it.
                corners = [((x - e) * a + (y - f) * b, -((x - e) * c + (y - f) * d)) for x, y in ((box.left, box.top), (box.right, box.bottom))]  # fmt: skip
                (x, y), (right, low) = (
                    map(min, zip(*corners, strict=True)),
                    map(max, zip(*corners, strict=True)),
                )
                field = {"id": f"{at}-{number}", "page": at, "kind": kind, "x": x, "y": y, "w": right - x, "h": low - y,
                         "name": _words(raw.FPDFAnnot_GetFormFieldName, form, note), "label": _words(raw.FPDFAnnot_GetFormFieldAlternateName, form, note)}  # fmt: skip
                if kind in {"check", "radio"}:
                    field["value"] = bool(raw.FPDFAnnot_IsChecked(form, note))
                else:
                    field["value"] = _words(raw.FPDFAnnot_GetFormFieldValue, form, note)
                if kind == "text" and flags & _MULTILINE:
                    field["long"] = True
                if kind == "text" and flags & _PASSWORD:
                    field["secret"] = True
                if kind in {"choice", "list"}:
                    field["options"] = [_words(raw.FPDFAnnot_GetOptionLabel, form, note, option) for option in range(min(500, raw.FPDFAnnot_GetOptionCount(form, note)))]  # fmt: skip
                found.append(field)
            finally:
                raw.FPDFPage_CloseAnnot(note)
        page.close()
    return found


def _words(ask: Any, *about: Any) -> str:
    """Texts come in two steps: first their length, then their letters."""
    size = min(ask(*about, None, 0), 2 * MAX_VALUE)
    if size <= 2:
        return ""
    buffer = (ctypes.c_ushort * (size // 2 + 1))()
    ask(*about, buffer, size)
    return bytes(buffer)[: size - 2].decode("utf-16-le", "replace").replace("\r\n", "\n").replace("\r", "\n")


def fill(document: pdfium.PdfDocument, values: dict[str, Any]) -> None:
    """Write values into fields as a person would, so that the form works out how they look."""
    document.init_forms()
    form = document.formenv
    pages: dict[int, list[tuple[int, Any]]] = {}
    for key, value in values.items():
        first, _, second = key.partition("-")
        pages.setdefault(int(first), []).append((int(second), value))
    for at, wanted in pages.items():
        if not 0 <= at < len(document):
            raise Refused("missing")
        page = document[at]
        for number, value in wanted:
            note = raw.FPDFPage_GetAnnot(page, number)
            if not note:
                continue
            try:
                _fill(form, page, note, value)
            finally:
                raw.FORM_ForceToKillFocus(form)
                raw.FPDFPage_CloseAnnot(note)
        page.close()


def _fill(form: Any, page: pdfium.PdfPage, note: Any, value: Any) -> None:
    kind = _KINDS.get(raw.FPDFAnnot_GetFormFieldType(form, note))
    if kind is None or raw.FPDFAnnot_GetFormFieldFlags(form, note) & _READ_ONLY:
        return
    if kind in {"check", "radio"}:
        if bool(raw.FPDFAnnot_IsChecked(form, note)) != bool(value):
            box = raw.FS_RECTF()
            raw.FPDFAnnot_GetRect(note, box)
            middle = (box.left + box.right) / 2, (box.top + box.bottom) / 2
            raw.FORM_OnMouseMove(form, page, 0, *middle)
            raw.FORM_OnLButtonDown(form, page, 0, *middle)
            raw.FORM_OnLButtonUp(form, page, 0, *middle)
        return
    raw.FORM_SetFocusedAnnot(form, note)
    words = str(value)[:MAX_VALUE]
    if kind in {"choice", "list"}:
        labels = [_words(raw.FPDFAnnot_GetOptionLabel, form, note, option) for option in range(min(500, raw.FPDFAnnot_GetOptionCount(form, note)))]  # fmt: skip
        if words in labels:
            raw.FORM_SetIndexSelected(form, page, labels.index(words), True)
            return
        if kind == "list":
            return
    raw.FORM_SelectAllText(form, page)
    data = ctypes.create_string_buffer((words.replace("\n", "\r") + "\0").encode("utf-16-le", "replace"))
    raw.FORM_ReplaceSelection(form, page, ctypes.cast(data, raw.FPDF_WIDESTRING))


def compose(
    out: Path, source: str, pages: list[dict[str, Any]], pictures: dict[str, str], save: Any
) -> set[str]:
    """Draw everything onto the pages of a PDF that already has them in the right order."""
    from veil.core.pdf.pdf_worker import opened

    with opened(source) as document:
        pen = Pen(document)
        try:
            for at, page in enumerate(pages):
                if page["items"]:
                    sheet = document[at]
                    put(pen, sheet, page["items"], pictures)
                    sheet.close()
            save(document, str(out))
            return pen.missing
        finally:
            pen.close()
