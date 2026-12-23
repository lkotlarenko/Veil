# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF: what it makes, what it takes out, and files that try to do harm."""

from __future__ import annotations

import io
import json
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops

from tests.helpers import Browser, finish, wait_for
from tests.pdfs import jpeg, pages, pdf, secrets, stream, talkative
from veil.addons.pdf.cleaning import clean, clean_jpeg, clean_jpeg2000
from veil.addons.pdf.objects import Name, Objects, Ref, Unreadable, parse, show
from veil.app import Application
from veil.core.jobs import FAILED, SUCCEEDED, Job
from veil.core.media.picture_worker import Refused


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        self.veil, self.browser = veil, browser
        self.inputs = veil.addons.inputs

    def put(self, name: str, data: bytes) -> str:
        upload = self.inputs.upload(name, len(data))
        upload.write(data)
        ref = upload.finish().ref
        self.inputs.arrived(upload)
        return ref

    def post(self, path: str, **data: Any) -> Any:
        return self.browser.post(f"/api/addons/pdf/{path}", data)

    def run(self, path: str, **data: Any) -> Job:
        reply = self.post(path, **data)
        assert reply.status == 200, reply.json
        job_id = reply.json["job"]["id"]
        wait_for(lambda: (job := self.veil.jobs.get(job_id)) and job.finished, 60)
        return finish(self.veil.jobs, job_id)

    def make(self, files: list[str], *results: tuple[str, list[list[int]]], **more: Any) -> list[bytes]:
        job = self.run(
            "make", files=files, results=[{"name": name, "pages": of} for name, of in results], **more
        )
        assert job.state == SUCCEEDED, job.error
        return results_of(job)


def results_of(job: Job) -> list[bytes]:
    data = (job.folder / job.file).read_bytes()
    if not job.file.endswith(".zip"):
        return [data]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return [archive.read(name) for name in archive.namelist()]


def sizes(data: bytes) -> list[tuple[int, int]]:
    document = pdfium.PdfDocument(data)
    found = [document.get_page_size(at) for at in range(len(document))]
    document.close()
    return [(round(width), round(height)) for width, height in found]


def drawn(data: bytes, at: int = 0) -> Image.Image:
    document = pdfium.PdfDocument(data)
    picture: Image.Image = document[at].render(scale=1, may_draw_forms=False).to_pil().convert("RGB")
    document.close()
    return picture


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    return Desk(veil, browser)


# --- Making ---


def test_pages_of_several_files_come_in_any_order_and_turned(desk: Desk) -> None:
    first = desk.put("first.pdf", pages((100, 200), (110, 200), (120, 200)))
    second = desk.put("second.pdf", pages((300, 150)))
    photo = desk.put("photo.jpg", jpeg((300, 200)))
    order = [[0, 2, 0], [1, 0, 90], [2, 0, 0], [0, 0, 270], [0, 1, 180]]
    (made,) = desk.make([first, second, photo], ("All together", order), paper="a4", margin="small")
    assert sizes(made) == [(120, 200), (150, 300), (842, 595), (200, 100), (110, 200)]
    assert drawn(made, 0).getpixel((5, 5)) == (51, 51, 51), "the third page of the first file"
    # Nothing of the files that were used is changed.
    assert desk.inputs.open(first).path.read_bytes() == pages((100, 200), (110, 200), (120, 200))


def test_a_file_is_split_and_pages_that_were_left_out_are_gone(desk: Desk) -> None:
    ref = desk.put("three.pdf", pages((100, 200), (110, 200), (120, 200), text="SECRETPART"))
    job = desk.run(
        "make",
        files=[ref],
        results=[{"name": "a", "pages": [[0, 0, 0]]}, {"name": "a", "pages": [[0, 2, 0], [0, 1, 0]]}],
    )
    assert job.file == "PDF.zip"
    assert [row["name"] for row in job.result["files"]] == ["a.pdf", "a_2.pdf"]
    one, two = results_of(job)
    assert (sizes(one), sizes(two)) == ([(100, 200)], [(120, 200), (110, 200)])
    parts = [
        zlib.decompress(objects.stream(number))
        for objects in [Objects(one)]
        for number in objects.used()
        if objects.is_stream(number)
    ]
    assert len(parts) == 1 and b"SECRETPART 0" in parts[0]


@pytest.mark.parametrize(
    ("paper", "margin", "size"),
    [("a4", "none", (842, 595)), ("letter", "large", (792, 612)), ("picture", "none", (842, 561)), ("picture", "small", (870, 589))],
)  # fmt: skip
def test_pictures_become_pages(desk: Desk, paper: str, margin: str, size: tuple[int, int]) -> None:
    out = io.BytesIO()
    Image.new("RGBA", (300, 200), (200, 0, 0, 255)).save(out, "PNG")
    (made,) = desk.make(
        [desk.put("red.png", out.getvalue())], ("Red", [[0, 0, 0]]), paper=paper, margin=margin
    )
    assert sizes(made) == [size]
    picture = drawn(made)
    red, green, blue = picture.getpixel((size[0] // 2, size[1] // 2))  # type: ignore[misc]
    assert red > 190 and green < 12 and blue < 12
    assert picture.getpixel((1, 1)) == (
        (255, 255, 255) if margin != "none" or paper == "a4" else picture.getpixel((9, 9))
    )


def test_a_photo_stands_upright_and_a_good_one_is_not_written_again(desk: Desk) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    out = io.BytesIO()
    Image.new("RGB", (400, 200), "blue").save(out, "JPEG", exif=exif)
    good = jpeg((200, 300))
    made = desk.make(
        [desk.put("turned.jpg", out.getvalue()), desk.put("good.jpg", good)],
        ("a", [[0, 0, 0], [1, 0, 0]]),
        paper="picture",
    )
    assert sizes(made[0]) == [(421, 842), (561, 842)]
    assert clean_jpeg(good) in made[0]
    assert not secrets(made[0])


def test_what_somebody_wrote_into_a_form_stays_readable(desk: Desk) -> None:
    look = stream(b"q 0 0 1 rg 0 0 80 20 re f Q", b"/Type/XObject/Subtype/Form/BBox[0 0 80 20]")
    form = pdf([
        b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R]>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Annots[4 0 R]>>",
        b"<</Type/Annot/Subtype/Widget/FT/Tx/T(name)/V(Ada)/F 4/Rect[10 10 90 30]/P 3 0 R/AP<</N 5 0 R>>>>", look,
    ])  # fmt: skip
    ref = desk.put("form.pdf", form)
    assert desk.browser.get(f"/api/addons/pdf/look?file={ref}").json["form"] is True
    (made,) = desk.make([ref], ("filled in", [[0, 0, 0]]))
    assert drawn(made).getpixel((50, 80)) == (0, 0, 255)
    assert b"AcroForm" not in made


def test_pages_become_pictures_in_the_gallery_or_a_download(desk: Desk, gallery: Any) -> None:
    ref = desk.put("Two pages.pdf", pages((100, 200), (200, 100)))
    folder = desk.browser.get("/api/shared-folders").json["folders"][0]["id"]
    job = desk.run("pictures", file=ref, format="png", sharpness=150, folder=folder)
    assert job.state == SUCCEEDED, job.error
    target = gallery.context.folders("folders")[0] / "PDF"
    with Image.open(target / "Two pages 1.png") as first, Image.open(target / "Two pages 2.png") as second:
        assert [first.size, second.size, first.format] == [(209, 417), (417, 209), "PNG"]
    job = desk.run("pictures", file=ref, format="jpg", sharpness=100, pages=[1])
    assert job.file == "Two pages 2.jpg"
    # The result can go on to another addon.
    reply = desk.post("keep", job=job.id, keeper="drop")
    assert (reply.status, reply.json) == (200, {"ok": True, "name": "Two pages 2.jpg"})


def test_a_pdf_gets_smaller_and_looks_the_same(desk: Desk) -> None:
    photo = jpeg((2000, 2600), details=False, quality=97)
    soft = Image.open(io.BytesIO(photo)).resize((200, 260)).resize((2000, 2600), Image.Resampling.BICUBIC)
    out = io.BytesIO()
    soft.save(out, "JPEG", quality=98, subsampling=0)
    plain = zlib.compress(b"".join(b"\2" + bytes(3 * 600) for _ in range(600)))
    about = b"/Type/XObject/Subtype/Image/BitsPerComponent 8/ColorSpace/DeviceRGB"
    big = pdf([
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 260]/Resources<</XObject<</I 4 0 R/P 6 0 R>>>>/Contents 5 0 R>>",
        stream(out.getvalue(), about + b"/Width 2000/Height 2600/Filter/DCTDecode"),
        stream(b"q 200 0 0 260 0 0 cm /I Do Q q 20 0 0 20 0 0 cm /P Do Q"),
        stream(plain, about + b"/Width 600/Height 600/Filter/FlateDecode/DecodeParms<</Predictor 15/Colors 3/Columns 600>>"),
    ])  # fmt: skip
    ref = desk.put("big.pdf", big)
    made = {}
    for level in ("good", "small", "smallest"):
        job = desk.run("shrink", files=[ref], level=level)
        assert job.state == SUCCEEDED, job.error
        (made[level],) = results_of(job)
        difference = ImageChops.difference(drawn(big), drawn(made[level])).convert("L")
        assert not any(difference.histogram()[60:]), level
    assert len(made["smallest"]) < len(made["small"]) < len(made["good"]) < len(big)
    job = desk.run("shrink", files=[desk.put("small.pdf", made["smallest"])], level="good")
    assert [row["state"] for row in job.result["files"]] == ["kept"]


# --- Hidden details ---


def test_hidden_details_are_found_and_taken_out(desk: Desk) -> None:
    data = talkative()
    assert len(secrets(data)) == 20
    ref = desk.put("talkative.pdf", data)
    found = desk.post("inspect", file=ref).json["found"]
    assert found == {"notes": 6, "scripts": 3, "comments": 2, "authors": 2, "attachments": 1, "pictures": 2}
    about = desk.browser.get(f"/api/addons/pdf/look?file={ref}").json
    assert about["details"] == {"Title": "SECRETTITLE", "Author": "SECRETINFO", "Producer": "SECRETPROGRAM"}
    (made,) = results_of(desk.run("clean", files=[ref]))
    assert secrets(made) == set()
    assert b"/Info" not in made and b"CreationDate" not in made
    for at in (0, 1):
        assert ImageChops.difference(drawn(data, at), drawn(made, at)).getbbox() is None
    assert b"https://example.org/" in made and b"A remark" in made
    (bare,) = results_of(desk.run("clean", files=[ref], comments=False))
    assert b"https://example.org/" in bare and b"A remark" not in bare and b"Highlight" not in bare


def test_everything_that_pdf_makes_is_clean(desk: Desk) -> None:
    ref = desk.put("talkative.pdf", talkative())
    (made,) = desk.make([ref], ("sorted", [[0, 1, 0], [0, 0, 0]]))
    assert not secrets(made)
    (small,) = results_of(desk.run("shrink", files=[ref], level="smallest"))
    assert not secrets(small)


def test_a_result_that_is_not_clean_is_never_given_out(
    desk: Desk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from veil.addons.pdf import pdf_worker

    source = tmp_path / "raw.pdf"
    source.write_bytes(talkative())
    raw, out = tmp_path / "joined.pdf", tmp_path / "clean.pdf"
    places = [[0, 0, 0]]
    pdf_worker.join(
        str(raw), [{"path": str(source), "kind": "pdf"}], places, {"size": "a4", "margin": 0}, 10**8
    )
    calls = iter((True, False))  # The first cleaning does nothing.
    real = clean
    monkeypatch.setattr(
        pdf_worker, "clean", lambda objects, **how: {} if next(calls) else real(objects, **how)
    )
    with pytest.raises(Refused, match="unclean"):
        pdf_worker.finish(str(raw), str(out), True, {}, 10**8)


def test_cleaning_a_jpeg_keeps_its_picture() -> None:
    data = jpeg()
    cleaned = clean_jpeg(data)
    assert b"SECRET" not in cleaned
    pictures = [Image.open(io.BytesIO(item)).convert("RGB") for item in (data, cleaned)]
    assert ImageChops.difference(*pictures).getbbox() is None
    assert clean_jpeg(cleaned) == cleaned
    for size in (3, 20, len(cleaned) // 2):  # Cut off, it still ends.
        clean_jpeg(data[:size])
    assert clean_jpeg(b"no picture") == b"no picture"
    head = b"\0\0\0\x0cjP  \r\n\x87\n"
    packed = b"\0\0\0\x0exml SECRET" + b"\0\0\0\0jp2cDATA"
    assert clean_jpeg2000(head + packed) == head + b"\0\0\0\0jp2cDATA"
    # A box with an impossible length takes the rest with it.
    assert clean_jpeg2000(head + b"\0\0\0\x01xml " + bytes(8)) == head


# --- Reading objects ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        (b"<</A 1/B[ 2 0 R  3 0 R ]/C(x\\)y(z))/D<</E true>>/F<48 49>>>", {b"A": b"1", b"B": [Ref(2), Ref(3)], b"C": b"(x\\)y(z))", b"D": {b"E": b"true"}, b"F": b"<48 49>"}),
        (b"/Meta#64ata", Name(b"Metadata")), (b"[1 2 3 0 R 4 0]", [b"1", b"2", Ref(3), b"4", b"0"]), (b"-1.5", b"-1.5"), (b"null", b"null"),
    ],
)  # fmt: skip
def test_values_are_read_and_written(text: bytes, value: Any) -> None:
    assert parse(text)[0] == value
    assert parse(show(value))[0] == value


@pytest.mark.parametrize(
    "text",
    [b"", b"<<", b"<</A", b"<</A 1", b"[1", b"(open", b"(a(b)", b"<<1 2>>", b">>", b"]", b"[" * 5000, b"<</A" * 5000, b"<zz>", b"(\\"],
)  # fmt: skip
def test_nonsense_is_refused_at_once(text: bytes) -> None:
    started = time.monotonic()
    with pytest.raises(Unreadable):
        parse(text)
    assert time.monotonic() - started < 0.5


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"xref\n", b"xxxx\n"), (b"startxref\n", b"startxref\n9"), (b"/Root 1 0 R", b"/Root 1 0 X"), (b"/Root 1 0 R", b"/Encrypt 1 0 R/Root 1 0 R"),
        (b"1 0 obj", b"7 0 obj"), (b"/Length ", b"/Length 9"), (b"/Length ", b"/Lengxh "), (b"endstream", b"enxstream"), (b"endobj", b"enxobj"),
    ],
)  # fmt: skip
def test_only_the_simple_form_is_read(old: bytes, new: bytes) -> None:
    good = pages((100, 100))
    assert len(Objects(good).used()) == 4
    with pytest.raises(Unreadable):
        Objects(good.replace(old, new, 1))


# --- Files that try to do harm ---


HUGE = pdf([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[" + b"3 0 R " * 5000 + b"]/Count 5000>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>"])  # fmt: skip
EMPTY = pdf([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[]/Count 0>>"])
CIRCLE = pdf([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[2 0 R]/Count 9>>"])


def locked(user: bool) -> bytes:
    """A PDF with rules by its author. With ``user``, it needs a password to open."""
    base = pages((100, 100))
    key = b"<" + (b"11" if user else b"00") * 32 + b">"
    about = (
        b"/Encrypt<</Filter/Standard/V 1/R 2/P -64/O%s/U%s>>/ID[<00112233445566778899aabbccddeeff><00>]"
        % (b"<" + b"22" * 32 + b">", key)
    )
    return base.replace(b"/Root 1 0 R", b"/Root 1 0 R" + about)


@pytest.mark.parametrize(
    ("name", "data", "words"),
    [
        ("cut", pages((100, 100))[:120], "damaged"), ("text", b"%PDF-1.7\nnothing", "damaged"), ("picture", jpeg((40, 40)), "damaged"),
        ("many pages", HUGE, "more than 3,000 pages"), ("no pages", EMPTY, "PDF"), ("circle", CIRCLE, "PDF"), ("locked", locked(True), "password"),
    ],
)  # fmt: skip
def test_files_that_cannot_be_used_are_explained(desk: Desk, name: str, data: bytes, words: str) -> None:
    ref = desk.put(f"{name}.pdf", data)
    reply = desk.browser.get(f"/api/addons/pdf/look?file={ref}")
    assert reply.status == 400 and words in reply.json["error"]
    job = desk.run("make", files=[ref], results=[{"name": "a", "pages": [[0, 0, 0]]}])
    assert job.state == FAILED and words in job.error
    assert not list(job.folder.glob("**/*.pdf"))


def test_packed_bombs_end_calmly(desk: Desk) -> None:
    """Contents that unpack to 280 MB, and a picture that claims to be gigantic."""
    paint = zlib.compress(b"0 0 m 1 1 l S\n" * 20_000_000, 9)
    bomb = pdf([
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R>>", stream(paint, b"/Filter/FlateDecode"),
    ])  # fmt: skip
    ref = desk.put("bomb.pdf", bomb)
    (made,) = desk.make([ref], ("a", [[0, 0, 0]]))  # Copied without being unpacked.
    assert len(made) < 2 * len(bomb)
    zeros = zlib.compress(bytes(400_000_000), 9)
    about = b"/Type/XObject/Subtype/Image/BitsPerComponent 8/ColorSpace/DeviceRGB/Filter/FlateDecode"
    picture = pdf([
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 60 80]/Resources<</XObject<</I 4 0 R>>>>/Contents 5 0 R>>",
        stream(zeros, about + b"/Width 10000/Height 10000"), stream(b"q 60 0 0 80 0 0 cm /I Do Q"),
    ])  # fmt: skip
    job = desk.run("shrink", files=[desk.put("zeros.pdf", picture)], level="small")
    assert job.state == FAILED and job.error
    # The next file works as if nothing had happened.
    assert (
        desk.browser.get(f"/api/addons/pdf/look?file={desk.put('a.pdf', pages((10, 10)))}").json["pages"] == 1
    )


def test_descriptions_cannot_fill_the_disk(tmp_path: Path) -> None:
    """Objects can be packed too. What they become is limited while it is written."""
    from veil.addons.pdf import pdf_worker

    source = tmp_path / "a.pdf"
    source.write_bytes(pages((100, 100), text="x" * 200_000))
    with pytest.raises(Refused, match="large"):
        pdf_worker.join(
            str(tmp_path / "out.pdf"),
            [{"path": str(source), "kind": "pdf"}],
            [[0, 0, 0]],
            {"size": "a4", "margin": 0},
            500,
        )
    assert (tmp_path / "out.pdf").stat().st_size <= 500


def test_nothing_is_ever_written_over_another_file(tmp_path: Path) -> None:
    from veil.addons.pdf import pdf_worker

    source, victim = tmp_path / "a.pdf", tmp_path / "victim.pdf"
    source.write_bytes(pages((100, 100)))
    victim.write_bytes(b"precious")
    with pytest.raises(FileExistsError):
        pdf_worker.join(
            str(victim),
            [{"path": str(source), "kind": "pdf"}],
            [[0, 0, 0]],
            {"size": "a4", "margin": 0},
            10**6,
        )
    assert victim.read_bytes() == b"precious"


@pytest.mark.parametrize(
    "name",
    [
        "../../evil",
        "..\\..\\evil",
        "/etc/evil",
        "C:\\evil",
        "CON",
        "a\0b",
        "évil\u202efdp",
        "." * 50,
        "x" * 5000,
    ],
)
def test_names_never_leave_the_folder(desk: Desk, name: str) -> None:
    ref = desk.put("a.pdf", pages((100, 100)))
    job = desk.run("make", files=[ref], results=[{"name": name, "pages": [[0, 0, 0]]}])
    assert job.state == SUCCEEDED, job.error
    assert job.file.endswith(".pdf") and "/" not in job.file and "\\" not in job.file and len(job.file) < 200
    assert [path.parent for path in job.folder.rglob("*.pdf")] == [job.folder]


@pytest.mark.parametrize(
    "results",
    [
        None, [], {}, [{}], [{"name": "a"}], [{"name": "a", "pages": []}], [{"name": 1, "pages": [[0, 0, 0]]}], [{"name": "a", "pages": [[0, 0]]}],
        [{"name": "a", "pages": [[1, 0, 0]]}], [{"name": "a", "pages": [[-1, 0, 0]]}], [{"name": "a", "pages": [[0, -1, 0]]}], [{"name": "a", "pages": [[0, 0, 45]]}],
        [{"name": "a", "pages": [[0, True, 0]]}], [{"name": "a", "pages": [[0, 10**30, 0]]}], [{"name": "a", "pages": [[0, 0, 0], [0, 0, 90]]}],
        [{"name": "a", "pages": [[0, 0, 0]]}] * 301, [{"name": "a", "pages": [[0, at, 0] for at in range(2000)]}] * 2, "abc", [["name", "pages"]],
    ],
)  # fmt: skip
def test_requests_that_make_no_sense_are_refused(desk: Desk, results: Any) -> None:
    ref = desk.put("a.pdf", pages((100, 100)))
    reply = desk.post("make", files=[ref], results=results)
    assert reply.status == 400 and reply.json["error"]


def test_only_fitting_files_and_choices_are_taken(desk: Desk) -> None:
    ref, comic = desk.put("a.pdf", pages((100, 100))), desk.put("comic.cbz", b"PK")
    one = [{"name": "a", "pages": [[0, 0, 0]]}]
    for path, data in (
        ("make", {"files": [comic], "results": one}), ("make", {"files": [ref], "results": one, "paper": "a0"}), ("make", {"files": [ref], "results": one, "margin": "-9"}),
        ("shrink", {"files": [ref], "level": "tiny"}), ("shrink", {"files": [comic], "level": "good"}), ("clean", {"files": []}), ("inspect", {"file": comic}),
        ("pictures", {"file": ref, "format": "svg", "sharpness": 150}), ("pictures", {"file": ref, "format": "png", "sharpness": 9000}),
        ("pictures", {"file": ref, "format": "png", "sharpness": 150, "pages": [5]}), ("pictures", {"file": ref, "format": "png", "sharpness": 150, "pages": []}),
        ("inspect", {"file": "/etc/passwd"}), ("keep", {"job": "0" * 32, "keeper": "drop"}),
    ):  # fmt: skip
        reply = desk.post(path, **data)
        assert reply.status in {400, 404} and reply.json["error"], (path, data)
    assert desk.browser.get(f"/api/addons/pdf/page?file={ref}&at=7").status == 400
    assert desk.browser.get(f"/api/addons/pdf/page?file={ref}&at=0").body[:4] == b"RIFF"


def test_a_task_can_be_stopped(desk: Desk) -> None:
    ref = desk.put("many.pdf", pages(*[(2000, 2000)] * 60))
    reply = desk.post("pictures", file=ref, format="png", sharpness=300)
    job_id = reply.json["job"]["id"]
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) and job.done > 0, 30)
    started = time.monotonic()
    desk.browser.post("/api/jobs/cancel", {"id": job_id})
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) is None or job.finished, 10)
    assert time.monotonic() - started < 5


def test_the_description_says_which_files_fit(desk: Desk) -> None:
    (about,) = [item for item in desk.browser.get("/api/addons").json["addons"] if item["id"] == "pdf"]
    assert json.loads(json.dumps(about["accepts"])) == {
        "action": "Open in PDF",
        "actions": {},
        "kinds": ["book", "image"],
        "endings": [".pdf"],
    }
