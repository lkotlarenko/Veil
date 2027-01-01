# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Helper programs with parts, such as languages: chosen, fetched and removed in a real browser."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Answer, FakeWeb
from tests.looks import CHECK_STRUCTURE
from veil.app import Application
from veil.core.binary_catalog import LANGUAGES
from veil.core.packages import Package, Source

expect = playwright.expect
SMALL: dict[str, Any] = {"viewport": {"width": 320, "height": 740}, "has_touch": True, "is_mobile": True}


def source(name: str, web: FakeWeb) -> dict[str, tuple[Source, ...]]:
    data = name.encode() * 1000
    web.pages[f"{name}.example"] = Answer(body=data)
    return {"any": (Source(f"https://{name}.example/{name}", len(data), hashlib.sha256(data).hexdigest()),)}


@pytest.fixture
def words(filled: Application, web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> dict[str, Package]:
    """A program with all the languages of Tesseract, whose files are small and come from an example."""
    whole = Package("reader", "Reader", "Reads pictures.", "3.1", "MIT", "https://reader.example", ("reader",), source("reader", web),
                    from_system=False, parts_name="Languages")  # fmt: skip
    packages = {"reader": whole}
    for item in LANGUAGES:
        name = item.id.replace("tesseract", "reader")
        packages[name] = replace(item, id=name, part_of="reader", sources=source(name, web))
    monkeypatch.setattr(filled.binaries, "_packages", packages)
    return packages


@pytest.mark.parametrize("options", [{}, {**SMALL, "color_scheme": "dark"}], ids=["computer", "phone"])
def test_a_program_with_languages(open_page: OpenPage, filled: Application, words: Any, options: Any) -> None:
    filled.own.person.set("language", "en")  # Veil speaks English here, the browser Portuguese.
    page = open_page("#/settings/advanced", locale="pt-BR", **options)
    section = page.locator("section", has=page.get_by_role("heading", name="Helper programs"))
    section.get_by_role("button", name="Set up").click()
    dialog = page.get_by_role("dialog", name="Set up Reader")
    pressed = dialog.locator(".chip[aria-pressed=true]")
    expect(pressed).to_have_text(["Portuguese10 KB"])  # The language of the browser.
    expect(dialog).to_contain_text(
        "Veil can download Reader and Portuguese now (16 KB) from reader.example and reader-por.example"
    )
    dialog.get_by_role("button", name="Japanese").click()
    expect(dialog).to_contain_text("Reader, Portuguese and Japanese now")
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    for name in ("Japanese", "Portuguese"):
        dialog.get_by_role("button", name=name).click()
    expect(dialog.get_by_role("button", name="Set up")).to_be_disabled()
    expect(dialog).to_contain_text("Choose at least one.")
    dialog.get_by_role("button", name="Portuguese").click()
    dialog.get_by_role("button", name="Set up").click()
    expect(section).to_contain_text("Reader 3.1")
    section.get_by_text("Languages (Portuguese)").click()
    section.get_by_role("button", name="Set up: German").click()
    dialog = page.get_by_role("dialog", name="Set up German")
    expect(dialog).to_contain_text("from reader-deu.example")
    dialog.get_by_role("button", name="Set up").click()
    expect(section.get_by_text("Languages (Portuguese and German)")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == [] and page.evaluate(CHECK_STRUCTURE) == []
    section.get_by_role("button", name="Remove Portuguese").click()  # The list is still open.
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(section.get_by_text("Languages (German)")).to_be_visible()
    section.get_by_role("button", name="Remove Reader").click()
    expect(page.get_by_role("dialog")).to_contain_text("Languages are removed, too.")
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(section).to_contain_text("Not set up")


def test_only_one_part_is_chosen_if_one_is_enough(open_page: OpenPage, words: Any) -> None:
    words["reader"] = replace(words["reader"], one_part=True, parts_name="Size")
    page = open_page("#/settings/advanced", locale="fr")
    page.get_by_role("button", name="Set up", exact=True).click()
    dialog = page.get_by_role("dialog")
    pressed = dialog.locator(".chip[aria-pressed=true]")
    expect(pressed).to_contain_text(["French"])
    dialog.get_by_role("button", name="German").click()
    expect(pressed).to_contain_text(["German"])
    expect(pressed).to_have_count(1)


def test_a_gamepad_sets_up_a_language(open_page: OpenPage, words: Any, filled: Application) -> None:
    page = open_page("#/settings/advanced", locale="en")
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.get_by_role("heading", name="Helper programs")).to_be_visible()
    pad = Pad(page)
    pad.go_to("Helper programs", ("DOWN",))
    pad.press("A")
    pad.walk_to("Set up")
    pad.press("A")
    dialog = page.get_by_role("dialog", name="Set up Reader")
    expect(dialog.get_by_role("button", name="English")).to_be_focused()
    pad.press("DOWN")
    pad.press("A")
    expect(dialog.locator(".chip[aria-pressed=true]")).to_have_count(2)
    pad.walk_to("Set up")
    pad.press("A")
    expect(page.get_by_text("Reader 3.1")).to_be_visible()
    assert len(filled.binaries.parts("reader")) == 2


def test_what_cannot_be_set_up_is_explained(open_page: OpenPage, words: Any, filled: Application) -> None:
    words["reader"] = replace(words["reader"], sources={"other-x64": ()})
    page = open_page("#/settings/advanced")
    section = page.locator("section", has=page.get_by_role("heading", name="Helper programs"))
    expect(section).to_contain_text("There is no copy of Reader for this kind of computer.")
    expect(section.get_by_role("button", name="Set up")).to_have_count(0)
    text = json.dumps(filled.binaries.public({}))
    assert str(filled.binaries._folder) not in text


def test_a_page_can_ask_for_some_of_its_programs(open_page: OpenPage, words: Any) -> None:
    """Editing a video does not have to wait for a program that only writes down speech."""
    page = open_page("#/")
    ask = """async programs => {
      const { setupCard } = await import('/components/programs.js');
      return (await setupCard({ programs, reason: 'Why', ready: () => {} }))?.textContent || '';
    }"""
    assert "Reader" in page.evaluate(ask, ["reader"])
    assert page.evaluate(ask, ["another"]) == "" == page.evaluate(ask, [])
