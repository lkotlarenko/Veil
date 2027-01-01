# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speaking instead of typing: a recording of the page arrives, and its words go back once."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.helpers import Browser, Reply, finish, wait_for
from tests.household import invite
from tests.tools import needs_whisper, pretend_ears, program, spoken, use_tools
from veil.app import Application
from veil.core import dictation
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED
from veil.core.transcription import RATE

SECOND = b"\x10\x00" * RATE


def send(browser: Browser, sound: bytes, language: str = "en", length: int | None = None) -> Reply:
    headers: dict[str, str | None] = {"Content-Type": "application/octet-stream", "Content-Length": str(len(sound) if length is None else length)}  # fmt: skip
    return browser.send("POST", f"/api/dictation?language={language}", sound, headers)


@pytest.fixture
def ears(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_ears(veil, monkeypatch)


def words(browser: Browser, job: str) -> Reply:
    return browser.post("/api/dictation/words", {"job": job})


def test_words_come_back_once_and_leave_no_trace(veil: Application, browser: Browser, ears: SimpleNamespace) -> None:  # fmt: skip
    assert browser.get("/api/dictation").json["ready"] is True
    job = send(browser, SECOND, "pt").json["job"]
    done = finish(veil.jobs, job["id"])
    assert done.state == SUCCEEDED and done.result == {} and done.snapshot()["aside"]
    assert ears.heard == [(SECOND, "whisper-base", "pt")]
    assert not done.folder.exists() or not list(done.folder.iterdir())
    assert words(browser, job["id"]).json["text"] == "Hello there."
    assert words(browser, job["id"]).status == 404
    kept = [str(tuple(row)) for row in veil.database.read("SELECT * FROM jobs")]
    assert not any("Hello" in row for row in kept)


@pytest.mark.parametrize(
    ("sound", "language", "status"),
    [(b"", "en", 400), (b"\0" * 100, "en", 400), (SECOND + b"\0", "en", 400), (b"\0" * (dictation.MOST_BYTES + 2), "en", 413), (SECOND, "../x", 400), (SECOND, "xx", 400)],
    ids=["empty", "short", "half", "long", "odd", "unknown"],
)  # fmt: skip
def test_what_is_no_recording(browser: Browser, ears: SimpleNamespace, sound: bytes, language: str, status: int) -> None:  # fmt: skip
    assert send(browser, sound, language).status == status
    assert ears.heard == []


def test_a_recording_is_as_long_as_it_says(veil: Application, ears: SimpleNamespace) -> None:
    recording = dictation.Dictation(veil.jobs, veil.addons.transcriber).receive(dictation.LEAST_BYTES, "en")
    with pytest.raises(Problem, match="too long"):
        recording.write(bytes(dictation.LEAST_BYTES + 2))
    recording.write(bytes(dictation.LEAST_BYTES - 2))
    with pytest.raises(Problem):
        recording.finish()
    assert ears.heard == []


def test_without_the_program_the_page_learns_what_is_missing(browser: Browser) -> None:
    assert browser.get("/api/dictation").json["ready"] is False
    reply = send(browser, SECOND)
    assert (reply.status, reply.json["code"]) == (400, "not_set_up")


def test_no_words_are_said_plainly(veil: Application, browser: Browser, ears: SimpleNamespace) -> None:
    ears.text = ""
    done = finish(veil.jobs, send(browser, SECOND).json["job"]["id"])
    assert done.state == FAILED and "no words" in done.error


def test_a_smaller_model_helps_if_the_memory_is_full(veil: Application, browser: Browser, ears: SimpleNamespace) -> None:  # fmt: skip
    ears.short_of = {"whisper-base", "whisper-small"}
    finish(veil.jobs, send(browser, SECOND).json["job"]["id"])
    assert ears.heard[0][1] == "whisper-tiny"


def test_it_can_be_stopped_and_has_limits(veil: Application, browser: Browser, ears: SimpleNamespace) -> None:
    ears.go.clear()
    jobs = [send(browser, SECOND).json["job"]["id"]]
    wait_for(lambda: ears.heard)
    jobs += [send(browser, SECOND).json["job"]["id"] for _ in range(dictation.MOST_WAITING)]
    assert send(browser, SECOND).status == 429
    for job in reversed(jobs):
        assert browser.post("/api/jobs/cancel", {"id": job}).status == 200
    assert {finish(veil.jobs, job).state for job in jobs} == {CANCELLED}
    ears.go.set()
    for number in range(dictation.MOST_TEXTS + 2):
        last = send(browser, SECOND)
        assert last.status == 200, f"{number}: the sounds of stopped recordings still take up room"
        finish(veil.jobs, last.json["job"]["id"])
    assert len(veil.own.dictation._texts) == dictation.MOST_TEXTS and not veil.own.dictation._sounds


def test_nobody_else_can_read_the_words(veil: Application, browser: Browser, ears: SimpleNamespace) -> None:
    ben = invite(veil, browser, "Ben")
    job = send(browser, SECOND).json["job"]["id"]
    finish(veil.jobs, job)
    assert words(ben.browser, job).status == 404
    assert words(browser, job).status == 200


@needs_whisper
def test_a_real_sentence(veil: Application, browser: Browser, tmp_path: Path) -> None:
    use_tools(veil)
    talk = spoken(tmp_path / "talk.wav", "Front_Left", "Rear_Right")
    command = [program("ffmpeg"), "-v", "error", "-i", str(talk), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]  # fmt: skip
    sound = subprocess.run(command, check=True, capture_output=True, timeout=60).stdout
    job = send(browser, sound).json["job"]["id"]
    done = finish(veil.jobs, job)
    assert done.state == SUCCEEDED, done.error
    said = words(browser, job).json["text"].lower()
    assert all(word in said for word in ("front", "left", "rear", "right"))
