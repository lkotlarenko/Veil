# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDFs for the tests, written by hand: small, full of details, or hostile."""

from __future__ import annotations

import io
import re
import zlib

from PIL import Image


def pdf(objects: list[bytes], trailer: bytes = b"") -> bytes:
    """Put a file together. The first object is the root."""
    out, places = b"%PDF-1.7\n", []
    for number, item in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n" % number + item + b"\nendobj\n"
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    head = b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    end = b"trailer<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, trailer, len(out))
    return out + head + table + end


def stream(data: bytes, about: bytes = b"") -> bytes:
    return b"<<%s/Length %d>>stream\n" % (about, len(data)) + data + b"\nendstream"


def pages(*sizes: tuple[int, int], text: str = "Page") -> bytes:
    """Pages with a coloured area each, so that they can be told apart: the first is darkest."""
    kids = b" ".join(b"%d 0 R" % (3 + 2 * at) for at in range(len(sizes)))
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, len(sizes))]
    for at, (width, height) in enumerate(sizes):
        objects.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]/Contents %d 0 R>>" % (width, height, 4 + 2 * at)
        )
        shade = b"%.2f" % (at / 10)
        objects.append(
            stream(
                b"%s %s %s rg 0 0 %d %d re f %% %s %d"
                % (shade, shade, shade, width, height, text.encode(), at)
            )
        )
    return pdf(objects)


def jpeg(size: tuple[int, int] = (600, 800), *, details: bool = True, quality: int = 92) -> bytes:
    exif = Image.Exif()
    if details:
        exif[0x010F] = "SECRETCAMERA"
    out = io.BytesIO()
    noise = Image.merge("RGB", [Image.effect_noise(size, 60) for _ in range(3)])
    noise.save(out, "JPEG", quality=quality, exif=exif, comment=b"SECRETREMARK" if details else b"")
    return out.getvalue() + (b"\xff\xd8SECRETFILM" if details else b"")


def talkative() -> bytes:
    """A PDF that tells more than it shows, in every place that I know. Each secret begins with SECRET."""
    photo = jpeg()
    about = b"/Type/XObject/Subtype/Image/Width 600/Height 800/BitsPerComponent 8/ColorSpace/DeviceRGB/Metadata 7 0 R"
    return pdf([
        b"<</Type/Catalog/Pages 2 0 R/Metadata 7 0 R/OpenAction<</S/JavaScript/JS(SECRETOPEN)>>"
        b"/Names<</EmbeddedFiles<</Names[(a)9 0 R]>>/JavaScript<</Names[(j)<</S/JavaScript/JS(SECRETNAMED)>>]>>>>>>",
        b"<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</XObject<</AA 5 0 R/Thumb 11 0 R>>>>/Contents 6 0 R"
        b"/Meta#64ata 7 0 R/PieceInfo<</X<</Private(SECRETPIECE)>>>>/LastModified(SECRETDATE)/Thumb 7 0 R"
        b"/Annots[8 0 R 12 0 R 13 0 R 14 0 R 15 0 R]/AA<</O<</S/JavaScript/JS(SECRETPAGE)>>>>>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]/Rotate 90>>",
        stream(photo, about + b"/Filter/DCTDecode"),
        stream(b"q 600 0 0 400 0 0 cm /AA Do Q q 600 0 0 400 0 400 cm /Thumb Do Q"),
        stream(b"<x:xmpmeta>SECRETXMP</x:xmpmeta>", b"/Type/Metadata/Subtype/XML"),
        b"<</Type/Annot/Subtype/Text/Rect[10 10 30 30]/T(SECRETAUTHOR)/M(SECRETWHEN)/NM(SECRETNUMBER)/Contents(A remark)>>",
        b"<</Type/Filespec/F(SECRETFILE)/EF<</F 16 0 R>>>>",
        b"<</Author(SECRETINFO)/Title(SECRETTITLE)/Producer(SECRETPROGRAM)>>",
        stream(zlib.compress(photo), about + b"/Filter[/FlateDecode/DCTDecode]"),
        b"<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/A<</S/URI/URI(https://example.org/)/Next<</S/Launch/F(SECRETLAUNCH)>>>>>>",
        b"<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/A 17 0 R>>",
        b"<</Type/Annot/Subtype/FileAttachment/Rect[0 0 9 9]/FS 9 0 R>>",
        b"<</Type/Annot/Subtype/Highlight/Rect[50 50 90 90]/C[1 1 0]/QuadPoints[50 90 90 90 50 50 90 50]/T(SECRETREADER)>>",
        stream(b"SECRETATTACHMENT"),
        b"<</Type/Action/S/JavaScript/JS(SECRETACTION)>>",
    ], b"/Info 10 0 R/ID[<AA><BB>]")  # fmt: skip


def secrets(data: bytes) -> set[bytes]:
    """Find every secret in a file, also in its packed parts."""
    found = set(re.findall(rb"SECRET[A-Z]+", data))
    for part in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        try:
            found |= set(re.findall(rb"SECRET[A-Z]+", zlib.decompress(part)))
        except zlib.error:
            continue
    return found
