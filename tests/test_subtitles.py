# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Subtitle files become times and plain text, whatever they contain."""

from __future__ import annotations

import itertools
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, wait_for
from veil.app import Application
from veil.core import subtitles
from veil.core.errors import Problem
from veil.core.subtitles import Cue, parse, split_text, write

SRT = "1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>Hello</i> you\r\nand you\r\n\r\n2\r\n00:01:00,5 --> 00:01:01,000\r\n{\\an8}Up\r\n"
VTT = """WEBVTT - title

STYLE
::cue { background: url(https://evil.example/x) }

NOTE 00:00 is no time

name
00:01.000 --> 00:02.000 line:0 align:start
<v Anna>Fish &amp; chips <00:00:01.500><c.loud>now</c>

01:00:00.000 --> 01:00:01.000 line:90%
Late
"""
ASS = """[Script Info]
Title: x
[V4+ Styles]
Format: Name, Fontname
Style: Default,Arial
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Comment: 0,0:00:00.00,0:00:09.00,Default,,0,0,0,,Not this
Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\\pos(1,2)\\an8}Hello, {\\i1}you{\\i0}\\Nand\\hyou
Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,{\\p1}m 0 0 l 100 0{\\p0}
Dialogue: 0,wrong,0:00:04.00,Default,,0,0,0,,No time
[Fonts]
Dialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,Outside
"""


def test_every_format_becomes_the_same() -> None:
    assert parse(SRT.encode(), ".srt") == [
        Cue(1000, 2500, "Hello you\nand you"), Cue(60_500, 61_000, "Up", top=True)
    ]  # fmt: skip
    assert parse(VTT.encode(), ".VTT") == [
        Cue(1000, 2000, "Fish & chips now", top=True), Cue(3_600_000, 3_601_000, "Late")
    ]  # fmt: skip
    assert parse(ASS.encode(), ".ass") == [Cue(1000, 2500, "Hello, you\nand you", top=True)]


@pytest.mark.parametrize("coding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_old_files_keep_their_letters(coding: str) -> None:
    data = "1\n00:00:01,000 --> 00:00:02,000\nGrüße, señor\n".encode(coding)
    assert parse(data, ".srt")[0].text == "Grüße, señor"


def test_small_mistakes_in_files_do_no_harm() -> None:
    text = "7\n00:00:05,000 --> 00:00:06,000\nB\n8\n00:00:01,000 --> 00:00:02,000\nA\n\n9\n00:00:09,000 --> 00:00:08,000\nBackwards\n\n00:00:03,000 --> 00:00:04,000\n   \n"
    assert parse(text.encode(), ".srt") == [Cue(1000, 2000, "A"), Cue(5000, 6000, "B")]
    kept = "1\n00:00:01,000 --> 00:00:02,000\n3 < 4 and I <3 you\n"
    assert parse(kept.encode(), ".srt")[0].text == "3 < 4 and I <3 you"


ATTACKS = [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg/onload=alert(1)>",
    "<iframe src='javascript:alert(1)'></iframe>", "<a href=javascript:alert(1)>x</a>", "<b onclick=alert(1)>b</b>",
    "&lt;script&gt;alert(1)&lt;/script&gt;", "&#60;img src=x onerror=alert(1)&#62;", "<scr<b>ipt>alert(1)</scr</b>ipt>",
    "{\\fn<script>}x", "\x00\x1b[31mred\x07", "</p><style>*{display:none}</style>", "a\u2028b\u2029c", "<" * 5000,
    "{" * 5000, "<a" * 3000, "{\\" * 3000, "&" * 5000, "\ud7ff\ue000\U000f0000",
]  # fmt: skip


@pytest.mark.parametrize("ending", [".srt", ".vtt", ".ass"])
@pytest.mark.parametrize("attack", ATTACKS)
def test_attacks_stay_text(attack: str, ending: str) -> None:
    """The page shows them with textContent, see test_ui_subtitles.py. Here: small, printable and quick."""
    if ending == ".ass":
        text = f"[Events]\nFormat: Start, End, Text\nDialogue: 0:00:01.00,0:00:02.00,ok {attack}\n"
    else:
        text = f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nok {attack}\n"
    started = time.perf_counter()
    cues = parse(text.encode("utf-8", "replace"), ending)
    assert time.perf_counter() - started < 1
    assert len(cues) == 1 and cues[0].text.startswith("ok") and len(cues[0].text) <= subtitles.MAX_TEXT
    assert all(letter == "\n" or letter.isprintable() or letter == "\u3000" for letter in cues[0].text)


@pytest.mark.parametrize("ending", [".srt", ".vtt"])
@pytest.mark.parametrize(
    "attack",
    [
        *ATTACKS,
        "a --> b",
        "1\n\n2\n00:00:03,000 --> 00:00:09,000\nextra",
        "WEBVTT",
        "NOTE x",
        "7",
        "{\\an8}up",
    ],
)
def test_what_is_written_has_no_other_meaning(attack: str, ending: str) -> None:
    cues = [Cue(0, 900, f"ok {attack}"), Cue(3_723_004, 3_724_000, "last")]
    text = write(cues, ending)
    body = text.removeprefix("WEBVTT\n\n")
    assert "\0" not in text and text.count(" --> ") == 2
    if ending == ".vtt":
        assert text.startswith("WEBVTT\n\n") and "<" not in body
    else:
        assert not re.search(r"</?[A-Za-z][^<>]{0,300}>|\{\\[^{}]{0,300}\}", body)
    first, last = parse(text.encode(), ending)
    assert (first.start, first.end) == (0, 900) and first.text.startswith("ok") and not first.top
    assert last == Cue(3_723_004, 3_724_000, "last")


def test_plain_text_survives_both_kinds() -> None:
    cues = [
        Cue(1000, 2500, "3 < 4 & I <3 you,\nJürgen"),
        Cue(2500, 4000, "日本語です。"),
        Cue(5000, 5001, "42"),
    ]
    assert parse(write(cues, ".vtt").encode(), ".vtt") == cues
    assert parse(write(cues, ".srt").encode(), ".srt") == cues
    assert write(cues[2:], ".srt") == "1\n00:00:05,000 --> 00:00:05,001\n42\n"
    assert write([Cue(5, 5, "never"), Cue(-1, 5, "never"), Cue(1, 2, " \0 ")], ".srt") == ""


def test_long_texts_become_several_short_ones() -> None:
    text = "This is the first sentence, which is rather long for one line. " * 4
    made = split_text(Cue(10_000, 30_000, text.strip()))
    assert " ".join(cue.text for cue in made).replace("\n", " ") == text.strip()
    assert len(made) > 2 and all(len(line) <= subtitles.LINE for cue in made for line in cue.text.split("\n"))
    assert (made[0].start, made[-1].end) == (10_000, 30_000)
    assert all(one.end == two.start for one, two in itertools.pairwise(made))
    japanese = "今日は天気がいいですから、公園まで歩いて行きました。" * 6
    parts = split_text(Cue(0, 9000, japanese))
    assert "".join(cue.text for cue in parts).replace("\n", "") == japanese
    assert all(len(line) <= subtitles.LINE // 2 for cue in parts for line in cue.text.split("\n"))
    assert parts[0].text.endswith("。")
    assert split_text(Cue(0, 1000, "Short.")) == [Cue(0, 1000, "Short.")]
    assert "".join(cue.text for cue in split_text(Cue(0, 9000, "x" * 500))).replace("\n", "") == "x" * 500


def test_noise_never_breaks_the_reader() -> None:
    chance = random.Random(5)  # noqa: S311 - the same noise every time
    pieces = ["00:00:01,000 --> 00:00:02,000", "\n", "\r", "<", ">", "{", "}", "\\", ",", ":", "[Events]", "Format:",
              "Start,End,Text", "Dialogue:", "0:00:01.00", "line:", "%", "\0", "é", "9" * 30, "&amp;", "-->"]  # fmt: skip
    for number in range(600):
        text = "".join(chance.choice(pieces) for _ in range(120))
        try:
            cues = parse(text.encode(), (".srt", ".vtt", ".ass")[number % 3])
        except Problem:
            continue
        assert all(cue.text and 0 <= cue.start < cue.end for cue in cues)


def test_large_files_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(Problem, match="up to 8 MB"):
        parse(b" " * (subtitles.MAX_SIZE + 1), ".srt")
    monkeypatch.setattr(subtitles, "MAX_CUES", 5)
    with pytest.raises(Problem, match="too many"):
        parse(("00:00:01,000 --> 00:00:02,000\nx\n\n" * 6).encode(), ".srt")
    for nothing in (b"", b"hello", bytes(range(256)) * 50):
        with pytest.raises(Problem, match="no subtitles"):
            parse(nothing, ".srt")


def test_eight_megabytes_take_only_a_moment() -> None:
    line = b"00:00:01,000 --> 00:00:02,000\n" + b"<a{\\" * 105 + b"\n\n"
    data = line * (subtitles.MAX_SIZE // len(line))
    started = time.perf_counter()
    with pytest.raises(Problem):
        parse(data * 1, ".srt") and parse(b"\n".join([data, data]), ".srt")
    assert time.perf_counter() - started < 20


def test_line_ends_that_a_program_doubled_are_no_empty_lines() -> None:
    doubled = SRT.replace("\r\n", "\r\r\n").encode()
    assert parse(doubled, ".srt") == parse(SRT.encode(), ".srt")


# --- Next to a video ---


@pytest.fixture
def films(veil: Application, browser: Browser, tmp_path: Path) -> tuple[Path, str]:
    folder = tmp_path / "films"
    (folder / "inside").mkdir(parents=True)
    (folder / "inside" / "clip.mp4").write_bytes(b"video")
    veil.addons.addons["gallery"].context.settings.set("folders", [str(folder)])
    browser.post("/api/addons/gallery/scan", {})
    found: list[Any] = []

    def ready() -> bool:
        found[:] = browser.get("/api/files?source=gallery&kinds=video").json["items"]
        return bool(found)

    wait_for(ready)
    return folder / "inside", found[0]["ref"]


def test_files_with_the_same_name_belong_to_a_video(browser: Browser, films: tuple[Path, str]) -> None:
    folder, ref = films
    for name in ("clip.srt", "clip.pt-BR.vtt", "CLIP.en.forced.SRT", "clip2.srt", "clips.srt", "clip.txt", "other.srt",
                 "clip.mp4.html"):  # fmt: skip
        (folder / name).write_bytes(SRT.encode())
    (folder / "clip.de.srt").mkdir()
    tracks = browser.get(f"/api/subtitles?ref={ref}").json["tracks"]
    assert [(track["label"], track["type"]) for track in tracks] == [
        ("", "SRT"), ("pt-BR", "VTT"), ("en.forced", "SRT")
    ]  # fmt: skip
    assert str(folder) not in str(tracks) and "clip" not in str(tracks)
    cues = browser.get(f"/api/subtitles/cues?ref={ref}&track={tracks[0]['id']}").json["cues"]
    assert cues == [[1000, 2500, "Hello you\nand you", 0], [60500, 61000, "Up", 1]]
    (folder / "clip.srt").unlink()
    assert browser.get(f"/api/subtitles/cues?ref={ref}&track={tracks[0]['id']}").status == 404


@pytest.mark.skipif(os.name == "nt", reason="needs a special right on Windows")
def test_links_lead_nowhere(browser: Browser, films: tuple[Path, str], tmp_path: Path) -> None:
    folder, ref = films
    secret = tmp_path / "secret.srt"
    secret.write_text(SRT)
    (folder / "clip.en.srt").symlink_to(secret)
    (folder / "clip.de.srt").symlink_to(folder / "clip.en.srt")
    if sys.platform != "win32":
        os.mkfifo(folder / "clip.fr.srt")
    assert browser.get(f"/api/subtitles?ref={ref}").json["tracks"] == []


def test_nobody_reads_other_files(browser: Browser, films: tuple[Path, str]) -> None:
    folder, ref = films
    (folder / "clip.srt").write_text(SRT)
    for track in ("../../secret", "0" * 16, "clip.srt", "%2e%2e"):
        assert browser.get(f"/api/subtitles/cues?ref={ref}&track={track}").status == 404
    assert (
        browser.get(f"/api/subtitles/cues?ref={ref}").status == 400
    )  # The video itself is no subtitle file.
    for wrong in ("", "gallery:999999", "gallery:../clip.srt", "nobody:1", "upload:../../x"):
        assert browser.get(f"/api/subtitles?ref={wrong}").status == 400
    stranger = Browser(browser.port)
    assert stranger.get(f"/api/subtitles?ref={ref}").status == 401


def test_a_file_from_a_device_or_from_drop(browser: Browser) -> None:
    raw: dict[str, str | None] = {"Content-Type": "application/octet-stream", "X-Veil-Name": "mine.ass"}
    sent = browser.send("POST", "/api/files/upload", ASS.encode(), raw).json["file"]
    assert sent["kind"] == "subtitle"
    cues = browser.get(f"/api/subtitles/cues?ref={sent['ref']}").json["cues"]
    assert cues == [[1000, 2500, "Hello, you\nand you", 1]]
