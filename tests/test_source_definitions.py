# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json
from typing import Any

import pytest

from tests.helpers import GALLERY_THUMB, KEYED_THUMB, SOURCES, definition
from veil.addons.booru.adapters import adapter_for
from veil.addons.booru.adapters.dapi import DapiAdapter
from veil.addons.booru.adapters.listing import ListingAdapter
from veil.addons.booru.addon import BooruAddon
from veil.addons.booru.definition import SourceDefinition, normalize_search_tags
from veil.core.errors import Problem


def test_only_enabled_sources_are_used(booru: BooruAddon) -> None:
    off = SourceDefinition.from_dict(
        "off",
        {"alias": "Off", "source_url": "https://off.example/index.php",
         "source_img_path": "https://off.example/images/", "enabled": False},
    )  # fmt: skip
    booru.sources.add([off])
    assert set(booru.sources.clients) == {"gallery", "openapi", "keyed"}


def test_a_name_or_host_belongs_to_one_source_only(booru: BooruAddon) -> None:
    copy = SourceDefinition.from_dict("copy", {**SOURCES["gallery"], "alias": "Other name"})
    with pytest.raises(Problem, match=r"gallery\.example"):
        booru.sources.add([copy])
    assert "copy" not in booru.sources.clients


def test_a_key_is_stored_encrypted_and_deleted_with_its_source(booru: BooruAddon) -> None:
    client = booru.sources.client("keyed")
    assert client._api_credentials() == ("1234567", "test-key")
    public = {source["id"]: source for source in booru.sources.public()}
    assert public["keyed"]["has_key"] and not public["gallery"]["needs_key"]
    assert "test-key" not in str(public)
    for user_id, key in (("abc", "key"), ("1", ""), ("", "key"), ("1", "x" * 600)):
        with pytest.raises(Problem):
            booru.sources.set_credentials("keyed", user_id, key)
    booru.sources.remove("keyed")
    booru.sources.add([definition("keyed")])
    assert booru.sources.client("keyed")._api_credentials() is None


@pytest.mark.parametrize("name", ["keyed", "Keyed API", "KEYED.EXAMPLE"])
def test_source_is_found_by_id_alias_or_host(name: str) -> None:
    assert definition("keyed").matches_name(name)


def test_search_tags_are_normalised() -> None:
    assert normalize_search_tags("two words, feet; stockings") == ["two_words", "feet", "stockings"]
    assert normalize_search_tags("artist-name") == ["artist_name"]
    assert normalize_search_tags("<script>") == []


def test_media_candidates_come_from_the_thumbnail() -> None:
    urls = definition("gallery").media_urls_from_thumb(GALLERY_THUMB)
    assert urls[0] == "https://img.gallery.example/gallery//images/105/abc123.jpg"
    keyed = definition("keyed").media_urls_from_thumb(KEYED_THUMB)
    assert "https://cdn.keyed.example//images/1351/aaa111.png" in keyed


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://img.gallery.example/gallery//images/105/a.jpg", True),
        ("https://other.gallery.example/gallery/images/105/a.jpg", True),
        ("https://evil.example/gallery/images/105/a.jpg", False),
        ("https://notgallery.example/gallery/images/105/a.jpg", False),
        ("http://img.gallery.example/gallery/images/105/a.jpg", False),
        ("https://img.gallery.example/other/105/a.jpg", False),
        ("https://img.gallery.example/gallery/images/../a.jpg", False),
    ],
)
def test_media_allowlist(url: str, allowed: bool) -> None:
    assert definition("gallery").is_allowed_media(url) is allowed


def test_listing_url_replaces_only_the_query() -> None:
    adapter = adapter_for(definition("gallery"))
    assert adapter.address(["cats"], 20) == (
        "https://gallery.example/index.php?page=post&s=list&tags=cats&pid=20"
    )
    assert adapter.address([], 0) == "https://gallery.example/index.php?page=post&s=list&tags=all"


def test_api_urls() -> None:
    keyed = adapter_for(definition("keyed")).address(["all"], 0, ("42", "a&b"))
    assert keyed.startswith("https://api.keyed.example/index.php?")
    assert "json=1" in keyed and keyed.endswith("&user_id=42&api_key=a%26b")
    assert "tags=all" not in keyed
    open_url = adapter_for(definition("openapi")).address(["cats"], 40)
    assert open_url.startswith("https://open.example/index.php?")
    assert "json=1" not in open_url
    assert "pid=2" in open_url


def test_api_mode_is_chosen_by_configuration() -> None:
    assert isinstance(adapter_for(definition("gallery")), ListingAdapter)
    assert isinstance(adapter_for(definition("openapi")), DapiAdapter)
    assert isinstance(adapter_for(definition("keyed")), DapiAdapter), (
        "0.9.24 entries with credential fields must keep working"
    )


@pytest.mark.parametrize(
    "change", [{"api": "soap"}, {"api_host": "evil.example"}, {"source_url": "http://x.example/a"}]
)
def test_invalid_definitions_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        SourceDefinition.from_dict("keyed", {**SOURCES["keyed"], **change})


def test_credentials_are_not_public() -> None:
    public = json.dumps(definition("keyed").public_dict())
    assert "test-key" not in public
    assert "1234567" not in public
