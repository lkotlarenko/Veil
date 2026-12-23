# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What authors of addons rely on: the script that packs addons, and the examples in the guide."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import addon as author
import pytest

from veil.core.community.packages import open_package
from veil.core.community.sources import read_index
from veil.core.manifest import CATEGORIES, FILE, SETTING_KINDS, check_manifest
from veil.core.media_types import FILE_KINDS

ROOT = Path(__file__).parents[1]
GUIDE = (ROOT / "docs" / "ADDON_SDK.md").read_text(encoding="utf-8")
EXAMPLE = ROOT / "docs" / "example-addon"
STATIC = ROOT / "src" / "veil" / "web" / "static"


def test_from_nothing_to_a_repository(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "my-addon"
    assert author.main(["new", str(folder), "My addon", "--author", "Somebody"]) == 0
    assert author.main(["check", str(folder)]) == 0
    assert author.main(["pack", str(folder)]) == 0
    assert "My addon is fine." in capsys.readouterr().out
    package = folder / "my-addon-0.1.0.veiladdon"
    first = package.read_bytes()
    (offer,) = read_index((folder / "addons.json").read_bytes(), "https://a.example/b/addons.json", []).offers
    assert offer.package == "https://a.example/b/my-addon-0.1.0.veiladdon" and offer.size == len(first)
    # Packing again changes nothing, and neither the old package nor hidden files get in.
    (folder / ".tests").mkdir()
    (folder / ".tests" / "secret.txt").write_text("x")
    assert author.main(["pack", str(folder)]) == 0
    assert package.read_bytes() == first
    assert set(open_package(package, tmp_path / "open").files) == {FILE, "ui/index.js"}


@pytest.mark.parametrize(
    ("folder", "name", "words"),
    [("My Addon", "My addon", "small letters"), ("gallery", "My addon", "Gallery"), ("mine", "Veil", "Veil")],
)
def test_mistakes_of_authors_are_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], folder: str, name: str, words: str
) -> None:
    assert author.main(["new", str(tmp_path / folder), name, "--author", "Somebody"]) == 1
    assert words.lower() in capsys.readouterr().err.lower()


def test_an_existing_folder_stays_as_it_is(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "mine").mkdir()
    assert author.main(["new", str(tmp_path / "mine"), "Mine", "--author", "Somebody"]) == 1
    assert author.main(["pack", str(tmp_path / "mine")]) == 1
    assert list((tmp_path / "mine").iterdir()) == []


def test_the_example_can_be_packed(tmp_path: Path) -> None:
    folder = tmp_path / "word-count"
    shutil.copytree(EXAMPLE, folder)
    assert author.main(["pack", str(folder)]) == 0
    assert not (EXAMPLE / "addons.json").exists()


def _examples(language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", GUIDE, re.DOTALL)


def test_the_descriptions_in_the_guide_are_right() -> None:
    manifest, index = map(json.loads, _examples("json"))
    assert check_manifest(manifest).entry_backend == "backend.js"
    found = read_index(json.dumps(index).encode(), "https://a.example/addons.json", [])
    assert len(found.offers) == 1 and found.problems == []


def test_the_guide_names_every_choice() -> None:
    for name in (*CATEGORIES, *SETTING_KINDS, *FILE_KINDS):
        assert f"`{name}`" in GUIDE, name


def test_the_tokens_in_the_guide_exist() -> None:
    tokens = set(re.findall(r"(--[a-z0-9-]+):", (STATIC / "tokens.css").read_text(encoding="utf-8")))
    used = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*[a-z0-9])", "".join(re.findall(r"`[^`\n]*`|```css.*?```", GUIDE, re.DOTALL))))  # fmt: skip
    assert len(used) > 25 and used - tokens == set()
    styles = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("base.css", "kit/controls.css"))
    paragraph = GUIDE[GUIDE.index("Useful classes are") :].split("\n\n")[0]
    for name in re.findall(r"`([a-z]+)`", paragraph):
        assert f".{name}" in styles, name
