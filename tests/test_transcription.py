# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writing down speech: how it works with the real whisper.cpp, and what happens when something is wrong."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import finish, wait_for
from tests.tools import FOLDER, film, needs_tools, needs_whisper, program, spoken, use_tools
from veil.app import Application
from veil.core import memory, transcription
from veil.core.binary_catalog import MODELS, PACKAGES
from veil.core.capabilities import Capabilities
from veil.core.contract import Addon, AddonContext
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job, JobHandler
from veil.core.media import speech_worker
from veil.core.media.encoding import AAC
from veil.core.media.listening import Listening
from veil.core.packages import Source
from veil.core.process import RunningProcess
from veil.core.subtitles import Cue
from veil.core.transcription import NAMES, RATE, Transcriber, Transcript

LIMIT = 100.0


class Heard(Addon):
    id, name, description, icon = "heard", "Heard", "Only for tests.", "music"
    capabilities = Capabilities(required_binaries=("ffmpeg", "ffprobe", "whisper"))


class Deaf(Heard):
    id = "deaf"
    capabilities = Capabilities(required_binaries=("ffmpeg", "ffprobe"))


class Bench:
    """Writes sounds down inside real jobs."""

    def __init__(self, veil: Application) -> None:
        self.veil = veil
        self.context: AddonContext = veil.addons._make(Heard)
        self.transcriber = veil.addons.transcriber
        self.listening = Listening(self.context)
        self.results: dict[str, Any] = {}
        self.work: Callable[[Job, dict[str, Any]], Any] = self._write_down
        handler = JobHandler(run=self._run, timeout=LIMIT, parallel=4)
        veil.jobs.register("bench", {"hear": handler})

    def _write_down(self, job: Job, params: dict[str, Any]) -> Transcript:
        return self.listening.write_down(job, Path(params["path"]), params["model"], params["language"])

    def _run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        self.results[job.id] = self.work(job, params)
        return {}

    def start(self, path: Path, language: str = "auto", model: str = "whisper-tiny") -> Job:
        params = {"path": str(path), "model": model, "language": language}
        return self.veil.jobs.submit("bench", "hear", params, title="Listening")

    def end(self, job: Job) -> Job:
        wait_for(lambda: (now := self.veil.jobs.get(job.id)) and now.finished, LIMIT)
        assert not list(job.folder.glob("*.pcm")), "the plain samples are still there"
        return finish(self.veil.jobs, job.id)

    def hear(self, path: Path, language: str = "auto") -> Transcript:
        job = self.end(self.start(path, language))
        assert (job.state, job.error) == (SUCCEEDED, "")
        found: Transcript = self.results[job.id]
        return found


@pytest.fixture
def bench(veil: Application) -> Bench:
    return Bench(veil)


@pytest.fixture
def real(bench: Bench) -> Bench:
    use_tools(bench.veil)
    return bench


# --- With the real library ---


@needs_whisper
def test_speech_is_written_down_with_its_times(real: Bench, tmp_path: Path) -> None:
    path = spoken(tmp_path / "talk.ogg", "Front_Left", "Front_Right", "Rear_Left", "Rear_Right")
    found = real.hear(path)
    assert found.language == "en"
    words = "".join(sign for sign in found.text.lower() if sign.isalpha() or sign == " ")
    assert "front left" in words and "front right" in words
    assert found.segments[0].start < 1500 and 3000 < found.segments[-1].end <= 9000
    assert [cue.start for cue in found.cues] == sorted(cue.start for cue in found.cues)


@needs_whisper
def test_the_sound_of_a_video_and_a_chosen_language(real: Bench, tmp_path: Path) -> None:
    talk = spoken(tmp_path / "talk.wav", "Front_Center", "Side_Left")
    path = film(tmp_path / "film.mkv", "-c:v", "libx264", "-c:a", "copy", sound=False)
    whole = tmp_path / "whole.mkv"
    command = [program("ffmpeg"), "-v", "error", "-i", str(path), "-i", str(talk), "-c", "copy", str(whole)]
    subprocess.run(command, check=True, timeout=60)
    found = real.hear(whole, "en")
    assert found.language == "en" and "center" in found.text.lower().replace("centre", "center")


@needs_whisper
def test_nothing_is_invented_where_nobody_speaks(real: Bench, tmp_path: Path) -> None:
    command = [program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "20"]
    subprocess.run([*command, str(tmp_path / "quiet.wav")], check=True, timeout=60)
    job = real.end(real.start(tmp_path / "quiet.wav"))
    assert (job.state, job.error) == (FAILED, "Veil heard no speech in this sound.")


@needs_whisper
@pytest.mark.skipif(sys.platform != "linux", reason="only Linux shows the limits of a process")
def test_the_helper_can_open_nothing_once_it_has_its_model(real: Bench) -> None:
    def work(job: Job, params: dict[str, Any]) -> Any:
        library = real.veil.binaries.find("whisper")
        (model,) = real.veil.binaries.files("whisper-tiny")
        start = {
            "library": str(library),
            "model": str(model),
            "language": "en",
            "threads": 2,
            "english": False,
        }
        with transcription._Listening(job, start) as listening:
            listening.hear(bytes(2 * RATE), lambda part: None)
            home = Path("/proc") / str(listening._process._process.pid)
            nice = int((home / "stat").read_text().rsplit(")", 1)[1].split()[16])
            return (home / "limits").read_text(), nice

    real.work = work
    job = real.end(real.start(Path()))
    assert (job.state, job.error) == (SUCCEEDED, "")
    text, nice = real.results[job.id]
    limits = {line[:26].strip(): line[26:47].strip() for line in text.splitlines()}
    assert limits["Max open files"] == limits["Max processes"] == limits["Max file size"] == "0"
    assert int(limits["Max address space"]) == transcription.MEMORY and limits["Max cpu time"].isdigit()
    assert nice >= 15


@needs_whisper
@pytest.mark.parametrize("kind", ["empty", "noise", "cut", "zeros"])
def test_a_model_that_is_nonsense_only_costs_the_task(real: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str) -> None:  # fmt: skip
    """The checksum refuses such a file already. This is what happens behind it."""
    good = next((Path(FOLDER).resolve() / "whisper-tiny").glob("*.bin")).read_bytes()
    bad = {"empty": b"", "noise": random.Random(1).randbytes(300_000), "cut": good[: len(good) // 2], "zeros": good[:200] + bytes(len(good) - 200)}[kind]  # noqa: S311  # fmt: skip
    file = tmp_path / "model.bin"
    file.write_bytes(bad)
    monkeypatch.setattr(real.veil.binaries, "files", lambda name: [file])
    job = real.end(real.start(spoken(tmp_path / "talk.wav", "Front_Left")))
    assert job.state == FAILED
    assert (
        "could not be started" in job.error
        or "could not be written down" in job.error
        or "no speech" in job.error
    )


@needs_whisper
def test_a_changed_model_is_noticed_before_it_is_used(real: Bench, tmp_path: Path) -> None:
    folder = tmp_path / "tools"
    for name in ("whisper", "whisper-tiny", "ffmpeg"):
        shutil.copytree(Path(FOLDER).resolve() / name, folder / name)
    real.veil.binaries._folder = folder
    (file,) = (folder / "whisper-tiny").glob("*.bin")
    data = bytearray(file.read_bytes())
    data[len(data) // 2] ^= 1
    file.write_bytes(bytes(data))
    job = real.end(real.start(spoken(tmp_path / "talk.wav", "Front_Left")))
    assert job.state == FAILED and "Fast is missing or damaged" in job.error


@needs_whisper
def test_another_library_is_refused(tmp_path: Path) -> None:
    """The layout of its structures is only known for one version."""
    library = Path(FOLDER).resolve() / "whisper"
    name = next(path.name for path in library.iterdir() if path.stem == "whisper")
    loaded = Path.cwd()
    try:
        real = speech_worker.load(str(library / name))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                real, "whisper_version", lambda: b"1.9.6-dev"
            )  # What the official file for Macs says.
            speech_worker.check_layout(real)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(speech_worker, "VERSIONS", (b"1.9.7",))
            with pytest.raises(ValueError, match="another version"):
                speech_worker.check_layout(real)
            patch.undo()
            patch.setitem(speech_worker.KNOWN, "beam_size", 5)
            with pytest.raises(ValueError, match="beam_size"):
                speech_worker.check_layout(real)
    finally:
        import os

        os.chdir(loaded)


@needs_whisper
@pytest.mark.parametrize(
    "source",
    [
        "anoisesrc=d=40:a=1",
        "sine=f=50:d=40",
        "sine=f=900:d=0.01",
        "aevalsrc='sgn(sin(9*t))':d=30",
    ],
    ids=["noise", "hum", "moment", "square"],
)
def test_hostile_sounds(real: Bench, tmp_path: Path, source: str) -> None:
    """They may give no text or a wrong one, but nothing breaks. All together take too long on a slow computer."""
    path = tmp_path / "sound.wav"
    ffmpeg = [program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*ffmpeg, source, str(path)], check=True, timeout=60)
    job = real.end(real.start(path))
    assert job.state == SUCCEEDED or job.error == "Veil heard no speech in this sound.", job.error


@needs_tools
@pytest.mark.parametrize("content", [b"", b"RIFF" + b"\xff" * 5000, b"\x1aE\xdf\xa3" + bytes(9000), b"#EXTM3U\nfile:///etc/passwd\n", b"ffconcat version 1.0\nfile '/etc/passwd'\n"])  # fmt: skip
def test_files_that_are_no_sound(pretend: Callable[[str], Bench], tmp_path: Path, content: bytes) -> None:
    bench = pretend("sys.exit(3)")
    path = tmp_path / "bad.wav"
    path.write_bytes(content)
    job = bench.end(bench.start(path))
    assert (job.state, job.error) == (FAILED, "This file could not be read. It may be damaged.")


def test_the_helper_uses_no_graphics_card(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = tmp_path / "model.bin"
    model.write_bytes(b"model")
    options = speech_worker.ModelOptions(use_gpu=True)
    used: list[bool] = []

    def begin(place: int, size: int, wanted: Any) -> None:
        used.append(wanted.use_gpu)

    library = SimpleNamespace(
        whisper_context_default_params_by_ref=lambda: SimpleNamespace(contents=options),
        whisper_init_from_buffer_with_params=begin,
    )
    monkeypatch.setattr(speech_worker, "load", lambda path: library)
    with pytest.raises(ValueError, match="could not be loaded"):
        speech_worker.Listener("library", str(model), "auto", 1)
    assert used == [False]


@needs_whisper
def test_the_helper_takes_ten_minutes_at_most(real: Bench) -> None:
    start = {
        "library": str(real.veil.binaries.find("whisper")),
        "model": str(real.veil.binaries.files("whisper-tiny")[0]),
        "language": "en",
        "threads": 1,
        "english": False,
    }
    question = json.dumps({"samples": speech_worker.MAX_SAMPLES + 1}).encode() + b"\n"
    data = json.dumps(start).encode() + b"\n" + question + bytes(2 * speech_worker.MAX_SAMPLES + 2)
    command = [sys.executable, "-I", "-S", str(transcription.SCRIPT), str(transcription.MEMORY)]
    done = subprocess.run(command, input=data, capture_output=True, timeout=100)
    assert done.stdout == b"\x00\x00\x00\x02{}", "only the answer to the start"


# What a file can do to the times of its sound: begin later than the picture, have times that do not begin at 0, or a gap.
FILES = {
    "plain": ([], 0.0), "late sound": (["-itsoffset", "2.4"], 2.4), "late sound in mp4": (["-itsoffset", "2.4"], 2.4),
    "late file": ([], 0.0), "both": (["-itsoffset", "1.7"], 1.7), "stream": ([], 0.0), "changing pictures": (["-itsoffset", "0.6"], 0.6),
}  # fmt: skip


def shifted(folder: Path, kind: str, sound: Path) -> tuple[Path, float]:
    """Return a video of this kind, and by how much its sound begins after the picture."""
    options, late = FILES[kind]
    ending = {"late sound in mp4": "mp4", "stream": "ts"}.get(kind, "mkv")
    whole = folder / f"whole.{ending}"
    picture = "testsrc2=s=64x48:r=25:d=14" + (
        ",select='lt(mod(n,17),5)'" if kind == "changing pictures" else ""
    )
    subprocess.run([program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", picture, *options, "-i", str(sound), "-map", "0:v", "-map", "1:a",
                    "-c:v", "libx264", *AAC, *(["-fps_mode", "vfr"] if kind == "changing pictures" else []),
                    *(["-output_ts_offset", "5"] if kind in {"late file", "both"} else []), str(whole)], check=True, timeout=60)  # fmt: skip
    return whole, late


@needs_tools
@pytest.mark.parametrize("kind", FILES)
def test_times_count_from_the_first_picture(pretend: Any, tmp_path: Path, kind: str) -> None:
    """The helper says like a real model that everything is one sentence. Whoever speaks begins after three seconds."""
    bench = pretend("tell({'segments': [[0, count * 1000 // 16000, 'Hello there.']], 'language': 'en'})")
    voice = tmp_path / "voice.wav"
    tone = "aevalsrc='between(t,3,5)*0.4*sin(2*PI*300*t)*(0.4+0.6*abs(sin(8*t)))+0.002*random(0)':s=48000:d=9"
    subprocess.run([program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", tone, str(voice)], check=True, timeout=60)  # fmt: skip
    path, late = shifted(tmp_path, kind, voice)
    (cue,) = bench.hear(path).segments
    assert cue.start == pytest.approx((3 + late) * 1000 - 100, abs=90), cue
    assert cue.end == pytest.approx((5 + late) * 1000 + 250, abs=110), cue


@needs_whisper
@pytest.mark.parametrize("kind", ["plain", "both", "late sound in mp4"])
def test_a_real_voice_after_silence_is_on_time(real: Bench, tmp_path: Path, kind: str) -> None:
    talk, later = spoken(tmp_path / "talk.wav", "Front_Center"), tmp_path / "later.wav"
    subprocess.run([program("ffmpeg"), "-v", "error", "-i", str(talk), "-af", "adelay=6000:all=1,apad=pad_dur=3", str(later)], check=True, timeout=60)  # fmt: skip
    path, late = shifted(tmp_path, kind, later)
    found = real.hear(path, "en").segments
    assert found and found[0].start == pytest.approx((6 + late) * 1000, abs=350), found
    assert found[-1].end < (6 + late) * 1000 + 2400, found


# --- With helpers that misbehave ---

HELPER = """import json, os, sys, time
start = json.loads(sys.stdin.buffer.readline())
def tell(data):
    data = data if isinstance(data, bytes) else json.dumps(data).encode()
    sys.stdout.buffer.write(len(data).to_bytes(4, "big") + data); sys.stdout.buffer.flush()
tell(b"{}")
turn = 0
while line := sys.stdin.buffer.readline():
    count = json.loads(line)["samples"]
    samples = sys.stdin.buffer.read(2 * count)
    turn += 1
    ACTION
"""


@pytest.fixture
def pretend(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Bench]:
    """Set up a model that is only a small file, and let a script play the helper. FFmpeg is the real one."""
    folder = tmp_path / "programs"
    packages = {item.id: item for item in PACKAGES}
    source = Source("https://words.example/tiny.bin", 5, hashlib.sha256(b"model").hexdigest())
    packages["whisper-tiny"] = replace(packages["whisper-tiny"], sources={"any": (source,)}, memory=1)
    binaries = bench.veil.binaries
    monkeypatch.setattr(binaries, "_packages", packages)
    ending = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    for name, file, data in (("whisper", f"whisper{ending}", b"x"), ("whisper-tiny", "tiny.bin", b"model")):
        (folder / name).mkdir(parents=True)
        (folder / name / file).write_bytes(data)
        (folder / name / "veil.json").write_text('{"version": "1"}')
    if FOLDER:
        real = Path(FOLDER).resolve() / "ffmpeg"
        find = binaries.find
        ending = ".exe" if sys.platform == "win32" else ""
        monkeypatch.setattr(binaries, "find", lambda name: real / f"{name}{ending}" if name.startswith("ff") else find(name))  # fmt: skip
    monkeypatch.setattr(binaries, "_folder", folder)

    def play(action: str) -> Bench:
        script = tmp_path / "helper.py"
        script.write_text(HELPER.replace("ACTION", action.replace("\n", "\n    ")), "utf-8")
        monkeypatch.setattr(transcription, "SCRIPT", script)
        return bench

    return play


@pytest.fixture
def plain(bench: Bench) -> Callable[..., Job]:
    """Write down samples without FFmpeg. ``seconds`` of a hum, or what is given."""

    def write(seconds: float = 10, language: str = "auto", data: bytes | None = None) -> Job:
        def work(job: Job, params: dict[str, Any]) -> Transcript:
            with bench.transcriber.turn(job):
                file = job.folder / "a.raw"
                file.write_bytes(b"\x00\x10" * int(seconds * RATE) if data is None else data)
                told: list[float] = []
                bench.results["told"] = told
                return bench.transcriber.write_down(
                    job, file, params["model"], params["language"], told.append
                )

        bench.work = work
        return bench.end(bench.start(Path(), language))

    return write


FAILURE = "The speech could not be written down. Try again, or choose another model."


@pytest.mark.parametrize("action", [
    "sys.exit(3)", "tell(b'')", "tell(b'nonsense')", "tell([])", "tell(5)", "tell(b'[' * 200000)", "sys.stdout.buffer.write(b'\\xff' * 4); sys.stdout.flush()",
    "tell({})", "tell({'segments': 5, 'language': 'en'})", "tell({'segments': [1], 'language': 'en'})", "tell({'segments': [[0, 9, 5]], 'language': 'en'})",
    "tell({'segments': [[0, float('inf'), 'a']], 'language': 'en'})", "tell({'segments': [[0, 9, 'a']] * 20001, 'language': 'en'})", "tell({'at': 'x'})",
    "for _ in range(1100): tell({'at': 5}); sys.stdin.buffer.readline()",
])  # fmt: skip
def test_a_helper_that_dies_or_lies_costs_the_task(pretend: Any, plain: Any, action: str) -> None:
    pretend(action)
    job = plain()
    assert (job.state, job.error) == (FAILED, FAILURE)


def test_the_helper_is_alone_and_modest(pretend: Any, plain: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = pretend("tell({'segments': [[0, 9000, f'{sys.flags.isolated} {sys.flags.no_site} {start[\"threads\"]} {sys.argv[1]}']], 'language': 'en'})")  # fmt: skip
    monkeypatch.setattr("os.cpu_count", lambda: 6)
    limits: list[int] = []
    monkeypatch.setattr("veil.core.transcription.RunningProcess", lambda *all, **more: limits.append(more.get("memory", 0)) or RunningProcess(*all, **more))  # type: ignore[func-returns-value]  # fmt: skip
    assert result(bench, plain()).text == f"1 1 3 {transcription.MEMORY}"
    assert limits == [transcription.MEMORY]  # Windows has no other way to limit it.


def test_a_helper_that_hangs_is_ended(pretend: Any, plain: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transcription, "STEP_TIMEOUT", 0.5)
    pretend("time.sleep(60)")
    started = time.monotonic()
    assert plain().error == FAILURE
    assert time.monotonic() - started < 20


def test_a_model_that_does_not_start_is_explained(pretend: Any, plain: Any, tmp_path: Path) -> None:
    pretend("pass")
    (tmp_path / "helper.py").write_text("import sys; sys.exit(1)")
    assert "Choose a smaller one" in plain().error


def test_what_the_helper_says_is_cleaned(pretend: Any, plain: Any) -> None:
    said = [
        [0, 1000, " a\x00b\u202e \n\n c\ud800 "], [500, 99_999_999, "<b>bold</b>"], [-5, 2000, "late\u2028\ufffd"], [3000, 3000, "flat"],
        [3000, 4000, "\u200b"], [3000, 4000, "..."], [4000, 5000, "x" * 5000], [6000, 5000, "back"],
    ]  # fmt: skip
    bench = pretend(
        f"tell({{'segments': json.loads({json.dumps(json.dumps(said))}), 'language': '../../etc'}})"
    )
    found = result(bench, plain(10))
    assert found.language == ""
    assert found.segments == (
        Cue(0, 1000, "ab c"), Cue(500, 10_000, "<b>bold</b>"), Cue(500, 2000, "late"), Cue(4000, 5000, "x" * 1000),
    )  # fmt: skip


def result(bench: Bench, job: Job) -> Transcript:
    assert (job.state, job.error) == (SUCCEEDED, "")
    found: Transcript = bench.results[job.id]
    return found


def test_a_long_sound_is_read_in_parts_that_begin_with_a_sentence(pretend: Any, plain: Any) -> None:
    """The last sentence of a part may be cut, so the next one begins with it. Nothing is lost or said twice."""
    bench = pretend(
        "length = count * 1000 // 16000\n"
        "tell({'at': 50}); sys.stdin.buffer.readline()\n"
        "tell({'segments': [[t, min(t + 70000, length), f'{turn} {t}'] for t in range(0, length, 70000)], 'language': 'pt' if turn == 1 else 'en'})"
    )
    found = result(bench, plain(1500))
    assert found.language == "pt"
    assert found.segments[0].start == 0 and found.segments[-1].end == 1_500_000
    assert all(one.end == two.start for one, two in zip(found.segments, found.segments[1:], strict=False))
    assert [item.start for item in found.segments] == list(range(0, 1_500_000, 70_000))
    told = bench.results["told"]
    assert told == sorted(told) and told[-1] == 1.0


def test_a_part_without_an_end_does_not_repeat_for_ever(pretend: Any, plain: Any) -> None:
    bench = pretend("tell({'segments': [[0, 10, f'{turn} a'], [20, 600000, f'{turn} b']], 'language': 'en'})")
    found = result(bench, plain(1300))
    assert [item.text for item in found.segments] == ["1 a", "1 b", "2 a", "2 b", "3 a", "3 b"]


def test_a_sentence_that_never_ends_is_kept_a_few_times(pretend: Any, plain: Any) -> None:
    bench = pretend("tell({'segments': [[t, t + 100, 'Thank you.'] for t in range(0, 9000, 100)], 'language': 'en'})")  # fmt: skip
    assert len(result(bench, plain()).segments) == transcription.MAX_REPEATS


def test_words_in_silence_are_left_out(pretend: Any, plain: Any) -> None:
    bench = pretend("tell({'segments': [[0, 1000, 'you'], [1000, 2000, 'Hello.']], 'language': 'en'})")
    found = result(bench, plain(data=bytes(2 * RATE) + b"\x00\x10" * RATE))
    assert found.text == "Hello."


def test_too_much_text_is_refused(pretend: Any, plain: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    pretend("tell({'segments': [[t, t + 1, f'{t} words'] for t in range(200)], 'language': 'en'})")
    monkeypatch.setattr(transcription, "MAX_TEXT", 1000)
    assert "too much text" in plain().error
    monkeypatch.undo()


def test_too_many_segments_are_refused(pretend: Any, plain: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    pretend("tell({'segments': [[t, t + 1, f'{t} words'] for t in range(200)], 'language': 'en'})")
    monkeypatch.setattr(transcription, "MAX_SEGMENTS", 100)
    assert plain().state == FAILED


def test_a_sound_that_is_too_long_is_refused(pretend: Any, plain: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    pretend("tell({'segments': [], 'language': 'en'})")
    monkeypatch.setattr(transcription, "LONGEST", 5)
    assert "longer than" in plain(10).error


# --- With FFmpeg before it ---


@needs_tools
def test_a_long_file_is_refused_before_any_work(pretend: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    bench = pretend("tell({})")
    path = film(tmp_path / "long.mkv", seconds=6)
    assert bench.listening.check_speech(path, path.name) == pytest.approx(6, abs=0.2)
    monkeypatch.setattr(transcription, "LONGEST", 5)
    with pytest.raises(Problem, match="longer than"):
        bench.listening.check_speech(path, path.name)


@needs_tools
def test_the_samples_never_fill_the_disk(pretend: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    bench = pretend("tell({'segments': [[0, 900, 'Hello.']], 'language': 'en'})")
    limits: list[Any] = []
    real = Listening._write
    monkeypatch.setattr(Listening, "_write", lambda *all, **more: limits.append(more.get("limit")) or real(*all, **more))  # type: ignore[func-returns-value]  # fmt: skip
    bench.end(bench.start(film(tmp_path / "film.mkv")))
    assert limits == [(transcription.LONGEST + 1) * RATE * 2]


@needs_tools
def test_a_file_that_hides_its_length_is_still_refused(pretend: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    bench = pretend("tell({'segments': [[0, 500, 'Hello.']], 'language': 'en'})")
    path = tmp_path / "long.wav"
    command = [program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=d=30", str(path)]
    subprocess.run(command, check=True, timeout=60)
    from veil.core.media import listening

    for module in (transcription, listening):
        monkeypatch.setattr(module, "LONGEST", 10)
    refused = bench.end(bench.start(path))
    assert refused.state == FAILED and "longer than" in refused.error
    # Its header says something else than what comes out.
    look = Listening.look_at
    monkeypatch.setattr(Listening, "look_at", lambda *all: replace(look(*all), duration=1.0))
    refused = bench.end(bench.start(path))
    assert refused.state == FAILED and "longer than" in refused.error


@needs_tools
def test_stopping_ends_everything_and_leaves_nothing(pretend: Any, tmp_path: Path) -> None:
    sign = tmp_path / "working"
    bench = pretend(f"open({str(sign)!r}, 'w').close(); time.sleep(60)")
    job = bench.start(film(tmp_path / "a.mkv", "-c:v", "libx264"))
    wait_for(sign.exists)
    started = time.monotonic()
    bench.veil.jobs.cancel(job.id)
    assert bench.end(job).state == CANCELLED
    assert time.monotonic() - started < 10
    assert not job.folder.exists()


@needs_tools
def test_a_full_disk_stops_the_work(pretend: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = pretend("tell({'segments': [[0, 500, 'Hello.']], 'language': 'en'})")
    path = film(tmp_path / "a.mkv", "-c:v", "libx264")
    job = bench.start(path)
    assert bench.end(job).state == SUCCEEDED
    monkeypatch.setattr(bench.veil.jobs, "has_space", lambda needed: needed == 0)
    assert bench.end(bench.start(path)).error == "There is not enough free disk space."


@needs_tools
def test_a_video_without_sound_is_explained(pretend: Any, tmp_path: Path) -> None:
    bench = pretend("sys.exit(3)")
    path = film(tmp_path / "mute.mkv", "-c:v", "libx264", sound=False)
    assert bench.end(bench.start(path)).error == "There is no sound in “mute.mkv”."


# --- One after the other ---


def test_only_one_sound_at_a_time_and_waiting_costs_nothing(pretend: Any, tmp_path: Path) -> None:
    bench = pretend("pass")
    inside: list[int] = []
    most: list[int] = []
    go = threading.Event()

    def work(job: Job, params: dict[str, Any]) -> None:
        with bench.transcriber.turn(job):
            inside.append(1)
            most.append(len(inside))
            go.wait(20)
            inside.pop()

    bench.work = work
    first = bench.start(Path())
    wait_for(lambda: inside)
    others = [bench.start(Path()) for _ in range(3)]
    wait_for(lambda: all((now := bench.veil.jobs.get(job.id)) and now.current for job in others))
    waiting = bench.veil.jobs.get(others[0].id)
    assert waiting and waiting.current == "Waiting for another recording"
    started = time.monotonic()
    bench.veil.jobs.cancel(others[1].id)  # One that waits can be stopped at once.
    assert bench.end(others[1]).state == CANCELLED and time.monotonic() - started < 3
    go.set()
    assert {bench.end(job).state for job in (first, others[0], others[2])} == {SUCCEEDED}
    assert set(most) == {1}


def test_a_failure_gives_the_turn_back(pretend: Any, plain: Any) -> None:
    pretend("sys.exit(3)")
    assert plain().state == FAILED
    pretend("tell({'segments': [[0, 500, 'Hello.']], 'language': 'en'})")
    assert plain().state == SUCCEEDED


# --- What can be chosen ---


def test_nothing_is_offered_before_it_is_set_up(bench: Bench) -> None:
    assert bench.transcriber.options()["models"] == []
    with pytest.raises(Problem, match="not set up yet"):
        bench.transcriber.check("whisper-tiny", "auto")


@pytest.mark.parametrize(("model", "language"), [
    (None, "auto"), ("", "auto"), ("tiny", "auto"), ("whisper", "auto"), ("whisper-base", "auto"), ("../whisper-tiny", "auto"), (["whisper-tiny"], "auto"),
    ({}, "auto"), ("whisper-tiny", None), ("whisper-tiny", ""), ("whisper-tiny", "xx"), ("whisper-tiny", "--help"), ("whisper-tiny", ["en"]), ("whisper-tiny", {}),
])  # fmt: skip
def test_only_what_is_set_up_can_be_chosen(pretend: Any, model: Any, language: Any) -> None:
    bench = pretend("pass")
    with pytest.raises(Problem, match="Choose a"):
        bench.transcriber.check(model, language)
    assert bench.transcriber.check("whisper-tiny", "pt") == ("whisper-tiny", "pt")


def test_the_usual_languages_come_first(pretend: Any) -> None:
    offered = pretend("pass").transcriber.options()
    assert [item["name"] for item in offered["languages"][:3]] == ["English", "Japanese", "Portuguese"]
    rest = [item["name"] for item in offered["languages"][3:]]
    assert rest == sorted(rest) and len(offered["languages"]) == len(NAMES) == 99
    assert [item["id"] for item in offered["models"]] == ["whisper-tiny"]


@needs_whisper
def test_the_library_knows_every_language_of_the_list() -> None:
    library = next(path for path in (Path(FOLDER).resolve() / "whisper").iterdir() if path.stem == "whisper")
    code = "import sys; sys.path.insert(0, sys.argv[1]); import speech_worker as w; l = w.load(sys.argv[2]); print([n for n in sys.argv[3].split() if not 0 <= l.whisper_lang_id(n.encode()) < 99])"  # fmt: skip
    folder = str(Path(speech_worker.__file__).parent)
    command = [sys.executable, "-S", "-c", code, folder, str(library), " ".join(NAMES)]
    assert subprocess.run(command, capture_output=True, text=True, timeout=60, check=True).stdout == "[]\n"


def test_too_little_memory_is_said_before_the_start(pretend: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = pretend("pass")
    small = Transcriber(bench.veil.binaries, free=lambda: 0)
    with pytest.raises(Problem, match="too little free memory for the model “Fast”"):
        small.check("whisper-tiny", "auto")
    Transcriber(bench.veil.binaries, free=lambda: None).check("whisper-tiny", "auto")
    needs = [model.memory for model in MODELS]
    assert needs == sorted(needs) and needs[0] > 100_000_000 and needs[-1] < transcription.MEMORY


def test_free_memory_is_known_here() -> None:
    free = memory.free_memory()
    assert free is not None and 10_000_000 < free < 2**50


def test_only_addons_that_said_so_can_listen(veil: Application) -> None:
    with pytest.raises(ContractError, match="did not declare the program whisper"):
        _ = veil.addons._make(Deaf).transcriber


def test_the_limits_of_both_sides_fit() -> None:
    assert speech_worker.MAX_SAMPLES == transcription.WINDOW * RATE and speech_worker.RATE == RATE


def test_text_has_paragraphs_where_nobody_speaks() -> None:
    parts = (
        Cue(0, 900, "Hello."),
        Cue(900, 1500, "How are you?"),
        Cue(4000, 5000, "日本"),
        Cue(5000, 5500, "です。"),
        Cue(5500, 6000, "Yes."),
    )
    assert Transcript(parts, "en").text == "Hello. How are you?\n\n日本です。 Yes."
