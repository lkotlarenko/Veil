# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speech in the Editor: written down once for a file, corrected, and moved to where it is heard after cutting."""

# ruff: noqa: F811 - fixtures
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.test_films import H264, made, make, part
from tests.test_media_tools import Desk, desk, digest, studio  # noqa: F401 - fixtures
from tests.tools import film, needs_tools, needs_whisper, pretend_speech, spoken
from veil.addons.editor import speech_desk
from veil.addons.editor.addon import EditorAddon
from veil.addons.editor.speech_desk import Piece, fit
from veil.core.errors import Problem
from veil.core.jobs import FAILED, SUCCEEDED, Job
from veil.core.subtitles import Cue, neighbours, parse
from veil.core.transcription import MAX_SEGMENT, Transcript

BASE = "/api/addons/editor/speech"
CHOICE = {"model": "whisper-tiny", "language": "en"}
WORDS = (Cue(200, 1200, "One & two"), Cue(1900, 2900, "Three"), Cue(4000, 5000, "Four"))


@pytest.fixture
def speech(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> Desk:
    pretend_speech(monkeypatch, WORDS)
    return studio


def write_down(desk: Desk, *refs: str) -> Job:
    reply = desk.browser.post(f"{BASE}/start", {"files": list(refs), **CHOICE})
    assert reply.status == 200, reply.json
    return desk.end(reply.json["job"]["id"])


def lines(desk: Desk, ref: str) -> Any:
    return desk.browser.post(f"{BASE}/lines", {"file": ref}).json["lines"]


def text(desk: Desk, form: str, *parts: dict[str, Any]) -> Any:
    return desk.browser.post(f"{BASE}/file", {"form": form, "parts": list(parts)})


# --- Where words are heard after cutting ---


def test_words_move_with_the_cuts() -> None:
    said = Transcript(WORDS, "en")
    pieces = [Piece(3.5, 6, 2, said), Piece(0, 2.3, 1, said), Piece(0, 10, 1, None), Piece(2.3, 3, 0.5, said)]
    assert [(cue.start, cue.end, cue.text) for cue in fit(pieces, subtitles=True)] == [
        (250, 750, "Four"),  # Twice as fast.
        (1450, 2450, "One & two"),
        (13550, 14750, "Three"),  # Its middle is behind the cut, so it is not said twice.
    ]


def test_uncut_words_stay_where_they_are() -> None:
    assert fit([Piece(0, 6, 1, Transcript(WORDS, "en"))], subtitles=False) == list(WORDS)


def test_repeating_a_long_text_has_a_limit() -> None:
    said = Transcript(tuple(Cue(at * 10, at * 10 + 10, "x" * 50) for at in range(5000)), "en")
    with pytest.raises(Problem, match="too much text"):
        fit([Piece(0, 100, 1, said)] * 500, subtitles=False)


# --- Writing down, correcting, saving ---


@needs_tools
def test_a_video_gets_its_text_and_subtitles(speech: Desk) -> None:
    source = film(speech.media / "talk.mp4", *H264, seconds=6)
    before = digest(source)
    (ref,) = speech.refs("talk.mp4")
    assert lines(speech, ref) is None
    assert write_down(speech, ref).state == SUCCEEDED
    assert lines(speech, ref) == [[200, 1200, "One & two"], [1900, 2900, "Three"], [4000, 5000, "Four"]]
    reply = text(speech, "txt", part(ref, 0, 3.5)).json
    assert (reply["text"], reply["name"]) == ("One & two Three", "talk.txt")
    for form in ("srt", "vtt"):
        made_text = text(speech, form, part(ref, 1.5, 6, speed=2)).json["text"]
        assert parse(made_text.encode(), f".{form}") == [Cue(200, 700, "Three"), Cue(1250, 1750, "Four")]
    assert digest(source) == before and speech.leftovers() == []


@needs_tools
def test_a_line_is_corrected_or_left_out(speech: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=6)
    (ref,) = speech.refs("talk.mp4")

    def correct(line: Any, was: Any, now: Any) -> int:
        data = {"file": ref, "line": line, "was": was, "text": now}
        return int(speech.browser.post(f"{BASE}/correct", data).status)

    assert correct(0, "One & two", "1") == 404  # Nothing was written down yet.
    write_down(speech, ref)
    assert correct(1, "Three", "  Drei\n\u202e\x00 –->  ") == 200
    assert correct(1, "Three", "Tres") == 409  # Another device was faster.
    assert correct(2, "Four", " ") == 200
    assert lines(speech, ref) == [[200, 1200, "One & two"], [1900, 2900, "Drei –->"]]
    for line, was, now in ((True, "One & two", "x"), ("0", "One & two", "x"), (0, "One & two", 5), (0, "One & two", None),
                           (0, "One & two", "x" * (MAX_SEGMENT + 1))):  # fmt: skip
        assert correct(line, was, now) == 400
    assert correct(-1, "Drei –->", "x") == correct(99, "x", "y") == 409
    correct(0, "One & two", "<b>a</b> 00:00:01,000 --> 00:00:09,000 {\\an8}")
    (cue, _) = parse(text(speech, "srt", part(ref, 0, 6)).json["text"].encode(), ".srt")
    assert (cue.start, cue.end, cue.top) == (200, 1200, False) and "<" not in cue.text
    assert text(speech, "srt", *[part(ref, 0, 6)] * 501).status == 400
    monkeypatch.setattr(speech_desk, "MAX_TEXT", 60)
    assert correct(1, "Drei –->", "x" * 60) == 400


@needs_tools
def test_subtitles_go_next_to_the_original_and_replace_nothing(speech: Desk) -> None:
    source = film(speech.media / "talk.mp4", *H264, seconds=6)
    before = digest(source)
    (speech.media / "Talk.srt").write_text("my own", encoding="utf-8")
    (ref,) = speech.refs("talk.mp4")

    def save(**more: Any) -> Any:
        return speech.browser.post(f"{BASE}/beside", {"file": ref, "form": "srt", **more})

    assert save().status == 404  # Nothing was written down yet.
    write_down(speech, ref)
    assert speech.browser.post(f"{BASE}/lines", {"file": ref}).json["beside"] is True
    assert [save().json["name"], save().json["name"], save(form="vtt").json["name"]] == [
        "talk.2.srt",
        "talk.3.srt",
        "talk.vtt",
    ]
    assert parse((speech.media / "talk.2.srt").read_bytes(), ".srt") == list(WORDS)
    assert len(neighbours(source, speech.media)) == 4
    assert (speech.media / "Talk.srt").read_text(encoding="utf-8") == "my own"
    for wrong in ("txt", "exe", "../", ""):
        assert save(form=wrong).status == 400
    assert digest(source) == before and speech.leftovers() == []


@needs_tools
def test_a_changed_file_needs_a_new_text(speech: Desk) -> None:
    path = film(speech.media / "talk.mp4", *H264, seconds=6)
    (ref,) = speech.refs("talk.mp4")
    write_down(speech, ref)
    film(path, *H264, seconds=3)
    assert lines(speech, ref) is None and text(speech, "srt", part(ref, 0, 3)).status == 404


@needs_tools
def test_only_a_few_texts_are_kept(speech: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(speech_desk, "KEPT", 1)
    for name in ("a.m4a", "b.m4a"):
        film(speech.media / name, "-vn", "-c:a", "aac", seconds=2)
    one, two = speech.refs("a.m4a", "b.m4a")
    write_down(speech, one, two)
    assert lines(speech, one) is None and lines(speech, two)


@needs_tools
def test_one_file_without_speech_does_not_stop_the_others(speech: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    for name in ("a.m4a", "b.m4a"):
        film(speech.media / name, "-vn", "-c:a", "aac", seconds=2)
    one, two = speech.refs("a.m4a", "b.m4a")
    desk_of = speech.veil.addons.addons["editor"]
    assert isinstance(desk_of, EditorAddon)
    real = desk_of.speech.ffmpeg.write_down

    def picky(job: Job, path: Path, model: str, language: str) -> Transcript:
        if path.name == "a.m4a" or picky_about_all:
            raise Problem("Veil heard no speech in this sound.")
        return real(job, path, model, language)

    picky_about_all = False
    monkeypatch.setattr(desk_of.speech.ffmpeg, "write_down", picky)
    job = write_down(speech, one, two)
    assert (job.state, job.result["files"]) == (SUCCEEDED, 1) and "no speech" in job.result["problem"]
    assert lines(speech, one) is None and lines(speech, two)
    picky_about_all = True
    job = write_down(speech, one, two)
    assert (job.state, job.error) == (FAILED, "Veil heard no speech in this sound.")


# --- Next to a finished video ---


@needs_tools
@pytest.mark.parametrize("form", ["srt", "vtt"])
def test_subtitles_go_next_to_the_video_and_are_found_there(speech: Desk, form: str) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=6)
    (ref,) = speech.refs("talk.mp4")
    write_down(speech, ref)
    job = make(speech, [part(ref, 1.5, 3), part(ref, 3.5, 6)], subtitles=form)
    video = made(speech, job)
    ((written, _),) = neighbours(video, speech.media).values()
    assert parse(written.read_bytes(), f".{form}") == [Cue(400, 1400, "Three"), Cue(2000, 3000, "Four")]
    assert "next to it" in job.result["files"][0]["note"] and speech.leftovers() == []


@needs_tools
def test_a_quick_cut_moves_the_subtitles_too(speech: Desk) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=6)
    (ref,) = speech.refs("talk.mp4")
    write_down(speech, ref)
    video = made(speech, make(speech, [part(ref, 1.8, 6)], quick=True, subtitles="srt"))  # Begins at 1.
    assert parse(video.with_suffix(".srt").read_bytes(), ".srt")[0] == Cue(900, 1900, "Three")


@needs_tools
def test_each_part_has_its_own_subtitles_in_a_download(speech: Desk) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=6)
    (ref,) = speech.refs("talk.mp4")
    write_down(speech, ref)
    job = make(speech, [part(ref, 0, 1.5), part(ref, 3.5, 6), part(ref, 5.2, 6)], together=False, subtitles="srt", folder="")  # fmt: skip
    notes = [row["note"] for row in job.result["files"]]
    assert ["next to it" in note for note in notes] == [True, True, False]
    assert "no subtitles" in notes[2] and job.file.endswith(".zip")
    with zipfile.ZipFile(job.folder / job.file) as archive:
        names = [Path(name) for name in archive.namelist()]
    assert sorted(name.suffix for name in names) == [".mp4"] * 3 + [".srt"] * 2
    assert {name.stem for name in names if name.suffix == ".srt"} < {name.stem for name in names if name.suffix == ".mp4"}  # fmt: skip


# --- What must not work ---


@needs_tools
@pytest.mark.parametrize("data", [
    {"form": "exe"}, {"form": ".srt"}, {"form": "../x"}, {"parts": []}, {"parts": "x"}, {"parts": [5]},
    {"parts": [{"from": 0, "to": 1}]}, {"parts": [{"ref": 5, "from": 0, "to": 1}]},
    {"side": {"from": "0"}}, {"side": {"to": None}}, {"side": {"speed": True}}, {"side": {"speed": [1]}},
])  # fmt: skip
def test_nonsense_is_refused(speech: Desk, data: dict[str, Any]) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=2)
    (ref,) = speech.refs("talk.mp4")
    write_down(speech, ref)
    good: dict[str, Any] = {"form": "srt", "parts": [part(ref, 0, 2) | data.get("side", {})]}
    reply = speech.browser.post(f"{BASE}/file", good | {key: value for key, value in data.items() if key != "side"})  # fmt: skip
    assert reply.status == 400, reply.json


@needs_tools
def test_other_files_and_kinds_are_refused(speech: Desk) -> None:
    film(speech.media / "talk.mp4", *H264, seconds=2, sound=False)
    (speech.media / "notes.txt").write_text("hello")
    (silent,) = speech.refs("talk.mp4")
    root = silent.split(":")[0] + ":" + silent.split(":")[1] if silent.count(":") > 1 else "file"
    for files in ([silent], ["../../etc/passwd"], ["/etc/passwd"], [f"{root}:../x.mp4"], [f"{root}:notes.txt"], [], None, "x", [5]):  # fmt: skip
        reply = speech.browser.post(f"{BASE}/start", {"files": files, **CHOICE})
        assert reply.status in (400, 404), files
    assert (
        speech.browser.post(
            "/api/addons/editor/films/start",
            {"parts": [part(silent)], "format": "mp4", "folder": "", "subtitles": "ass"},
        ).status
        == 400
    )


# --- With the real program ---


@needs_whisper
def test_a_real_voice_becomes_subtitles(studio: Desk) -> None:
    spoken(studio.media / "voice.wav", "Front_Left", "Rear_Right")
    (ref,) = studio.refs("voice.wav")
    job = write_down(studio, ref)
    assert (job.state, job.error) == (SUCCEEDED, "")
    found = parse(text(studio, "srt", part(ref, 0, 60)).json["text"].encode(), ".srt")
    words = re.findall(r"\w+", " ".join(cue.text for cue in found).lower())
    assert words[:2] == ["front", "left"] and studio.leftovers() == []
