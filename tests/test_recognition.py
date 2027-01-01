# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading text in pictures: how good it is with the real Tesseract, and what happens when something is wrong."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw, ImageFont

from tests.helpers import finish, wait_for
from tests.tools import FOLDER, needs_tesseract, use_tools
from veil.app import Application
from veil.core import recognition
from veil.core.binary_catalog import PACKAGES
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job, JobHandler
from veil.core.media.pictures import picture_workers
from veil.core.packages import Source
from veil.core.recognition import PageText, TextReader, Unreadable
from veil.core.workers import WorkerPool

PORTUGUESE = ("Atenção: a informação está à disposição", "do cidadão na avenida São João.", "Não há razão para preocupação.")  # fmt: skip
ENGLISH = ("The quick brown fox jumps over", "the lazy dog near the river bank.")
JAPANESE = ("日本語の文章を読む練習をしています。", "今日は天気がいいですから、公園まで歩いて行きました。")
FONTS = {
    "latin": ("DejaVuSans.ttf", "/usr/share/fonts/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"),
    "japanese": ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "msgothic.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc"),
}  # fmt: skip


def font(script: str, size: int) -> ImageFont.FreeTypeFont:
    for name in FONTS[script]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    pytest.skip(f"This computer has no font for {script} text.")


def sheet(path: Path, lines: tuple[str, ...], script: str = "latin", size: int = 32) -> Path:
    """Dark letters on light paper, about as large as they are on a scanned page."""
    page = Image.new("RGB", (1400, 700), (250, 248, 240))
    pen = ImageDraw.Draw(page)
    for at, line in enumerate(lines):
        pen.text((90, 80 + at * size * 3 // 2), line, font=font(script, size), fill=(30, 30, 40))
    page.save(path, quality=92)
    return path


Work = Callable[[Job], Any]


class Bench:
    """Runs something inside a real job."""

    def __init__(self, veil: Application) -> None:
        self.veil, self.reader = veil, TextReader(veil.binaries)
        self.pictures: WorkerPool = picture_workers(1)
        self.result: Any = None

    def start(self, work: Work, timeout: float = 100) -> Job:
        def run(job: Job, params: dict[str, Any]) -> dict[str, Any]:
            self.result = work(job)
            return {}

        self.veil.jobs.register("bench", {"read": JobHandler(run=run, timeout=timeout)})
        return self.veil.jobs.submit("bench", "read", {}, title="Reading")

    def end(self, job: Job) -> Job:
        wait_for(lambda: (now := self.veil.jobs.get(job.id)) and now.finished, 100)
        return finish(self.veil.jobs, job.id)

    def read(self, languages: list[str], *paths: Path) -> list[PageText]:
        def work(job: Job) -> list[PageText]:
            with self.reader.open(job, self.pictures, languages) as reading:
                return [reading.read(path) for path in paths]

        job = self.end(self.start(work))
        assert (job.state, job.error) == (SUCCEEDED, "")
        assert not list(job.folder.glob("languages-*"))
        return list(self.result)


@pytest.fixture
def bench(veil: Application) -> Iterator[Bench]:
    made = Bench(veil)
    yield made
    made.pictures.close()


# --- With the real library ---


@needs_tesseract
def test_portuguese_and_english_are_read_together(bench: Bench, tmp_path: Path) -> None:
    use_tools(bench.veil)
    assert {item["id"] for item in bench.reader.languages()} >= {"tesseract-por", "tesseract-eng"}
    first, second = sheet(tmp_path / "a.png", PORTUGUESE), sheet(tmp_path / "b.jpg", ENGLISH)
    pages = bench.read(["tesseract-por", "tesseract-eng"], first, second)
    assert pages[0].text.replace("\n\n", "\n") == "\n".join(PORTUGUESE)
    assert pages[1].text.replace("\n\n", "\n") == "\n".join(ENGLISH)
    word = next(word for line in pages[0].lines for word in line[3] if word[5] == "Atenção:")
    assert (pages[0].width, pages[0].height) == (1400, 700)
    assert 85 <= word[0] <= 100 and 80 <= word[1] <= 105 and word[4] > 80
    assert word[2] - word[0] == pytest.approx(font("latin", 32).getlength("Atenção:"), abs=12)


@needs_tesseract
def test_japanese_has_no_spaces_between_its_words(bench: Bench, tmp_path: Path) -> None:
    use_tools(bench.veil)
    (page,) = bench.read(["tesseract-jpn"], sheet(tmp_path / "a.png", JAPANESE, "japanese"))
    assert page.text.replace("\n\n", "\n") == "\n".join(JAPANESE)


@needs_tesseract
def test_japanese_from_top_to_bottom(bench: Bench, tmp_path: Path) -> None:
    use_tools(bench.veil)
    columns = ("日本語の文章を読む練習をしています。", "今日は天気がいいですから公園まで歩いて", "東京の空は青くてとてもきれいでした。",
               "明日も友達と一緒に本を読みます。")  # fmt: skip
    page = Image.new("L", (1200, 1100), 255)
    for number, column in enumerate(columns):
        for at, sign in enumerate(column):
            ImageDraw.Draw(page).text((900 - number * 75, 80 + at * 46), sign, font=font("japanese", 44), fill=0)  # fmt: skip
    page.save(tmp_path / "a.png")
    (found,) = bench.read(["tesseract-jpn"], tmp_path / "a.png")
    assert {line[1] for line in found.lines} == {2}
    # Commas and points have other places in such a text than this picture gives them.
    text = found.text.replace("\n", "")
    places = [text.index(part) for part in ("日本語の文章を読む練習", "今日は天気がいい", "東京の空は青くて", "明日も友達と一緒")]  # fmt: skip
    assert places == sorted(places)


@needs_tesseract
def test_an_empty_page_and_a_broken_one(bench: Bench, tmp_path: Path) -> None:
    use_tools(bench.veil)
    Image.new("L", (800, 600), 255).save(tmp_path / "empty.png")
    (tmp_path / "broken.jpg").write_bytes(b"\xff\xd8\xff" + b"nonsense" * 99)
    good = sheet(tmp_path / "good.png", ENGLISH)

    def work(job: Job) -> list[str]:
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            found = [reading.read(tmp_path / "empty.png").text]
            with pytest.raises(Unreadable):
                reading.read(tmp_path / "broken.jpg")
            return [*found, reading.read(good).text]

    assert bench.end(bench.start(work)).state == SUCCEEDED
    assert bench.result[0] == "" and "quick brown fox" in bench.result[1]


@needs_tesseract
@pytest.mark.skipif(sys.platform != "linux", reason="only Linux shows the limits of a process")
def test_the_helper_can_open_nothing_once_it_has_its_languages(bench: Bench, tmp_path: Path) -> None:
    use_tools(bench.veil)

    def work(job: Job) -> tuple[str, int]:
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            reading.read(sheet(tmp_path / "a.png", ENGLISH))
            assert reading._process is not None
            home = Path("/proc") / str(reading._process._process.pid)
            return (home / "limits").read_text(), int(
                (home / "stat").read_text().rsplit(")", 1)[1].split()[16]
            )

    assert bench.end(bench.start(work)).state == SUCCEEDED
    limits = {line[:26].strip(): line[26:47].strip() for line in bench.result[0].splitlines()}
    assert limits["Max open files"] == limits["Max processes"] == limits["Max file size"] == "0"
    assert int(limits["Max address space"]) == recognition.MEMORY and limits["Max cpu time"].isdigit()
    assert bench.result[1] >= 10


@needs_tesseract
def test_a_changed_language_is_noticed_before_it_is_used(bench: Bench, tmp_path: Path) -> None:
    folder = tmp_path / "tools"
    shutil.copytree(Path(FOLDER).resolve() / "tesseract-eng", folder / "tesseract-eng")
    shutil.copytree(Path(FOLDER).resolve() / "tesseract", folder / "tesseract")
    bench.veil.binaries._folder = folder
    file = folder / "tesseract-eng" / "eng.traineddata"
    data = bytearray(file.read_bytes())
    data[len(data) // 2] ^= 1
    file.write_bytes(bytes(data))
    job = bench.end(bench.start(lambda job: bench.reader.open(job, bench.pictures, ["tesseract-eng"]).__enter__()))  # fmt: skip
    assert job.state == FAILED and "English is missing or damaged" in job.error


# --- With helpers that misbehave ---

HELPER = """import json, sys, time
start = json.loads(sys.stdin.buffer.readline())
def tell(data):
    sys.stdout.buffer.write(len(data).to_bytes(4, "big") + data); sys.stdout.buffer.flush()
tell(b"{}")
while line := sys.stdin.buffer.readline():
    task = json.loads(line)
    pixels = sys.stdin.buffer.read(task["width"] * task["height"])
    ACTION
"""


@pytest.fixture
def pretend(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Set up a language that is only a small file, and let a script play the helper."""
    folder = tmp_path / "programs"
    packages = {item.id: item for item in PACKAGES}
    source = Source("https://words.example/eng.traineddata", 5, hashlib.sha256(b"words").hexdigest())
    packages["tesseract-eng"] = replace(packages["tesseract-eng"], sources={"any": (source,)})
    monkeypatch.setattr(bench.veil.binaries, "_packages", packages)
    monkeypatch.setattr(bench.veil.binaries, "_folder", folder)
    ending = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    for name, file, data in (("tesseract", f"tesseract{ending}", b"x"), ("tesseract-eng", "eng.traineddata", b"words")):  # fmt: skip
        (folder / name).mkdir(parents=True)
        (folder / name / file).write_bytes(data)
        (folder / name / "veil.json").write_text('{"version": "1"}')

    def play(action: str) -> None:
        script = tmp_path / "helper.py"
        script.write_text(HELPER.replace("ACTION", action), "utf-8")
        monkeypatch.setattr(recognition, "SCRIPT", script)

    return play


def read_twice(bench: Bench, path: Path) -> Work:
    def work(job: Job) -> list[str]:
        said = []
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            for _ in range(2):
                try:
                    said.append(reading.read(path).text)
                except Unreadable as exc:
                    said.append(str(exc))
        return said

    return work


@pytest.fixture
def small(tmp_path: Path) -> Path:
    Image.new("L", (30, 20), 255).save(tmp_path / "small.png")
    return tmp_path / "small.png"


LIAR = 'tell(json.dumps({"lines": LINES}).encode())'


@pytest.mark.parametrize("action", [
    "sys.exit(3)", "tell(b'')", "tell(b'nonsense')", "tell(b'[]')", "tell(b'[' * 200000)", "sys.stdout.buffer.write(b'\\xff' * 4); sys.stdout.flush()",
    LIAR.replace("LINES", "[1]"), LIAR.replace("LINES", '[[0, 0, [0, 0, 1], [[0, 0, 9, 9, 90, "a"]]]]'), LIAR.replace("LINES", "[[0, 0, [0, 0, 1, 1], [[0, 0, 9, 9, 90, 5]]]]"),
    LIAR.replace("LINES", '[[0, 0, [0, 0, 1, 1], [[0, 0, float("inf"), 9, 90, "a"]]]]'),
])  # fmt: skip
def test_a_helper_that_dies_or_lies_costs_one_page(bench: Bench, pretend: Any, small: Path, action: str) -> None:  # fmt: skip
    pretend(action)
    assert bench.end(bench.start(read_twice(bench, small))).state == SUCCEEDED
    assert bench.result == ["The text of this page could not be read."] * 2


def test_a_helper_that_hangs_is_ended(bench: Bench, pretend: Any, small: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(recognition, "PAGE_TIMEOUT", 0.5)
    pretend("time.sleep(60)")
    started = time.monotonic()
    assert bench.end(bench.start(read_twice(bench, small))).state == SUCCEEDED
    assert bench.result == ["The text of this page could not be read."] * 2
    assert time.monotonic() - started < 20


def test_stopping_ends_the_helper_in_the_middle_of_a_page(bench: Bench, pretend: Any, small: Path, tmp_path: Path) -> None:  # fmt: skip
    sign = tmp_path / "working"
    pretend(f"open({str(sign)!r}, 'w').close(); time.sleep(60)")
    job = bench.start(read_twice(bench, small))
    wait_for(sign.exists)
    started = time.monotonic()
    bench.veil.jobs.cancel(job.id)
    assert bench.end(job).state == CANCELLED
    assert time.monotonic() - started < 10
    assert not job.folder.exists()


def test_what_the_helper_says_is_cleaned(bench: Bench, pretend: Any, small: Path) -> None:
    words = [
        [0, 0, 9, 9, 95, "a\x00b\u202e\n\ud800c"], [10, 0, 9999, 9, 95, "wide" * 1000], [-5, -5, 5, 5, 900, "e\u0301"],
        [5, 5, 5, 5, 95, "flat"], [0, 0, 9, 9, 10, "|"], [0, 0, 9, 9, 10, "x"], [0, 0, 9, 9, 99, "\u200b"],
    ]  # fmt: skip
    pretend(LIAR.replace("LINES", f"json.loads({json.dumps(json.dumps([[7, 9, [-1, 0, 50, 50], words]]))})"))

    def work(job: Job) -> PageText:
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            return reading.read(small)

    assert bench.end(bench.start(work)).state == SUCCEEDED
    ((start, direction, base, found),) = bench.result.lines
    assert (start, direction, base) == (0, 0, [0, 0, 30, 20])
    assert found == [[0, 0, 9, 9, 95, "abc"], [10, 0, 30, 9, 95, "wide" * 50], [0, 0, 5, 5, 100, "é"], [0, 0, 9, 9, 10, "x"]]  # fmt: skip


@pytest.mark.parametrize("languages", [
    None, [], "tesseract-eng", ["eng"], ["../tesseract-eng"], ["-l"], ["/etc/passwd"], ["tesseract"], ["tesseract-por"], [{}], [["tesseract-eng"]], ["tesseract-eng", None],
])  # fmt: skip
def test_only_languages_that_are_set_up_can_be_chosen(bench: Bench, pretend: Any, languages: Any) -> None:
    with pytest.raises(Problem, match="Choose at least one language"):
        bench.reader.check(languages)
    assert bench.reader.check(["tesseract-eng"] * 9) == ["tesseract-eng"]


def test_a_giant_picture_is_refused_before_it_is_read(bench: Bench, pretend: Any, tmp_path: Path) -> None:
    pretend("tell(b'{\"lines\": []}')")
    Image.new("1", (20_000, 7_000)).save(tmp_path / "giant.png")
    assert bench.end(bench.start(read_twice(bench, tmp_path / "giant.png"))).state == SUCCEEDED
    assert bench.result == ["This picture is too large for this format."] * 2


def test_a_long_picture_fits_the_limit_of_the_helper() -> None:
    from veil.core.media import text_worker

    assert recognition.EDGE**2 <= text_worker.MAX_PIXELS
    assert (recognition.MEMORY, recognition.MAX_WORDS) == (text_worker.MEMORY, text_worker.MAX_WORDS)


def test_a_full_disk_stops_the_work(bench: Bench, pretend: Any, small: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    pretend("tell(b'{\"lines\": []}')")
    monkeypatch.setattr(shutil, "copyfile", lambda *paths: (_ for _ in ()).throw(OSError(28, "full")))
    job = bench.end(bench.start(read_twice(bench, small)))
    assert (job.state, job.error) == (FAILED, "There is not enough free disk space.")


def test_nothing_runs_when_nothing_is_read(bench: Bench, pretend: Any, small: Path) -> None:
    pretend("tell(b'{\"lines\": []}')")
    before = threading.active_count()
    assert bench.end(bench.start(read_twice(bench, small))).state == SUCCEEDED
    assert bench.result == ["", ""]
    bench.pictures.close()
    wait_for(lambda: threading.active_count() <= before + 1)


# --- Attacks on the real library and on what is fetched ---


@needs_tesseract
@pytest.mark.parametrize("kind", ["empty", "noise", "cut", "zeros"])
def test_a_language_that_is_nonsense_only_costs_the_task(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str) -> None:  # fmt: skip
    """The checksum refuses such a file already. This is what happens behind it."""
    folder = tmp_path / "tools"
    for name in ("tesseract", "tesseract-eng"):
        shutil.copytree(Path(FOLDER).resolve() / name, folder / name)
    file = folder / "tesseract-eng" / "eng.traineddata"
    real = file.read_bytes()
    bad = {"empty": b"", "noise": random.Random(1).randbytes(300_000), "cut": real[: len(real) // 2], "zeros": real[:200] + bytes(len(real) - 200)}[kind]  # noqa: S311  # fmt: skip
    file.write_bytes(bad)
    bench.veil.binaries._folder = folder
    monkeypatch.setattr(bench.veil.binaries, "files", lambda name: [file])
    path = sheet(tmp_path / "a.png", ENGLISH)

    def work(job: Job) -> str:
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            return reading.read(path).text

    job = bench.end(bench.start(work))
    if job.state == FAILED:
        assert job.error in ("The text could not be read. Set up the languages again in the settings.",
                             "The text of this page could not be read.")  # fmt: skip
    else:
        assert "quick brown fox" not in bench.result
    assert not list(job.folder.glob("languages-*"))


def test_two_swapped_languages_are_noticed(
    bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both files are real, but each one lies in the place of the other."""
    folder = tmp_path / "programs"
    packages = {item.id: item for item in PACKAGES}
    contents = {"eng": b"first", "por": b"other"}
    for name, data in contents.items():
        source = Source(f"https://words.example/{name}.traineddata", 5, hashlib.sha256(data).hexdigest())
        packages[f"tesseract-{name}"] = replace(packages[f"tesseract-{name}"], sources={"any": (source,)})
        (folder / f"tesseract-{name}").mkdir(parents=True)
        (folder / f"tesseract-{name}" / f"{name}.traineddata").write_bytes(contents["por" if name == "eng" else "eng"])  # fmt: skip
        (folder / f"tesseract-{name}" / "veil.json").write_text('{"version": "1"}')
    monkeypatch.setattr(bench.veil.binaries, "_packages", packages)
    monkeypatch.setattr(bench.veil.binaries, "_folder", folder)
    for name in ("tesseract-eng", "tesseract-por"):
        with pytest.raises(Problem, match="is missing or damaged"):
            bench.veil.binaries.files(name)


@needs_tesseract
def test_hostile_pictures(bench: Bench, tmp_path: Path) -> None:
    """Shapes and patterns that are hard for a program that looks for letters. A good page still works after them."""
    use_tools(bench.veil)
    noise = random.Random(2)  # noqa: S311
    made = {
        "dot": Image.new("L", (1, 1)), "hair": Image.new("L", (4000, 1)), "pole": Image.new("L", (1, 4000), 255), "black": Image.new("L", (2000, 2000)),
        "noise": Image.frombytes("L", (1200, 1200), noise.randbytes(1200 * 1200)),
        "dust": Image.frombytes("L", (1200, 1200), bytes(0 if noise.random() < 0.02 else 255 for _ in range(1200 * 1200))),
        "grid": Image.frombytes("L", (1200, 1200), bytes(0 if x % 9 < 2 or y % 9 < 2 else 255 for y in range(1200) for x in range(1200))),
        "huge": Image.new("L", (9000, 9000), 255),
    }  # fmt: skip
    for name, image in made.items():
        image.save(tmp_path / f"{name}.png")
    good = sheet(tmp_path / "good.png", ENGLISH)

    def work(job: Job) -> list[str]:
        with bench.reader.open(job, bench.pictures, ["tesseract-eng"]) as reading:
            for name in made:
                try:
                    page = reading.read(tmp_path / f"{name}.png")
                except Unreadable:
                    continue
                assert len(page.text) <= recognition.MAX_TEXT and max(page.width, page.height) <= recognition.EDGE  # fmt: skip
            return [reading.read(good).text]

    job = bench.end(bench.start(work))
    assert (job.state, job.error) == (SUCCEEDED, "")
    assert "quick brown fox" in bench.result[0]


@pytest.mark.parametrize("lines", [
    [[0, 0, [0, 0, 1, 1], [[0, 0, 9, 9, 90, "word"]] * 21_000]], [[0, 0, [0, 0, 1, 1], [[0, 0, 9, 9, 90, "x" * 200]] * 5_000]],
    [[0, 0, [0, 0, 1, 1], [[0, 0, 9, 9, 90, "a"]]]] * 30_000,
])  # fmt: skip
def test_a_flood_of_words_is_cut(lines: list[Any]) -> None:
    checked = recognition._checked({"lines": lines}, 100, 100)
    assert sum(len(line[3]) for line in checked) <= recognition.MAX_WORDS
    assert len(recognition.text_of(checked)) <= recognition.MAX_TEXT


@pytest.mark.parametrize("number", [float("nan"), float("inf"), 10**400, None, "9", [1], {}])
def test_strange_numbers_do_not_get_through(number: Any) -> None:
    word = [0, 0, number, 9, 90, "a"]
    try:
        checked = recognition._checked({"lines": [[0, 0, [0, 0, 1, 1], [word]]]}, 100, 100)
    except (ValueError, TypeError, KeyError, OverflowError):
        return  # The caller treats exactly these as an unreadable page.
    assert all(0 <= value <= 100 for line in checked for found in line[3] for value in found[:4])


def test_only_an_addon_that_declared_it_gets_the_reader(veil: Application) -> None:
    assert veil.addons.addons["scan"].context.text_reader.languages() == []
    with pytest.raises(ContractError, match="did not declare"):
        _ = veil.addons.addons["drop"].context.text_reader
