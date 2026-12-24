# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cleaning the sound of a video, with the same tools as in the sound editor."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.test_films import BASE, H264, VP9, made, make, part
from tests.test_media_tools import Desk, desk, studio  # noqa: F401 - fixtures
from tests.test_sounds import Heard
from tests.test_sounds import make as make_sound
from tests.test_sounds import part as piece
from tests.tools import film, needs_tools, program
from veil.addons.editor.hearing import HEARD, window
from veil.core.jobs import SUCCEEDED

HUMMING = "aevalsrc='0.1*sin(2*PI*50*t)+0.1*sin(2*PI*1000*t)+0.1*sin(2*PI*9000*t)':d=%d:s=48000"


def talk(path: Path, *options: str, seconds: int = 4, sound: str = HUMMING) -> Path:
    """A video whose picture gets white for one moment in each second, with a sound of its own."""
    path.parent.mkdir(parents=True, exist_ok=True)
    picture = f"color=black:s=160x120:r=25:d={seconds},drawbox=c=white:t=fill:enable='lt(mod(t,1),0.2)'"
    command = [program("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i",
               sound % seconds if "%d" in sound else sound]  # fmt: skip
    subprocess.run([*command, *(options or H264), str(path)], check=True, timeout=60)
    return path


def frames(path: Path) -> list[str]:
    """The checksum of every picture of a film."""
    command = [program("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:v", "-f", "framemd5", "-"]
    lines = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=60
    ).stdout.splitlines()
    return [line.rsplit(",", 1)[1].strip() for line in lines if not line.startswith("#")]


@needs_tools
def test_the_filters_do_the_same_as_in_the_sound_editor(studio: Desk) -> None:  # noqa: F811
    """One film and one sound with the same content and the same changes."""
    source = talk(studio.media / "a.mkv", "-c:v", "libx264", "-c:a", "pcm_s16le")
    command = [program("ffmpeg"), "-v", "error", "-i", str(source), "-vn", str(studio.media / "a.wav")]
    subprocess.run(command, check=True, timeout=60)
    video, sound = studio.refs("a.mkv", "a.wav")
    look = {"hum": 50, "low": 80, "bands": [0, 0, 0, 6, 0, 0, -12, 0], "gain": 3, "fade_in": 0.5}
    as_film = Heard(made(studio, make(studio, [part(video, 0, 4)], format="wav", look=look)))
    as_sound = Heard(made(studio, make_sound(studio, [piece(sound, 0, 4)], look=look)))
    assert as_film.seconds == pytest.approx(as_sound.seconds, abs=0.03)
    for tone in (1000, 9000):
        assert as_film.has(tone, 1, 3) == pytest.approx(as_sound.has(tone, 1, 3), abs=0.5), tone
    assert (
        max(as_film.has(50, 1, 3), as_sound.has(50, 1, 3)) < -60
        and as_film.loud(0, 0.1) < as_film.loud(1, 2) - 12
    )


@needs_tools
@pytest.mark.parametrize(("form", "source"), [("mp4", H264), ("webm", VP9)])
def test_cleaning_the_sound_leaves_the_picture_alone(
    form: str,
    source: tuple[str, ...],
    studio: Desk,  # noqa: F811
) -> None:
    path = talk(studio.media / f"a.{form}", *source)
    (ref,) = studio.refs(f"a.{form}")
    job = make(studio, [part(ref, 0, 4)], format=form, look={"hum": 50, "low": 80})
    result = made(studio, job)
    assert "exactly as before" in job.result["files"][0]["note"]
    assert frames(result) == frames(path)
    heard = Heard(result)
    assert heard.has(50, 1, 3) < heard.has(1000, 1, 3) - 25 and abs(heard.seconds - 4) < 0.1
    assert studio.leftovers() == []


@needs_tools
@pytest.mark.parametrize("cuts", ["one", "joined", "faster", "copied"])
def test_sound_and_picture_stay_together(cuts: str, studio: Desk) -> None:  # noqa: F811
    """The picture flashes when the sound beeps, before and after everything that can be done."""
    beeps = "aevalsrc='if(lt(mod(t,1),0.2),0.5*sin(2*PI*1000*t),0)+0.002*(random(0)-0.5)':d=8:s=48000"
    talk(studio.media / "a.mp4", seconds=8, sound=beeps)
    (ref,) = studio.refs("a.mp4")
    parts = {
        "one": [part(ref, 1, 7)], "copied": [part(ref, 0, 8)], "faster": [part(ref, 0, 8, speed=2)],
        "joined": [part(ref, 0, 2), part(ref, 4, 6, volume=50), part(ref, 6, 8, speed=2)],
    }[cuts]  # fmt: skip
    look = {"noise": 60, "low": 100, "loudness": "voice", "bands": [0, 0, 0, 3, 0, 0, 0, 0]}
    path = made(studio, make(studio, parts, look=look))
    heard = Heard(path)
    probe = ("signalstats,metadata=mode=print:key=lavfi.signalstats.YAVG:file=-",)
    command = [program("ffmpeg"), "-v", "error", "-i", str(path), "-vf", *probe, "-an", "-f", "null", "-"]
    said = subprocess.run(command, check=True, capture_output=True, text=True, timeout=60).stdout
    bright = [float(line.partition("=")[2]) > 120 for line in said.splitlines() if "YAVG" in line]
    rate = len(bright) / heard.seconds
    flashes = [at / rate for at in range(1, len(bright)) if bright[at] and not bright[at - 1]]
    assert len(flashes) >= 2
    for at in flashes:
        if at < heard.seconds - 0.15:
            assert (
                heard.has(1000, at + 0.03, at + 0.08) > heard.has(1000, max(0, at - 0.12), at - 0.06) + 12
            ), at


@needs_tools
def test_loudness_and_volume_of_a_part(studio: Desk) -> None:  # noqa: F811
    talk(studio.media / "a.mp4", seconds=6)
    (ref,) = studio.refs("a.mp4")
    parts = [part(ref, 0, 3), part(ref, 3, 6, volume=0)]
    heard = Heard(made(studio, make(studio, parts, look={"loudness": "voice"}, format="m4a")))
    assert heard.loud(0.5, 2.5) > -22 and heard.loud(3.5, 5.5) < -70


@needs_tools
def test_a_video_without_sound_ignores_these_tools(studio: Desk) -> None:  # noqa: F811
    path = film(studio.media / "a.mp4", *H264, sound=False)
    (ref,) = studio.refs("a.mp4")
    result = made(studio, make(studio, [part(ref)], look={"noise": 50, "loudness": "voice"}))
    assert not studio.look(result).sound and frames(result) == frames(path)


@needs_tools
@pytest.mark.parametrize("look", [{"speed": 2}, {"tape": True}, {"mono": True}, {"noise": "5"}, {"echo": 5}, [], {"hum": 55}])  # fmt: skip
def test_wrong_changes_are_refused(look: Any, studio: Desk) -> None:  # noqa: F811
    film(studio.media / "a.mp4", *H264)
    (ref,) = studio.refs("a.mp4")
    for address in ("start", "check", "try"):
        data = {"parts": [part(ref)], "format": "mp4", "folder": "", "look": look}
        assert studio.browser.post(f"{BASE}/{address}", data).status == 400


@needs_tools
def test_a_few_seconds_can_be_heard_first(studio: Desk) -> None:  # noqa: F811
    talk(studio.media / "a.mp4", seconds=40, sound="aevalsrc='0.2*sin(2*PI*t*if(lt(t,20),500,2000))':d=40")
    (ref,) = studio.refs("a.mp4")
    data = {
        "parts": [part(ref, 0, 10), part(ref, 20, 40, speed=2)],
        "look": {"low": 60, "fade_in": 5},
        "at": 8,
    }
    reply = studio.browser.post(f"{BASE}/try", data)
    job = studio.end(reply.json["job"]["id"])
    assert job.state == SUCCEEDED, job.error
    sound = studio.browser.get(f"{BASE}/heard?job={job.id}")
    path = studio.media / "heard.wav"
    path.write_bytes(sound.body)
    heard = Heard(path)
    # Two seconds of the first part, and then all ten of the second one, which is twice as fast.
    assert sound.status == 200 and abs(heard.seconds - 12) < 0.1
    assert abs(heard.pitch(0.2, 1.8) - 500) < 10 and abs(heard.pitch(3, 11) - 2000) < 30
    assert heard.loud(0, 0.5) > -25  # It does not fade in, because it is the middle.
    assert studio.browser.get(f"{BASE}/heard?job={'x' * 20}").status == 404
    other = make(studio, [part(ref, 0, 4)], folder="", format="wav")
    assert studio.browser.get(f"{BASE}/heard?job={other.id}").status == 404


def test_the_window_follows_cuts_and_speed() -> None:
    assert window([(0, 100, 1)], 50) == [(0, 50, 50 + HEARD)]
    assert window([(0, 10, 1), (20, 60, 2)], 5) == [(0, 5, 10), (1, 20, 40)]
    assert window([(5, 6, 1)], 500) == [(0, 5, 6)]
    assert window([(0, 0.06, 1)], 0) == [(0, 0, 0.06)]


@needs_tools
def test_old_requests_make_the_same_as_before(studio: Desk) -> None:  # noqa: F811
    """A request of an older page has no changes for the sound, so nothing is done to it."""
    talk(studio.media / "a.mp4")
    (ref,) = studio.refs("a.mp4")
    old = made(studio, make(studio, [part(ref, 0, 2), part(ref, 2, 4)]))
    new = made(studio, make(studio, [part(ref, 0, 2), part(ref, 2, 4)], look={}, tags={}))
    assert old.read_bytes() == new.read_bytes()


@needs_tools
def test_sound_with_one_channel_stays_as_loud_as_it_is(studio: Desk) -> None:  # noqa: F811
    path = talk(studio.media / "a.mp4", *H264, "-ac", "1")
    (ref,) = studio.refs("a.mp4")
    before = Heard(path).loud(0.5, 1.5)
    joined = Heard(made(studio, make(studio, [part(ref, 0, 2), part(ref, 2, 4)])))
    assert joined.channels == 2 and joined.loud(0.5, 1.5) == pytest.approx(before, abs=0.5)
