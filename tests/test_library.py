# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saved posts, pinned searches and avoided tags of the Booru Explorer."""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers import GALLERY_THUMB, definition
from veil.addons.booru import library
from veil.addons.booru.addon import BooruAddon
from veil.core.errors import Problem

IMAGE = "https://img.gallery.example/gallery//images/105/"


def post(name: str, **extra: Any) -> dict[str, Any]:
    return {"id": name, "url": f"{IMAGE}{name}.jpg", "thumb_url": GALLERY_THUMB, "tags": ["cat"], **extra}


def test_posts_are_saved_once_and_newest_first(booru: BooruAddon) -> None:
    source = definition("gallery")
    assert booru.library.save(source, [post("1"), post("2")]) == 2
    assert booru.library.save(source, [post("2")]) == 0
    booru.library.save(source, [post("3")])
    assert [item["id"] for item in booru.library.saved("gallery")] == ["3", "1", "2"]
    assert booru.library.saved("openapi") == []
    booru.library.unsave("gallery", [f"{IMAGE}1.jpg", None])
    assert [item["id"] for item in booru.library.saved("gallery")] == ["3", "2"]


def test_only_safe_fields_are_kept(booru: BooruAddon) -> None:
    source = definition("gallery")
    booru.library.save(source, [post("1", thumb_url="https://evil.example/x.jpg", html="<script>", source="x",
                                     url_candidates=["https://evil.example/a.jpg", f"{IMAGE}1.png"])])  # fmt: skip
    (item,) = booru.library.saved("gallery")
    assert item == {
        "id": "1", "url": f"{IMAGE}1.jpg", "tags": ["cat"], "source": "gallery",
        "url_candidates": [f"{IMAGE}1.png"],
    }  # fmt: skip
    for bad in ({}, "x", {"url": "https://evil.example/a.jpg"}, {"url": 5}):
        with pytest.raises(Problem):
            booru.library.save(source, [bad])


def test_the_number_of_saved_posts_is_limited(booru: BooruAddon, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "MAX_SAVED", 2)
    source = definition("gallery")
    booru.library.save(source, [post("1"), post("2")])
    with pytest.raises(Problem, match="up to"):
        booru.library.save(source, [post("3")])
    assert len(booru.library.saved("gallery")) == 2


def test_searches_can_be_pinned_and_tags_avoided(booru: BooruAddon) -> None:
    booru.library.pin("gallery", "cat, two words")
    booru.library.pin("gallery", "dog")
    assert booru.library.pinned("gallery") == [["dog"], ["cat", "two_words"]]
    booru.library.unpin("gallery", "dog")
    assert len(booru.library.pinned("gallery")) == 1
    with pytest.raises(Problem):
        booru.library.pin("gallery", " ")
    booru.library.avoid("gallery", ["dog"])
    assert booru.library.avoided("gallery") == ["dog"]
    booru.library.avoid("gallery", [])
    assert booru.library.avoided("gallery") == []


def test_removing_a_source_forgets_everything_about_it(booru: BooruAddon) -> None:
    booru.library.save(definition("gallery"), [post("1")])
    booru.library.pin("gallery", "cat")
    booru.library.avoid("gallery", ["dog"])
    booru.library.forget("gallery")
    assert booru.library.everything("gallery") == {"saved": [], "pinned": [], "avoid": []}
