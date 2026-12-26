# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files of strangers in which one value is something else. Each reader makes the best of it, or says calmly that it cannot."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests import catalogs, community, extensions
from tests.odd import odd_ones
from veil.addons.folio import opds, packages, repositories
from veil.addons.tunes import rss
from veil.core import themes
from veil.core.community import sources
from veil.core.errors import Problem
from veil.core.manifest import parse_manifest

SITE = "https://a.example/list.json"
ADDON = community.manifest(
    sdk_version=2,
    settings_schema=[{"name": "size", "kind": "number", "label": "Size", "minimum": 1, "maximum": 9, "presets": [2], "default": 3},
                     {"name": "look", "kind": "choice", "label": "Look", "choices": ["a", "b"], "default": "a"}],
    permissions={"storage": True, "network": ["api.example.org"]}, tips=["Try it."],
)  # fmt: skip
THEME = {"format": themes.FORMAT, "version": themes.VERSION, "theme": {
    "name": "Sea", "accent": "#0088aa", "surface": "#ffffff", "raised": "#eeeeee", "text": "#111111", "roundness": 100,
    "density": "comfortable", "contrast": "normal"}}  # fmt: skip
REPOSITORY = {"name": "R", "sources": [{"id": "en.a", "name": "A", "version": 1, "downloadURL": "a.aix", "iconURL": "i.png",
              "contentRating": 1, "languages": ["en"], "altNames": ["x"], "minAppVersion": "0.8"}]}  # fmt: skip
CHAPTERS = {"version": "1.2.0", "chapters": [{"startTime": 0, "title": "A"}, {"startTime": 9.5, "title": "B", "toc": False}]}  # fmt: skip
READERS: dict[str, tuple[Any, Callable[[bytes], Any]]] = {
    "addon": (ADDON, parse_manifest),
    "addons": ({"veil_addons": 1, "name": "L", "addons": [community.entry(ADDON, b"x")]}, lambda data: sources.read_index(data, SITE, ["gallery"])),
    "repository": (REPOSITORY, lambda data: repositories.read_index(data, SITE)),
    "catalog": (catalogs.json_feed(), lambda data: opds.read_feed(data, SITE)),
    "pages": (json.loads(catalogs.manifest()), lambda data: opds.read_manifest(data, SITE)),
    "theme": (THEME, lambda data: themes.read_file(json.loads(data))),
    "chapters": (CHAPTERS, rss.read_chapters),
}  # fmt: skip


@pytest.mark.parametrize("name", READERS)
def test_one_odd_value_never_breaks_a_reader(name: str) -> None:
    right, read = READERS[name]
    read(json.dumps(right).encode())
    for odd in odd_ones(right):
        try:
            read(json.dumps(odd).encode())
        except (Problem, opds.BadFeed):
            pass
        except Exception as exc:
            raise AssertionError(f"{type(exc).__name__}: {str(odd)[:900]}") from exc


@pytest.mark.parametrize("part", ["source", "filters", "settings"])
def test_one_odd_value_never_breaks_an_extension(tmp_path: Path, part: str) -> None:
    right = {"source": extensions.source(), "filters": extensions.FILTERS, "settings": extensions.SETTINGS}
    with zipfile.ZipFile(io.BytesIO(extensions.package())) as archive:
        packages.read_package(_written(tmp_path, extensions.package()), tmp_path / "out")
        folder = tmp_path / "out" / "Payload"
        assert archive.namelist()
    shutil.rmtree(tmp_path / "out")
    for odd in odd_ones(right[part]):
        data = extensions.package(
            more={f"Payload/{part}.json": json.dumps(odd).encode(), "Payload/icon.png": b""}
        )
        try:
            packages.read_package(_written(tmp_path, data), tmp_path / "out")
        except Problem:
            assert not folder.exists()
        except Exception as exc:
            raise AssertionError(f"{type(exc).__name__}: {str(odd)[:900]}") from exc
        shutil.rmtree(tmp_path / "out", ignore_errors=True)


def _written(tmp_path: Path, data: bytes) -> Path:
    (tmp_path / "a.aix").write_bytes(data)
    return tmp_path / "a.aix"
