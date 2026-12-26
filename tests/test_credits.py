# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page about the people and libraries of Veil says the same as the notices, and leaves nothing out."""

from __future__ import annotations

import json
import re

import credit_list as credits
import pytest

from veil.web.pages import STATIC

PINNED = re.compile(r"(?m)^([A-Za-z0-9._-]+)==([^\s;\\]+)")


def _plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_the_list_on_the_page_is_the_one_of_the_notices() -> None:
    assert credits.TARGET.read_text(encoding="utf-8") == credits.written(), (
        "Run: python scripts/credit_list.py"
    )
    assert credits.main(["--test"]) == 0


def test_every_package_of_veil_is_in_the_notices_with_its_version() -> None:
    needed = {_plain(name): version for name, version in PINNED.findall((credits.ROOT / "requirements.txt").read_text("utf-8"))}  # fmt: skip
    found = credits.read(credits.NOTICES.read_text(encoding="utf-8"))
    known = dict(item["name"].rsplit(" ", 1) for item in found if item["group"] == "packages")
    assert {_plain(name): version for name, version in known.items()} == needed


def test_every_part_has_a_licence_a_use_and_a_web_page() -> None:
    for item in credits.read(credits.NOTICES.read_text(encoding="utf-8")):
        assert item["licence"] and item["text"], item["name"]
        assert item["link"].startswith("https://"), item["name"]


@pytest.mark.parametrize("missing", ["Licence: ", "Used for: ", "## Added to the installers"])
def test_notices_with_a_gap_are_refused(missing: str) -> None:
    text = credits.NOTICES.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        credits.read(text.replace(missing, "## Something else" if missing.startswith("#") else "", 1))


def test_people_have_a_name_known_roles_and_no_address_of_their_own() -> None:
    text = (STATIC / "shell" / "credits.json").read_text(encoding="utf-8")
    page = (STATIC / "shell" / "credits.js").read_text(encoding="utf-8")
    known = set(re.findall(r"(\w+): \[t\('", page[page.index("const ROLES") : page.index("const GROUPS")]))
    data = json.loads(text)
    assert "creator" in data["people"][0]["roles"]
    for person in data["people"]:
        assert person["name"] and person["roles"] and set(person["roles"]) <= known
        assert person.get("link", "https://").startswith("https://")
    assert "@" not in text
