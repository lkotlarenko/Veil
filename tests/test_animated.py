# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pictures: what Veil knows about them, writes, and refuses."""

from __future__ import annotations

import io
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from PIL import Image

from tests.animations import (
    DELAYS,
    chunk,
    control,
    difference,
    drawn,
    gif,
    gif_frame,
    more,
    moving,
    pictures_in,
    png,
    webp,
    webp_frame,
)
from tests.files import picture
from tests.helpers import wait_for
from veil.core.errors import Problem
from veil.core.jobs import Job, JobEngine, JobHandler
from veil.core.media import animated, animated_files, frame_plan
from veil.core.media.animated import MEMORY, SCRIPT, AnimatedPictures, Options
from veil.core.media.animated_files import Unusable, scan
from veil.core.media.ffmpeg import TooLarge
from veil.core.media.frame_plan import FramePlan, PlanError, Shape, Step
from veil.core.media.pictures import ask_for_picture, picture_workers

SOURCE = Path(__file__).resolve().parents[1] / "src"
FORMS = ("GIF", "WEBP", "PNG")


@pytest.fixture
def engine() -> Iterator[AnimatedPictures]:
    made = AnimatedPictures()
    yield made
    made.close()


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def put(folder: Path, data: bytes, name: str = "a.gif") -> Path:
    path = folder / name
    path.write_bytes(data)
    return path


def write(engine: AnimatedPictures, source: Path | list[Path], plan: FramePlan, folder: Path, **options: Any) -> Path:  # fmt: skip
    for old in folder.iterdir():
        old.unlink()
    return engine.write(
        None, source if isinstance(source, list) else [source], plan, Options(**options), folder
    )


def a_job(folder: Path) -> Job:
    engine = cast(JobEngine, SimpleNamespace(announce=lambda job: None))
    return Job("a" * 32, "editor", "export", "Test", folder, JobHandler(run=lambda job, params: {}), engine)


def only(*numbers: int) -> FramePlan:
    return FramePlan(tuple(Step(0, number, 100) for number in numbers))


# --- What a file is ---


@pytest.mark.parametrize("clear", [True, False])
@pytest.mark.parametrize("form", [*FORMS, "AVIF"])
def test_every_kind_is_recognised_by_what_is_in_it(engine: AnimatedPictures, tmp_path: Path, form: str, clear: bool) -> None:  # fmt: skip
    path = put(tmp_path, moving(form, drawn(clear=clear), plays=0 if form == "AVIF" else 3), "no ending")
    found = engine.look(path)
    assert found and found.name == {"GIF": "GIF", "WEBP": "WebP", "PNG": "APNG", "AVIF": "AVIF"}[form]
    assert (found.width, found.height, found.delays) == (121, 80, DELAYS)
    assert found.plays == (0 if form == "AVIF" else 3) and found.length == sum(DELAYS)
    assert found.see_through or not clear


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("plays", [0, 1, 7])
def test_the_number_of_rounds_is_the_one_that_browsers_play(engine: AnimatedPictures, tmp_path: Path, form: str, plays: int) -> None:  # fmt: skip
    found = engine.look(put(tmp_path, moving(form, plays=plays)))
    assert found and found.plays == plays


@pytest.mark.parametrize("data", [picture(1), moving("GIF", drawn(1), [50]), moving("WEBP", drawn(1), [50]), moving("PNG", drawn(1), [50]),
                                  png(2, 2, 1, []), b"\xff\xd8\xff", b"", b"GIF8", b"Hello"])  # fmt: skip
def test_a_picture_with_one_frame_does_not_move(engine: AnimatedPictures, tmp_path: Path, data: bytes) -> None:  # fmt: skip
    assert engine.look(put(tmp_path, data)) is None


def test_very_short_times_are_shown_as_browsers_do(engine: AnimatedPictures, tmp_path: Path) -> None:
    frames = [gif_frame(delay=delay) for delay in (0, 1, 2, 5)]
    found = engine.look(put(tmp_path, gif(1, 1, frames)))
    assert found and found.delays == (100, 100, 20, 50)


def test_a_hidden_first_picture_of_a_png_is_not_a_frame(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    data = moving("PNG", drawn(3), [50, 60], default_image=True)
    path = put(tmp_path, data)
    found = engine.look(path)
    assert found and found.delays == (50, 60)
    made = pictures_in(write(engine, path, found.plan(), work, form="apng"))[0]
    assert difference(made, drawn(3)[1:]) == 0


# --- What Veil writes ---


@pytest.mark.parametrize("clear", [True, False])
@pytest.mark.parametrize("form", ["gif", "webp", "apng"])
@pytest.mark.parametrize("source", FORMS)
def test_every_frame_and_every_time_stays(engine: AnimatedPictures, tmp_path: Path, work: Path, source: str, form: str, clear: bool) -> None:  # fmt: skip
    path = put(tmp_path, moving(source, drawn(clear=clear), plays=4))
    found = engine.look(path)
    assert found
    result = write(engine, path, found.plan(), work, form=form, lossless=True)
    frames, times = pictures_in(result)
    assert difference(frames, drawn(clear=clear)) == 0 and tuple(times) == DELAYS
    again = engine.look(result)
    assert again and again.plays == 4 and list(work.iterdir()) == [result]


@pytest.mark.parametrize("form", ["gif", "webp", "apng"])
def test_very_long_times_stay(engine: AnimatedPictures, tmp_path: Path, work: Path, form: str) -> None:
    path = put(tmp_path, moving("WEBP", drawn(4), [65_535, 65_536, 700_003, 2_000]))
    found = engine.look(path)
    assert found and found.delays == (65_535, 65_536, 700_003, 2_000)
    made = engine.look(write(engine, path, found.plan(), work, form=form))
    assert made and all(
        abs(a - b) <= 10 for a, b in zip(made.delays, (65_535, 65_536, 655_350, 2_000), strict=True)
    )


@pytest.mark.parametrize("form", ["gif", "webp", "apng"])
def test_any_order_of_frames_can_be_written(engine: AnimatedPictures, tmp_path: Path, work: Path, form: str) -> None:  # fmt: skip
    path = put(tmp_path, moving("GIF"))
    order = [9, 0, 0, 5, 4, 3, 9]
    made, times = pictures_in(write(engine, path, only(*order), work, form=form, lossless=True))
    assert difference(made, [drawn()[number] for number in order]) == 0 and times == [100] * 7


def test_frames_of_several_files_and_photos_are_joined(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    first = put(tmp_path, moving("GIF"), "a.gif")
    second = put(tmp_path, moving("WEBP", drawn(4, clear=False)), "b.webp")
    file = io.BytesIO()
    Image.new("RGB", (300, 80), "red").save(file, "PNG")  # Wider, so it gets room above and below.
    photo = put(tmp_path, file.getvalue(), "c.png")
    plan = FramePlan((Step(1, 3, 40), Step(0, 2, 50), Step(2, 0, 60), Step(0, 1, 70)))
    made, times = pictures_in(write(engine, [first, second, photo], plan, work, form="apng"))
    assert times == [40, 50, 60, 70]
    assert difference([made[0], made[1], made[3]], [drawn(4, clear=False)[3], drawn()[2], drawn()[1]]) == 0
    assert made[2].getpixel((60, 40)) == (255, 0, 0, 255) and made[2].getpixel((60, 2))[3] == 0  # type: ignore[index]


def test_the_shape_changes_for_all_frames(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:
    path = put(tmp_path, moving("WEBP"))
    found = engine.look(path)
    assert found
    plan = replace(found.plan(), shape=Shape(crop=(0.0, 0.0, 0.5, 1.0), turn=90, mirror=True))
    made = pictures_in(write(engine, path, plan, work, form="apng"))[0]
    expected = [
        frame.crop((0, 0, 60, 80)).transpose(Image.Transpose.ROTATE_270).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        for frame in drawn()
    ]  # fmt: skip
    assert difference(made, expected) == 0
    for shape, size in ((Shape(edge=60), (60, 40)), (Shape(width=50, height=50), (50, 50)), (Shape(even=True), (120, 80)),
                        (Shape(edge=5000), (121, 80))):  # fmt: skip
        made = pictures_in(write(engine, path, replace(plan, shape=shape), work, form="webp"))[0]
        assert {frame.size for frame in made} == {size}


def test_paper_fills_what_is_see_through(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:
    path = put(tmp_path, moving("GIF"))
    made = pictures_in(write(engine, path, only(0, 1), work, form="apng", paper="#336699"))[0]
    assert made[0].getpixel((120, 0)) == (0x33, 0x66, 0x99, 255)


def test_one_frame_can_be_taken_out(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:
    source = put(tmp_path, moving("WEBP", [Image.new("RGBA", (121, 80)), *drawn(3)], [50] * 4))
    path = write(engine, source, only(0, 0, 1, 2, 3), work, form="webp", lossless=True)
    for at, expected in ((-1, 0), (3, 1), (4, 2)):
        with Image.open(io.BytesIO(engine.frame(path, at))) as image:
            assert image.format == "PNG" and difference([image.convert("RGBA")], [drawn(3)[expected]]) == 0
    with Image.open(io.BytesIO(engine.frame(path, 3, form="jpg", edge=50))) as image:
        assert image.format == "JPEG" and image.size == (50, 33)
    with pytest.raises(Problem, match="does not exist"):
        engine.frame(path, 5)


@pytest.mark.parametrize("form", FORMS)
def test_sheets_contain_the_same_frames_in_any_order(engine: AnimatedPictures, tmp_path: Path, form: str) -> None:  # fmt: skip
    path = put(tmp_path, moving(form, drawn(clear=False)))
    for first, count in ((0, 3), (3, 3), (6, 4), (1, 2), (8, 5)):
        with Image.open(io.BytesIO(engine.sheet(path, first, count, 200))) as image:
            shown = min(count, 10 - first)
            assert image.format == "WEBP" and image.size == (121, 80 * shown)
            wanted = drawn(clear=False)[first + shown - 1].getpixel((2, 78))
            got = image.convert("RGBA").getpixel((2, 80 * shown - 2))
            assert all(abs(a - b) < 40 for a, b in zip(wanted, got, strict=True))  # type: ignore[arg-type]
    for first, count in ((-1, 2), (10, 1), (0, 0)):
        with pytest.raises(Problem):
            engine.sheet(path, first, count, 200)


def test_colours_without_loss_only_up_to_the_wanted_number(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    noise = [Image.frombytes("RGB", (64, 64), random.Random(seed).randbytes(64 * 64 * 3)).convert("RGBA") for seed in (1, 2)]  # noqa: S311  # fmt: skip
    path = put(tmp_path, moving("WEBP", noise, [50, 50]))
    for colours in (256, 32):
        result = write(engine, path, only(0, 1), work, form="gif", colours=colours)
        frames = pictures_in(result)[0]
        assert all(len(frame.getcolors(5000) or []) <= colours for frame in frames)


def test_too_large_results_end_early_and_leave_nothing(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    path = put(tmp_path, moving("GIF"))
    for order in ((0, 1, 2), (2, 1, 0)):
        with pytest.raises(TooLarge):
            write(engine, path, only(*order), work, form="apng", limit=300)
        assert list(work.iterdir()) == []


def test_details_of_the_maker_do_not_stay(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:
    exif = Image.Exif()
    exif[0x0110] = "Secret Phone"
    path = put(tmp_path, moving("WEBP", exif=exif, xmp=b"<x>Secret Place</x>"))
    assert b"Secret" in path.read_bytes()
    for form in ("gif", "webp", "apng"):
        assert b"Secret" not in write(engine, path, only(0, 1), work, form=form).read_bytes()


# --- Plans ---


def test_plans_can_be_changed_like_a_list() -> None:
    plan = FramePlan(tuple(Step(0, number, 100) for number in range(5)))

    def order(changed: FramePlan) -> list[int]:
        return [step.frame for step in changed.steps]

    assert order(frame_plan.trim(plan, 1, 3)) == [1, 2, 3]
    assert order(frame_plan.delete(plan, [0, 4])) == [1, 2, 3]
    assert order(frame_plan.duplicate(plan, [1])) == [0, 1, 1, 2, 3, 4]
    assert order(frame_plan.move(plan, [0, 1], 5)) == [2, 3, 4, 0, 1]
    assert order(frame_plan.move(plan, [4, 2], 1)) == [0, 2, 4, 1, 3]
    assert order(frame_plan.move(plan, [1, 2], 2)) == [0, 1, 2, 3, 4]
    assert order(frame_plan.reverse(plan)) == [4, 3, 2, 1, 0]
    assert order(frame_plan.boomerang(plan)) == [0, 1, 2, 3, 4, 3, 2, 1]
    assert order(frame_plan.keep_every(plan, 2)) == [0, 2, 4]
    assert order(plan) == [0, 1, 2, 3, 4]  # Nothing changes the plan itself.
    assert order(frame_plan.join(plan, frame_plan.trim(plan, 0, 0))) == [0, 1, 2, 3, 4, 0]


def test_pictures_become_a_plan() -> None:
    plan = frame_plan.of_pictures(3, 250)
    assert [(step.source, step.frame, step.delay) for step in plan.steps] == [
        (0, 0, 250),
        (1, 0, 250),
        (2, 0, 250),
    ]


def test_times_can_be_changed() -> None:
    plan = FramePlan(tuple(Step(0, number, 100) for number in range(4)))

    def times(changed: FramePlan) -> list[int]:
        return [step.delay for step in changed.steps]

    assert times(frame_plan.set_delay(plan, 40, [1])) == [100, 40, 100, 100]
    assert times(frame_plan.set_delay(plan, 1)) == [11] * 4  # Browsers would show less than that as 100.
    assert times(frame_plan.change_speed(plan, 2, [0, 3])) == [50, 100, 100, 50]
    assert times(frame_plan.set_rate(plan, 30)) == [33, 34, 33, 33]
    assert times(frame_plan.keep_every(plan, 3)) == [300, 100]
    assert times(frame_plan.limit_rate(plan, 150)) == [200, 200]
    assert times(frame_plan.limit_rate(frame_plan.trim(plan, 0, 2), 150)) == [300]
    uneven = frame_plan.set_delay(plan, 33)
    assert sum(times(frame_plan.in_hundredths(uneven))) == 130
    assert frame_plan.with_plays(plan, 3).plays == 3


@pytest.mark.parametrize("wrong", [
    lambda plan: frame_plan.trim(plan, 3, 2), lambda plan: frame_plan.trim(plan, 0, 5), lambda plan: frame_plan.delete(plan, range(5)),
    lambda plan: frame_plan.delete(plan, [5]), lambda plan: frame_plan.delete(plan, []), lambda plan: frame_plan.move(plan, [0], 6),
    lambda plan: frame_plan.set_rate(plan, 0), lambda plan: frame_plan.change_speed(plan, 0), lambda plan: frame_plan.with_plays(plan, -1),
    lambda plan: frame_plan.keep_every(plan, 0), lambda plan: frame_plan.check(plan, [4]), lambda plan: frame_plan.check(plan, []),
    lambda plan: frame_plan.check(replace(plan, shape=Shape(crop=(0.5, 0, 0.6, 1))), [5]), lambda plan: frame_plan.check(replace(plan, shape=Shape(turn=45)), [5]),
    lambda plan: frame_plan.check(replace(plan, shape=Shape(width=50)), [5]), lambda plan: frame_plan.check(replace(plan, shape=Shape(edge=-1)), [5]),
])  # fmt: skip
def test_impossible_plans_are_refused(wrong: Any) -> None:
    with pytest.raises(PlanError):
        wrong(FramePlan(tuple(Step(0, number, 100) for number in range(5))))


def test_a_plan_cannot_grow_without_end() -> None:
    plan = FramePlan(tuple(Step(0, 0, 100) for _ in range(3000)))
    with pytest.raises(PlanError, match="5,000"):
        frame_plan.duplicate(plan, range(3000))
    with pytest.raises(PlanError, match="5,000"):
        frame_plan.boomerang(plan)


def test_wrong_options_never_reach_a_program(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:
    path = put(tmp_path, moving("GIF"))
    for options in (
        {"form": "exe"},
        {"dither": "bayer,movie=x"},
        {"paper": "red"},
        {"paper": "#fff;x"},
        {"colours": 1},
        {"quality": 0},
    ):
        with pytest.raises(Problem, match="Choose a format"):
            write(engine, path, only(0, 1), work, **options)


# --- Attacks ---

HUGE_PLACE = gif_frame(65000, 65000, 500, 500)
ATTACKS: dict[str, tuple[bytes, str]] = {
    "gif: giant canvas": (gif(65535, 65535, [gif_frame()] * 3), "too large"),
    "gif: giant frame": (gif(1, 1, [gif_frame(width=65535, height=65535)] * 3), "too large"),
    "gif: later frame is giant": (gif(1, 1, [gif_frame(), gif_frame(width=60000, height=60000)]), "too large"),
    "gif: many large frames outside": (gif(1, 1, [gif_frame(), *[gif_frame(5, 5, 4000, 4000)] * 200]), "same time"),
    "gif: 100,000 frames": (gif(8, 8, [gif_frame()] * 100_000), "too many frames"),
    "gif: large and many": (gif(2000, 2000, [gif_frame()] * 400), "same time"),
    "gif: days": (gif(2, 2, [gif_frame(delay=65535)] * 10), "takes too long"),
    "gif: cut off": (moving("GIF")[:-200], "damaged"),
    "gif: no size": (gif(4, 4, [gif_frame(), gif_frame(width=0, height=0)]), "damaged"),
    "gif: short control": (gif(4, 4, [gif_frame(), b"!\xf9\x01\0\0", gif_frame()]), "damaged"),
    "png: giant canvas": (png(65535, 65535, 2, [control(1, 1, 1), more(2, 1, 1)], pixels=b"x"), "too large"),
    "png: announces millions": (png(4, 4, 2**31, [control(1, 4, 4), more(2, 4, 4)]), "too many frames"),
    "png: announces more than there are": (png(4, 4, 3, [control(1, 4, 4), more(2, 4, 4)]), "damaged"),
    "png: outside": (png(4, 4, 2, [control(1, 4, 4, x=1), more(2, 4, 4)]), "damaged"),
    "png: outside by overflow": (png(4, 4, 2, [control(1, 4, 4, x=2**32 - 1), more(2, 4, 4)]), "damaged"),
    "png: wrong order": (png(4, 4, 2, [control(5, 4, 4), more(2, 4, 4)]), "damaged"),
    "png: wrong check": (png(4, 4, 2, [control(1, 4, 4), chunk(b"fdAT", b"\0\0\0\2abc", right=False)]), "damaged"),
    "png: wrong length": (png(4, 4, 2, [control(1, 4, 4), struct.pack(">I", 2**31 - 1) + b"fdAT" + b"abc"]), "damaged"),
    "png: frame without data": (png(4, 4, 2, [control(1, 4, 4)]), "damaged"),
    "png: unknown disposal": (png(4, 4, 2, [control(1, 4, 4, after=9), more(2, 4, 4)]), "damaged"),
    "png: cut off": (moving("PNG")[:-100], "damaged"),
    "webp: giant canvas": (webp(16383, 16383, [webp_frame(0, 0, 1, 1)] * 2), "too large"),
    "webp: 100,000 frames": (webp(4, 4, [webp_frame(0, 0, 1, 1)] * 100_000), "too many frames"),
    "webp: outside": (webp(4, 4, [webp_frame(0, 0, 1, 1), webp_frame(4, 4, 1, 1)]), "damaged"),
    "webp: picture inside is giant": (webp(4, 4, [webp_frame(0, 0, 1, 1), webp_frame(0, 0, 1, 1, inside=(16383, 16383))]), "damaged"),
    "webp: says it is longer": (webp(4, 4, [webp_frame(0, 0, 1, 1)] * 2, size=2**31), "damaged"),
    "webp: cut off": (moving("WEBP")[:-100], "damaged"),
    "avif: cut off": (moving("AVIF")[:-100], "damaged"),
}  # fmt: skip


@pytest.mark.parametrize("name", ATTACKS)
def test_attacks_are_refused_before_anything_is_opened(engine: AnimatedPictures, tmp_path: Path, name: str) -> None:  # fmt: skip
    data, words = ATTACKS[name]
    path, started = put(tmp_path, data), time.monotonic()
    with pytest.raises(Problem, match=words):
        engine.look(path)
    assert time.monotonic() - started < 5
    assert engine.look(put(tmp_path, moving("GIF"), "good.gif"))  # The helper goes on.


def test_an_avif_that_announces_too_much_is_refused(engine: AnimatedPictures, tmp_path: Path) -> None:
    data = moving("AVIF")
    at = data.index(b"stts") + 12  # The first pair of a number of frames and their time.
    for count, words in ((10**6, "too many frames"), (2**32 - 1, "too many frames")):
        with pytest.raises(Problem, match=words):
            engine.look(
                put(tmp_path, data[:at] + struct.pack(">II", count, 1) + data[at + 8 :], f"{count}.avif")
            )
    box = data.index(b"tkhd") - 4
    wide = box + int.from_bytes(data[box : box + 4], "big") - 8  # The size is at the end.
    with pytest.raises(Problem, match="too large"):
        engine.look(
            put(
                tmp_path,
                data[:wide] + struct.pack(">II", 60000 << 16, 60000 << 16) + data[wide + 8 :],
                "wide.avif",
            )
        )


@pytest.mark.parametrize("data", [
    gif(4, 4, [gif_frame(), gif_frame(data=b"\x02\xff" + b"\xff" * 255 + b"\0")]),  # Not what the format allows.
    gif(4, 4, [gif_frame(), gif_frame(width=4, height=4)]),  # Fewer points than announced.
    png(4, 4, 2, [control(1, 4, 4), chunk(b"fdAT", b"\0\0\0\2" + b"nothing packed")]),
])  # fmt: skip
def test_frames_that_cannot_be_opened_end_the_work(engine: AnimatedPictures, tmp_path: Path, work: Path, data: bytes) -> None:  # fmt: skip
    path = put(tmp_path, data)
    found = engine.look(path)
    assert found and found.frames == 2
    with pytest.raises(Problem, match="damaged"):
        write(engine, path, found.plan(), work, form="webp")
    assert list(work.iterdir()) == []


def test_parts_outside_of_the_picture_are_cut_off(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    white = b"\x02\x02\x4c\x01\0"  # One point in the second colour.
    data = gif(3, 3, [gif_frame(), gif_frame(2, 2, data=white), gif_frame(7, 7, data=white)])
    path = put(tmp_path, data)
    found = engine.look(path)
    assert found and (found.width, found.height, found.frames) == (3, 3, 3)
    made = pictures_in(write(engine, path, found.plan(), work, form="apng"))[0]
    assert [frame.getpixel((2, 2))[3] for frame in made] == [0, 255, 255]  # type: ignore[index]


@pytest.mark.parametrize(("after", "expected"), [(1, 255), (2, 0), (3, 0)])
def test_what_happens_after_a_frame(engine: AnimatedPictures, tmp_path: Path, work: Path, after: int, expected: int) -> None:  # fmt: skip
    """Stays, disappears, or gives back what was there before."""
    path = put(tmp_path, gif(2, 1, [gif_frame(after=1), gif_frame(1, 0, after=after), gif_frame(0, 0)]))
    found = engine.look(path)
    assert found
    made = pictures_in(write(engine, path, found.plan(), work, form="apng"))[0]
    assert [frame.getpixel((1, 0))[3] for frame in made] == [0, 255, expected]  # type: ignore[index]


def test_random_damage_never_does_more_than_fail(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    choice = random.Random(7)  # noqa: S311 - the same damage in every run
    for number in range(90):
        data = bytearray(moving(FORMS[number % 3], drawn(4, (40, 30))))
        for _ in range(choice.randint(1, 6)):
            data[choice.randrange(12, len(data))] = choice.randrange(256)
        if number % 5 == 0:
            del data[choice.randrange(20, len(data)) :]
        path = put(tmp_path, bytes(data), f"{number}.bin")
        try:
            found = engine.look(path)
            if found:
                write(engine, path, found.plan(), work, form="webp")
        except Problem as exc:
            assert "moving picture" in str(exc)
    assert engine.look(put(tmp_path, moving("GIF"), "good.gif"))


def test_scanning_alone_finds_no_way_around_the_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(animated_files, "MAX_FILE", 1000)
    with pytest.raises(Unusable, match="file"):
        scan(io.BytesIO(moving("GIF")))
    assert scan(io.BytesIO(picture(1, 200, 200))) is None  # An ordinary picture may be as large as it wants.
    monkeypatch.setattr(animated_files, "MAX_FILE", 10**9)
    monkeypatch.setattr(animated_files, "MAX_STEPS", 5)
    with pytest.raises(Unusable, match="many"):
        scan(io.BytesIO(moving("GIF")))


def test_everything_together_is_limited_before_the_work() -> None:
    animated_files.check_size(1920, 1080, 700)
    with pytest.raises(Unusable, match="much"):
        animated_files.check_size(1920, 1080, 800)


def test_veil_writes_the_gif_itself_if_the_program_left_out_a_frame(tmp_path: Path, work: Path) -> None:
    class Forgetful:
        ready = True

        def draw(self, _job: Any, _reel: Path, target: Path, *_rest: Any, **_more: Any) -> None:
            target.write_bytes(moving("GIF", drawn(9), list(DELAYS[:-1])))

    path = put(tmp_path, moving("WEBP"))
    engine = AnimatedPictures(cast(Any, Forgetful()))
    try:
        found = engine.look(path)
        assert found
        made = engine.write(a_job(work), [path], found.plan(), Options("gif"), work)
        again = engine.look(made)
        assert again and again.delays == found.delays and len(again.delays) == 10
    finally:
        engine.close()


def test_a_result_without_all_frames_is_never_kept() -> None:
    from veil.core.media import animated_worker
    from veil.core.media.picture_worker import Refused

    file = io.BytesIO(moving("GIF"))
    assert json.loads(animated_worker._checked(file, list(DELAYS)))["frames"] == 10
    for wrong in (DELAYS[:-1], (*DELAYS[:-1], 70), (*DELAYS, 10)):
        with pytest.raises(Refused, match="unlike"):
            animated_worker._checked(file, list(wrong))


MEASURE = """
import json, sys
from veil.core.media import animated_worker, picture_worker
picture_worker.limit_resources(int(sys.argv[2]), animated_worker.MAX_WRITTEN)
answer = animated_worker.Work().do(json.loads(sys.argv[1]))
peak = next(int(line.split()[1]) for line in open('/proc/self/status') if line.startswith('VmHWM'))
print(json.dumps([peak // 1024, len(answer)]))
"""


@pytest.mark.skipif(sys.platform != "linux", reason="Only Linux tells how much memory was used at most")
@pytest.mark.parametrize("form", ["webp", "gif", "png"])
def test_a_long_and_large_picture_needs_little_memory(tmp_path: Path, form: str) -> None:
    """250 frames with 1200 x 1000 points would need 1,200 MB. In reversed order, too, because frames wait on the disk."""
    frame = gif_frame(width=1200, height=1000, data=_flat(1200 * 1000))
    path = put(tmp_path, gif(1200, 1000, [frame] * 250))
    assert path.stat().st_size < 1_500_000
    plan = FramePlan(tuple(Step(0, number, 50) for number in reversed(range(250))))
    task = {**plan.task(), "do": "make", "sources": [str(path)], "out": str(tmp_path / "out"), "form": form, "quality": 1, "lossless": True,
            "solid": False, "paper": "", "limit": 0, "colours": 256, "dither": "fine", "shelf": str(tmp_path / "shelf")}  # fmt: skip
    result = subprocess.run([sys.executable, "-c", MEASURE, json.dumps(task), str(MEMORY)], env={**os.environ, "PYTHONPATH": str(SOURCE)},
                            capture_output=True, timeout=120)  # fmt: skip
    assert result.returncode == 0, result.stderr[-2000:].decode()
    peak, _length = json.loads(
        result.stdout[result.stdout.rindex(b"[") :]
    )  # After the news about the progress.
    assert peak < 150


def _flat(points: int) -> bytes:
    """The data of a GIF frame in one colour, packed as well as the format allows."""
    file = io.BytesIO()
    Image.new("P", (1200, points // 1200)).save(file, "GIF", optimize=False, interlace=0)
    data = file.getvalue()
    place = b"," + struct.pack("<HHHH", 0, 0, 1200, points // 1200)
    at = data.index(place) + len(place)
    table = 3 * 2 ** ((data[at] & 7) + 1) if data[at] & 0x80 else 0
    return data[at + 1 + table : -1]


def test_the_helper_ends_when_its_time_is_over(engine: AnimatedPictures, tmp_path: Path, work: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    path = put(tmp_path, gif(1200, 1000, [gif_frame(width=1200, height=1000, data=_flat(1200 * 1000))] * 200))
    found = engine.look(path)
    assert found
    started = time.monotonic()
    with pytest.raises(Problem, match="damaged"):
        engine.write(None, [path], found.plan(), Options("webp"), work, timeout=0.5)
    assert time.monotonic() - started < 6 and list(work.iterdir()) == []


def test_a_full_disk_ends_the_work(engine: AnimatedPictures, tmp_path: Path, work: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    path = put(tmp_path, moving("GIF"))
    monkeypatch.setattr(animated, "has_room", lambda folder, needed: False)
    with pytest.raises(Problem, match="disk space"):
        write(engine, path, only(0, 1), work)
    from veil.core.media import animated_worker
    from veil.core.media.picture_worker import Refused

    real = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(shutil, "disk_usage", lambda folder: real._replace(free=animated_worker.RESERVE + 10))
    with pytest.raises(Refused, match="disk"):
        animated_worker._Disk(tmp_path).check(1)


def test_progress_is_told_while_the_helper_works(engine: AnimatedPictures, tmp_path: Path, work: Path) -> None:  # fmt: skip
    path = put(tmp_path, gif(1200, 1000, [gif_frame(width=1200, height=1000, data=_flat(1200 * 1000))] * 120))
    found = engine.look(path)
    assert found
    told: list[float] = []
    engine.write(None, [path], found.plan(), Options("webp"), work, tell=told.append)
    assert told and told == sorted(told) and told[0] > 0 and told[-1] <= 1


def test_nothing_runs_after_the_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.core.workers.IDLE_SECONDS", 0.2)
    before = threading.active_count()
    engine = AnimatedPictures()
    assert engine._pool._free == [] and threading.active_count() == before
    engine.look(put(tmp_path, moving("GIF")))
    wait_for(lambda: engine._pool._free == [] and threading.active_count() == before, 5)
    engine.close()


def test_the_helper_is_a_part_of_every_installer() -> None:
    from veil.core.packaged import PARTS

    assert ".".join(("veil", *SCRIPT.relative_to(SOURCE / "veil").with_suffix("").parts)) in PARTS


# --- What others build on it ---

OWN_HELPER = """
import sys
sys.path.insert(0, FOLDER)
from typing import Any
from PIL import Image, ImageOps
from veil.core.media.animated_worker import MAX_WRITTEN, Work, make
from veil.core.media.picture_worker import serve

def do(task: dict[str, Any]) -> bytes:
    if task["do"] != "make":
        return Work().do(task)
    def change(picture: Image.Image) -> Image.Image:
        picture.paste(tuple(task["colour"]), (0, 0, 5, 5))
        return picture
    return make(task, change)

serve(do, MAX_WRITTEN)
"""


@pytest.mark.parametrize("form", ["gif", "webp", "apng"])
def test_an_addon_can_change_every_frame(tmp_path: Path, work: Path, form: str) -> None:
    """How the Editor puts a text or a sign on all frames."""
    script = tmp_path / "helper.py"
    script.write_text(OWN_HELPER.replace("FOLDER", repr(str(SOURCE))), encoding="utf-8")
    engine = AnimatedPictures(script=script)
    try:
        path = put(tmp_path, moving("GIF"))
        found = engine.look(path)
        assert found
        extra = {"colour": [1, 200, 3, 255]}
        result = engine.write(None, [path], found.plan(), Options(form, lossless=True), work, extra=extra)
        frames, times = pictures_in(result)
        assert tuple(times) == DELAYS
        assert {frame.getpixel((2, 2)) for frame in frames} == {(1, 200, 3, 255)}
    finally:
        engine.close()


def test_a_preview_shows_the_first_frame_with_something_on_it(tmp_path: Path) -> None:
    pool = picture_workers(1)
    try:
        for form in FORMS:
            empty = Image.new("RGBA", (121, 80))
            path = put(tmp_path, moving(form, [empty, *drawn(3)], [50] * 4))
            data = ask_for_picture(pool, {"path": str(path), "edge": 100, "square": False})
            with Image.open(io.BytesIO(data)) as image:
                assert image.convert("RGBA").getchannel("A").getextrema()[1] == 255
                assert getattr(image, "n_frames", 1) == 1
    finally:
        pool.close()
