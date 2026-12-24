# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What pictures say about themselves: shown, removed and written. The proof is always in the bytes of the result."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest
from PIL import ExifTags, Image, ImageChops, ImageCms
from PIL.PngImagePlugin import PngInfo

from tests.test_editor_engine import engine, job, scene  # noqa: F401 - a fixture
from veil.addons.editor.engine import Engine
from veil.core.errors import Problem
from veil.core.media import picture_chunks as chunks
from veil.core.media.metadata import MAX_LINE, MAX_ROWS, MAX_TEXT, PICTURE_FIELDS, Details, clean_fields
from veil.core.xml import read_xml

SECRETS = (
    b"SecretCamera",
    b"SecretSerial",
    b"SecretMakerNote",
    b"SecretThumb",
    b"SecretXmp",
    b"SecretText",
    b"SecretTail",
)
PROFILE = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
NAMES = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF"}
FULL = {
    "title": "Grüße 東京", "author": "A & B <i>", "description": "One\nTwo ]]> \"x\"", "copyright": "© 2026; me=you",
    "date": "2026-07-31 18:30:05",
}  # fmt: skip
XMP = (
    b"<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
    b"<rdf:Description rdf:about='' xmlns:dc='http://purl.org/dc/elements/1.1/' xmlns:x2='urn:x' x2:Serial='SecretXmp'>"
    b"<dc:title><rdf:Alt><rdf:li xml:lang='x-default'>Old title</rdf:li></rdf:Alt></dc:title>"
    b"</rdf:Description></rdf:RDF></x:xmpmeta>"
)


def secret_exif(turned: int = 1) -> bytes:
    exif = Image.Exif()
    base = ExifTags.Base
    exif[base.Orientation] = turned
    exif[base.Make], exif[base.Artist] = "SecretCamera", "Old author"
    exif.get_ifd(ExifTags.IFD.GPSInfo).update({1: "N", 2: (48.0, 51.0, 30.0), 3: "W", 4: (2.0, 17.0, 42.0)})
    inner = exif.get_ifd(ExifTags.IFD.Exif)
    inner[base.DateTimeOriginal] = "2025:01:02 03:04:05"
    inner[base.BodySerialNumber] = "SecretSerial"
    inner[base.MakerNote] = b"SecretMakerNote"
    return exif.tobytes()


def photo(path: Path, turned: int = 1, frames: int = 1) -> Path:
    """A picture with everything that a camera or a program may put into its file."""
    form = NAMES[path.suffix[1:]]
    pictures = [scene((300, 200)).rotate(90 * number) for number in range(frames)]
    options: dict[str, Any] = (
        {} if frames == 1 else {"save_all": True, "append_images": pictures[1:], "duration": 80, "loop": 0}
    )
    if form == "GIF":
        pictures[0].save(path, form, comment=b"SecretText", **options)
    elif form == "PNG":
        info = PngInfo()
        info.add_text("Comment", "SecretText")
        info.add_text("Private", "SecretText", zip=True)
        info.add_itxt("XML:com.adobe.xmp", XMP.decode())
        info.add(b"prVt", b"SecretText")
        pictures[0].save(path, form, pnginfo=info, exif=secret_exif(turned), icc_profile=PROFILE, **options)
    else:
        pictures[0].save(
            path, form, exif=secret_exif(turned), xmp=XMP, icc_profile=PROFILE, quality=90, **options
        )
    data = path.read_bytes()
    if form == "JPEG":  # A small copy, a comment, another picture and notes of a well-known program.
        more = [(0xE0, b"JFXX\0\x10SecretThumb"), (0xE2, b"FPXR\0SecretThumb"), (0xED, b"Photoshop 3.0\0SecretText"),
                (0xFE, b"SecretText"), (0xEB, b"SecretText")]  # fmt: skip
        data = data[:2] + b"".join(chunks._segment(*part) for part in more) + data[2:]
    path.write_bytes(data + b"SecretTail")
    return path


def clean_of(data: bytes) -> bool:
    return not any(secret in data for secret in SECRETS)


def pixels(data: bytes) -> list[bytes]:
    with Image.open(io.BytesIO(data)) as image:
        found = []
        for number in range(getattr(image, "n_frames", 1)):
            image.seek(number)
            found.append(image.convert("RGBA").tobytes())
        return found


ALL = [("jpg", 1), ("png", 1), ("webp", 1), ("gif", 1), ("png", 3), ("webp", 3), ("gif", 3)]


# --- Without encoding again ---


@pytest.mark.parametrize(("ending", "frames"), ALL)
def test_removing_everything_leaves_only_the_picture(
    ending: str, frames: int, engine: Engine, tmp_path: Path
) -> None:
    path = photo(tmp_path / f"a.{ending}", frames=frames)
    before = path.read_bytes()
    assert not clean_of(before)
    data, again = engine.relabel(job(tmp_path), path, "jpg", Details())
    assert not again and clean_of(data) and path.read_bytes() == before
    assert pixels(data) == pixels(before) and len(pixels(data)) == frames
    made = Image.open(io.BytesIO(data))
    assert not made.getexif() and not made.info.get("xmp") and not made.info.get("comment")
    if ending != "gif":
        assert made.info["icc_profile"] == PROFILE  # The colours stay right.
    if frames > 1:
        made.seek(1)
        made.load()
        assert made.info.get("loop", 0) == 0 and made.info["duration"] == 80
    path.write_bytes(data)
    found = engine.inspect(path)
    assert (found["groups"], found["fields"], found["place"]) == ([], {}, None)


@pytest.mark.parametrize("ending", ["jpg", "png", "webp"])
def test_a_photo_that_lies_on_its_side_stays_upright(ending: str, engine: Engine, tmp_path: Path) -> None:
    path = photo(tmp_path / f"a.{ending}", turned=6)
    data, _again = engine.relabel(job(tmp_path), path, "jpg", Details())
    exif = Image.open(io.BytesIO(data)).getexif()
    assert clean_of(data) and dict(exif) == {ExifTags.Base.Orientation: 6}


@pytest.mark.parametrize(("ending", "frames"), ALL)
@pytest.mark.parametrize("keep", [False, True])
def test_new_details_can_be_read_again(
    ending: str, frames: int, keep: bool, engine: Engine, tmp_path: Path
) -> None:
    path = photo(tmp_path / f"a.{ending}", frames=frames)
    old = pixels(path.read_bytes())
    fields = clean_fields(FULL, PICTURE_FIELDS)
    data, again = engine.relabel(job(tmp_path), path, "jpg", Details(keep, fields))
    assert not again and pixels(data) == old
    if not keep:
        assert clean_of(data)
    path.write_bytes(data)
    found = engine.inspect(path)
    assert found["fields"] == (fields if ending != "gif" else {"description": fields["description"]})
    if ending != "gif":
        assert found["place"] == ({"latitude": 48.858333, "longitude": -2.295} if keep else None)
        xmp = Image.open(io.BytesIO(data)).info["xmp"]
        read_xml(xmp if isinstance(xmp, bytes) else xmp.encode())


@pytest.mark.parametrize("ending", ["jpg", "png", "webp"])
def test_kept_details_and_single_changes(ending: str, engine: Engine, tmp_path: Path) -> None:
    path = photo(tmp_path / f"a.{ending}")
    found = engine.inspect(path)
    assert found["fields"]["author"] == "Old author" and found["fields"]["title"] == "Old title"
    data, _again = engine.relabel(
        job(tmp_path), path, "jpg", Details(True, {"author": "", "description": "New"})
    )
    path.write_bytes(data)
    after = engine.inspect(path)["fields"]
    assert after == {"title": "Old title", "description": "New", "date": "2025-01-02 03:04:05"}
    # The private notes and small copies of the camera do not come along, but its name does.
    assert b"SecretCamera" in data and b"SecretMakerNote" not in data and b"SecretThumb" not in data


# --- With an export ---


@pytest.mark.parametrize("ending", ["jpg", "png", "webp"])
@pytest.mark.parametrize("form", ["jpg", "png", "webp", "avif"])
def test_an_export_has_exactly_the_wanted_details(
    ending: str, form: str, engine: Engine, tmp_path: Path
) -> None:
    path = photo(tmp_path / f"a.{ending}", turned=6)
    fields = clean_fields(FULL, PICTURE_FIELDS)
    plain = engine.export(job(tmp_path), path, {}, form, False)
    named = engine.export(job(tmp_path), path, {}, form, False, fields)
    kept = engine.export(job(tmp_path), path, {}, form, True)
    old = {"title": "Old title", "author": "Old author", "date": "2025-01-02 03:04:05"}
    old |= (
        {"description": "SecretText"} if ending != "webp" else {}
    )  # Its comment is what others call description.
    result = tmp_path / f"b.{form}"
    for data, wanted in ((plain, {}), (named, fields), (kept, old)):
        made = Image.open(io.BytesIO(data))
        assert made.size == (200, 300) and made.getexif().get(ExifTags.Base.Orientation, 1) == 1
        assert made.info["icc_profile"] == PROFILE
        result.write_bytes(data)
        assert engine.inspect(result)["fields"] == wanted
    assert clean_of(plain) and clean_of(named) and b"SecretMakerNote" not in kept
    assert ImageChops.difference(Image.open(io.BytesIO(plain)).convert("RGB"), Image.open(io.BytesIO(named)).convert("RGB")).getbbox() is None  # fmt: skip


# --- Attacks ---

HOSTILE = (
    "x=y", "-map 0", "a;b#c\\", "]]></rdf:li></rdf:Alt><evil/>", "<!DOCTYPE x [<!ENTITY a 'b'>]>&a;", "%s{0}$(id)`id`",
    "../../etc/passwd", "<?xpacket end='w'?>", "&lt;&#x26;", "🦊" * 60, "\u05d0\u05d1 abc",
)  # fmt: skip


@pytest.mark.parametrize("ending", ["jpg", "png", "webp", "gif"])
def test_strange_texts_stay_texts(ending: str, engine: Engine, tmp_path: Path) -> None:
    source = photo(tmp_path / f"a.{ending}")
    path = tmp_path / f"b.{ending}"
    for text in HOSTILE:
        fields = clean_fields(
            dict.fromkeys(("title", "author", "description", "copyright"), text), PICTURE_FIELDS
        )
        assert set(fields.values()) == {text}
        path.write_bytes(engine.relabel(job(tmp_path), source, "jpg", Details(False, fields))[0])
        found = engine.inspect(path)["fields"]
        assert found == (fields if ending != "gif" else {"description": text}), text


def test_fields_are_checked() -> None:
    wrong: Any
    assert clean_fields({"title": " a\u202eb\u2066c\x1b\0 d\u2028e "}) == {"title": "abc d e"}
    assert clean_fields({"description": "a\r\nb\x07\n\n c "}) == {"description": "a\nb\n\nc"}
    assert clean_fields({"title": ""}) == {"title": ""}
    for wrong in (
        {"title": "x" * (MAX_LINE + 1)}, {"title": "x" * 10_000}, {"description": "x" * (MAX_TEXT + 1)},
        {"description": "x" * 10_000_000}, {"title": 5}, {"title": None}, {"Title": "x"}, {"title\n": "x"}, [], "x", None,
        {"comment": "x"}, {"description": ["x"]}, {"date": "tomorrow"}, {"date": "2026-02-30"}, {"date": "2026-13"},
        {"date": "٢٠٢٦"}, {"date": "0000"}, {"date": "2026-07-31 25:00"}, {"date": "2026-07-31\n-map 0"[:30]},
    ):  # fmt: skip
        with pytest.raises(Problem):
            clean_fields(wrong)
    assert [clean_fields({"date": text})["date"] for text in ("", "2026", "2026-07", "2026-07-31", "2026-07-31T18:30")] == [
        "", "2026", "2026-07", "2026-07-31", "2026-07-31 18:30:00",
    ]  # fmt: skip
    with pytest.raises(Problem):
        clean_fields({"date": "2026"}, PICTURE_FIELDS)
    with pytest.raises(Problem):
        clean_fields({"album": "x"}, PICTURE_FIELDS)


def test_endless_details_are_shortened(engine: Engine, tmp_path: Path) -> None:
    info = PngInfo()
    for number in range(500):
        info.add_text(f"Name {number} " + "n" * 60, "x\u202e\x1b" * 900, zip=True)
    Image.new("RGB", (8, 8)).save(tmp_path / "a.png", pnginfo=info)
    found = engine.inspect(tmp_path / "a.png")
    rows = [row for group in found["groups"] for row in group["rows"]]
    assert len(rows) == MAX_ROWS and found["more"] == 500 - MAX_ROWS
    assert all(len(row["name"]) <= 60 and len(row["value"]) <= 500 for row in rows)
    assert not any("\u202e" in row["value"] or "\x1b" in row["value"] for row in rows)


@pytest.mark.parametrize("bad", ["entities", "bomb", "broken", "deep"])
def test_dangerous_xmp_is_ignored(bad: str, engine: Engine, tmp_path: Path) -> None:
    entities = b"<!DOCTYPE x [<!ENTITY a 'aaaaaaaaaa'>" + b"".join(
        b"<!ENTITY %c '%s'>" % (98 + n, b"&%c;" % (97 + n) * 10) for n in range(9)
    )
    xmp = {
        "entities": b"<!DOCTYPE x [<!ENTITY f SYSTEM 'file:///etc/passwd'>]>" + XMP.replace(b"Old title", b"&f;"),
        "bomb": entities + b"]>" + XMP.replace(b"Old title", b"&j;"), "broken": XMP[:200], "deep": b"<a>" * 5000,
    }[bad]  # fmt: skip
    path = tmp_path / "a.jpg"
    Image.new("RGB", (8, 8)).save(path, xmp=xmp)
    assert engine.inspect(path)["fields"] == {}
    assert engine.relabel(job(tmp_path), path, "jpg", Details(True))[0]


# --- Strange files ---


def test_broken_files_never_end_in_a_wrong_picture(engine: Engine, tmp_path: Path) -> None:
    """Cut and changed files are either refused or saved again. The helper always survives."""
    for ending, clean in (("jpg", chunks.clean_jpeg), ("png", chunks.clean_png), ("gif", chunks.clean_gif)):
        data = photo(tmp_path / f"a.{ending}").read_bytes()
        for at in [*range(0, 40), *range(40, len(data) - 12, max(1, len(data) // 60))]:
            for wrong in (data[:at], data[:at] + b"\xff\xff\xff\xff" + data[at + 4 :]):
                try:
                    made = clean(wrong, chunks.Notes())
                except chunks.Strange:
                    continue
                assert len(made) <= len(wrong) + 32
    data = photo(tmp_path / "a.webp").read_bytes()
    for at in range(0, len(data), max(1, len(data) // 100)):
        for wrong in (data[:at], data[:at] + b"\xff\xff\xff\xff" + data[at + 4 :]):
            try:
                chunks.clean_webp(wrong, chunks.Notes(), (300, 200), False)
            except chunks.Strange:
                continue
    (tmp_path / "bad.jpg").write_bytes(b"\xff\xd8\xff")
    with pytest.raises(Problem, match="could not be read"):
        engine.relabel(job(tmp_path), tmp_path / "bad.jpg", "jpg", Details())
    assert engine.inspect(photo(tmp_path / "good.jpg"))["fields"]


def test_a_photo_with_a_second_picture_for_bright_screens_is_no_movie(engine: Engine, tmp_path: Path) -> None:
    """Many phones put two pictures into one JPEG. Only the first one is shown."""
    path = tmp_path / "a.jpg"
    second = Image.new("RGB", (300, 200), (255, 0, 255))
    scene((300, 200)).save(path, "MPO", save_all=True, append_images=[second])
    assert getattr(Image.open(io.BytesIO(path.read_bytes())), "n_frames", 1) == 2
    data, again = engine.relabel(job(tmp_path), path, "jpg", Details())
    made = Image.open(io.BytesIO(data))
    assert not again and getattr(made, "n_frames", 1) == 1 and len(data) < path.stat().st_size * 0.8
    assert Image.open(io.BytesIO(engine.export(job(tmp_path), path, {}, "jpg", False))).size == (300, 200)


@pytest.mark.parametrize("ending", ["heic", "avif", "bmp"])
def test_other_pictures_are_saved_again(ending: str, engine: Engine, tmp_path: Path) -> None:
    path = tmp_path / f"a.{ending}"
    if ending == "heic":
        pytest.importorskip("pillow_heif").register_heif_opener()
    options: dict[str, Any] = {} if ending == "bmp" else {"exif": secret_exif()}
    scene((300, 200)).save(path, **options)
    data, again = engine.relabel(job(tmp_path), path, "jpg", Details(False, {"title": "New"}))
    assert again and clean_of(data) and Image.open(io.BytesIO(data)).format == "JPEG"
    (tmp_path / "b.jpg").write_bytes(data)
    assert engine.inspect(tmp_path / "b.jpg")["fields"] == {"title": "New"}


def test_a_png_with_text_behind_the_picture(engine: Engine, tmp_path: Path) -> None:
    path = tmp_path / "a.png"
    Image.new("RGB", (8, 8)).save(path)
    body = b"tEXtTitle\0Late title"
    late = struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body))
    data = path.read_bytes()
    path.write_bytes(data[:-12] + late + data[-12:])
    assert engine.inspect(path)["fields"] == {"title": "Late title"}
    assert b"Late title" not in engine.relabel(job(tmp_path), path, "jpg", Details())[0]


# --- Places in which something could be left over ---


def riff(name: bytes, body: bytes) -> bytes:
    return name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2)


def test_the_small_picture_at_the_beginning_of_a_jpeg_is_left_out() -> None:
    data = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(data, "JPEG")
    old = data.getvalue()
    assert old[2:4] == b"\xff\xe0" and old[6:11] == b"JFIF\0"
    small = b"SMALLPIC" * 6  # 4 x 4 points
    whole = old[:4] + struct.pack(">H", 16 + len(small)) + old[6:18] + b"\x04\x04" + small + old[20:]
    assert Image.open(io.BytesIO(whole)).size == (40, 30)
    made = chunks.clean_jpeg(whole, chunks.Notes())
    assert b"SMALLPIC" not in made and made == chunks.clean_jpeg(old, chunks.Notes())
    assert Image.open(io.BytesIO(made)).tobytes() == Image.open(io.BytesIO(old)).tobytes()


def test_nothing_is_left_inside_the_frames_of_a_moving_webp() -> None:
    frames = [Image.new("RGB", (32, 32), colour) for colour in ((200, 0, 0), (0, 200, 0))]
    data = io.BytesIO()
    frames[0].save(data, "WEBP", save_all=True, append_images=frames[1:], duration=100, lossless=True)
    old, parts, at = data.getvalue(), b"", 12
    while at < len(old):
        name, length = old[at : at + 4], struct.unpack("<I", old[at + 4 : at + 8])[0]
        body = old[at + 8 : at + 8 + length]
        parts += riff(name, body + riff(b"NOTE", b"SecretNote") if name == b"ANMF" else body)
        at += 8 + length + length % 2
    made = chunks.clean_webp(riff(b"RIFF", b"WEBP" + parts), chunks.Notes(), (32, 32), False)
    assert b"SecretNote" in parts and b"SecretNote" not in made
    result = Image.open(io.BytesIO(made))
    assert getattr(result, "n_frames", 1) == 2


def test_a_gif_only_keeps_how_often_it_moves() -> None:
    frames = [Image.new("RGB", (16, 16), colour) for colour in ((200, 0, 0), (0, 200, 0))]
    data = io.BytesIO()
    frames[0].save(data, "GIF", save_all=True, append_images=frames[1:], loop=3, duration=100)
    old = data.getvalue()
    start = 13 + (3 << ((old[10] & 7) + 1) if old[10] & 0x80 else 0)
    secret = b"\x21\xff\x0bXMP DataXMP\x0aSecretNote\x00" + b"\x21\xff\x0bSecretName!\x03abc\x00"
    # The same sign for repeating, but with more in it than a number.
    longer = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x03\x00\x0aSecretMore\x00"
    made = chunks.clean_gif(old[:start] + secret + longer + old[start:], chunks.Notes())
    assert b"Secret" not in made
    result = Image.open(io.BytesIO(made))
    assert getattr(result, "n_frames", 1) == 2 and result.info["loop"] == 3
