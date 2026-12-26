# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts texts, lines and pictures onto the pages of a PDF. Only the locked-in helper uses this.

Each text gets the fonts of this computer that know its letters, and only the letters in use go into the file. Scripts
whose letters change with their neighbours, such as Arabic and Hindi, are drawn as sharp pictures, because PDFium only
sets one letter after the other.
"""

from __future__ import annotations

import ctypes
import io
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageDraw, ImageFont

from veil.core.media import fonts

# Hebrew to Arabic, India to Myanmar, Khmer and Mongolian, and the older forms of Arabic letters.
COMPLEX = re.compile(r"[\u0590-\u08ff\u0900-\u109f\u1780-\u18af\ufb1d-\ufdff\ufe70-\ufefc]")
RIGHT = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
EMOJI = re.compile(
    r"((?:[\U0001f1e6-\U0001f1ff]{2}|[\U0001f000-\U0001faff]|[\u203c-\u3299]\ufe0f)(?:[\ufe0f\u20e3\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f]|\u200d.)*)"
)
STRONG = re.compile(r"[^\W\d_]")
DOTS = 400 / 72  # For each point of a script that is drawn.
_STANDARD = {"sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"), "serif": ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"),
             "mono": ("Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique")}  # fmt: skip
Matrix = tuple[float, float, float, float, float, float]
Colour = tuple[int, int, int, int]


def colour(code: str, opacity: float = 1.0) -> Colour:
    return int(code[:2], 16), int(code[2:4], 16), int(code[4:6], 16), max(0, min(255, round(opacity * 255)))


def turned(x: float, y: float, degrees: float) -> Matrix:
    """Turn to the left around a point that becomes the origin."""
    angle = math.radians(degrees)
    return math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle), x, y


@dataclass(frozen=True)
class Face:
    kind: str = "sans"
    bold: bool = False
    italic: bool = False


@dataclass(frozen=True)
class Piece:
    """A part of a text that one font can show. ``width`` is for letters of the size 1."""

    text: str
    place: str
    width: float
    drawn: bool = False


_EMOJI = "emoji"  # Instead of a place.


class Pen:
    """Writes into one PDF. The fonts stay open until the file is saved."""

    def __init__(self, document: pdfium.PdfDocument) -> None:
        self._document = document
        self._faces: dict[Face, list[fonts.Letters]] = {}
        self._letters: dict[str, fonts.Letters] = {}
        self._fonts: dict[str, tuple[raw.FPDF_FONT, object]] = {}
        self._pieces: dict[tuple[str, Face], tuple[Piece, ...]] = {}
        self._coloured = fonts.coloured()
        self.missing: set[str] = set()  # Letters that no font of this computer has.

    def close(self) -> None:
        for font, _ in self._fonts.values():
            raw.FPDFFont_Close(font)
        self._fonts.clear()

    # --- Choosing fonts ---

    def _choices(self, face: Face) -> list[fonts.Letters]:
        if face not in self._faces:
            found = []
            for place in fonts.places_for(face.kind, face.bold, face.italic):
                if place not in self._letters:
                    try:
                        self._letters[place] = fonts.Letters(place)
                    except fonts.MissingLetters:
                        continue
                found.append(self._letters[place])
            self._faces[face] = found
        return self._faces[face]

    def pieces(self, text: str, face: Face) -> tuple[Piece, ...]:
        """Split a text into parts that each have one font."""
        key = text, face
        if key not in self._pieces:
            if len(self._pieces) > 20_000:
                self._pieces.clear()
            self._pieces[key] = tuple(self._split(text, face))
        return self._pieces[key]

    def _split(self, text: str, face: Face) -> Iterator[Piece]:
        for at, part in enumerate(EMOJI.split(text)):
            if at % 2 and self._coloured:
                font, size = self._coloured
                yield Piece(part, _EMOJI, font.getlength(part) / size, True)
            elif part:
                yield from self._written(part.replace("\ufe0f", ""), face)

    def _written(self, text: str, face: Face) -> Iterator[Piece]:
        choices = self._choices(face)
        if COMPLEX.search(text) and (place := self._shaping(text, choices)):
            # Otherwise, a space at the end would stand on the left side of Arabic words.
            words = text.rstrip()
            shaped = _shaped(place, 1000)
            yield Piece(words, place, shaped.getlength(words) / 1000, True)
            if rest := text[len(words) :]:
                yield Piece(rest, place, shaped.getlength(" ") * len(rest) / 1000, True)
            return
        parts: list[tuple[fonts.Letters | None, str]] = []
        for letter in text:
            last = parts[-1][0] if parts else None
            if last is not None and last.has(letter) and (letter.isspace() or last is choices[0]):
                font: fonts.Letters | None = last
            else:
                font = next((item for item in choices if item.has(letter)), None) or self._script(letter)
            if font is None and ord(letter) > 0xFF:
                self.missing.add(letter)
                letter = "?"
                font = choices[0] if choices else None
            if parts and font is last:
                parts[-1] = last, parts[-1][1] + letter
            else:
                parts.append((font, letter))
        for font, words in parts:
            if font is None:  # This computer has none of the fonts.
                name = _STANDARD[face.kind][face.bold + 2 * face.italic]
                yield Piece(words, f"={name}", self._standard_width(f"={name}", words))
            else:
                yield Piece(words, font.place, font.width(words))

    def _script(self, letter: str) -> fonts.Letters | None:
        place = fonts.place_for_script(letter)
        if not place:
            return None
        if place not in self._letters:
            self._letters[place] = fonts.Letters(place)
        return self._letters[place] if self._letters[place].has(letter) else None

    def _shaping(self, text: str, choices: list[fonts.Letters]) -> str:
        letters = {letter for letter in text if not letter.isspace() and letter.isprintable()}
        more = [font for letter in letters if COMPLEX.match(letter) and (font := self._script(letter))]
        return next((font.place for font in [*choices, *more] if all(map(font.has, letters))), "")

    def _standard_width(self, place: str, words: str) -> float:
        width = ctypes.c_float()
        total = 0.0
        for letter in words:
            known = raw.FPDFFont_GetGlyphWidth(self._font(place), ord(letter), 1000, width)
            total += width.value / 1000 if known else 0.5
        return total

    def width(self, text: str, face: Face, size: float) -> float:
        return sum(piece.width for piece in self.pieces(text, face)) * size

    def _font(self, place: str) -> raw.FPDF_FONT:
        if place not in self._fonts:
            data: object = None
            if place.startswith("="):
                font = raw.FPDFText_LoadStandardFont(self._document, place[1:].encode())
            else:
                content = Path(place).read_bytes()
                data = (ctypes.c_uint8 * len(content)).from_buffer_copy(content)
                font = raw.FPDFText_LoadFont(self._document, data, len(content), raw.FPDF_FONT_TRUETYPE, True)
            if not font:
                raise ValueError("font")
            self._fonts[place] = font, data
        return self._fonts[place][0]

    # --- Drawing. Every place is counted from the lower left corner of ``at``. ---

    def text(self, page: pdfium.PdfPage, words: str, x: float, y: float, size: float, face: Face, ink: Colour, at: Matrix = (1, 0, 0, 1, 0, 0)) -> float:  # fmt: skip
        """Write a line that begins at x and stands on y. Return where it ends."""
        for piece in self.pieces(words, face):
            if piece.text.strip():
                if piece.drawn:
                    self._draw_shaped(page, piece, x, y, size, ink, at)
                else:
                    self._write(page, piece, x, y, size, ink, at)
            x += piece.width * size
        return x

    def _write(self, page: pdfium.PdfPage, piece: Piece, x: float, y: float, size: float, ink: Colour, at: Matrix) -> None:  # fmt: skip
        item = raw.FPDFPageObj_CreateTextObj(self._document, self._font(piece.place), size)
        words = (piece.text + "\0").encode("utf-16-le", "replace")
        if not raw.FPDFText_SetText(
            item, ctypes.cast(ctypes.create_string_buffer(words), raw.FPDF_WIDESTRING)
        ):
            raw.FPDFPageObj_Destroy(item)
            return
        raw.FPDFPageObj_SetFillColor(item, *ink)
        self._place(page, item, (1, 0, 0, 1, x, y), at)

    def _draw_shaped(self, page: pdfium.PdfPage, piece: Piece, x: float, y: float, size: float, ink: Colour, at: Matrix) -> None:  # fmt: skip
        if piece.place == _EMOJI:
            self._draw_emoji(page, piece, x, y, size, ink[3], at)
            return
        dots = min(DOTS, 4000 / max(size, piece.width * size))
        font = _shaped(piece.place, size * dots)
        left, top, right, bottom = font.getbbox(piece.text, anchor="ls")
        wide, high = math.ceil(right - left) + 4, math.ceil(bottom - top) + 4
        if wide * high > 40_000_000:
            return
        mask = Image.new("L", (wide, high))
        ImageDraw.Draw(mask).text((2 - left, 2 - top), piece.text, 255, font=font, anchor="ls")
        picture = Image.new("RGBA", mask.size, ink[:3])
        picture.putalpha(mask.point(lambda value: value * ink[3] // 255))
        place = x + (left - 2) / dots, y - (bottom + 2) / dots, wide / dots, high / dots
        self.picture(page, picture, *place, at)

    def _draw_emoji(self, page: pdfium.PdfPage, piece: Piece, x: float, y: float, size: float, opacity: int, at: Matrix) -> None:  # fmt: skip
        if self._coloured is None:
            return
        font, dots = self._coloured
        left, top, right, bottom = map(math.floor, font.getbbox(piece.text, anchor="ls"))
        if right <= left or bottom <= top:
            return
        picture = Image.new("RGBA", (right - left + 1, bottom - top + 1))
        ImageDraw.Draw(picture).text(
            (-left, -top), piece.text, (0, 0, 0), font=font, anchor="ls", embedded_color=True
        )
        if opacity < 255:
            picture.putalpha(picture.getchannel("A").point(lambda value: value * opacity // 255))
        scale = size / dots
        self.picture(page, picture, x + left * scale, y - bottom * scale, picture.width * scale, picture.height * scale, at)  # fmt: skip

    def picture(self, page: pdfium.PdfPage, picture: Image.Image | bytes, x: float, y: float, wide: float, high: float, at: Matrix = (1, 0, 0, 1, 0, 0)) -> None:  # fmt: skip
        """Put a picture onto the page. The bytes of a JPEG go into the file as they are."""
        image = pdfium.PdfImage.new(self._document)
        if isinstance(picture, bytes):
            image.load_jpeg(io.BytesIO(picture), inline=True)
        else:
            bitmap = pdfium.PdfBitmap.from_pil(picture)
            image.set_bitmap(bitmap)
            bitmap.close()
        for matrix in ((wide, 0, 0, high, x, y), at):
            raw.FPDFPageObj_Transform(image, *matrix)
        page.insert_obj(image)  # This way, the page owns it. Otherwise, it would be gone too early.

    def shape(self, page: pdfium.PdfPage, points: Sequence[Sequence[float]], fill: Colour | None = None, line: Colour | None = None, width: float = 1, closed: bool = True, at: Matrix = (1, 0, 0, 1, 0, 0), *, over: bool = False) -> None:  # fmt: skip
        """Draw along points. One with six numbers is a curve with its two handles. ``over`` keeps the text below visible."""
        path = raw.FPDFPageObj_CreateNewPath(*points[0][:2])
        for point in points[1:]:
            (raw.FPDFPath_BezierTo if len(point) == 6 else raw.FPDFPath_LineTo)(path, *point)
        if closed:
            raw.FPDFPath_Close(path)
        raw.FPDFPath_SetDrawMode(
            path, raw.FPDF_FILLMODE_WINDING if fill else raw.FPDF_FILLMODE_NONE, line is not None
        )
        if fill:
            raw.FPDFPageObj_SetFillColor(path, *fill)
        if line:
            raw.FPDFPageObj_SetStrokeColor(path, *line)
            raw.FPDFPageObj_SetStrokeWidth(path, width)
            raw.FPDFPageObj_SetLineCap(path, raw.FPDF_LINECAP_ROUND)
            raw.FPDFPageObj_SetLineJoin(path, raw.FPDF_LINEJOIN_ROUND)
        if over:
            raw.FPDFPageObj_SetBlendMode(path, b"Multiply")
        self._place(page, path, (1, 0, 0, 1, 0, 0), at)

    def box(self, page: pdfium.PdfPage, x: float, y: float, wide: float, high: float, fill: Colour | None = None, line: Colour | None = None, width: float = 1) -> None:  # fmt: skip
        self.shape(page, [(x, y), (x + wide, y), (x + wide, y + high), (x, y + high)], fill, line, width)

    @staticmethod
    def _place(page: pdfium.PdfPage, item: raw.FPDF_PAGEOBJECT, own: Matrix, at: Matrix) -> None:
        raw.FPDFPageObj_Transform(item, *own)
        raw.FPDFPageObj_Transform(item, *at)
        raw.FPDFPage_InsertObject(page, item)

    @staticmethod
    def link(page: pdfium.PdfPage, address: str, x: float, y: float, wide: float, high: float) -> None:
        note = raw.FPDFPage_CreateAnnot(page, raw.FPDF_ANNOT_LINK)
        if not note:
            return
        raw.FPDFAnnot_SetRect(note, raw.FS_RECTF(left=x, bottom=y, right=x + wide, top=y + high))
        raw.FPDFAnnot_SetBorder(note, 0, 0, 0)
        raw.FPDFAnnot_SetURI(note, address.encode("ascii", "ignore"))
        raw.FPDFPage_CloseAnnot(note)


def ellipse(x: float, y: float, wide: float, high: float) -> list[tuple[float, ...]]:
    """The points around an ellipse that fills a box."""
    a, b = wide / 2, high / 2
    p, q = x + a, y + b
    k = 0.5523
    return [
        (p + a, q), (p + a, q + k * b, p + k * a, q + b, p, q + b), (p - k * a, q + b, p - a, q + k * b, p - a, q),
        (p - a, q - k * b, p - k * a, q - b, p, q - b), (p + k * a, q - b, p + a, q - k * b, p + a, q),
    ]  # fmt: skip


def _shaped(place: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(place, size)
