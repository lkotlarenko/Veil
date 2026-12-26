# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Docs in the demo. It has to say the same as the program."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import pytest

from tests.browser import CHECK_DESIGN, playwright  # type: ignore[attr-defined]
from tests.files import picture
from tests.helpers import Browser, wait_for
from tests.test_ui_site import Open, site, visit  # noqa: F401 - fixtures
from tests.twins import Twins

expect = playwright.expect
PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
EMPTY: dict[str, Any] = {"last": {}, "documents": [], "versions": [], "papers": [], "signatures": [], "pictures": []}  # fmt: skip
LOOK = {"paper": "a5", "margin": "wide", "face": "serif", "size": 14, "numbers": True}


@pytest.mark.parametrize("place", ["", "document/1", "document/2", "document/new", "paper/1"])
@pytest.mark.parametrize("size", [{}, PHONE], ids=["desktop", "phone"])
def test_the_pages_fit(visit: Open, place: str, size: dict[str, Any]) -> None:  # noqa: F811
    page = visit(f"#/docs/{place}", **size)
    expect(page.locator("main h1:visible, main .docs-title:visible").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate(CHECK_DESIGN) == []


def test_writing_stays_in_this_browser(visit: Open) -> None:  # noqa: F811
    page = visit("#/docs/document/new")
    expect(page.get_by_label("Title", exact=True)).to_be_focused()
    page.keyboard.type("Trip to the coast")
    page.keyboard.press("Enter")
    expect(page.get_by_role("textbox", name="Text of the document")).to_be_focused()
    page.keyboard.type("We leave at nine.")
    wait_for(lambda: "/document/3" in page.evaluate("location.hash"))
    page.reload()
    expect(page.get_by_label("Title", exact=True)).to_have_value("Trip to the coast")
    expect(page.get_by_role("textbox", name="Text of the document")).to_contain_text("We leave at nine.")


def test_a_picture_can_be_shown(visit: Open) -> None:  # noqa: F811
    page = visit("#/docs")
    shown = page.evaluate(
        """async bytes => {
      const { answer, place } = await import('./demo/api.js');
      const { picture } = await answer('/api/addons/docs/picture', { file: new File([new Uint8Array(bytes)], 'sea.png') });
      const { document: made } = await answer('/api/addons/docs/save', { title: 'Sea', blocks: [{ t: 'img', src: picture.id, w: picture.w, h: picture.h }, { t: 'img', src: 'f'.repeat(32) }] });
      return [picture.w, picture.h, made.blocks.length, place(`/api/addons/docs/picture/${picture.id}`).slice(0, 11)];
    }""",
        list(picture(3, 60, 40)),
    )
    assert shown == [60, 40, 1, "data:image/"]


@pytest.fixture
def twins(visit: Open, browser: Browser) -> Twins:  # noqa: F811
    twins = Twins(visit("#/math"), browser, "docs", {"created", "changed"})
    twins.begin(EMPTY)
    return twins


def p(*runs: Any, **more: Any) -> dict[str, Any]:
    return {"t": "p", "r": list(runs), **more}


def everything(twins: Twins) -> None:
    for search in ("", "sea", "SEA air", "kitchen", "naïve", "nowhere"):
        twins.ask(f"list?search={quote(search)}")
    twins.ask("list?folder=Kitchen")


def test_documents_are_the_same(twins: Twins) -> None:
    everything(twins)
    text = [{"t": "h", "n": 1, "r": ["Naïve plans"]}, p("By the ", {"x": "sea", "b": 1}, {"br": 1}, "at noon", al="center"),
            {"t": "list", "k": "check", "items": [{"b": [p("air")], "on": 1}, {"b": [p("x" * 300)]}]}, {"t": "table", "rows": [[{"b": [p("a")], "h": 1}, {"b": [p("b")]}]]}]  # fmt: skip
    twins.ask("save", {"title": "  Trip  to\nthe coast ", "blocks": text, "look": LOOK, "folder": "Kitchen"})
    twins.ask("save", {"title": "", "blocks": [p("Only a text " * 30)], "look": {"size": 13, "paper": "b0"}})
    twins.ask("save", {"id": 1, "version": 1, "pinned": True})
    twins.ask("save", {"id": 1, "version": 1, "title": "Old"})
    twins.ask("copy", {"id": 1})
    twins.ask("copy", {"id": 2})
    everything(twins)
    twins.ask("versions/keep", {"id": 1, "name": " First "})
    twins.ask("save", {"id": 1, "version": 2, "blocks": [p("New")]})
    twins.ask("versions?id=1")
    twins.ask("version?id=1")
    twins.ask("versions/take", {"id": 1, "version": 1})
    twins.ask("versions/take", {"id": 1, "version": 3})
    twins.ask("versions?id=1")
    twins.ask("versions/remove", {"id": 1})
    twins.ask("remove", {"documents": [2, 99]})
    twins.ask("document?id=1")
    everything(twins)


def test_papers_are_the_same(twins: Twins) -> None:
    twins.ask("paper/new", {})
    twins.ask("paper/new", {"size": "a5"})
    twins.ask("paper?id=2")
    text = {"k": "text", "x": 1.5, "y": 2.0, "w": 100.0, "h": 20.0, "c": "112233", "text": "Sea air", "size": 12.0, "face": "sans"}  # fmt: skip
    page = {"s": "", "at": 0, "size": [612.0, 792.0], "turn": 90, "items": [text]}
    twins.ask("paper/save", {"id": 1, "version": 2, "title": "Form", "pages": [page, page], "values": {}})
    twins.ask("paper/save", {"id": 1, "version": 2, "title": "Old"})
    twins.ask("paper/save", {"id": 2, "version": 2, "folder": "Kitchen", "pinned": True})
    twins.ask("paper?id=1")
    lines = {"lines": [[[0.1, 0.2], [0.5, 0.6]]], "w": 100.0, "h": 40.0, "c": "000000", "width": 2.0}
    twins.ask("signatures/keep", lines)
    twins.ask("signatures/keep", {**lines, "c": "ff0000"})
    twins.ask("signatures/remove", {"id": 1})
    twins.ask("signatures")
    everything(twins)
    twins.ask("remove", {"papers": [1]})
    everything(twins)


WRONG: list[tuple[str, dict[str, Any] | None]] = [
    ("document?id=9", None), ("version?id=9", None), ("paper?id=9", None), ("copy", {"id": 9}), ("remove", {}), ("save", {"title": 5}), ("save", {"id": 9, "version": 1}),
    ("versions/keep", {"id": 9, "name": "A"}), ("versions/keep", {"id": 9, "name": " "}), ("versions/take", {"id": 9, "version": 1}), ("versions/remove", {"id": 9}), ("paper/new", {"size": "a1"}),
    ("paper/save", {"id": 9, "version": 1}), ("signatures/keep", {"lines": []}),
]  # fmt: skip


def test_both_refuse_the_same(twins: Twins) -> None:
    for path, data in WRONG:
        assert "error" in twins.ask(path, data), (path, data)
