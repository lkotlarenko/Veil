# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The part of the Editor that changes pictures, without its page."""

from __future__ import annotations

import io
import itertools
import json
import math
import struct
import threading
import time
import zlib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from PIL import ExifTags, Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from tests.sources import SingleFiles
from veil.addons.editor import draw, shape
from veil.addons.editor.engine import EDGES, Engine
from veil.addons.editor.notes import INKS
from veil.addons.editor.recipe import HIDES, MAX_TEXT, PLAIN, SLIDERS, clean, look_of
from veil.core.errors import Problem
from veil.core.inputs import InputFiles, OfferedFile
from veil.core.job import Job, JobHandler, Stopped
from veil.core.jobs import JobEngine
from veil.core.media.fonts import MissingLetters, font_for
from veil.core.media.pictures import PICTURE_FORMATS

TEXT = {
    "kind": "text",
    "text": "Holiday 2026",
    "colour": "light",
    "place": "bottom-right",
    "size": 40,
    "opacity": 80,
}
ARROW = {"kind": "arrow", "colour": "blue", "thick": 4, "line": [0.25, 0.25, 0.75, 0.25]}
RED, GREEN, BLUE, YELLOW = (200, 30, 30), (30, 160, 30), (30, 30, 200), (210, 200, 40)


class Shelf(SingleFiles):
    """Offers the files of one folder like the Gallery does."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def locate_file(self, item_id: str) -> OfferedFile | None:
        path = self.folder / f"{item_id}.png"
        return OfferedFile(path, path.name) if item_id.isalnum() and path.is_file() else None


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    inputs = InputFiles(tmp_path / "uploads")
    (tmp_path / "shelf").mkdir()
    inputs.offer("shelf", "Shelf", Shelf(tmp_path / "shelf"))
    engine = Engine(inputs)
    yield engine
    engine.close()


def job(folder: Path) -> Job:
    engine = cast(JobEngine, SimpleNamespace(announce=lambda job: None))
    return Job("a" * 32, "editor", "export", "Test", folder, JobHandler(run=lambda job, params: {}), engine)


def corners(size: tuple[int, int] = (400, 200)) -> Image.Image:
    """Red, green / blue, yellow. Every turn and flip looks different."""
    picture = Image.new("RGB", size, RED)
    pen = ImageDraw.Draw(picture)
    width, height = size
    pen.rectangle((width // 2, 0, width, height // 2 - 1), GREEN)
    pen.rectangle((0, height // 2, width // 2 - 1, height), BLUE)
    pen.rectangle((width // 2, height // 2, width, height), YELLOW)
    return picture


def scene(size: tuple[int, int] = (3000, 2000)) -> Image.Image:
    """Something like a photo: a sky, soft shapes and fine lines."""
    width, height = size
    sky = Image.linear_gradient("L").resize(size)
    picture = Image.merge("RGB", (sky.point(lambda v: 40 + v // 2), sky.point(lambda v: 90 + v // 3), sky.point(lambda v: 230 - v // 2)))  # fmt: skip
    pen = ImageDraw.Draw(picture)
    unit = width // 30
    for number in range(12):
        left, top = number * unit * 2 + unit, height // 2 + round(math.sin(number) * height / 5)
        pen.ellipse(
            (left, top, left + unit * 3, top + unit * 4), ((number * 53) % 256, (number * 97) % 256, 120)
        )
    pen.line((0, height * 0.8, width, height * 0.6), (250, 250, 245), max(2, unit // 6))
    return picture


def save(picture: Image.Image, path: Path, **options: Any) -> Path:
    path.parent.mkdir(exist_ok=True)
    picture.save(path, **options)
    return path


def render(picture: Image.Image, stamp: Any = None, **recipe: Any) -> Image.Image:
    return draw.render(picture, picture.size, {**PLAIN, **clean(recipe)}, stamp)


def pixel(picture: Image.Image, across: float, down: float) -> Any:
    return picture.getpixel((int(picture.width * across), int(picture.height * down)))


def names(picture: Image.Image) -> str:
    """Name the colours of the four corners."""
    known = {RED: "R", GREEN: "G", BLUE: "B", YELLOW: "Y"}
    found = ""
    for place in ((0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)):
        colour = pixel(picture.convert("RGB"), *place)
        found += known[
            min(known, key=lambda item: sum(abs(a - b) for a, b in zip(item, colour, strict=True)))
        ]
    return found


# --- Notes on a picture ---


def near(found: Any, colour: tuple[int, int, int]) -> bool:
    return all(abs(a - b) < 12 for a, b in zip(found, colour, strict=False))


def paper(size: tuple[int, int] = (800, 400)) -> Image.Image:
    return Image.new("RGB", size, (120, 120, 120))


@pytest.mark.parametrize("size", [(800, 400), (400, 800), (4000, 2000)])
def test_an_arrow_goes_from_one_point_to_the_other(size: tuple[int, int]) -> None:
    result = render(paper(size), notes=[ARROW])
    blue = INKS["blue"]
    assert near(pixel(result, 0.26, 0.25), blue) and near(pixel(result, 0.5, 0.25), blue)
    assert near(pixel(result, 0.735, 0.25), blue), "the tip"
    assert not near(pixel(result, 0.77, 0.25), blue) and not near(pixel(result, 0.5, 0.35), blue)


@pytest.mark.parametrize(
    ("recipe", "place"),
    [({}, (0.2, 0.1)), ({"mirror": True}, (0.8, 0.1)), ({"turn": 90}, (0.9, 0.2)), ({"turn": 180}, (0.8, 0.9)),
     ({"turn": 270, "mirror": True}, (0.1, 0.2)), ({"crop": [0, 0, 0.5, 0.5]}, (0.4, 0.2))],
)  # fmt: skip
def test_notes_stay_with_what_they_point_at(recipe: dict[str, Any], place: tuple[float, float]) -> None:
    note = {"kind": "box", "colour": "red", "thick": 10, "box": [0.195, 0.09, 0.01, 0.02]}
    result = render(paper(), notes=[note], **recipe)
    assert near(pixel(result, *place), INKS["red"])


@pytest.mark.parametrize("angle", [-20.0, 7.5, 30.0])
def test_notes_follow_a_straightened_picture(angle: float) -> None:
    """A black dot is in the picture, and the note points exactly at it."""
    picture = paper()
    ImageDraw.Draw(picture).ellipse((330, 150, 350, 170), (0, 0, 0))
    dark = render(picture, angle=angle).convert("L").point(lambda value: 255 * (value < 60))
    left, top, right, bottom = dark.getbbox() or (0, 0, 0, 0)
    middle = (left + right) / 2, (top + bottom) / 2
    note = {"kind": "box", "colour": "white", "thick": 3, "box": [0.415, 0.38, 0.02, 0.04]}
    marked = render(picture, angle=angle, notes=[note])
    white = marked.convert("L").point(lambda value: 255 * (value > 200)).getbbox() or (0, 0, 0, 0)
    assert abs((white[0] + white[2]) / 2 - middle[0]) < 2 and abs((white[1] + white[3]) / 2 - middle[1]) < 2


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("plate", [True, False])
def test_a_text_is_upright_and_inside_its_box(turn: int, plate: bool) -> None:
    note = {"kind": "text", "colour": "red", "text": "Look here", "plate": plate, "box": [0.25, 0.25, 0.5, 0.5]}  # fmt: skip
    result = render(paper((600, 600)), turn=turn, notes=[note])
    assert ImageChops.difference(result, paper((600, 600))).getbbox() is not None
    left, top, right, bottom = ImageChops.difference(result, paper((600, 600))).getbbox() or (0, 0, 0, 0)
    assert right - left > 2 * (bottom - top), "never sideways"
    assert left >= 140 and right <= 460 and top >= 148 and bottom <= 452


def test_notes_look_the_same_in_a_small_preview() -> None:
    notes = [ARROW, {"kind": "box", "colour": "green", "thick": 6, "box": [0.1, 0.5, 0.3, 0.3]},
             {"kind": "text", "colour": "yellow", "text": "Here", "plate": True, "box": [0.5, 0.5, 0.4, 0.3]}]  # fmt: skip
    recipe = {**PLAIN, **clean({"notes": notes})}
    large = draw.render(paper((2400, 1200)), (2400, 1200), recipe)
    small = draw.render(paper((2400, 1200)), (2400, 1200), recipe, edge=600)
    difference = ImageStat.Stat(ImageChops.difference(large.resize(small.size, Image.Resampling.BOX), small))
    assert max(difference.mean) < 2


def test_notes_leave_the_original_and_see_through_parts_alone() -> None:
    picture = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    before = picture.copy()
    result = render(picture, notes=[ARROW])
    assert ImageChops.difference(picture, before).getbbox() is None
    assert pixel(result, 0.5, 0.25)[3] == 255 and pixel(result, 0.5, 0.8)[3] == 0


def test_a_text_without_words_is_left_out_and_notes_are_no_preset() -> None:
    empty = {"kind": "text", "colour": "red", "text": "  ", "plate": True, "box": [0, 0, 1, 1]}
    assert clean({"notes": [empty, ARROW]})["notes"] == [ARROW]
    assert look_of(clean({"notes": [ARROW], "fade": 5})) == {"fade": 5}


# --- Recipes ---


@pytest.mark.parametrize(
    "wrong",
    [
        [], "text", None, {"unknown": 1}, {"exposure": "10"}, {"exposure": True}, {"exposure": float("nan")},
        {"exposure": float("inf")}, {"exposure": None}, {"turn": 45}, {"turn": True}, {"turn": "90"}, {"mirror": 1},
        {"crop": [0, 0, 1]}, {"crop": [0, 0, 1, "1"]}, {"crop": {"x": 1}}, {"ratio": [1]}, {"size": [100]},
        {"size": 100}, {"mark": "text"}, {"mark": {"kind": "text"}}, {"mark": {**TEXT, "place": "../../etc"}},
        {"mark": {**TEXT, "colour": "red"}}, {"mark": {**TEXT, "text": 5}}, {"mark": {**TEXT, "size": "large"}},
        {"mark": {**TEXT, "text": "x" * (MAX_TEXT + 1)}}, {"mark": {**TEXT, "text": "x" * 1_000_000}},
        {"mark": {**TEXT, "kind": "picture"}}, {"mark": {**TEXT, "kind": "picture", "ref": "x" * 201, "name": ""}},
        {"mark": {**TEXT, "kind": "picture", "ref": "", "name": ""}}, {"version": 2},
        {"hues": []}, {"hues": {"pink": [1, 1, 1]}}, {"hues": {"red": [1, 1]}}, {"hues": {"red": [1, 1, "1"]}}, {"hues": {"red": 5}},
        {"hues": {"red": [float("nan"), 0, 0]}}, {"grain": "5"}, {"vignette": True}, {"hide": None}, {"hide": {}}, {"hide": ["all"]},
        {"hide": [{"kind": "cover"}]}, {"hide": [{"kind": "glass", "box": [0, 0, 1, 1]}]}, {"hide": [{"kind": ["blur"], "box": [0, 0, 1, 1]}]},
        {"hide": [{"kind": "blur", "box": [0, 0, 1]}]}, {"hide": [{"kind": "blur", "box": [0, 0, 1, float("inf")]}]},
        {"hide": [{"kind": "blur", "box": [0, 0, 1, 1], "path": "/etc/passwd"}]}, {"hide": [{"kind": "blur", "box": [0, 0, 1, 1]}] * 21},
        {"notes": {}}, {"notes": [1]}, {"notes": [{"kind": "pen", "colour": "red", "thick": 2}]}, {"notes": [{**ARROW, "colour": "url(x)"}]},
        {"notes": [{**ARROW, "line": [0, 0, 1]}]}, {"notes": [{**ARROW, "line": [0, 0, 1, float("nan")]}]}, {"notes": [{**ARROW, "thick": "9"}]},
        {"notes": [{"kind": "text", "colour": "red", "text": "a", "box": [0, 0, 1, 1]}]}, {"notes": [ARROW] * 31},
    ],
)  # fmt: skip
def test_wrong_recipes_are_refused(wrong: Any) -> None:
    with pytest.raises(Problem):
        clean(wrong)


def test_numbers_stay_inside_their_limits() -> None:
    recipe = clean({"exposure": 1e9, "sharpen": -50, "angle": -90, "crop": [5, -5, 0, 9], "size": [10**9, -5], "ratio": [0, 1000],
                    "mark": {**TEXT, "size": 1000, "opacity": -1}, "version": 1})  # fmt: skip
    assert recipe["exposure"] == 100 and recipe["sharpen"] == 0 and recipe["angle"] == -45.0
    assert (
        recipe["crop"] == [0.98, 0, 0.02, 1] and recipe["size"] == [16383, 0] and recipe["ratio"] == [1, 100]
    )
    assert (recipe["mark"]["size"], recipe["mark"]["opacity"]) == (100, 5)


def test_a_recipe_can_be_read_again() -> None:
    recipe = clean({"exposure": 20, "crop": [0.1, 0.2, 0.3, 0.4], "mark": TEXT, "turn": 90, "ratio": [4, 5]})
    assert clean(json.loads(json.dumps(recipe))) == recipe
    assert look_of({**recipe, "contrast": 0}) == {"exposure": 20, "mark": TEXT, "ratio": [4, 5]}


def test_text_becomes_one_visible_line() -> None:
    assert clean({"mark": {**TEXT, "text": " a\n\n\tb\x00\u202ec\u200b "}})["mark"]["text"] == "a b c"
    assert clean({"mark": {**TEXT, "text": "\n \x07"}})["mark"] is None


# --- Each change ---


def test_nothing_changes_without_edits() -> None:
    picture = scene((300, 200))
    assert ImageChops.difference(render(picture), picture).getbbox() is None


@pytest.mark.parametrize(
    ("recipe", "found"),
    [
        ({}, "RGBY"), ({"turn": 90}, "BRYG"), ({"turn": 180}, "YBGR"), ({"turn": 270}, "GYRB"),
        ({"mirror": True}, "GRYB"), ({"mirror": True, "turn": 180}, "BYRG"), ({"mirror": True, "turn": 90}, "YGBR"),
    ],
)  # fmt: skip
def test_pictures_turn_and_flip(recipe: dict[str, Any], found: str) -> None:
    result = render(corners(), **recipe)
    assert names(result) == found
    assert result.size == ((200, 400) if recipe.get("turn") in (90, 270) else (400, 200))


def test_cropping_keeps_exactly_this_part() -> None:
    picture = scene((400, 200))
    result = render(picture, crop=[0.25, 0.5, 0.5, 0.25])
    assert ImageChops.difference(result, picture.crop((100, 100, 300, 150))).getbbox() is None
    assert render(picture, crop=[0.999, 0.999, 0.02, 0.02]).size == (8, 4)


@pytest.mark.parametrize("ratio", [(1, 1), (4, 3), (3, 4), (16, 9), (4, 5)])
@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize("angle", [0, 12.5])
def test_a_ratio_uses_the_largest_part_in_the_middle(ratio: tuple[int, int], turn: int, angle: float) -> None:
    result = render(corners((1200, 800)), ratio=list(ratio), turn=turn, angle=angle)
    assert result.width / result.height == pytest.approx(ratio[0] / ratio[1], abs=0.01)
    assert names(result) == ("BRYG" if turn else "RGBY")
    assert angle or 1200 in result.size or 800 in result.size


@pytest.mark.parametrize("angle", [-45, -10, 0.1, 3, 30, 45])
@pytest.mark.parametrize("size", [(600, 400), (400, 600), (1000, 100)])
def test_straightening_never_shows_empty_corners(angle: float, size: tuple[int, int]) -> None:
    result = render(Image.new("RGB", size, "white"), angle=angle)
    lowest = min(low for low, _high in result.getextrema())  # type: ignore[misc]
    assert lowest >= 250
    assert result.width / result.height == pytest.approx(size[0] / size[1], rel=0.05)


def test_straightening_turns_clockwise() -> None:
    picture = Image.new("RGB", (400, 400), "white")
    ImageDraw.Draw(picture).line((0, 200, 400, 200), "black", 6)
    result = render(picture, angle=10).convert("L")
    left, right = (
        min(range(result.height), key=lambda y: result.getpixel((x, y)) or 0) for x in (5, result.width - 6)
    )
    assert math.degrees(math.atan2(right - left, result.width - 11)) == pytest.approx(10, abs=1)


@pytest.mark.parametrize(
    ("size", "expected"),
    [([0, 0], (400, 200)), ([100, 0], (100, 50)), ([0, 100], (200, 100)), ([300, 50], (100, 50)),
     ([9000, 9000], (400, 200)), ([1, 0], (1, 1))],
)  # fmt: skip
def test_pictures_fit_into_a_size_and_never_grow(size: list[int], expected: tuple[int, int]) -> None:
    assert render(corners(), size=size).size == expected


def brightness(picture: Image.Image) -> float:
    return ImageStat.Stat(picture.convert("L")).mean[0]


def strength(picture: Image.Image) -> float:
    return ImageStat.Stat(picture.convert("HSV")).mean[1]


def test_sliders_do_what_they_say() -> None:
    grey = Image.linear_gradient("L").convert("RGB")
    photo = scene((300, 200))
    assert (
        brightness(render(grey, exposure=40))
        > brightness(grey) + 10
        > brightness(render(grey, exposure=-40)) + 20
    )

    def range_of(picture: Image.Image) -> int:
        light = picture.convert("L")
        return int(light.getpixel((0, 200))) - int(light.getpixel((0, 55)))  # type: ignore[arg-type]

    assert range_of(render(grey, contrast=60)) > range_of(grey) > range_of(render(grey, contrast=-60))

    def at(picture: Image.Image, place: int) -> int:
        return int(picture.convert("L").getpixel((0, place)))  # type: ignore[arg-type]

    assert (
        at(render(grey, shadows=80), 40) > at(grey, 40) + 15
        and abs(at(render(grey, shadows=80), 235) - 235) < 4
    )
    assert (
        at(render(grey, highlights=-80), 200) < at(grey, 200) - 15
        and abs(at(render(grey, highlights=-80), 20) - 20) < 4
    )
    assert strength(render(photo, saturation=50)) > strength(photo) > strength(render(photo, saturation=-50))
    assert strength(render(photo, vibrance=60)) > strength(photo) > strength(render(photo, vibrance=-60))
    assert strength(render(photo, saturation=-100)) < 1
    warm, cold = pixel(render(grey, warmth=60), 0.5, 0.5), pixel(render(grey, warmth=-60), 0.5, 0.5)
    assert warm[0] > warm[2] + 20 and cold[2] > cold[0] + 20
    assert at(render(grey, fade=100), 0) > 15 and at(render(grey, fade=100), 255) < 245


@pytest.mark.parametrize("name", SLIDERS)
@pytest.mark.parametrize("value", [-100, -30, 30, 100])
def test_brighter_places_stay_brighter(name: str, value: int) -> None:
    """A slider that turns light into dark would look broken."""
    grey = Image.linear_gradient("L").convert("RGB")
    result = render(grey, **{name: value}).convert("L")
    values = [int(result.getpixel((0, place))) for place in range(0, 256, 5)]  # type: ignore[arg-type]
    assert all(later >= earlier - 1 for earlier, later in itertools.pairwise(values))


def test_sharpening_makes_edges_harder() -> None:
    soft = corners((2400, 1200)).filter(ImageFilter.GaussianBlur(2))
    place = (1180, 100, 1220, 120)
    edge, sharp = (picture.convert("L").crop(place) for picture in (soft, render(soft, sharpen=100)))
    assert ImageStat.Stat(sharp).stddev[0] > ImageStat.Stat(edge).stddev[0] + 0.2


# --- Watermarks ---


def changed_part(before: Image.Image, after: Image.Image) -> tuple[float, float, float, float]:
    box = ImageChops.difference(before.convert("RGB"), after.convert("RGB")).getbbox()
    assert box is not None
    return box[0] / before.width, box[1] / before.height, box[2] / before.width, box[3] / before.height


@pytest.mark.parametrize("kind", ["text", "picture"])
@pytest.mark.parametrize("row", ["top", "middle", "bottom"])
@pytest.mark.parametrize("column", ["left", "centre", "right"])
def test_a_watermark_is_where_it_belongs(kind: str, row: str, column: str) -> None:
    plain = Image.new("RGB", (900, 600), (90, 120, 150))
    mark = {**TEXT, "place": f"{row}-{column}", "size": 30, "opacity": 100}
    if kind == "picture":
        mark |= {"kind": "picture", "ref": "shelf:logo", "name": "logo"}
    left, top, right, bottom = changed_part(plain, render(plain, corners(), mark=mark))
    assert 0 < left < right < 1 and 0 < top < bottom < 1 and 0.2 < right - left < 0.31
    middle_x, middle_y = (left + right) / 2, (top + bottom) / 2
    assert {"left": middle_x < 0.3, "centre": 0.45 < middle_x < 0.55, "right": middle_x > 0.7}[column]
    assert {"top": middle_y < 0.3, "middle": 0.45 < middle_y < 0.55, "bottom": middle_y > 0.7}[row]


@pytest.mark.parametrize("size", [(1, 1), (3, 900), (900, 3), (40, 30), (2000, 50)])
@pytest.mark.parametrize("text", ["I", "W" * MAX_TEXT, "Ünïcödé çãõ"])
def test_a_watermark_fits_on_every_picture(size: tuple[int, int], text: str) -> None:
    result = render(
        Image.new("RGB", size, "grey"), mark={**TEXT, "text": text, "size": 100, "place": "middle-centre"}
    )
    assert result.size == size


def test_opacity_makes_a_watermark_weaker() -> None:
    plain = Image.new("RGB", (900, 600), "black")
    strong, weak = (brightness(render(plain, mark={**TEXT, "opacity": value})) for value in (100, 30))
    assert strong > weak * 2 > 0


def test_a_see_through_logo_stays_see_through() -> None:
    logo = Image.new("RGBA", (100, 100))
    ImageDraw.Draw(logo).ellipse((25, 25, 75, 75), (255, 0, 0, 255))
    mark = {
        "kind": "picture",
        "ref": "shelf:logo",
        "name": "",
        "place": "middle-centre",
        "size": 50,
        "opacity": 100,
    }
    result = render(Image.new("RGB", (400, 400), "blue"), logo, mark=mark)
    assert pixel(result, 0.5, 0.5)[0] > 200 and pixel(result, 0.3, 0.3) == (0, 0, 255)


def test_letters_that_no_font_has_are_noticed() -> None:
    assert font_for("plain", 20).getname()[0] == "Aileron"  # The same on every computer.
    with pytest.raises(MissingLetters):
        font_for("\U00013000", 20)


# --- Preview and finished file ---

RECIPES: dict[str, dict[str, Any]] = {
    "plain": {},
    "colours": {"exposure": 25, "contrast": 30, "highlights": -40, "shadows": 35, "warmth": 20, "vibrance": 30, "fade": 15},
    "grey": {"saturation": -100, "contrast": 40},
    "crop": {"crop": [0.21, 0.13, 0.52, 0.61]},
    "small crop": {"crop": [0.4, 0.4, 0.12, 0.1]},
    "straight": {"angle": 7.3},
    "turned": {"turn": 90, "mirror": True, "angle": -4.2, "ratio": [4, 5]},
    "sharp": {"sharpen": 60},
    "text": {"mark": TEXT},
    "everything": {"turn": 270, "angle": 3, "crop": [0.1, 0.1, 0.7, 0.8], "size": [2000, 2000], "exposure": -20,
                   "saturation": 40, "sharpen": 40, "mark": {**TEXT, "place": "top-left"}},
    "ranges": {"tint": 30, "hues": {"blue": [40, 30, -30], "green": [-50, 0, 20], "red": [0, -100, 0]}},
    "clarity": {"clarity": 70, "structure": 60},
    "soft": {"clarity": -60, "structure": -40},
    "vignette": {"vignette": 80},
    "bright corners": {"vignette": -50, "crop": [0.1, 0.3, 0.5, 0.6]},
    "grain": {"grain": 70},
    "grain in a part": {"grain": 50, "turn": 90, "crop": [0.2, 0.1, 0.4, 0.8]},
    "hidden": {"turn": 90, "angle": 4, "mirror": True, "hide": [{"kind": kind, "box": [0.1 + 0.25 * at, 0.35, 0.2, 0.3]}
                                                                for at, kind in enumerate(HIDES)]},
    "all of it": {"exposure": 10, "tint": -20, "hues": {"aqua": [20, 20, 20]}, "clarity": 40, "structure": 20, "vignette": 40,
                  "sharpen": 30, "grain": 30, "hide": [{"kind": "blur", "box": [0.4, 0.4, 0.2, 0.2]}]},
}  # fmt: skip


@pytest.mark.parametrize("name", RECIPES)
def test_the_preview_shows_what_the_file_becomes(name: str, engine: Engine, tmp_path: Path) -> None:
    path = save(scene(), tmp_path / "photo.jpg", quality=95)
    recipe = clean(RECIPES[name])
    data, media_type = engine.preview(path, recipe, 1600, "png")
    shown = Image.open(io.BytesIO(data)).convert("RGB")
    made = Image.open(io.BytesIO(engine.export(job(tmp_path), path, recipe, "png", False))).convert("RGB")
    assert media_type == "image/jpeg" and made.size == shape.result_size(3000, 2000, {**PLAIN, **recipe})
    assert shown.width / shown.height == pytest.approx(made.width / made.height, rel=0.01)
    difference = ImageChops.difference(shown, made.resize(shown.size, Image.Resampling.LANCZOS)).convert("L")
    assert ImageStat.Stat(difference).mean[0] < 1.6
    counts = difference.histogram()
    assert sum(counts[30:]) / sum(counts) < 0.01  # Only at a few hard edges.


@pytest.mark.parametrize("edge", EDGES)
def test_previews_have_the_wanted_size(edge: int, engine: Engine, tmp_path: Path) -> None:
    path = save(scene((2600, 1300)), tmp_path / "photo.jpg")
    assert max(Image.open(io.BytesIO(engine.preview(path, {}, edge, "jpg")[0])).size) == edge
    assert engine.measure(path, {}) == (2600, 1300)


# --- Files of all kinds ---


def with_details(turned: int = 1) -> Image.Exif:
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = turned
    exif[ExifTags.Base.Make] = "SecretCamera"
    exif.get_ifd(ExifTags.IFD.GPSInfo).update({1: "N", 2: (48.0, 51.0, 30.0)})
    inner = exif.get_ifd(ExifTags.IFD.Exif)
    inner[ExifTags.Base.DateTimeOriginal] = "2026:07:01 12:00:00"
    inner[ExifTags.Base.MakerNote] = b"SecretMakerNote"
    return exif


@pytest.mark.parametrize("ending", ["jpg", "webp", "heic", "avif"])
@pytest.mark.parametrize("form", ["jpg", "png", "webp", "avif"])
def test_a_phone_photo_is_never_sideways(ending: str, form: str, engine: Engine, tmp_path: Path) -> None:
    if ending == "heic":
        pytest.importorskip("pillow_heif").register_heif_opener()
    turned = 6 if ending in {"jpg", "webp"} else 1  # Turned to the right to be seen.
    path = tmp_path / f"photo.{ending}"
    save(corners(), path, exif=with_details(turned).tobytes(), quality=95)
    shape, found = ((200, 400), "BRYG") if turned == 6 else ((400, 200), "RGBY")
    assert engine.measure(path, {}) == shape
    data = engine.export(job(tmp_path), path, {}, form, True)
    made = Image.open(io.BytesIO(data))
    assert made.size == shape and names(made) == found
    assert made.getexif().get(ExifTags.Base.Orientation, 1) == 1
    assert names(Image.open(io.BytesIO(engine.preview(path, {}, 240, form)[0]))) == found


@pytest.mark.parametrize("form", PICTURE_FORMATS)
def test_the_place_and_the_camera_are_only_kept_on_request(form: str, engine: Engine, tmp_path: Path) -> None:
    path = save(corners(), tmp_path / "photo.jpg", exif=with_details().tobytes(), comment=b"SecretComment",
                xmp=b"<x>SecretXmp</x>")  # fmt: skip
    clean_file = engine.export(job(tmp_path), path, {}, form, False)
    assert b"Secret" not in clean_file and not Image.open(io.BytesIO(clean_file)).getexif()
    kept = Image.open(io.BytesIO(engine.export(job(tmp_path), path, {}, form, True))).getexif()
    assert kept[ExifTags.Base.Make] == "SecretCamera" and kept.get_ifd(ExifTags.IFD.GPSInfo)[1] == "N"
    assert ExifTags.Base.MakerNote not in kept.get_ifd(ExifTags.IFD.Exif)


def test_the_small_picture_inside_a_photo_does_not_show_what_was_cut_off(
    engine: Engine, tmp_path: Path
) -> None:
    """Cameras put a small copy into the details. It would still show the whole photo."""
    small = io.BytesIO()
    corners((160, 80)).save(small, "JPEG")
    thumb = small.getvalue()
    # Two lists of details: the photo with its camera, and the small picture behind it.
    first = struct.pack("<HHHI4sI", 1, 0x010F, 2, 4, b"Cam\0", 26)
    second = struct.pack("<HHHIIHHIII", 2, 0x0201, 4, 1, 56, 0x0202, 4, 1, len(thumb), 0)
    exif = b"Exif\0\0II*\0\x08\0\0\0" + first + second + thumb
    path = save(corners(), tmp_path / "photo.jpg", exif=exif)
    assert path.read_bytes().count(b"\xff\xd8\xff") == 2
    data = engine.export(job(tmp_path), path, clean({"crop": [0, 0, 0.5, 0.5]}), "jpg", True)
    assert data.count(b"\xff\xd8\xff") == 1
    assert Image.open(io.BytesIO(data)).getexif()[ExifTags.Base.Make] == "Cam"


@pytest.mark.parametrize("ending", ["png", "webp"])
def test_see_through_pictures_get_white_paper_only_if_needed(
    ending: str, engine: Engine, tmp_path: Path
) -> None:
    picture = Image.new("RGBA", (300, 200))
    ImageDraw.Draw(picture).rectangle((100, 50, 200, 150), (200, 30, 30, 255))
    path = save(picture, tmp_path / f"logo.{ending}", lossless=True)
    recipe = clean({"exposure": 10, "sharpen": 50, "angle": 5, "mark": TEXT})
    for form in PICTURE_FORMATS:
        for data in (
            engine.export(job(tmp_path), path, recipe, form, False),
            engine.preview(path, recipe, 240, form)[0],
        ):
            made = Image.open(io.BytesIO(data))
            if form == "jpg":
                assert made.mode == "RGB" and min(pixel(made, 0.03, 0.1)) > 245
            else:
                assert made.convert("RGBA").getpixel((3, 20))[3] < 10  # type: ignore[index]


@pytest.mark.parametrize("mode", ["1", "L", "LA", "P", "CMYK", "I;16", "RGBA"])
def test_unusual_kinds_of_pixels_work(mode: str, engine: Engine, tmp_path: Path) -> None:
    ending = "jpg" if mode == "CMYK" else "png"
    picture = Image.new(
        mode, (300, 200), 200 if mode in {"1", "L", "P"} else 40000 if mode == "I;16" else None
    )
    path = save(picture, tmp_path / f"photo.{ending}")
    recipe = clean({"contrast": 20, "warmth": 10, "angle": 2, "sharpen": 20, "mark": TEXT})
    assert Image.open(io.BytesIO(engine.export(job(tmp_path), path, recipe, "jpg", False))).mode == "RGB"


# --- Broken and hostile files ---


def huge_png(width: int, height: int) -> bytes:
    """A few bytes that claim to be an enormous picture."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(100_000)))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize("kind", ["text", "empty", "cut", "huge", "very huge", "moving", "directory"])
def test_broken_and_huge_files_end_with_an_explanation(kind: str, engine: Engine, tmp_path: Path) -> None:
    path = tmp_path / "photo.png"
    if kind == "directory":
        path.mkdir()
    elif kind == "cut":
        whole = save(scene((900, 600)), tmp_path / "whole.png").read_bytes()
        path.write_bytes(whole[: len(whole) // 2])
    elif kind == "moving":
        corners().save(path, save_all=True, append_images=[corners().rotate(180)])
    else:
        path.write_bytes({"text": b"not a picture", "empty": b"", "huge": huge_png(30000, 30000), "very huge": huge_png(2**31 - 1, 2**31 - 1)}[kind])  # fmt: skip
    started = time.monotonic()
    for ask in (
        lambda: engine.measure(path, {}),
        lambda: engine.preview(path, {}, 800, "jpg"),
        lambda: engine.export(job(tmp_path), path, {}, "jpg", False),
    ):
        with pytest.raises(Problem) as problem:
            ask()
        assert "photo.png" not in str(problem.value) and str(tmp_path) not in str(problem.value)
    assert time.monotonic() - started < 10
    good = save(corners(), tmp_path / "good.png")
    assert engine.measure(good, {}) == (400, 200)  # Everything still works.


@pytest.mark.parametrize(
    "ref", ["shelf:missing", "shelf:../good", "../../etc/passwd", "/etc/passwd", "upload:../../x", "C:\\Windows\\win.ini",
            "\\\\server\\share", "file:///etc/passwd", "gallery:1", ":", "shelf:"],
)  # fmt: skip
def test_a_watermark_cannot_name_a_path(ref: str, engine: Engine, tmp_path: Path) -> None:
    path = save(corners(), tmp_path / "good.png")
    recipe = clean(
        {
            "mark": {
                "kind": "picture",
                "ref": ref,
                "name": "x",
                "place": "top-left",
                "size": 30,
                "opacity": 100,
            }
        }
    )
    for ask in (lambda: engine.preview(path, recipe, 240, "png"), lambda: engine.export(job(tmp_path), path, recipe, "png", False)):  # fmt: skip
        with pytest.raises(Problem, match="no longer available"):
            ask()


def test_a_picture_watermark_is_checked_like_every_picture(engine: Engine, tmp_path: Path) -> None:
    path = save(corners(), tmp_path / "good.png")
    mark = {"kind": "picture", "name": "x", "place": "middle-centre", "size": 50, "opacity": 100}
    shelf = tmp_path / "shelf"
    save(Image.new("RGB", (50, 50), "white"), shelf / "logo.png")
    (shelf / "broken.png").write_bytes(b"nothing")
    (shelf / "huge.png").write_bytes(huge_png(30000, 30000))
    made = engine.export(job(tmp_path), path, clean({"mark": {**mark, "ref": "shelf:logo"}}), "png", False)
    assert pixel(Image.open(io.BytesIO(made)), 0.5, 0.5) == (255, 255, 255)
    for name in ("broken", "huge"):
        with pytest.raises(Problem):
            engine.preview(path, clean({"mark": {**mark, "ref": f"shelf:{name}"}}), 240, "png")


def test_letters_without_a_font_are_explained(engine: Engine, tmp_path: Path) -> None:
    path = save(corners(), tmp_path / "good.png")
    with pytest.raises(Problem, match="no font"):
        engine.preview(path, clean({"mark": {**TEXT, "text": "\U00013000"}}), 240, "png")


def test_stopping_a_job_stops_the_drawing(engine: Engine, tmp_path: Path) -> None:
    """Not after the picture, but in the middle of it."""
    path = save(scene((9000, 9000)), tmp_path / "large.jpg")
    work = job(tmp_path)
    timer = threading.Timer(0.8, lambda: work.stop("cancelled"))
    timer.start()
    started = time.monotonic()
    with pytest.raises(Stopped):
        engine.export(work, path, clean({"angle": 20, "exposure": 10, "sharpen": 100}), "avif", False)
    assert time.monotonic() - started < 4
