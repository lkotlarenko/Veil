# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The part of Text that opens and saves files. The rest runs in the browser, see test_ui_text.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from veil.addons.drop.addon import DropAddon
from veil.addons.text import memory
from veil.addons.text.addon import MAX_FILE, TextAddon
from veil.addons.text.memory import (
    MAX_NAME,
    MAX_OPTION,
    MAX_PATTERN,
    MAX_PINNED,
    MAX_RECIPES,
    MAX_STEPS,
    MAX_TAGS,
)
from veil.app import Application

API = "/api/addons/text"


@pytest.fixture
def drop(veil: Application) -> DropAddon:
    addon = veil.addons.addons["drop"]
    assert isinstance(addon, DropAddon)
    return addon


def put(drop: DropAddon, folder: Path, name: str, data: bytes) -> str:
    path = folder / "source"
    path.write_bytes(data)
    kept = drop.keep_file(name, path)
    (found,) = (item for item in drop.find_files("", ("text", "image"), 0, 60).items if item["name"] == kept)
    return f"drop:{found['id']}"


def test_a_text_goes_to_drop_and_comes_back(browser: Browser, drop: DropAddon, veil: Application) -> None:
    text = "Olá\u200b, 👩\u200d👧\r\nline two\n" * 1000
    reply = browser.post(f"{API}/save", {"to": "drop", "name": "Notes.txt", "text": text})
    assert reply.status == 200 and reply.json["name"] == "Notes.txt"
    (item,) = browser.get("/api/files?source=drop&kinds=text").json["items"]
    file = browser.get(f"{API}/file?ref={item['ref']}")
    assert file.status == 200 and file.body == text.encode()
    assert file.headers["Content-Type"] == "application/octet-stream"
    assert "attachment" in file.headers["Content-Disposition"]
    folder = veil.addons.addons["text"].context.cache
    assert not list(folder.iterdir())  # Nothing stays behind.


@pytest.mark.parametrize(
    ("name", "saved"),
    [("letter", "letter.txt"), ("run.exe", "run.exe.txt"), ("page.html", "page.html.txt"),
     ("data.json", "data.json"), ("  ", "Text.txt"), ("a.TXT", "a.TXT")],
)  # fmt: skip
def test_only_text_files_are_made(browser: Browser, name: str, saved: str) -> None:
    assert browser.post(f"{API}/save", {"to": "drop", "name": name, "text": "x"}).json["name"] == saved


@pytest.mark.parametrize("name", ["../../evil.txt", "/etc/evil.txt", "C:\\evil.txt", "a\0b.txt", "CON.txt"])
def test_a_name_never_becomes_a_path(browser: Browser, drop: DropAddon, tmp_path: Path, name: str) -> None:
    kept = browser.post(f"{API}/save", {"to": "drop", "name": name, "text": "x"}).json["name"]
    assert not set(kept) & set('/\\:\0"<>|?*')
    assert not list(tmp_path.rglob("*evil*"))


def test_what_cannot_be_saved(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    def save(**data: object) -> tuple[int, str]:
        reply = browser.post(f"{API}/save", {"to": "drop", "name": "a.txt", "text": "x", **data})
        return reply.status, reply.json.get("error", "")

    assert save(text="") == (400, "There is no text yet.")
    assert save(text=["x"]) == (400, "There is no text yet.")
    assert save(to="gallery") == (400, "Choose where the file should go.")
    assert save(to="") == (400, "Choose where the file should go.")
    assert save(text="€" * (MAX_FILE // 3 + 1))[0] == 413
    assert save(text="half \ud83d emoji")[0] == 200


def test_only_small_text_files_are_opened(browser: Browser, drop: DropAddon, tmp_path: Path) -> None:
    def status(ref: str) -> int:
        return browser.get(f"{API}/file?ref={ref}").status

    assert status(put(drop, tmp_path, "ok.md", b"# Title")) == 200
    assert status(put(drop, tmp_path, "large.txt", b"x" * (MAX_FILE + 1))) == 413
    assert status(put(drop, tmp_path, "picture.png", b"x")) == 400
    for ref in ("", "drop:", "drop:../../veil.db", "upload:" + "0" * 32, "/etc/passwd", "nothing:1"):
        assert status(ref) == 400


def test_strangers_get_nothing(veil: Application, browser: Browser) -> None:
    stranger = Browser(browser.port)
    assert stranger.get(f"{API}/file?ref=drop:1").status == 401
    assert stranger.post(f"{API}/save", {"to": "drop", "name": "a", "text": "x"}).status in (401, 403)
    browser.csrf = "wrong"
    assert browser.post(f"{API}/save", {"to": "drop", "name": "a", "text": "x"}).status == 403


def test_it_declares_only_what_it_needs() -> None:
    capabilities = TextAddon.capabilities
    assert capabilities.input_files
    assert not (capabilities.network or capabilities.storage or capabilities.folders)
    assert not (capabilities.shared_folders or capabilities.required_binaries)


# --- Pinned tools and recipes ---

STEP = {"do": "wrap", "with": {"columns": 40, "x": "y", "z": True}}
WRONG_OPTIONS: list[dict[str, Any]] = [
    {"x": None}, {"x": [1]}, {"x": {}}, {"x": 1.5}, {"x": 10**9}, {"x": "y" * (MAX_OPTION + 1)}, {"X y": 1},
    {f"n{number}": 1 for number in range(9)},
]  # fmt: skip
RECIPE = {"id": "r1", "name": "Short lines", "steps": [STEP, {"do": "trim"}]}


def kept(browser: Browser) -> dict[str, Any]:
    reply = browser.get(f"{API}/state")
    assert reply.status == 200
    return {name: value for name, value in reply.json.items() if name != "ok"}


def test_pinned_tools_and_recipes_are_kept(browser: Browser) -> None:
    assert kept(browser) == {"pinned": None, "recipes": []}
    reply = browser.post(f"{API}/prefs", {"prefs": {"recipes": [RECIPE]}})
    assert reply.status == 200 and reply.json["recipes"] == [RECIPE]
    browser.post(f"{API}/prefs", {"prefs": {"pinned": ["data", "hidden"]}})
    assert kept(browser) == {"pinned": ["data", "hidden"], "recipes": [RECIPE]}
    browser.post(f"{API}/prefs", {"prefs": {"pinned": [], "recipes": []}})
    assert kept(browser) == {"pinned": [], "recipes": []}


@pytest.mark.parametrize(
    "prefs",
    [
        None, [], {}, "x", {"other": 1}, {"pinned": None}, {"pinned": "hidden"}, {"pinned": ["A b"]}, {"pinned": [1]},
        {"pinned": ["a", "a"]}, {"pinned": [f"t{number}" for number in range(MAX_PINNED + 1)]}, {"pinned": ["a" * 41]},
        {"recipes": {}}, {"recipes": [1]}, {"recipes": [RECIPE, RECIPE]}, {"recipes": [RECIPE | {"more": 1}]},
        {"recipes": [RECIPE | {"id": f"r{number}"} for number in range(MAX_RECIPES + 1)]},
        *({"recipes": [RECIPE | {"id": id}]} for id in ("", "../x", 5, None, "é")),
        *({"recipes": [RECIPE | {"name": name}]} for name in ("", "  ", "x" * 61, 5, "a\nb", "a\u202eb")),
        *({"recipes": [RECIPE | {"steps": steps}]} for steps in (
            [], {}, "trim", [1], ["trim"], [{"with": {}}], [{"do": "a b"}], [{"do": 1}], [{"do": "trim", "more": 1}],
            [{"do": "trim"}] * (MAX_STEPS + 1), [{"do": "trim", "with": []}],
            *([{"do": "trim", "with": wrong}] for wrong in WRONG_OPTIONS),
        )),
    ],
)  # fmt: skip
def test_wrong_pins_and_recipes_are_refused_and_change_nothing(browser: Browser, prefs: Any) -> None:
    browser.post(f"{API}/prefs", {"prefs": {"recipes": [RECIPE], "pinned": ["hidden"]}})
    reply = browser.post(f"{API}/prefs", {"prefs": prefs})
    assert reply.status == 400 and reply.json["error"]
    assert kept(browser) == {"pinned": ["hidden"], "recipes": [RECIPE]}


def test_too_many_recipes_are_explained(browser: Browser) -> None:
    many = [RECIPE | {"id": f"r{number}"} for number in range(MAX_RECIPES + 1)]
    reply = browser.post(f"{API}/prefs", {"prefs": {"recipes": many}})
    assert "Delete one first" in reply.json["error"]
    assert browser.post(f"{API}/prefs", {"prefs": {"recipes": many[1:]}}).status == 200


def test_damaged_entries_of_a_backup_do_not_break_the_page(browser: Browser, veil: Application) -> None:
    database = veil.addons.addons["text"].context.database
    browser.post(f"{API}/prefs", {"prefs": {"recipes": [RECIPE], "pinned": ["hidden"]}})
    for value in ("{", '"x"', '[{"id": "a"}]', "[" * 100_000):
        database.write("UPDATE text_prefs SET value = ? WHERE name = 'recipes'", value)
        assert kept(browser) == {"pinned": ["hidden"], "recipes": []}
    database.write("INSERT INTO text_prefs VALUES ('other', '1')")
    assert "other" not in kept(browser)


def test_all_devices_hear_about_a_new_recipe(browser: Browser, veil: Application) -> None:
    heard: list[Any] = []
    context = veil.addons.addons["text"].context
    context.tell_pages = lambda *_: heard.append(True)  # type: ignore[method-assign]
    browser.post(f"{API}/prefs", {"prefs": {"pinned": ["data"]}})
    assert heard == [True]


def test_patterns_are_kept_changed_and_deleted(browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    good = {"name": "Days", "pattern": r"\d+", "instead": "", "tags": ["dates"], "exact": True, "dot": False}

    def keep(**change: Any) -> int:
        return browser.post(f"{API}/pattern", good | change).status

    assert keep() == 200
    (one,) = browser.get(f"{API}/patterns").json["patterns"]
    assert {key: one[key] for key in good} == good
    for wrong in (
        {"name": ""}, {"name": "x" * (MAX_NAME + 1)}, {"name": 5}, {"pattern": ""}, {"pattern": "x" * (MAX_PATTERN + 1)},
        {"instead": "x" * (MAX_PATTERN + 1)}, {"tags": "dates"}, {"tags": ["x"] * (MAX_TAGS + 1)}, {"tags": [5]}, {"id": one["id"] + 99},
    ):  # fmt: skip
        assert keep(**wrong) in {400, 404}, wrong
    assert keep(id=one["id"], name="Years") == 200
    monkeypatch.setattr(memory, "MAX_PATTERNS", 1)
    assert keep(name="One too many") == 400
    assert [item["name"] for item in browser.get(f"{API}/patterns").json["patterns"]] == ["Years"]
    assert browser.post(f"{API}/pattern-delete", {"id": one["id"]}).status == 200
    assert browser.get(f"{API}/patterns").json["patterns"] == []
