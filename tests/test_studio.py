# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files for a new addon, and what the studio says about a planned one."""

from __future__ import annotations

import base64
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from veil.core.community.packages import open_package
from veil.core.community.starter import pack, starter
from veil.core.manifest import ManifestError, check_manifest, needed_version

ROOT = Path(__file__).resolve().parents[1]
PLAN = {
    "sdk_version": 1, "id": "my-tool", "name": "My tool", "version": "0.1.0", "author": "Ada", "license": "MIT",
    "description": "Does something useful.", "category": "more", "icon": "blocks", "permissions": {}, "entry_frontend": "ui/index.js",
}  # fmt: skip
RIGHTS = {
    "storage": True, "database": True, "library": True, "input_files": True, "offer_files": ["text"], "keep_files": True, "services": True,
    "study_cards": True, "programs": ["ffmpeg"], "badge": True, "network": ["a.example.org"],
    "notifications": True, "dates": True, "search": True, "measures": True, "sharing": True, "stay_awake": True,
    "language_models": True, "agent_tools": True, "tools": True, "folders": ["folders"], "calendar_feeds": True, "other_measures": True,
    "captions": True, "speech": True, "read_text": True, "voice_input": True, "own_times": True, "resolve_links": ["a.example.org"],
}  # fmt: skip
LISTS = {name: [{"id": "one", "label": "One"}] for name in ("notifications", "dates", "measures")}
LISTS["tools"] = [{"name": "look", "title": "Look", "description": "Looks."}]
ONLY_PROGRAMS = {"programs", "tools", "speech", "read_text", "own_times", "resolve_links"}
EVERYTHING: dict[str, Any] = {
    **PLAN, **LISTS, "sdk_version": 3, "entry_backend": "backend.js", "migrations": ["database/1.sql"],
    "permissions": RIGHTS,
    "accepts": {"action": "View", "kinds": ["text"]}, "widgets": [{"id": "today", "name": "Today"}],
    "gamepad_actions": [{"name": "hello", "label": "Hello", "button": "west"}],
    "settings_schema": [{"name": "place", "kind": "service", "label": "Place"}, {"name": "folders", "kind": "folders", "label": "Folders"}],
}  # fmt: skip


def plans() -> dict[str, dict[str, Any]]:
    """Every ability alone, with and without a program, and all together."""
    found: dict[str, dict[str, Any]] = {"nothing": PLAN, "everything": EVERYTHING}
    for name, value in RIGHTS.items():
        rights = {
            name: value,
            **({"library": True} if name in {"offer_files", "keep_files"} else {}),
            **({"network": ["a.example.org"]} if name == "resolve_links" else {}),
            **({"input_files": True} if name in {"captions", "speech", "read_text"} else {}),
        }
        plan = {**PLAN, "permissions": rights, "sdk_version": needed_version({"permissions": rights})}
        if name in LISTS:
            plan[name] = LISTS[name]
        if name == "database":
            plan["migrations"] = ["tables.sql", "more.sql"]
        if name == "services":
            plan["settings_schema"] = EVERYTHING["settings_schema"][:1]
        if name == "folders":
            plan["settings_schema"] = EVERYTHING["settings_schema"][1:]
        if name == "input_files":
            plan["accepts"] = EVERYTHING["accepts"]
        if name not in ONLY_PROGRAMS:
            found[name] = plan
        found[f"{name} and a program"] = {**plan, "entry_backend": "backend.js"}
    return found


@pytest.mark.parametrize("name", plans())
def test_the_first_files_are_a_complete_addon(name: str, tmp_path: Path) -> None:
    files = starter(check_manifest(plans()[name]))
    (tmp_path / "all.zip").write_bytes(pack(files))
    package = open_package(tmp_path / "all.zip", tmp_path / "all")
    assert package.manifest.id == "my-tool"
    assert set(package.files) == set(files) and "README.md" in files
    assert not any(sign in text for text in files.values() for sign in ("§", "//?", "//.\n"))


def test_free_texts_never_become_code() -> None:
    evil = "`);${alert(1)}//' §files§ */"
    plan = {**EVERYTHING, "name": evil[:40], "description": evil, "author": evil, "license": evil,
            "widgets": [{"id": "today", "name": evil}], "gamepad_actions": [{"name": "hello", "label": evil[:30], "button": "west"}]}  # fmt: skip
    files = starter(check_manifest(plan))
    assert all("alert" not in text for name, text in files.items() if name.endswith((".js", ".css", ".sql")))
    assert evil in files["README.md"] and json.loads(files["veil-addon.json"])["description"] == evil
    with pytest.raises(ManifestError):
        starter(check_manifest({**EVERYTHING, "widgets": [{"id": "x');alert(1)//", "name": "a"}]}))


def test_the_studio_says_what_people_will_see(browser: Browser) -> None:
    about = browser.get("/api/studio").json
    assert {item["name"] for item in about["permissions"]} == set(RIGHTS)
    titles = {item["name"]: item["title"] for item in about["permissions"]}
    assert (
        titles["library"] == "Keep files of its own" and titles["offer_files"] == "Offer files to other tools"
    )
    found = browser.post("/api/studio/check", {"manifest": EVERYTHING}).json
    assert found["problem"] == "" and found["addon"]["id"] == "x-my-tool" and found["addon"]["has_program"]
    assert {want["title"] for want in found["addon"]["wants"]} >= set(titles.values()) - {"Use the internet"}
    assert [item["name"] for item in found["files"]][:2] == ["README.md", "veil-addon.json"]


@pytest.mark.parametrize(
    ("change", "text"),
    [({"name": ""}, "missing"), ({"name": "Gallery"}, "like a part of Veil"), ({"id": "../x"}, "id"), ({"folders": ["a"]}, "does not exist"),
     ({"permissions": {"folders": ["a"]}}, "does not exist"), ({"permissions": {"programs": ["sh"]}}, "programs"),
     ({"entry_frontend": "../../ui/index.js"}, "entry_frontend"), ({"entry_backend": "/etc/x.js"}, "entry_backend")],
)  # fmt: skip
def test_a_wrong_plan_is_explained_and_never_packed(browser: Browser, change: dict[str, Any], text: str) -> None:  # fmt: skip
    plan = {"manifest": {**PLAN, **change}}
    found = browser.post("/api/studio/check", plan).json
    assert text in found["problem"] and found["addon"] is None and found["files"] == []
    assert browser.post("/api/studio/starter", plan).status == 400


@pytest.mark.parametrize("wrong", [None, 5, [], "x", {"manifest": []}])
def test_nonsense_is_refused(browser: Browser, wrong: Any) -> None:
    reply = browser.post("/api/studio/starter", {"manifest": wrong})
    assert reply.status == 400


def test_the_first_files_arrive_as_one_folder(browser: Browser) -> None:
    found = browser.post("/api/studio/starter", {"manifest": EVERYTHING}).json
    assert found["name"] == "my-tool.zip"
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(found["data"]))) as archive:
        names = archive.namelist()
        assert "my-tool/veil-addon.json" in names and "my-tool/.tests/questions.json" in names
        assert all(name.startswith("my-tool/") for name in names)


def test_the_script_for_authors_makes_the_same_files(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import addon

    assert addon.main(["new", str(tmp_path / "my-tool"), "My tool", "--author", "Ada", "--license", "MIT"]) == 0  # fmt: skip
    for name, text in starter(check_manifest(json.loads((tmp_path / "my-tool" / "veil-addon.json").read_text()))).items():  # fmt: skip
        assert (tmp_path / "my-tool" / name).read_text(encoding="utf-8") == text
