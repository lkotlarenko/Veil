# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Editing sound, through the addresses that the page uses and with the real FFmpeg."""

from __future__ import annotations

import io
import itertools
import math
import subprocess
import threading
import time
import wave
from array import array
from collections import namedtuple
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import wait_for
from tests.test_media_tools import Desk, desk, digest, studio  # noqa: F401 - fixtures
from tests.tools import Listener, film, needs_tools, program
from veil.addons.editor.addon import EditorAddon
from veil.addons.editor.sound_desk import KEPT_WAVES, step_of
from veil.addons.editor.sound_recipe import BANDS, MAX_CUTS, Look, clean_song
from veil.addons.editor.sounds import MOST_POINTS, QUIET
from veil.core.errors import Problem
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media import listening
from veil.core.media.listening import Listening
from veil.core.media.metadata import MAX_LINE
from veil.core.media.work import Delivery

BASE = "/api/addons/editor/sounds"


def tone(path: Path, *options: str, source: str = "sine=frequency=440:duration=4", rate: int = 44100) -> Path:
    """A sound from one of FFmpeg's own generators."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        program("ffmpeg"),
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        source,
        "-ar",
        str(rate),
        *options,
    ]
    subprocess.run([*command, str(path)], check=True, timeout=60)
    return path


def steps(path: Path, *options: str) -> Path:
    """Three seconds: 300 Hz, then 1000 Hz, then 3000 Hz."""
    return tone(path, *options, source="aevalsrc='0.4*sin(2*PI*t*if(lt(t,1),300,if(lt(t,2),1000,3000)))':d=3")


def part(ref: str, start: float = 0, end: float = 4) -> dict[str, Any]:
    return {"ref": ref, "from": start, "to": end}


def start(studio: Desk, parts: list[dict[str, Any]], **options: Any) -> Any:  # noqa: F811
    data = {"parts": parts, "format": "wav", "folder": studio.folder, **options}
    return studio.browser.post(f"{BASE}/start", data)


def make(studio: Desk, parts: list[dict[str, Any]], **options: Any) -> Job:  # noqa: F811
    reply = start(studio, parts, **options)
    assert reply.status == 200, reply.json
    return studio.end(reply.json["job"]["id"])


def made(studio: Desk, job: Job, number: int = 0) -> Path:  # noqa: F811
    assert (job.state, job.error) == (SUCCEEDED, ""), job.error
    row = job.result["files"][number]
    assert row["state"] == "done", row
    return studio.media / "Edited" / str(row["name"])


class Heard:
    """What is in a finished sound: how loud it is, and how much of one tone it has."""

    def __init__(self, path: Path) -> None:
        command = [program("ffmpeg"), "-v", "error", "-i", str(path), "-f", "wav", "-c:a", "pcm_s16le", "-"]
        data = subprocess.run(command, check=True, capture_output=True, timeout=60).stdout
        with wave.open(io.BytesIO(data)) as file:
            self.rate, self.channels = file.getframerate(), file.getnchannels()
            samples = array("h", file.readframes(1 << 30))
        self.left = samples[:: self.channels]
        self.right = samples[self.channels - 1 :: self.channels]

    @property
    def seconds(self) -> float:
        return float(len(self.left) / self.rate)

    def _piece(self, start: float, end: float) -> array[int]:
        return self.left[int(start * self.rate) : int(end * self.rate)]

    def loud(self, start: float, end: float) -> float:
        """In decibels, 0 is as loud as possible."""
        piece = self._piece(start, end)
        return 10 * math.log10(max(sum(value * value for value in piece) / len(piece) / 32768**2, 1e-12))

    def has(self, frequency: float, start: float, end: float) -> float:
        """How strong one tone is, in decibels."""
        piece = self._piece(start, end)
        turn = 2 * math.pi * frequency / self.rate
        real = sum(value * math.cos(turn * at) for at, value in enumerate(piece))
        other = sum(value * math.sin(turn * at) for at, value in enumerate(piece))
        return 20.0 * math.log10(max(2 * math.hypot(real, other) / len(piece) / 32768, 1e-9))

    def pitch(self, start: float, end: float) -> float:
        """The frequency of a simple tone, from how often it crosses the middle."""
        piece = self._piece(start, end)
        ups = sum(1 for now, then in itertools.pairwise(piece) if now < 0 <= then)
        return float(ups / (len(piece) / self.rate))


# --- Cutting and joining ---


@needs_tools
@pytest.mark.parametrize(
    ("name", "options", "form"),
    [("a.mp3", ("-c:a", "libmp3lame"), "mp3"), ("a.m4a", ("-c:a", "aac"), "m4a"),
     ("a.opus", ("-c:a", "libopus"), "opus")],
)  # fmt: skip
def test_a_simple_cut_loses_nothing(studio: Desk, name: str, options: tuple[str, ...], form: str) -> None:  # noqa: F811
    source = tone(studio.media / name, *options, rate=48000)
    before = digest(source)
    (ref,) = studio.refs(name)
    job = make(studio, [part(ref, 1, 3)], format=form)
    result = made(studio, job)
    assert "exactly as before" in job.result["files"][0]["note"]
    assert abs(studio.look(result).duration - 2) < 0.12
    assert digest(source) == before and studio.leftovers() == []


@needs_tools
def test_a_piece_in_the_middle_is_cut_out_exactly(studio: Desk) -> None:  # noqa: F811
    steps(studio.media / "a.wav")
    (ref,) = studio.refs("a.wav")
    heard = Heard(made(studio, make(studio, [part(ref, 0, 1), part(ref, 2, 3)])))
    assert abs(heard.seconds - 2) < 0.01
    assert abs(heard.pitch(0.1, 0.9) - 300) < 5 and abs(heard.pitch(1.1, 1.9) - 3000) < 10
    assert heard.has(1000, 0, 2) < -45


@needs_tools
def test_sounds_of_all_kinds_are_joined_in_order(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "low.mp3", "-ac", "1", source="sine=frequency=300:duration=1", rate=22050)
    tone(studio.media / "high.flac", "-ac", "2", source="sine=frequency=2000:duration=1", rate=96000)
    tone(studio.media / "mid.opus", "-c:a", "libopus", source="sine=frequency=900:duration=1", rate=48000)
    low, high, mid = studio.refs("low.mp3", "high.flac", "mid.opus")
    result = made(studio, make(studio, [part(high, 0, 1), part(low, 0, 1), part(mid, 0, 1)], format="flac"))
    heard = Heard(result)
    assert (heard.rate, heard.channels) == (48000, 2) and abs(heard.seconds - 3) < 0.1
    for number, pitch in enumerate((2000, 300, 900)):
        assert abs(heard.pitch(number + 0.2, number + 0.8) - pitch) < 10
    assert result.name == "high.flac" and studio.leftovers() == []


@needs_tools
def test_a_cut_does_not_click(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="aevalsrc='0.8*cos(2*PI*50*t)':d=2")
    (ref,) = studio.refs("a.wav")
    heard = Heard(made(studio, make(studio, [part(ref, 0, 1), part(ref, 1.01, 2)])))
    jumps = [abs(b - a) for a, b in zip(heard.left, heard.left[1:], strict=False)]
    assert max(jumps) < 32768 * 0.03  # Without soft edges it would be 1.6 of 2 at the cut.


@needs_tools
def test_each_part_can_become_its_own_file(studio: Desk) -> None:  # noqa: F811
    steps(studio.media / "a.wav")
    tone(studio.media / "b.wav")
    a, b = studio.refs("a.wav", "b.wav")
    job = make(studio, [part(a, 0, 1), part(a, 1, 3), part(b)], together=False, format="mp3")
    assert [row["name"] for row in job.result["files"]] == ["a, part 1.mp3", "a, part 2.mp3", "b.mp3"]
    assert [round(studio.look(made(studio, job, number)).duration) for number in range(3)] == [1, 2, 4]


@needs_tools
@pytest.mark.parametrize(
    ("form", "codec"),
    [("mp3", "mp3"), ("m4a", "aac"), ("opus", "opus"), ("flac", "flac"), ("wav", "pcm_s16le")],
)
def test_every_format_is_written(studio: Desk, form: str, codec: str) -> None:  # noqa: F811
    tone(studio.media / "a.wav")
    (ref,) = studio.refs("a.wav")
    guess = studio.browser.post(f"{BASE}/check", {"parts": [part(ref)], "format": form}).json
    result = made(studio, make(studio, [part(ref)], format=form, look={"gain": -3}))
    info = studio.look(result)
    assert (info.sound, info.picture, result.name) == (codec, None, f"a.{form}")
    assert abs(info.duration - 4) < 0.1 and abs(guess["seconds"] - 4) < 0.01
    assert result.stat().st_size / 8 < guess["bytes"] < result.stat().st_size * 8


# --- Improving ---


@needs_tools
@pytest.mark.parametrize("level", [0.002, 0.012, 0.05])
def test_background_noise_gets_quieter_and_the_voice_stays(studio: Desk, level: float) -> None:  # noqa: F811
    voice = "if(between(t,2,4),0.3*sin(2*PI*440*t)+0.01*sin(2*PI*1500*t),0)"
    tone(studio.media / "a.wav", source=f"aevalsrc='{voice}+{level}*(random(0)*2-1)':d=5")
    (ref,) = studio.refs("a.wav")
    before = Heard(studio.media / "a.wav")
    noise = {}
    for strength in (30, 100):
        after = Heard(made(studio, make(studio, [part(ref, 0, 5)], look={"noise": strength})))
        noise[strength] = after.loud(1, 1.9)
        for frequency in (440, 1500):
            assert abs(after.has(frequency, 2.5, 3.5) - before.has(frequency, 2.5, 3.5)) < (
                3 if level > 0.02 else 1.5
            )
    assert noise[30] < before.loud(1, 1.9) - 5 and noise[100] < noise[30] - 5


@needs_tools
def test_music_without_a_pause_is_not_taken_for_noise(studio: Desk) -> None:  # noqa: F811
    tone(
        studio.media / "a.wav",
        source="aevalsrc='0.2*sin(2*PI*220*t)+0.05*sin(2*PI*880*t)+0.01*sin(2*PI*3520*t)':d=4",
    )
    (ref,) = studio.refs("a.wav")
    after = Heard(made(studio, make(studio, [part(ref)], look={"noise": 60})))
    for frequency, volume in ((220, -14), (880, -26), (3520, -40)):
        assert abs(after.has(frequency, 1, 3) - volume) < 3


@needs_tools
def test_hum_and_rumble_go_away(studio: Desk) -> None:  # noqa: F811
    source = "aevalsrc='0.2*sin(2*PI*50*t)+0.1*sin(2*PI*100*t)+0.2*sin(2*PI*25*t)+0.2*sin(2*PI*1000*t)':d=4"
    tone(studio.media / "a.wav", source=source)
    (ref,) = studio.refs("a.wav")
    before = Heard(studio.media / "a.wav")
    hum = Heard(made(studio, make(studio, [part(ref)], look={"hum": 50})))
    rumble = Heard(made(studio, make(studio, [part(ref)], look={"low": 80})))
    for frequency in (50, 100):
        assert hum.has(frequency, 2, 3) < before.has(frequency, 2, 3) - 20
    assert rumble.has(25, 2, 3) < before.has(25, 2, 3) - 25
    for after in (hum, rumble):
        assert abs(after.has(1000, 2, 3) - before.has(1000, 2, 3)) < 1


@needs_tools
def test_hiss_above_goes_away(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="aevalsrc='0.2*sin(2*PI*500*t)+0.2*sin(2*PI*12000*t)':d=2")
    (ref,) = studio.refs("a.wav")
    after = Heard(made(studio, make(studio, [part(ref, 0, 2)], look={"high": 4000})))
    assert after.has(12000, 0.5, 1.5) < -45 and abs(after.has(500, 0.5, 1.5) - -14) < 1


@needs_tools
@pytest.mark.parametrize(("loudness", "target"), [("voice", -16), ("music", -14), ("broadcast", -23)])
def test_loudness_becomes_even(studio: Desk, loudness: str, target: float) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="aevalsrc='0.02*sin(2*PI*1000*t)':d=6")
    (ref,) = studio.refs("a.wav")
    result = made(studio, make(studio, [part(ref, 0, 6)], look={"loudness": loudness}))
    addon = studio.veil.addons.addons["editor"]
    assert isinstance(addon, EditorAddon)
    command = [program("ffmpeg"), "-nostats", "-i", str(result), "-af", "ebur128", "-f", "null", "-"]
    said = subprocess.run(command, check=True, capture_output=True, timeout=60).stderr.decode()
    measured = float(said.rsplit("I:", 1)[1].split("LUFS")[0])
    assert abs(measured - target) < 1


@needs_tools
def test_silence_has_no_loudness_and_still_works(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="anullsrc=duration=2")
    (ref,) = studio.refs("a.wav")
    heard = Heard(made(studio, make(studio, [part(ref, 0, 2)], look={"loudness": "voice", "noise": 50})))
    assert heard.loud(0, 2) < -80 and abs(heard.seconds - 2) < 0.05


@needs_tools
def test_volume_fades_and_the_equalizer(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="aevalsrc='0.1*sin(2*PI*1000*t)+0.1*sin(2*PI*60*t)':d=4")
    (ref,) = studio.refs("a.wav")
    before = Heard(studio.media / "a.wav")
    louder = Heard(made(studio, make(studio, [part(ref)], look={"gain": 6})))
    assert abs(louder.loud(1, 3) - before.loud(1, 3) - 6) < 0.3
    faded = Heard(made(studio, make(studio, [part(ref)], look={"fade_in": 1, "fade_out": 2})))
    assert faded.loud(0, 0.1) < before.loud(0, 0.1) - 15 and faded.loud(3.9, 4) < before.loud(3.9, 4) - 15
    assert abs(faded.loud(1.2, 1.9) - before.loud(1.2, 1.9)) < 0.3
    bands = [0.0] * len(BANDS)
    bands[BANDS.index(60)] = 9
    bass = Heard(made(studio, make(studio, [part(ref)], look={"bands": bands})))
    assert abs(bass.has(60, 1, 3) - before.has(60, 1, 3) - 9) < 1
    assert abs(bass.has(1000, 1, 3) - before.has(1000, 1, 3)) < 0.7


@needs_tools
def test_a_loud_sound_is_never_distorted(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="aevalsrc='0.8*sin(2*PI*440*t)':d=2")
    (ref,) = studio.refs("a.wav")
    heard = Heard(made(studio, make(studio, [part(ref, 0, 2)], look={"gain": 20})))
    assert max(heard.left) < 32000 and heard.has(1320, 0.5, 1.5) < heard.has(440, 0.5, 1.5) - 25


@needs_tools
@pytest.mark.parametrize("speed", [0.25, 0.5, 1.5, 4])
@pytest.mark.parametrize("tape", [False, True])
def test_speed_with_and_without_the_pitch(studio: Desk, speed: float, tape: bool) -> None:  # noqa: F811
    tone(studio.media / "a.wav")
    (ref,) = studio.refs("a.wav")
    heard = Heard(made(studio, make(studio, [part(ref)], look={"speed": speed, "tape": tape})))
    assert abs(heard.seconds - 4 / speed) < 0.1
    middle = heard.seconds / 2
    assert abs(heard.pitch(middle - 0.3, middle + 0.3) - (440 * speed if tape else 440)) < 12


@needs_tools
@pytest.mark.parametrize("bits", [16, 24])
def test_a_cut_without_compression_keeps_every_sample(studio: Desk, bits: int) -> None:  # noqa: F811
    codec = f"pcm_s{bits}le"
    noise = "anoisesrc=duration=2:amplitude=0.3"
    tone(studio.media / "a.wav", "-c:a", codec, source=f"{noise}[a];anoisesrc=d=2:seed=5[b];[a][b]join")
    tone(studio.media / "mono.wav", "-c:a", codec, source=noise)

    def samples(path: Path, start: float, end: float) -> bytes:
        times = ["-ss", str(start), "-to", str(end)]
        command = [
            program("ffmpeg"),
            "-v",
            "error",
            "-i",
            str(path),
            *times,
            "-f",
            f"s{bits}le",
            "-c:a",
            codec,
            "-",
        ]
        return subprocess.run(command, check=True, capture_output=True, timeout=30).stdout

    for name in ("a.wav", "mono.wav"):
        (ref,) = studio.refs(name)
        for form in ("wav", "flac"):
            result = made(studio, make(studio, [part(ref, 0.5, 1.5)], format=form))
            assert studio.look(result).deep is (bits == 24)
            assert samples(result, 0.1, 0.9) == samples(studio.media / name, 0.6, 1.4), (name, form)


@needs_tools
def test_mono_mixes_both_sides(studio: Desk) -> None:  # noqa: F811
    source = "aevalsrc='0.4*sin(2*PI*300*t)|0.4*sin(2*PI*2000*t)':d=2"
    tone(studio.media / "a.wav", source=source)
    (ref,) = studio.refs("a.wav")
    for form in ("wav", "mp3", "m4a", "opus", "flac"):
        heard = Heard(made(studio, make(studio, [part(ref, 0, 2)], look={"mono": True}, format=form)))
        assert heard.channels == 1, form
        assert heard.has(300, 0.5, 1.5) > -20 and heard.has(2000, 0.5, 1.5) > -20, form


# --- Tags ---


@needs_tools
@pytest.mark.parametrize("form", ["mp3", "m4a", "opus", "flac", "wav"])
def test_tags_are_written_and_removed(studio: Desk, form: str) -> None:  # noqa: F811
    tags = (
        "-metadata",
        "title=Old title",
        "-metadata",
        "artist=Old artist",
        "-metadata",
        "comment=SecretPlace",
    )
    tone(studio.media / "a.flac", *tags)
    (ref,) = studio.refs("a.flac")
    look = studio.browser.post(f"{BASE}/look", {"file": ref}).json
    assert look["tags"] == {"title": "Old title", "artist": "Old artist"}
    new = {"title": "Grüße = 'a':b,c;[d]\\", "artist": "", "album": "-i /etc/passwd"}
    plain = made(studio, make(studio, [part(ref, 0, 2)], format=form))
    named = made(studio, make(studio, [part(ref, 0, 2)], format=form, tags=new, look={"gain": 1}))
    kept = made(studio, make(studio, [part(ref, 0, 2)], format=form, keep_tags=True, tags={"title": "New"}))
    assert b"SecretPlace" not in plain.read_bytes() and not studio.look(plain).tags
    assert studio.look(named).tags == {name: text for name, text in new.items() if text}
    assert studio.look(kept).tags == {"title": "New", "artist": "Old artist"}


# --- What the page needs ---


def wave_of(studio: Desk, ref: str) -> bytes:  # noqa: F811
    job = studio.browser.post(f"{BASE}/measure", {"file": ref}).json["job"]
    if job is not None:
        assert studio.end(job["id"]).state == SUCCEEDED
    reply = studio.browser.get(f"{BASE}/wave?file={ref}")
    assert reply.status == 200, reply.json
    return reply.body


@needs_tools
def test_the_picture_of_a_sound_shows_where_it_is_loud(studio: Desk) -> None:  # noqa: F811
    source = "aevalsrc='if(lt(t,1),0,if(lt(t,2),0.01,0.9))*sin(2*PI*440*t)':d=3"
    tone(studio.media / "a.mp3", source=source)
    (ref,) = studio.refs("a.mp3")
    assert studio.browser.get(f"{BASE}/wave?file={ref}").status == 404
    points = wave_of(studio, ref)
    look = studio.browser.post(f"{BASE}/look", {"file": ref}).json
    assert abs(len(points) * look["step"] - look["seconds"]) < 0.1 and look["codec"] == "mp3"
    level = [points[int(at / look["step"])] / 255 * -QUIET + QUIET for at in (0.5, 1.5, 2.5)]
    assert level[0] < -58 and abs(level[1] - -40) < 2 and abs(level[2] - -1) < 1.5
    assert studio.browser.post(f"{BASE}/measure", {"file": ref}).json["job"] is None  # It is remembered.


@needs_tools
def test_only_a_few_pictures_of_sounds_are_kept(studio: Desk) -> None:  # noqa: F811
    names = [f"{number}.wav" for number in range(KEPT_WAVES + 2)]
    for name in names:
        tone(studio.media / name, source="sine=duration=0.3")
    refs = studio.refs(*names)
    for ref in refs:
        assert wave_of(studio, ref)
    assert studio.browser.get(f"{BASE}/wave?file={refs[0]}").status == 404
    assert studio.browser.get(f"{BASE}/wave?file={refs[-1]}").status == 200


def test_long_sounds_get_fewer_points() -> None:
    assert step_of(60) == 0.02
    assert 24 * 3600 / step_of(24 * 3600) <= MOST_POINTS


@needs_tools
def test_the_page_gets_the_sound_itself(studio: Desk) -> None:  # noqa: F811
    source = tone(studio.media / "a.mp3")
    (ref,) = studio.refs("a.mp3")
    reply = studio.browser.get(f"{BASE}/media?file={ref}", Range="bytes=0-9")
    assert reply.status == 206 and reply.body == source.read_bytes()[:10]
    assert reply.headers["content-type"] == "audio/mpeg"


@needs_tools
def test_a_few_seconds_can_be_heard_before(studio: Desk) -> None:  # noqa: F811
    steps(studio.media / "a.wav")
    tone(studio.media / "long.wav", source="sine=frequency=700:duration=40")
    a, long = studio.refs("a.wav", "long.wav")
    data = {"parts": [part(a, 0, 1), part(a, 2, 3), part(long, 0, 40)], "look": {"gain": -6}, "at": 1.5}
    reply = studio.browser.post(f"{BASE}/try", data)
    assert reply.status == 200, reply.json
    job = studio.end(reply.json["job"]["id"])
    assert job.state == SUCCEEDED
    sound = studio.browser.get(f"{BASE}/heard?job={job.id}")
    assert sound.status == 200 and sound.headers["content-type"] == "audio/wav"
    path = studio.media.parent / "heard.wav"
    path.write_bytes(sound.body)
    heard = Heard(path)
    assert abs(heard.seconds - 15) < 0.05
    assert abs(heard.pitch(0.1, 0.4) - 3000) < 15 and abs(heard.pitch(1, 5) - 700) < 5
    assert not (studio.media / "Edited").exists()
    for wrong in ("x", "", "../../etc"):
        assert studio.browser.get(f"{BASE}/heard?job={wrong}").status == 404
    other = make(studio, [part(a, 0, 1)], folder="")
    assert studio.browser.get(f"{BASE}/heard?job={other.id}").status == 404


def test_without_ffmpeg_the_page_learns_it(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    (desk.media / "a.mp3").write_bytes(b"ID3\x03\0\0\0\0\0\0")
    assert desk.browser.get(f"{BASE}/options").json["ready"] is False
    reply = start(desk, [part(desk.refs("a.mp3")[0])])
    assert reply.status == 400 and "FFmpeg" in reply.json["error"]


# --- Attacks ---

_HOSTILE = "0,amovie=/etc/passwd[x];[x]anull"


@pytest.mark.parametrize(
    "wrong",
    [
        {"noise": _HOSTILE}, {"noise": True}, {"noise": None}, {"noise": float("nan")}, {"hum": "50"}, {"hum": 55},
        {"hum": True}, {"hum": [50]}, {"low": "80,x"}, {"low": 5}, {"high": 100}, {"gain": _HOSTILE},
        {"gain": float("inf")}, {"loudness": _HOSTILE}, {"loudness": ["voice"]}, {"loudness": -16}, {"bands": _HOSTILE},
        {"bands": [0] * 7}, {"bands": [0] * 7 + [_HOSTILE]}, {"bands": {"0": 1}}, {"speed": "1,ametadata=print:file=/x"},
        {"speed": [2]}, {"tape": "yes"}, {"mono": 1}, {"fade_in": _HOSTILE}, {"fade_out": {}}, {"filter": "anull"},
        {"-i": "/etc/passwd"}, {5: 5},
    ],
)  # fmt: skip
def test_nothing_but_numbers_reaches_the_filters(wrong: dict[Any, Any]) -> None:
    clean_song({"parts": [part("gallery:1")], "format": "mp3", "look": {}})
    with pytest.raises(Problem):
        clean_song({"parts": [part("gallery:1")], "format": "mp3", "look": wrong})


@pytest.mark.parametrize(
    "wrong",
    [
        {"format": "../../x"}, {"format": "mp3 -y"}, {"format": ["mp3"]}, {"format": "mp4"}, {"parts": {}},
        {"parts": []}, {"parts": ["x"]}, {"parts": [part("gallery:1")] * (MAX_CUTS + 1)}, {"look": []},
        {"parts": [part("gallery:1") | {"from": _HOSTILE}]}, {"parts": [part("gallery:1") | {"to": True}]},
        {"parts": [part("gallery:1", 2, 1)]}, {"parts": [part("gallery:1") | {"volume": 5}]},
        {"parts": [part("gallery:1") | {"ref": 5}]}, {"tags": []}, {"tags": {"comment": "x"}},
        {"tags": {"title": 5}}, {"tags": {"title": None}}, {"tags": {"title": "x" * (MAX_LINE + 1)}},
        {"tags": {"title=x -y": "x"}},
    ],
)  # fmt: skip
def test_wrong_sounds_are_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(Problem):
        clean_song({"parts": [part("gallery:1")], "format": "mp3"} | wrong)


def test_a_tag_is_always_one_line() -> None:
    song = clean_song({"parts": [part("gallery:1")], "format": "mp3",
                       "tags": {"title": " a\nartist=b\0\r\x1b[0m\u2028c\ud800 "}})  # fmt: skip
    assert song.details.fields["title"] == "a artist=b [0m c"


@needs_tools
def test_extreme_numbers_become_possible_ones(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav", rate=8000)
    (ref,) = studio.refs("a.wav")
    wild = {"noise": 1e300, "low": 1e9, "high": 1e9, "gain": -1e9, "bands": [1e9] * 8, "speed": 1e9, "fade_in": 1e9,
            "fade_out": 1e9, "loudness": "music", "hum": 60, "tape": True, "mono": True}  # fmt: skip
    info = studio.look(made(studio, make(studio, [part(ref, -5, 1e300)], look=wild, format="opus")))
    assert abs(info.duration - 1) < 0.1
    reply = start(studio, [part(ref, 50, 60)])
    assert reply.status == 400 and "behind the end" in reply.json["error"]


@needs_tools
def test_a_playlist_that_calls_itself_a_sound_opens_nothing(studio: Desk) -> None:  # noqa: F811
    good = tone(studio.media.parent / "good.mkv")
    seen: list[str] = []
    with Listener(seen) as port:
        lists = {
            "hls.mp3": f"#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:{port}/x.ts\n#EXT-X-ENDLIST\n",
            "concat.wav": f"ffconcat version 1.0\nfile '{good}'\n",
        }
        for name, text in lists.items():
            (studio.media / name).write_text(text)
        for ref in studio.refs(*lists):
            for path in ("look", "measure", "start", "check", "try"):
                data = {"file": ref, "parts": [part(ref)], "format": "mp3"}
                reply = studio.browser.post(f"{BASE}/{path}", data)
                assert reply.status == 400 and str(studio.media.parent) not in reply.json["error"]
    assert seen == [] and studio.tasks() == []


@needs_tools
def test_damaged_and_empty_sounds_are_explained(studio: Desk) -> None:  # noqa: F811
    whole = tone(studio.media / "whole.flac", source="anoisesrc=duration=8")
    (studio.media / "broken.flac").write_bytes(whole.read_bytes()[: whole.stat().st_size // 4])
    (studio.media / "noise.mp3").write_bytes(b"ID3\x04" + b"\x01\xfe" * 3000)
    tone(studio.media / "nothing.wav", source="sine=duration=0.0001")
    data = tone(studio.media.parent / "x.wav").read_bytes()
    (studio.media / "zero.wav").write_bytes(data[:44])
    for ref in studio.refs("broken.flac", "noise.mp3", "nothing.wav", "zero.wav"):
        reply = start(studio, [part(ref, 0, 8)], look={"gain": 1})
        text = reply.json["error"] if reply.status == 400 else studio.end(reply.json["job"]["id"]).error
        assert text and str(studio.media) not in text and "ffmpeg" not in text.lower()
        for path in ("look", "measure", "check"):
            answer = studio.browser.post(
                f"{BASE}/{path}", {"file": ref, "parts": [part(ref, 0, 8)], "format": "mp3"}
            )
            assert answer.status in {200, 400}
            if answer.status == 200 and path == "measure":
                assert studio.end(answer.json["job"]["id"]).finished
    good, broken = studio.refs("whole.flac", "broken.flac")
    job = make(studio, [part(good, 0, 1), part(broken, 0, 8)], together=False, look={"gain": 1})
    assert [row["state"] for row in job.result["files"]] == ["done", "failed"]
    assert studio.leftovers() == []


@needs_tools
def test_files_without_sound_are_refused(studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4")
    for ref in (*studio.refs("a.mp4"), "gallery:999", "upload:../../etc/passwd", "/etc/passwd", ""):
        assert start(studio, [part(ref)]).status in {400, 404}
        for path in ("media", "wave"):
            assert studio.browser.get(f"{BASE}/{path}?file={ref}").status in {400, 404}


@needs_tools
def test_sounds_that_cannot_be_edited_are_explained(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    film(studio.media.parent / "silent.mp4", sound=False).rename(studio.media / "silent.m4a")
    (ref,) = studio.refs("silent.m4a")
    reply = studio.browser.post(f"{BASE}/look", {"file": ref})
    assert reply.status == 400 and "There is no sound" in reply.json["error"]
    tone(studio.media / "a.wav")
    (ref,) = studio.refs("a.wav")
    addon = studio.veil.addons.addons["editor"]
    assert isinstance(addon, EditorAddon)
    real = Listening.look_at
    for seconds, text in ((0.0, "unknown"), (86_401.0, "longer than a day")):
        monkeypatch.setattr(
            Listening, "look_at", lambda *all, seconds=seconds: replace(real(*all), duration=seconds)
        )
        reply = studio.browser.post(f"{BASE}/look", {"file": ref})
        assert reply.status == 400 and text in reply.json["error"]


@needs_tools
@pytest.mark.parametrize("at", ["1", True, -1, 86_401, None, [1]])
def test_only_a_place_in_the_sound_can_be_heard(studio: Desk, at: Any) -> None:  # noqa: F811
    tone(studio.media / "a.wav")
    reply = studio.browser.post(f"{BASE}/try", {"parts": [part(studio.refs("a.wav")[0])], "at": at})
    assert reply.status == 400 and "Choose a place" in reply.json["error"] and studio.tasks() == []


def test_levels_of_a_long_sound_do_not_fill_the_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listening, "MOST_LEVELS", 40)
    sound = Listening.__new__(Listening)

    def listen(job: Job, options: Any, watch: Any) -> Any:
        for level in (*range(-20, -60, -1), *[-80] * 60):
            watch(f"frame:1\nlavfi.astats.Overall.RMS_level={level}\n".encode())
        return SimpleNamespace(code=0)

    monkeypatch.setattr(sound, "_listen", listen, raising=False)
    nothing: Any = None
    assert sound.quiet_level(nothing, tmp_path / "a.wav", []) == -57


@needs_tools
def test_a_name_cannot_become_an_option(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "-y -f null.wav")
    result = made(studio, make(studio, [part(studio.refs("-y -f null.wav")[0])], look={"gain": 1}))
    assert result.name == "y -f null.wav" and result.parent == studio.media / "Edited"


# --- Stopping, room and existing files ---


@needs_tools
@pytest.mark.parametrize("kind", ["sound", "wave"])
def test_stopping_ends_ffmpeg_and_leaves_nothing(studio: Desk, kind: str) -> None:  # noqa: F811
    tone(
        studio.media / "a.opus",
        "-c:a",
        "libopus",
        "-b:a",
        "32k",
        source="anoisesrc=duration=2000:amplitude=0.1",
        rate=48000,
    )
    (ref,) = studio.refs("a.opus")
    if kind == "sound":
        reply = start(studio, [part(ref, 0, 2000)], look={"noise": 60, "loudness": "voice"})
    else:
        reply = studio.browser.post(f"{BASE}/measure", {"file": ref})
    job_id = reply.json["job"]["id"]
    wait_for(lambda: (job := studio.veil.jobs.get(job_id)) and (job.part > 0 or job.done > 0), 60)
    running = threading.active_count()
    before = time.monotonic()
    studio.browser.post("/api/jobs/cancel", {"id": job_id})
    job = studio.end(job_id)
    assert job.state == CANCELLED and time.monotonic() - before < 8
    assert not list((studio.media / "Edited").glob("*")) and studio.leftovers() == []
    assert threading.active_count() <= running


@needs_tools
def test_a_full_disk_is_noticed_before_the_start(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    tone(studio.media / "a.wav")
    (ref,) = studio.refs("a.wav")
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda path: usage(10**12, 10**12 - 2**30, 2**30))
    reply = start(studio, [part(ref)])
    assert reply.status == 400 and "disk space" in reply.json["error"]
    tried = studio.browser.post(f"{BASE}/try", {"parts": [part(ref)]})
    assert tried.status == 400 and studio.tasks() == []


@needs_tools
def test_a_full_disk_ends_the_work(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="anoisesrc=duration=600")
    studio.veil.addons.stands["editor"].wake()
    handler = studio.veil.jobs._handlers[("editor", "sound")]
    monkeypatch.setitem(studio.veil.jobs._handlers, ("editor", "sound"),
                        type(handler)(run=handler.run, timeout=60, max_bytes=1_000_000))  # fmt: skip
    job = make(studio, [part(studio.refs("a.wav")[0], 0, 600)], look={"gain": 1})
    assert job.state == FAILED and studio.leftovers() == []
    assert not list((studio.media / "Edited").glob("*"))


@needs_tools
def test_unneeded_files_give_their_room_back(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    tone(studio.media / "a.wav", source="sine=duration=60")
    studio.veil.addons.stands["editor"].wake()
    handler, second = studio.veil.jobs._handlers[("editor", "sound")], 44100 * 3
    monkeypatch.setitem(studio.veil.jobs._handlers, ("editor", "sound"),
                        type(handler)(run=handler.run, timeout=60, max_bytes=int(60 * second * 2.4)))  # fmt: skip
    job = make(studio, [part(studio.refs("a.wav")[0], 0, 60)], look={"gain": 1, "low": 100})
    assert abs(Heard(made(studio, job)).seconds - 60) < 0.1


@needs_tools
def test_the_room_is_looked_at_again_before_the_work(studio: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Something else may have filled the disk while the task was waiting."""
    tone(studio.media / "a.wav", source="sine=duration=60")
    wanted: list[int] = []

    def check_room(self: Delivery, size: int) -> None:
        wanted.append(size)
        raise Problem("There is not enough free disk space.")

    monkeypatch.setattr(Delivery, "check_room", check_room)
    job = make(studio, [part(studio.refs("a.wav")[0], 0, 60)], look={"gain": 1})
    assert "disk space" in str(job.error or job.result) and len(wanted) == 1
    assert wanted[0] > 60 * 44100 * 2 * 3 and studio.leftovers() == []


@needs_tools
def test_existing_files_are_never_replaced(studio: Desk) -> None:  # noqa: F811
    tone(studio.media / "a.wav")
    (studio.media / "Edited").mkdir()
    (studio.media / "Edited" / "a.wav").write_bytes(b"precious")
    assert made(studio, make(studio, [part(studio.refs("a.wav")[0])])).name == "a (2).wav"
    assert (studio.media / "Edited" / "a.wav").read_bytes() == b"precious"


@needs_tools
def test_many_parts_need_little_time(studio: Desk) -> None:  # noqa: F811
    """A long talk without its pauses. The page sends every part between two pauses."""
    tone(studio.media / "a.wav", source="sine=duration=60")
    (ref,) = studio.refs("a.wav")
    parts = [part(ref, number * 0.5, number * 0.5 + 0.4) for number in range(MAX_CUTS // 5)]
    heard = Heard(made(studio, make(studio, parts)))
    assert abs(heard.seconds - len(parts) * 0.4) < 0.1


def test_the_plain_look_changes_nothing() -> None:
    assert clean_song({"parts": [part("gallery:1")], "format": "mp3"}).look == Look()
