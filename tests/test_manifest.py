# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The description that every addon brings: what is allowed in it, and what people read about it."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.community import manifest
from veil.app import ADDONS
from veil.core.capabilities import Capabilities
from veil.core.manifest import MAX_MANIFEST, ManifestError, check_manifest, parse_manifest, version_number
from veil.core.permissions import describe


def test_a_short_description_is_enough() -> None:
    found = check_manifest(manifest())
    assert (found.id, found.entry_frontend, found.entry_backend) == ("hello", "ui/index.js", "")
    assert found.capabilities == Capabilities() and found.accepts is None and found.settings == ()


@pytest.mark.parametrize("addon", ADDONS, ids=lambda addon: addon.id)
def test_the_addons_of_veil_use_the_same_description(addon: Any) -> None:
    found = parse_manifest((addon.ui().parent / "veil-addon.json").read_bytes(), own=True)
    assert (addon.id, addon.name, addon.capabilities) == (found.id, found.name, found.capabilities)
    assert found.version == "1.0.0" and found.license == "AGPL-3.0-or-later"
    addon.check()


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"id": "Hello"}, "small letters"), ({"id": "../hello"}, "small letters"), ({"id": "a"}, "small letters"),
        ({"id": 5}, "small letters"), ({"version": "1.0"}, "three numbers"), ({"version": "1.0.0-beta"}, "three numbers"),
        ({"name": ""}, "missing"), ({"name": "x" * 41}, "up to 40"), ({"name": "Hel\u202elo"}, "plain text"),
        ({"author": "a\nb"}, "plain text"), ({"author": None}, "plain text"), ({"icon": "<svg>"}, "name of an icon"),
        ({"category": "veil"}, "use one of"), ({"homepage": "javascript:alert(1)"}, "https://"),
        ({"homepage": "http://example.org"}, "https://"), ({"sdk_version": 3}, "newer version of Veil"),
        ({"sdk_version": "1"}, "use the number"), ({"sdk_version": True}, "use the number"), ({"surprise": 1}, "does not exist"),
        ({"permissions": {"folders": ["folders"]}}, "does not exist"), ({"permissions": {"programs": ["ffmpeg"]}}, "entry_backend"),
        ({"permissions": {"shared_folders": True}}, "does not exist"), ({"provides": {"files": ["image"]}}, "does not exist"),
        ({"permissions": []}, "object"), ({"permissions": {"storage": "yes"}}, "true or false"),
        ({"permissions": {"network": "*"}}, "list"), ({"permissions": {"network": ["https://example.org"]}}, "names such as"),
        ({"permissions": {"network": ["*.*"]}}, "names such as"), ({"permissions": {"network": ["localhost"]}}, "names such as"),
        ({"permissions": {"network": ["127.0.0.1"]}}, "names such as"), ({"permissions": {"network": ["*.org"]}}, "names such as"),
        ({"permissions": {"network": ["a.example"] * 21}}, "up to"), ({"accepts": {"action": "Open", "kinds": ["image"]}}, "input_files"),
        ({"accepts": {"action": "Open", "kinds": ["program"]}, "permissions": {"input_files": True}}, "some of"),
        ({"accepts": {"action": "Open", "actions": {"video": "Look"}, "kinds": ["image"]}, "permissions": {"input_files": True}}, "does not exist"),
        ({"accepts": {"action": "Open", "actions": {"image": ""}, "kinds": ["image"]}, "permissions": {"input_files": True}}, "missing"),
        ({"accepts": {"action": "Open", "actions": {"image": "x" * 31}, "kinds": ["image"]}, "permissions": {"input_files": True}}, "up to 30"),
        ({"accepts": {"action": "Open", "actions": ["image"], "kinds": ["image"]}, "permissions": {"input_files": True}}, "object"),
        ({"entry_frontend": "index.js"}, "folder of its own"), ({"entry_frontend": "../ui/index.js"}, "path of a file"),
        ({"entry_frontend": "/ui/index.js"}, "path of a file"), ({"entry_frontend": "ui\\index.js"}, "path of a file"),
        ({"entry_frontend": "ui/index.html"}, "path of a file"), ({"entry_backend": "ui/backend.js"}, "without the backend"),
        ({"entry_backend": "C:/backend.js"}, "path of a file"), ({"settings_schema": {}}, "list"),
        ({"settings_schema": [{"name": "f", "kind": "folders", "label": "F"}]}, "one of these kinds"),
        ({"settings_schema": [{"name": "f", "kind": "switch", "label": "F", "shared": True}]}, "does not exist"),
        ({"settings_schema": [{"name": "n", "kind": "number", "label": "N", "minimum": 1, "maximum": 3, "default": 9}]}, "does not fit"),
        ({"settings_schema": [{"name": "c", "kind": "choice", "label": "C"}]}, "choices"),
        ({"settings_schema": [{"name": "k", "kind": "secret", "label": "K", "default": "x"}]}, "secret"),
        ({"settings_schema": [{"name": "t", "kind": "text", "label": "T"}] * 2}, "same name"),
        ({"shortcuts": {}}, "list with up to"), ({"shortcuts": [{"title": "A", "path": f"a{n}"} for n in range(41)]}, "up to 40"),
        ({"shortcuts": [{"title": "A", "path": "a"}] * 2}, "same place"), ({"shortcuts": [{"title": "A", "path": "a", "href": "b"}]}, "does not exist"),
        ({"shortcuts": [{"title": "A", "path": "../notes"}]}, "a path consists"), ({"shortcuts": [{"title": "A", "path": "/settings"}]}, "a path consists"),
        ({"shortcuts": [{"title": "A", "path": "a?b"}]}, "a path consists"), ({"shortcuts": [{"title": "A", "path": "javascript:alert(1)"}]}, "a path consists"),
        ({"shortcuts": [{"title": "A", "path": "a", "icon": "<svg>"}]}, "name of an icon"), ({"shortcuts": [{"title": "x" * 41, "path": "a"}]}, "up to 40"),
        ({"tips": "One"}, "list with up to"), ({"tips": ["A tip."] * 7}, "up to 6"), ({"tips": ["x" * 201]}, "up to 200"), ({"tips": [""]}, "missing"), ({"tips": [{"text": "A"}]}, "plain text"), ({"tips": ["a\nb"]}, "plain text"),
        ({"short_name": "x" * 15}, "up to 14"), ({"words": "x" * 201}, "up to 200"), ({"words": ["a"]}, "plain text"),
    ],
)  # fmt: skip
def test_mistakes_are_explained(changes: dict[str, Any], words: str) -> None:
    with pytest.raises(ManifestError, match=words.replace("*", r"\*")):
        check_manifest(manifest(**changes))


@pytest.mark.parametrize("data", [b"", b"[]", b"{", b"\xff\xfe", b"[" * 50_000, b" " * (MAX_MANIFEST + 1)])
def test_nonsense_is_no_description(data: bytes) -> None:
    with pytest.raises(ManifestError):
        parse_manifest(data)


@pytest.mark.parametrize(
    ("hosts", "host", "allowed"),
    [
        (("api.example.org",), "api.example.org", True), (("api.example.org",), "API.example.org.", True),
        (("api.example.org",), "example.org", False), (("api.example.org",), "api.example.org.evil.example", False),
        (("*.example.org",), "a.b.example.org", True), (("*.example.org",), "example.org", False),
        (("*.example.org",), "evilexample.org", False), (("*",), "anything.example", True), ((), "example.org", False),
    ],
)  # fmt: skip
def test_only_named_servers_are_reached(hosts: tuple[str, ...], host: str, allowed: bool) -> None:
    assert Capabilities(network=hosts).reaches(host) is allowed


def test_people_read_what_an_addon_wants() -> None:
    small = check_manifest(manifest(permissions={"network": ["api.example.org"], "storage": True}))
    large = check_manifest(
        manifest(permissions={"network": ["*"], "storage": True, "input_files": True, "study_cards": True})
    )
    assert describe(check_manifest(manifest())) == []
    assert describe(small)[0]["text"].startswith("It can talk with api.example.org, ")
    assert not describe(small)[0]["strong"]
    assert describe(large)[0]["strong"] and len(describe(large)) == 4
    assert [want["new"] for want in describe(large, small.capabilities)] == [True, True, True, False]
    # A smaller wish is nothing new, and without an old version nothing is marked.
    assert not any(want["new"] for want in [*describe(small, large.capabilities), *describe(large)])


def test_versions_are_numbers() -> None:
    assert version_number("1.10.0") > version_number("1.9.9")


def test_the_file_itself_is_kept_word_for_word() -> None:
    about = manifest(homepage="https://example.org/a")
    assert json.loads(json.dumps(check_manifest(about).data)) == about


def test_taking_links_is_only_for_addons_of_veil_and_can_depend_on_a_switch() -> None:
    switch = {"name": "on", "kind": "switch", "label": "On"}
    number = {"name": "many", "kind": "number", "label": "Many"}
    links = {"action": "Look for a video", "needs": "on"}
    description = {**manifest(), "accepts_links": links, "settings_schema": [switch, number]}
    found = check_manifest(description, own=True).accepts_links
    assert found is not None and (found.action, found.needs) == ("Look for a video", "on")
    with pytest.raises(ManifestError):
        check_manifest(description)
    for wrong in (
        {**links, "needs": "off"},
        {**links, "needs": "many"},
        {"needs": "on"},
        {**links, "x": 1},
        "x",
    ):
        with pytest.raises(ManifestError):
            check_manifest({**description, "accepts_links": wrong}, own=True)
