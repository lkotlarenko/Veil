# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads and writes what pictures say about themselves. Only used in helper processes, see picture_worker.py.

Details of the original only get into a changed picture by name. So nothing that shows or describes the old
picture is carried over by accident, such as the small copies and private notes of cameras.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from xml.etree import ElementTree

from PIL import ExifTags, Image
from PIL.PngImagePlugin import PngInfo

from veil.core.i18n import N, t
from veil.core.media.metadata import (
    MAX_LABEL,
    MAX_LINE,
    MAX_ROWS,
    MAX_TEXT,
    MAX_VALUE,
    PICTURE_FIELDS,
    plain_text,
    readable_date,
)
from veil.core.media.picture_chunks import (
    MOST_SEGMENT,
    Notes,
    Strange,
    clean_gif,
    clean_jpeg,
    clean_png,
    clean_webp,
)
from veil.core.media.picture_worker import FORMATS, MAX_PIXELS, Refused, open_plain
from veil.core.xml import BadXml, read_xml

MAX_FILE = 200 * 1024**2
MAX_XMP = 1024 * 1024
_Base, _IFD = ExifTags.Base, ExifTags.IFD
_KEPT = {
    _Base.ImageDescription, _Base.Make, _Base.Model, _Base.Software, _Base.DateTime, _Base.Artist, _Base.Copyright,
    _Base.XResolution, _Base.YResolution, _Base.ResolutionUnit, _Base.Rating, _Base.RatingPercent,
    _Base.XPTitle, _Base.XPComment, _Base.XPAuthor, _Base.XPKeywords, _Base.XPSubject,
}  # fmt: skip
_KEPT_INSIDE = {
    _Base.ExposureTime, _Base.FNumber, _Base.ExposureProgram, _Base.ISOSpeedRatings, _Base.SensitivityType,
    _Base.DateTimeOriginal, _Base.DateTimeDigitized, _Base.OffsetTime, _Base.OffsetTimeOriginal,
    _Base.OffsetTimeDigitized, _Base.ShutterSpeedValue, _Base.ApertureValue, _Base.BrightnessValue,
    _Base.ExposureBiasValue, _Base.MaxApertureValue, _Base.SubjectDistance, _Base.MeteringMode, _Base.LightSource,
    _Base.Flash, _Base.FocalLength, _Base.UserComment, _Base.SubsecTime, _Base.SubsecTimeOriginal,
    _Base.SubsecTimeDigitized, _Base.ColorSpace, _Base.ExposureMode, _Base.WhiteBalance, _Base.DigitalZoomRatio,
    _Base.FocalLengthIn35mmFilm, _Base.SceneCaptureType, _Base.CameraOwnerName, _Base.BodySerialNumber,
    _Base.LensSpecification, _Base.LensMake, _Base.LensModel, _Base.LensSerialNumber,
}  # fmt: skip
_LONGEST_KEPT = 4096  # Bytes of one value.
# Where the fields are in EXIF. The first one is written, all are read and emptied.
_EXIF = {
    "title": (_Base.XPTitle,),
    "author": (_Base.Artist, _Base.XPAuthor),
    "description": (_Base.ImageDescription, _Base.XPComment),
    "copyright": (_Base.Copyright,),
}
_WIDE = {_Base.XPTitle, _Base.XPComment, _Base.XPAuthor, _Base.XPKeywords, _Base.XPSubject}
_DATES = (_Base.DateTimeOriginal, _Base.DateTimeDigitized)
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_DC, _XMP, _PS = (
    "http://purl.org/dc/elements/1.1/", "http://ns.adobe.com/xap/1.0/", "http://ns.adobe.com/photoshop/1.0/",
)  # fmt: skip
_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_XMP_FIELDS = {
    "title": (f"{{{_DC}}}title",), "author": (f"{{{_DC}}}creator",), "copyright": (f"{{{_DC}}}rights",),
    "description": (f"{{{_DC}}}description",), "date": (f"{{{_PS}}}DateCreated", f"{{{_XMP}}}CreateDate"),
}  # fmt: skip
_PNG = {
    "title": N("Title"),
    "author": N("Author"),
    "description": N("Description"),
    "copyright": N("Copyright"),
    "date": N("Creation Time"),
}
_PNG_ALSO = {"comment": "description"}
_WORDS = {
    "Make": N("Maker of the camera"), "Model": N("Camera"), "Software": N("Program"), "DateTime": N("Changed on"),
    "DateTimeOriginal": N("Taken on"), "DateTimeDigitized": N("Saved on"), "ImageDescription": N("Description"),
    "Artist": N("Author"), "BodySerialNumber": N("Serial number of the camera"), "LensSerialNumber": N("Serial number of the lens"),
    "CameraOwnerName": N("Owner of the camera"), "LensModel": N("Lens"), "LensMake": N("Maker of the lens"),
    "ISOSpeedRatings": N("Light sensitivity (ISO)"), "FNumber": N("Aperture"), "ExposureTime": N("Exposure in seconds"),
    "FocalLength": N("Focal length in mm"), "FocalLengthIn35mmFilm": N("Focal length in 35 mm film"), "UserComment": "Comment",
    "XPTitle": N("Title"), "XPComment": N("Comment"), "XPAuthor": N("Author"), "XPKeywords": N("Keywords"), "XPSubject": N("Subject"),
    "MakerNote": N("Private notes of the camera"), "HostComputer": N("Device"), "ImageUniqueID": N("Number of the picture"),
    "GPSLatitude": N("Latitude"), "GPSLongitude": N("Longitude"), "GPSAltitude": N("Height in metres"), "GPSDateStamp": N("Date of the place"),
    "GPSTimeStamp": N("Time of the place"), "GPSImgDirection": N("Direction of view"), "GPSSpeed": N("Speed"),
    "GPSLatitudeRef": N("North or south"), "GPSLongitudeRef": N("East or west"), "GPSAltitudeRef": N("Above or below the sea"),
    "GPSImgDirectionRef": N("Kind of direction"), "GPSSpeedRef": N("Unit of the speed"), "GPSProcessingMethod": N("Found with"),
}  # fmt: skip


# --- Reading ---


def _text(value: object, wide: bool = False, limit: int = MAX_VALUE, lines: bool = False) -> str:
    if isinstance(value, bytes):
        if value[:8] in {b"ASCII\0\0\0", b"UNICODE\0"}:
            wide, value = value[:1] == b"U", value[8:]
        if not wide and b"\0" in value.rstrip(b"\0"):
            return f"{len(value)} bytes"
        value = value.decode("utf-16-le" if wide else "utf-8", "replace")
    elif isinstance(value, tuple):
        value = ", ".join(_text(part, limit=40) for part in value[:16]) + (" …" if len(value) > 16 else "")
    elif not isinstance(value, str):
        try:
            number = float(value)  # type: ignore[arg-type]
            value = f"{number:.6g}"
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            value = str(value)
    elif not value.isascii():  # Pillow reads every byte as a letter, but most programs write UTF-8.
        try:
            value = value.encode("latin-1").decode()
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return plain_text(str(value).strip("\0"), limit, lines)[:limit]


def _words(name: str) -> str:
    """Return a name such as ``WhiteBalance`` as words."""
    if name in _WORDS:
        return _WORDS[name]
    name = name.removeprefix("GPS")
    found = "".join(
        f" {sign}" if sign.isupper() and name[at - 1 : at].islower() else sign for at, sign in enumerate(name)
    )
    return plain_text(found, MAX_LABEL)[:MAX_LABEL] or t("Unnamed")


def _angle(value: object, side: object, limit: int) -> float | None:
    try:
        degrees, minutes, seconds = (float(part) for part in value)  # type: ignore[attr-defined]
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    angle = degrees + minutes / 60 + seconds / 3600
    if not 0 <= angle <= limit:
        return None
    return round(-angle if str(side).strip("\0 ").upper() in {"S", "W"} else angle, 6)


def _place(gps: Mapping[int, Any]) -> dict[str, float] | None:
    names = ExifTags.GPS
    north = _angle(gps.get(names.GPSLatitude), gps.get(names.GPSLatitudeRef), 90)
    east = _angle(gps.get(names.GPSLongitude), gps.get(names.GPSLongitudeRef), 180)
    return None if north is None or east is None else {"latitude": north, "longitude": east}


def _xmp_of(image: Image.Image) -> ElementTree.Element | None:
    """Return the XMP part, if there is one that is built well."""
    data = image.info.get("xmp") or image.info.get("XML:com.adobe.xmp") or b""
    data = data.encode("utf-8", "replace") if isinstance(data, str) else data
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_XMP:
        return None
    try:
        return read_xml(data.strip(b"\0 \n\r\t"))
    except BadXml:
        return None


def _xmp_values(root: ElementTree.Element) -> Iterator[tuple[str, str]]:
    """Yield full names with their texts. Lists become one text."""
    for part in root.iter(f"{{{_RDF}}}Description"):
        for name, value in part.attrib.items():
            if name.startswith("{") and not name.startswith(f"{{{_RDF}}}"):
                yield name, value
        for child in part:
            items = [item.text or "" for item in child.iter(f"{{{_RDF}}}li")]
            yield (
                child.tag,
                ", ".join(item.strip() for item in items if item.strip()) or (child.text or "").strip(),
            )


def _fields(exif: Image.Exif, texts: Mapping[str, str], xmp: Mapping[str, str]) -> dict[str, str]:
    """Return the fields that people can change, from wherever they are."""
    inner = exif.get_ifd(_IFD.Exif)
    found: dict[str, str] = {}
    for name in PICTURE_FIELDS:
        lines, limit = name == "description", MAX_TEXT if name == "description" else MAX_LINE
        values = [xmp.get(known, "") for known in _XMP_FIELDS[name]]
        if name == "date":
            values = [str(inner.get(_DATES[0]) or ""), *values, str(exif.get(_Base.DateTime) or "")]
        else:
            values += [_text(exif.get(tag, ""), tag in _WIDE, limit, lines) for tag in _EXIF[name]]
        values.append(texts.get(_PNG[name], ""))
        for value in values:
            text = plain_text(value, limit, lines)[:limit]
            text = readable_date(text) if name == "date" else text
            if text and (name != "date" or len(text) >= 10):
                found[name] = text
                break
    return found


def _png_texts(image: Image.Image) -> dict[str, str]:
    """The texts of a PNG, and the comment of a GIF."""
    found = {}
    for name, value in image.info.items():
        if isinstance(value, (str, bytes)) and name not in {
            "xmp",
            "XML:com.adobe.xmp",
            "icc_profile",
            "exif",
            "version",
        }:
            if image.format == "PNG" and isinstance(value, str) and "exif" not in str(name).lower():
                found[str(name)] = value[: MAX_TEXT * 4]
            elif image.format in {"GIF", "JPEG"} and name == "comment":
                text = value if isinstance(value, str) else value.decode("utf-8", "replace")
                found["Description" if image.format == "GIF" else "Comment"] = text[: MAX_TEXT * 4]
    return found


@contextmanager
def opened(path: str) -> Iterator[Image.Image]:
    with open_plain(path) as file, Image.open(file, formats=FORMATS) as image:
        if image.size[0] * image.size[1] > MAX_PIXELS:
            raise Refused("large")
        if image.format == "PNG":
            image.load()  # Texts can also be behind the picture.
        yield image


def _pictures(image: Image.Image) -> int:
    """How many pictures a file shows. Some cameras add more that are never shown."""
    return 1 if image.format == "MPO" else getattr(image, "n_frames", 1)


def _known(image: Image.Image) -> dict[str, str]:
    texts = _png_texts(image)
    for name, field in _PNG_ALSO.items():
        texts.setdefault(_PNG[field], texts.get(name.capitalize(), ""))
    root = _xmp_of(image)
    return _fields(image.getexif(), texts, dict(_xmp_values(root)) if root is not None else {})


def inspect(path: str) -> bytes:
    """Return everything that a picture says about itself, in groups for people, as JSON."""
    groups: list[dict[str, Any]] = []
    count = 0

    def add(title: str, rows: list[tuple[str, str]]) -> None:
        nonlocal count
        kept = []
        for name, value in rows:
            if value:
                count += 1
                if count <= MAX_ROWS:
                    kept.append({"name": name, "value": value})
        if kept:
            groups.append({"name": title, "rows": kept})

    with opened(path) as image:
        exif = image.getexif()
        inner, gps = exif.get_ifd(_IFD.Exif), exif.get_ifd(_IFD.GPSInfo)
        pointers = {_IFD.Exif, _IFD.GPSInfo, _IFD.Interop}
        camera = [
            (ExifTags.TAGS.get(tag, t("Number {number}", number=tag)), tag, value)
            for tag, value in [*exif.items(), *inner.items()]
            if tag not in pointers
        ]
        add(
            t("Camera and picture (EXIF)"),
            [(_words(name), _text(value, tag in _WIDE)) for name, tag, value in camera],
        )
        add(
            t("Place (GPS)"),
            [
                (_words(ExifTags.GPSTAGS.get(tag, t("Number {number}", number=tag))), _text(value))
                for tag, value in gps.items()
            ],
        )
        root = _xmp_of(image)
        if root is not None:
            add(
                t("More details (XMP)"),
                [
                    (_words(name.rpartition("}")[2][:1].upper() + name.rpartition("}")[2][1:]), _text(value))
                    for name, value in _xmp_values(root)
                ],
            )
        add(
            t("Texts in the file"),
            [(_words(name), _text(value)) for name, value in _png_texts(image).items()],
        )
        if small := exif.get_ifd(_IFD.IFD1):
            add(t("Small copy"), [(t("Small copy of the picture"), t("Yes"))] if small else [])
        result = {
            "groups": groups, "more": max(0, count - MAX_ROWS), "fields": _known(image), "place": _place(gps),
            "format": image.format, "moving": _pictures(image) > 1,
        }  # fmt: skip
    return json.dumps(result).encode()


# --- Writing ---


def _exif_date(text: str) -> str:
    return f"{text[:10].replace('-', ':')} {text[11:] or '12:00:00'}"


def _kept_exif(old: Image.Exif) -> Image.Exif:
    """Return a new EXIF part with the details that may stay in a changed picture."""
    new = Image.Exif()

    def copy(source: Mapping[int, Any], target: Any, allowed: set[Any] | None) -> None:
        for tag, value in source.items():
            size = (
                len(value)
                if isinstance(value, (bytes, str))
                else len(value) * 8
                if isinstance(value, tuple)
                else 8
            )
            if isinstance(value, str) and not value.isascii():
                value = value.encode("latin-1", "replace")  # Pillow made these letters from the bytes.
            if (allowed is None or tag in allowed) and size <= _LONGEST_KEPT:
                target[tag] = value

    copy(dict(old), new, _KEPT)
    copy(old.get_ifd(_IFD.Exif), new.get_ifd(_IFD.Exif), _KEPT_INSIDE)
    copy(old.get_ifd(_IFD.GPSInfo), new.get_ifd(_IFD.GPSInfo), None)
    return new


def _write_exif(exif: Image.Exif, fields: Mapping[str, str]) -> None:
    for name, tags in _EXIF.items():
        if name not in fields:
            continue
        for tag in tags:
            exif.pop(tag, None)
        if name == "description":
            exif.get_ifd(_IFD.Exif).pop(_Base.UserComment, None)
        if text := fields[name]:
            exif[tags[0]] = (
                text.encode("utf-16-le", "replace") + b"\0\0" if tags[0] in _WIDE else text.encode()
            )
    if "date" in fields:
        inner = exif.get_ifd(_IFD.Exif)
        for tag in (
            *_DATES,
            _Base.OffsetTimeOriginal,
            _Base.OffsetTimeDigitized,
            _Base.SubsecTimeOriginal,
            _Base.SubsecTimeDigitized,
        ):
            inner.pop(tag, None)
        exif.pop(_Base.DateTime, None)
        if fields["date"]:
            inner[_DATES[0]] = _exif_date(fields["date"])


def make_xmp(fields: Mapping[str, str]) -> bytes:
    """Return an XMP part with these fields. The XML is built by Python, so no text can break out of it."""
    if not any(fields.values()):
        return b""
    root = ElementTree.Element("x:xmpmeta", {"xmlns:x": "adobe:ns:meta/"})
    rdf = ElementTree.SubElement(root, "rdf:RDF", {"xmlns:rdf": _RDF})
    names = {"xmlns:dc": _DC, "xmlns:xmp": _XMP, "xmlns:photoshop": _PS}
    part = ElementTree.SubElement(rdf, "rdf:Description", {"rdf:about": "", **names})
    for name, tag in (
        ("title", "dc:title"),
        ("description", "dc:description"),
        ("copyright", "dc:rights"),
        ("author", "dc:creator"),
    ):
        if text := fields.get(name):
            kind = "rdf:Seq" if name == "author" else "rdf:Alt"
            item = ElementTree.SubElement(
                ElementTree.SubElement(ElementTree.SubElement(part, tag), kind), "rdf:li"
            )
            item.text = text
            if name != "author":
                item.set("xml:lang", "x-default")
    if date := fields.get("date"):
        for tag in ("xmp:CreateDate", "photoshop:DateCreated"):
            ElementTree.SubElement(part, tag).text = f"{date[:10]}T{date[11:] or '12:00:00'}"
    body = ElementTree.tostring(root, encoding="unicode")
    return f'<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>{body}<?xpacket end="r"?>'.encode()


def _plain_exif(exif: Image.Exif) -> bytes:
    """Return only the EXIF part itself, without the word in front that JPEG has."""
    new = Image.Exif()
    new.update(dict(exif))
    for part in (_IFD.Exif, _IFD.GPSInfo):
        new.pop(part, None)
        if values := exif.get_ifd(part):  # An empty one would still tell that there was something.
            new.get_ifd(part).update(values)
    return (
        new.tobytes().removeprefix(b"Exif\0\0")
        if len(new) or exif.get_ifd(_IFD.Exif) or exif.get_ifd(_IFD.GPSInfo)
        else b""
    )


def notes_for(
    image: Image.Image, form: str, keep: bool, fields: Mapping[str, str], turned: bool = False
) -> Notes:
    """Return what the new file says. ``turned`` keeps which way up the picture is shown."""
    old = image.getexif()
    way = old.get(_Base.Orientation, 1)
    said = {name: text for name, text in {**(_known(image) if keep else {}), **fields}.items() if text}
    if form == "GIF":
        return Notes(comment=said.get("description", ""))
    exif = _kept_exif(old) if keep else Image.Exif()
    there = _fields(exif, {}, {})
    _write_exif(exif, {**{name: text for name, text in said.items() if name not in there}, **fields})
    if turned and isinstance(way, int) and 2 <= way <= 8:
        exif[_Base.Orientation] = way
    data = _plain_exif(exif)
    if len(data) > MOST_SEGMENT - 6:
        raise Refused("details")
    texts = tuple((_PNG[name], text) for name, text in said.items()) if form == "PNG" else ()
    return Notes(exif=data, xmp=make_xmp(said), texts=texts)


def save_options(notes: Notes, form: str) -> dict[str, Any]:
    """Return what Pillow needs to write these notes into a new file."""
    options: dict[str, Any] = {"exif": b"Exif\0\0" + notes.exif} if notes.exif else {}
    if form == "PNG":
        info = PngInfo()
        for name, text in notes.texts:
            info.add_itxt(name, text)
        if notes.xmp:
            info.add_itxt("XML:com.adobe.xmp", notes.xmp.decode())
        return {**options, "pnginfo": info}
    return {**options, "xmp": notes.xmp} if notes.xmp else options


def relabel(path: str, keep: bool, fields: Mapping[str, str]) -> bytes:
    """Return the same picture with other details. Nothing is encoded again, so it looks exactly as before."""
    with open_plain(path) as file:
        data = file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise Refused("large")
    with opened(path) as image:
        form, size, pictures = image.format or "", image.size, _pictures(image)
        form = "JPEG" if form == "MPO" else form
        if form not in {"JPEG", "PNG", "WEBP", "GIF"}:
            raise Refused("again")
        notes = notes_for(image, form, keep, fields, turned=True)
        see_through = image.mode in {"RGBA", "LA", "PA"} or "transparency" in image.info
    try:
        if form == "WEBP":
            result = clean_webp(data, notes, size, see_through)
        else:
            result = {"JPEG": clean_jpeg, "PNG": clean_png, "GIF": clean_gif}[form](data, notes)
    except Strange:
        raise Refused("again") from None
    with Image.open(io.BytesIO(result), formats=[form]) as made:
        made.load()
        if made.size != size or getattr(made, "n_frames", 1) != pictures:
            raise Refused("again")
    return result
