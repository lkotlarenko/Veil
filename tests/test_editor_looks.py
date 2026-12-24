# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tools for light, colours and hidden places, and that old edits still look the same."""

from __future__ import annotations

import io
import os
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageStat

from tests.test_editor_engine import (  # noqa: F401 - a fixture
    RECIPES,
    brightness,
    engine,
    job,
    pixel,
    render,
    save,
    scene,
    strength,
    with_details,
)
from veil.addons.editor import effects, hiding, hues
from veil.addons.editor.engine import Engine
from veil.addons.editor.fonts import font_for
from veil.addons.editor.recipe import HIDES, HUES, MAX_HIDDEN, PLAIN, clean, look_of

# What Veil 1.3.0 made of ``scene((300, 200))``: the size, and the colours of 15 places. Without watermarks.
BEFORE: dict[str, tuple[tuple[int, int], str]] = {
    "plain": ((300, 200), "3d68d13d68d13d68d13d68d13d68d16884a66884a63e467812ca786884a692a17c92a17c92a17c92a17c92a17c"),
    "colours": ((300, 200), "417eec417eec417eec417eec417eec7396b87396b8515cb009d07d7396b8a4b07ba4b07ba4b07ba4b07ba4b07b"),
    "grey": ((300, 200), "5f5f5f5f5f5f5f5f5f5f5f5f5f5f5f8181818181813a3a3aa6a6a6818181a4a4a4a4a4a4a4a4a4a4a4a4a4a4a4"),
    "crop": ((156, 122), "456dc9456dc9456dc9456dc9456dc9607faed48478607fae607fae607fae9f23787990953e4678799095dd6978"),
    "small crop": ((36, 20), "09e57809e57809e5785d7db15d7db109e57809e57809e5783e46786180ad09e57809e5783e46783e46783e4678"),
    "straight": ((254, 169), "4b72c2486ec5436bca3f6ace3c66d1708a9dd484783e46786381aa472b786ac2788f9e7e73a778dd697883968a"),
    "turned": ((181, 226), "91a07cf1f2ee12ca784d72c03663d795a37875a27d3e46785075bd3965d498a4759e23786b87a25477b93d68d0"),
    "sharp": ((300, 200), "3d68d13d68d13d68d13d68d13d68d16c8aa96884a63e46780fcd756884a692a17c92a17c92a17c92a17c92a17c"),
    "everything": ((130, 223), "2556ce355fb700b55700b557647c732857ca3760b42f3670303973528e58295ac73a62b04a6b99a112743cad50"),
}  # fmt: skip


@pytest.mark.parametrize("name", BEFORE)
def test_old_edits_look_exactly_as_before(name: str) -> None:
    size, colours = BEFORE[name]
    recipe = {key: value for key, value in RECIPES[name].items() if key != "mark"}
    result = render(scene((300, 200)), **recipe)
    assert result.size == size
    places = [(across / 5, down / 3) for down in (0.5, 1.5, 2.5) for across in (0.5, 1.5, 2.5, 3.5, 4.5)]
    old = [tuple(bytes.fromhex(colours[at : at + 6])) for at in range(0, len(colours), 6)]
    for place, was in zip(places, old, strict=True):
        assert all(abs(a - b) <= 2 for a, b in zip(pixel(result, *place), was, strict=True)), place


# --- Light and colours ---


def test_the_tint_goes_from_green_to_magenta() -> None:
    grey = Image.new("RGB", (60, 40), (128, 128, 128))
    red, green, blue = pixel(render(grey, tint=80), 0.5, 0.5)
    assert min(red, blue) > green + 15
    red, green, blue = pixel(render(grey, tint=-80), 0.5, 0.5)
    assert green > max(red, blue) + 15


def test_every_hue_belongs_to_its_ranges() -> None:
    for name, middle in HUES.items():
        assert hues.share(middle) == {name: 1.0} or hues.share(middle)[name] == 1
    for hue in range(360):
        parts = hues.share(hue)
        assert sum(parts.values()) == pytest.approx(1) and min(parts.values()) >= 0


def test_one_range_of_colours_changes_alone() -> None:
    """The ranges next to it change a little, and all others stay as they are."""
    names = list(HUES)
    picture = Image.new("RGB", (800, 60))
    for number, middle in enumerate(HUES.values()):
        picture.paste(
            ImageColor.getrgb(f"hsl({middle}, 60%, 45%)"), (number * 100, 0, number * 100 + 100, 60)
        )

    def colours(result: Image.Image) -> list[Any]:
        return [result.getpixel((number * 100 + 50, 30)) for number in range(8)]

    before = colours(picture)
    for number, name in enumerate(names):
        for other, (old, new) in enumerate(zip(before, colours(render(picture, hues={name: [0, -100, 0]})), strict=True)):  # fmt: skip
            if other == number:
                assert max(new) - min(new) < 14, name
            elif abs(other - number) not in (1, 7):
                assert all(abs(a - b) < 5 for a, b in zip(old, new, strict=True)), (name, names[other])
        assert brightness(render(picture, hues={name: [0, 0, 80]})) > brightness(picture) + 1
        assert brightness(render(picture, hues={name: [0, 0, -80]})) < brightness(picture) - 1
        assert strength(render(picture, hues={name: [0, 60, 0]})) > strength(picture) + 1
    blue = names.index("blue")
    assert (
        colours(render(picture, hues={"blue": [100, 0, 0]}))[blue][0] > before[blue][0] + 15
    )  # Towards purple.
    assert (
        colours(render(picture, hues={"blue": [-100, 0, 0]}))[blue][1] > before[blue][1] + 15
    )  # Towards aqua.


def test_grey_has_no_range_of_colours() -> None:
    grey = Image.linear_gradient("L").convert("RGB")
    result = render(grey, hues={name: [100, 100, 100] for name in HUES})
    assert max(high for _low, high in ImageChops.difference(result, grey).getextrema()) <= 4  # type: ignore[misc]


@pytest.mark.parametrize("by", [-100, 100])
def test_strong_changes_of_ranges_work_with_every_other_slider(by: int) -> None:
    """Colours that leave the range from 0 to 1 must not reach the powers of the other sliders."""
    ranges = {name: [by, 100, by] for name in HUES}
    for other in (
        {"exposure": 40},
        {"warmth": -60},
        {"shadows": 50, "highlights": -50},
        {"tint": 40, "contrast": 30},
    ):
        assert render(scene((60, 40)), hues=ranges, **other).size == (60, 40)


def spread(picture: Image.Image, box: tuple[int, int, int, int]) -> float:
    return ImageStat.Stat(picture.convert("L").crop(box)).stddev[0]


@pytest.mark.parametrize("name", ["clarity", "structure"])
def test_clarity_changes_the_contrast_between_neighbours(name: str) -> None:
    soft = Image.new("L", (900, 600), 110)
    pen = ImageDraw.Draw(soft)
    width = 24 if name == "clarity" else 4
    for left in range(0, 900, width * 2):
        pen.rectangle((left, 0, left + width - 1, 600), 140)
    picture = soft.convert("RGB")
    middle = (300, 200, 600, 400)
    more, less = render(picture, **{name: 80}), render(picture, **{name: -80})
    assert spread(more, middle) > spread(picture, middle) * 1.15 > spread(picture, middle) > spread(less, middle) * 1.15  # fmt: skip
    assert abs(brightness(more) - brightness(picture)) < 3
    flat = Image.new("RGB", (900, 600), (90, 120, 150))
    assert ImageChops.difference(render(flat, **{name: 100}), flat).getbbox() is None


def test_a_vignette_is_about_the_corners() -> None:
    flat = Image.new("RGB", (900, 600), (120, 120, 120))
    dark, bright = render(flat, vignette=80), render(flat, vignette=-80)
    assert pixel(dark, 0.5, 0.5) == pixel(bright, 0.5, 0.5) == (120, 120, 120)
    assert pixel(dark, 0.01, 0.01)[0] < 50 and pixel(bright, 0.99, 0.99)[0] > 200
    assert abs(pixel(dark, 0.01, 0.01)[0] - pixel(dark, 0.99, 0.99)[0]) <= 2


def test_grain_is_the_same_every_time_and_has_no_colour() -> None:
    flat = Image.new("RGB", (900, 600), (120, 120, 120))
    result = render(flat, grain=60)
    assert result.tobytes() == render(flat, grain=60).tobytes()
    assert 2 < spread(result, (0, 0, 900, 600)) < 20 and abs(brightness(result) - 120) < 1.5
    red, green, blue = result.split()
    assert red.tobytes() == green.tobytes() == blue.tobytes()
    program = (
        "from PIL import Image; import hashlib; from veil.addons.editor.effects import _grains;"
        "print(hashlib.sha256(_grains().tobytes()).hexdigest())"
    )
    source = str(Path(effects.__file__).parents[3])
    seen = {subprocess.run([sys.executable, "-c", program], capture_output=True, check=True, timeout=60, env={**os.environ, "PYTHONPATH": source}).stdout for _ in range(2)}  # fmt: skip
    assert len(seen) == 1


def test_strips_have_no_seams(monkeypatch: pytest.MonkeyPatch) -> None:
    picture = scene((900, 600))
    recipe = {"clarity": 60, "structure": 50, "vignette": 60, "grain": 40}
    whole = render(picture, **recipe)
    monkeypatch.setattr(effects, "STRIP", 900 * 37)
    difference = ImageChops.difference(render(picture, **recipe), whole)
    assert max(high for _low, high in difference.getextrema()) <= 2  # type: ignore[misc]


@pytest.mark.parametrize("size", [(1, 1), (1, 700), (700, 1), (3, 5)])
def test_every_tool_works_on_tiny_pictures(size: tuple[int, int]) -> None:
    everything = {
        "tint": 50, "hues": {"red": [50, 50, 50]}, "clarity": 100, "structure": -100, "vignette": 100, "grain": 100, "sharpen": 100,
        "hide": [{"kind": kind, "box": [0.5, 0.5, 0.004, 0.004]} for kind in HIDES],
    }  # fmt: skip
    for mode in ("RGB", "RGBA"):
        assert render(Image.new(mode, size), **everything).size == size


def test_see_through_places_stay_see_through() -> None:
    picture = Image.new("RGBA", (300, 200))
    ImageDraw.Draw(picture).rectangle((100, 50, 200, 150), (200, 30, 30, 255))
    recipe = {"clarity": 50, "vignette": 50, "grain": 50, "hues": {"red": [20, 0, 0]}}
    result = render(picture, **recipe)
    assert result.getchannel("A").tobytes() == picture.getchannel("A").tobytes()


# --- Hidden places ---


def written(text: str, size: tuple[int, int], height: int) -> Image.Image:
    picture = Image.new("RGB", size, "white")
    ImageDraw.Draw(picture).text((8, 0), text, "black", font_for(text, height))
    return picture


@pytest.mark.parametrize("kind", HIDES)
def test_nobody_can_work_out_a_hidden_text(kind: str) -> None:
    """Somebody who knows the font, the size and the place tries all texts and compares the pictures."""
    chance = random.Random(5)  # noqa: S311
    numbers = [f"{chance.randrange(10**6):06}" for _ in range(300)]
    place = {"kind": kind, "box": [0, 0, 1, 1]}

    def seen(text: str) -> bytes:
        return hiding.hide(written(text, (160, 46), 36), [place]).tobytes()

    found = Counter(seen(number) for number in numbers)
    assert len(found) <= 5 and found.most_common(1)[0][1] > 150
    # A usual mosaic would tell all of them apart.
    usual = {written(number, (160, 46), 36).resize((16, 5), Image.Resampling.BOX).tobytes() for number in numbers}  # fmt: skip
    assert len(usual) > 290


def test_a_cover_has_nothing_of_the_picture() -> None:
    result = render(scene((300, 200)), hide=[{"kind": "cover", "box": [0.2, 0.2, 0.5, 0.5]}])
    assert result.crop((60, 40, 210, 140)).getcolors() == [(150 * 100, (0, 0, 0))]
    glass = Image.new("RGBA", (300, 200), (250, 10, 10, 0))  # Nothing is seen, but the colours are there.
    for kind in HIDES:
        hidden = hiding.hide(glass, [{"kind": kind, "box": [0, 0, 1, 1]}])
        assert (250, 10, 10) not in {colour[:3] for _n, colour in hidden.getcolors(100_000) or []}  # type: ignore[index]


@pytest.mark.parametrize("kind", HIDES)
@pytest.mark.parametrize(
    "shape",
    [{}, {"turn": 90}, {"turn": 180, "mirror": True}, {"turn": 270}, {"mirror": True}, {"angle": 9}, {"crop": [0.3, 0.2, 0.6, 0.7]}],
)  # fmt: skip
def test_a_hidden_place_stays_hidden_however_the_picture_is_turned(kind: str, shape: dict[str, Any]) -> None:
    """The place belongs to what is in the picture and not to the page."""
    picture = Image.new("RGB", (400, 300), (30, 90, 40))
    ImageDraw.Draw(picture).rectangle((160, 120, 199, 149), (255, 0, 255))
    assert any(red > 200 for red, _g, _b in colours_of(render(picture, **shape)))
    hidden = render(picture, hide=[{"kind": kind, "box": [0.35, 0.35, 0.2, 0.2]}], **shape)
    assert not any(red > 200 and blue > 200 for red, _green, blue in colours_of(hidden))


def colours_of(picture: Image.Image) -> list[tuple[int, int, int]]:
    return [colour for _count, colour in picture.convert("RGB").getcolors(1_000_000) or []]  # type: ignore[misc]


@pytest.mark.parametrize("ending", ["jpg", "png", "webp"])
@pytest.mark.parametrize("form", ["jpg", "png", "webp", "avif"])
def test_an_export_never_contains_what_was_hidden(
    ending: str, form: str, engine: Engine, tmp_path: Path  # noqa: F811
) -> None:  # fmt: skip
    """Not in the picture, and not in the small copies and notes that cameras and programs put into a file."""
    exif = with_details()
    exif.get_ifd(0x8769)[0x9286] = b"UNICODE\0Secret comment"
    exif[0x014A] = 7  # Points to more pictures in the file.
    options: dict[str, Any] = {"exif": exif.tobytes()}
    if ending != "webp":
        options["xmp"] = (
            b"<x:xmpmeta xmlns:x='adobe:ns:meta/'><Thumbnail>SecretPreview</Thumbnail></x:xmpmeta>"
        )
    picture = Image.new("RGB", (400, 300), (30, 90, 40))
    ImageDraw.Draw(picture).rectangle((160, 120, 199, 149), (255, 0, 255))
    path = save(picture, tmp_path / f"photo.{ending}", **options)
    recipe = clean({"hide": [{"kind": "cover", "box": [0.38, 0.38, 0.14, 0.14]}]})
    for details in (False, True):
        data = engine.export(job(tmp_path), path, recipe, form, details)
        assert b"SecretPreview" not in data and b"SecretMakerNote" not in data
        made = Image.open(io.BytesIO(data))
        assert made.size == (400, 300) and getattr(made, "n_frames", 1) == 1
        assert not any(red > 150 and blue > 150 for red, _green, blue in colours_of(made))


def test_hidden_places_belong_to_one_picture() -> None:
    recipe = clean(
        {"exposure": 10, "hide": [{"kind": "blur", "box": [0, 0, 0.5, 0.5]}], "hues": {"red": [1, 0, 0]}}
    )
    assert look_of(recipe) == {"exposure": 10, "hues": {"red": [1, 0, 0]}}
    assert look_of({**PLAIN}) == {} and clean({"hues": {"red": [0, 0, 0]}}) == {"hues": None}
    many = clean({"hide": [{"kind": "blur", "box": [5, -5, 0, 9]}] * MAX_HIDDEN})["hide"]
    assert many[0]["box"] == [0.996, 0, 0.004, 1]


# --- Very large pictures ---


def test_every_tool_at_once_fits_into_the_memory_of_the_helper(
    engine: Engine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """100 megapixels, exported and shown. The helper is stopped if it wants more than its limit."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", None)  # Only for looking at the result here.
    path = tmp_path / "large.jpg"
    Image.radial_gradient("L").resize((12_500, 8_000)).convert("RGB").save(path, quality=80)
    recipe = {
        **clean({}), "clarity": 60, "structure": -40, "vignette": 50, "grain": 40, "sharpen": 50, "exposure": 10,
        "tint": 20, "angle": 1, "hues": {"blue": [20, 10, 0]},
        "hide": [{"kind": kind, "box": [0.1 + 0.2 * at, 0.4, 0.1, 0.1]} for at, kind in enumerate(HIDES)],
    }  # fmt: skip
    result = Image.open(io.BytesIO(engine.export(job(tmp_path), path, recipe, "jpg", False)))
    assert result.size == engine.measure(path, recipe) and result.size[0] > 11_000
    assert max(Image.open(io.BytesIO(engine.preview(path, recipe, 1600, "jpg")[0])).size) == 1600
