# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finding decks and bringing cards in: tables, small decks of Veil, pins, tags, filters and dropped files."""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, OpenPage, playwright  # type: ignore[attr-defined]
from tests.cards import cards_of, write_package
from tests.helpers import Browser, finish, wait_for
from tests.test_inputs import upload
from tests.test_ui_cards import DESKTOP, PHONE, Cards
from veil.addons.cards.starters import starters
from veil.addons.cards.tables import MAX_ROWS
from veil.app import Application
from veil.core.i18n import speaking
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job

expect = playwright.expect
API = "/api/addons/cards/"


@pytest.fixture
def cards(browser: Browser) -> Cards:
    return Cards(browser)


def bring(veil: Application, browser: Browser, name: str, data: bytes) -> Job:
    ref = upload(browser, name, data).json["file"]["ref"]
    reply = browser.post(f"{API}import", {"files": [ref], "progress": True})
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


def found(cards: Cards, **more: Any) -> list[dict[str, Any]]:
    query = "&".join(f"{key}={value}" for key, value in more.items())
    return list(cards.get(f"find?{query}")["items"])


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("Animals.csv", b"the dog,el perro\nthe cat,el gato\n"),
        ("Animals.csv", b"the dog;el perro\r\nthe cat;el gato\r\n"),
        ("Animals.tsv", b"the dog\tel perro\nthe cat\tel gato"),
        ("Animals.csv", b'Front,Back\n"the dog","el perro"\nthe cat,el gato\n\n'),
        ("Animals.csv", b"Tags;Answer;Question\nx;el perro;the dog\nx;el gato;the cat\n"),
        ("Animals.csv", "\ufeffthe dog,el perro\nthe cat,el gato".encode()),
        ("Animals.csv", "the dog\tel perro\nthe cat\tel gato".encode("utf-16")),
        ("Animals.txt", b"#separator:tab\n#html:true\n#deck:Animals\n#tags column:3\nthe dog\tel <b>perro</b>\tpet\nthe cat\tel gato\tpet"),
    ],
)  # fmt: skip
def test_tables_of_every_kind_become_cards(
    veil: Application, browser: Browser, cards: Cards, name: str, data: bytes
) -> None:
    job = bring(veil, browser, name, data)
    assert job.state == SUCCEEDED, job.error
    assert (job.result["cards"], job.result["decks"]) == (2, ["Animals"])
    assert {item["title"] for item in found(cards)} == {"the dog", "the cat"}
    assert len(found(cards, search="perro")) == 1
    again = bring(veil, browser, name, data)
    assert (again.result["cards"], again.result["same"]) == (0, 2), "a file that comes again adds nothing"


def test_what_a_table_can_say(veil: Application, browser: Browser, cards: Cards) -> None:
    table = "Front;Back;Tags;Deck\nbank;orilla;a b;Words::Nature\nbank;banco;;Words\nolé, olá;<script>alert(1)</script>;;Words\n;no front;;\nno back;;;\n"
    job = bring(veil, browser, "x.csv", table.encode("cp1252"))
    assert (job.result["cards"], job.result["skipped"]) == (3, 2), job.error
    decks = {deck["name"]: deck for deck in cards.get("overview")["decks"]}
    assert (decks["Words"]["cards"], decks["Words::Nature"]["cards"]) == (3, 1)
    assert cards.get("deck-tags")["tags"] == {str(decks["Words::Nature"]["id"]): ["a", "b"]}
    changed = bring(veil, browser, "x.csv", table.replace("orilla", "ribera").encode("cp1252"))
    assert (changed.result["cards"], changed.result["updated"]) == (0, 1)
    for item in found(cards):
        # It is only a text there. An element would have its name at the beginning of a list.
        assert "['script'" not in str(cards.get(f"card/{item['id']}"))


@pytest.mark.parametrize(
    "data", [b"", b"only one side\nand another\n", b"\x00\x01\x02" * 50, b'"' + b"x" * 200_000 + b"," + b"y"]
)
def test_a_useless_table_changes_nothing(veil: Application, browser: Browser, cards: Cards, data: bytes) -> None:  # fmt: skip
    if data:
        job = bring(veil, browser, "x.csv", data)
        assert (job.state == FAILED and "cards" in job.error) or "table" in job.error
    assert cards.get("overview")["decks"] == [] and found(cards) == []


def test_too_many_rows_and_stopping_leave_nothing_behind(
    veil: Application, browser: Browser, cards: Cards, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = cards.deck("Mine")
    cards.add(kept, "own", "card")
    rows = "".join(f"front {at},back {at}\n" for at in range(1000)).encode()
    assert MAX_ROWS == 100_000
    monkeypatch.setattr("veil.addons.cards.tables.MAX_ROWS", 500)
    assert "too many rows" in bring(veil, browser, "big.csv", rows).error
    monkeypatch.setattr("veil.addons.cards.tables.MAX_ROWS", MAX_ROWS)
    asked = 0
    check = Job.check

    def stop_later(job: Job, written: int = 0) -> None:
        nonlocal asked
        asked += 1
        if asked == 3:
            job.stop("Cancelled.")
        check(job, written)

    monkeypatch.setattr(Job, "check", stop_later)
    assert bring(veil, browser, "big.csv", rows).state in {CANCELLED, FAILED}
    monkeypatch.setattr(Job, "check", check)
    assert [deck["name"] for deck in cards.get("overview")["decks"]] == ["Mine"]
    assert [item["title"] for item in found(cards)] == ["own"]


def test_other_texts_are_refused(browser: Browser) -> None:
    ref = upload(browser, "notes.md", b"a,b").json["file"]["ref"]
    assert browser.post(f"{API}import", {"files": [ref]}).status == 400


@pytest.mark.parametrize("language", ["en", "es", "pt-BR"])
def test_the_small_decks_are_complete(language: str) -> None:
    with speaking(language):
        for starter in starters():
            made = starter.cards()
            assert len(made) >= 26 and len({card.key for card in made}) == len(made), starter.id
            assert len({card.front for card in made}) >= len(made) - 3, starter.id
            for card in made:
                card.check()
                assert "|" not in card.front + card.back
        assert len(starters()) == 5
    with speaking("es"):
        capitals = next(one for one in starters() if one.id == "capitals-es").cards()
        assert ("Alemania", "Berlín") in {(card.front, card.back) for card in capitals}
        elements = next(one for one in starters() if one.id == "elements-es").cards()
        assert len(elements) == 118 and elements[78].front == "Au" and "Oro" in elements[78].back


def test_a_small_deck_is_added_once(browser: Browser, cards: Cards) -> None:
    items = cards.get("starters")["items"]
    assert not any(item["here"] for item in items)
    assert cards.send("starter", id="spelling")["cards"] == 26
    assert cards.send("starter", id="spelling")["cards"] == 0
    assert [item["id"] for item in cards.get("starters")["items"] if item["here"]] == ["spelling"]
    assert browser.post(f"{API}starter", {"id": "x"}).status == 404


def test_pins_and_numbers_of_decks(veil: Application, browser: Browser, cards: Cards) -> None:
    outer, inner = cards.deck("Words"), cards.deck("Words::Food")
    cards.deck("Nothing")
    cards.add(inner, "bread", "pan")
    cards.send("pin", id=inner, pinned=True)
    card = cards_of(veil).study.next(outer)["card"]
    cards.send("answer", id=card["id"], revision=card["revision"], rating=3, took=1000)
    decks = {deck["name"]: deck for deck in cards.get("overview")["decks"]}
    assert (decks["Words"]["cards"], decks["Words"]["studied"], decks["Words"]["pinned"]) == (1, 0, False)
    assert decks["Words::Food"]["pinned"] and decks["Nothing"]["studied"] is None
    assert browser.post(f"{API}pin", {"id": 999, "pinned": True}).status == 404


# --- In the page ---

DROP = """([files, steps]) => {
    const data = new DataTransfer();
    for (const [name, text] of files) data.items.add(new File([Uint8Array.from(atob(text), sign => sign.charCodeAt(0))], name));
    const target = document.querySelector('dialog[open]') || document.querySelector('#main');
    for (const name of steps) target.dispatchEvent(new DragEvent(name, { bubbles: true, cancelable: true, dataTransfer: data }));
}"""


def drop(page: Any, *files: tuple[str, bytes], steps: tuple[str, ...] = ("dragover", "drop")) -> None:
    page.evaluate(DROP, [[[name, base64.b64encode(data).decode()] for name, data in files], list(steps)])


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_files_are_dropped_on_the_page(open_page: OpenPage, cards: Cards, tmp_path: Path, size: Any) -> None:
    package = write_package(tmp_path / "a.apkg", [{"fields": ["from a package", "b"]}]).read_bytes()
    page = open_page("#/cards", **size)
    expect(page.get_by_text("Learn with cards")).to_be_visible()
    drop(page, ("a.apkg", package), steps=("dragover",))
    expect(page.get_by_text("Drop your cards here")).to_be_visible()
    drop(page, ("a.apkg", package), steps=("dragleave",))
    expect(page.get_by_text("Drop your cards here")).to_be_hidden()
    drop(page, ("a.apkg", package), ("Birds.csv", b"owl,buho\neagle,aguila\n"), ("x.exe", b"MZ"))
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="1 card added")).to_be_visible()
    expect(dialog.get_by_role("heading", name="2 cards added")).to_be_visible()
    expect(page.get_by_text("Drop your cards here")).to_be_hidden()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_role("button", name=re.compile("Learn Birds"))).to_be_visible()
    # A file that is dropped while the guide is open is what the guide asked for.
    page.get_by_role("button", name="Find decks").click()
    expect(page.get_by_role("dialog", name="Find decks")).to_be_visible()
    drop(page, ("Fish.csv", b"tuna,atun"))
    expect(page.get_by_role("dialog", name="Find decks")).to_have_count(0)
    expect(page.get_by_role("dialog").get_by_role("heading", name="1 card added")).to_be_visible()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_searching_filtering_and_sorting(open_page: OpenPage, cards: Cards, size: Any) -> None:
    languages = cards.deck("Languages")
    food, music = cards.deck("Languages::Español::Food"), cards.deck("Music")
    cards.deck("Nothing yet")
    for at in range(3):
        cards.add(food, f"word {at}", "x", tags=("kitchen",))
    cards.add(music, "note", "y")
    cards.send("pin", id=music, pinned=True)
    page = open_page("#/cards", **size)
    rows = page.locator(".cd-open .cd-name")
    expect(rows).to_have_count(5)
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Hide the decks in Languages").click()
    expect(rows).to_have_count(3)
    page.reload()
    expect(rows).to_have_count(3)  # What was folded stays folded.
    search = page.get_by_role("searchbox", name="Search decks")
    for words, count in (("espanol food", 1), ("kitchen", 1), (">2", 3), ("music", 1), ("nowhere", 0), ("", 3)):  # fmt: skip
        search.fill(words)
        expect(rows).to_have_count(count)
    expect(page.get_by_text("No deck fits.")).to_have_count(0)
    for label, count in (("Due now", 4), ("Recently studied", 0), ("Pinned", 1), ("Empty", 1)):
        page.get_by_role("button", name=f"{label} ({count})").click()
        expect(rows).to_have_count(count)
    page.get_by_role("group", name="Which decks").get_by_role("button", name="All").click()
    page.get_by_role("button", name="By name").click()
    page.get_by_role("dialog").get_by_role("button", name="Most cards").click()
    expect(rows.first).to_contain_text("Languages")
    expect(rows).to_have_count(5)
    page.get_by_role("button", name="More for Nothing yet").click()
    page.get_by_role("dialog").get_by_role("button", name="Pin", exact=True).click()
    expect(page.get_by_role("button", name="Pinned (2)")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    assert languages


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_guide_to_decks(open_page: OpenPage, cards: Cards, size: Any, theme: Any) -> None:
    page = open_page("#/cards", **size, color_scheme=theme)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.get_by_role("button", name="Find decks").click()
    dialog = page.get_by_role("dialog", name="Find decks")
    expect(dialog.get_by_text("Spelling alphabet")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Add: Spelling alphabet").click()
    expect(dialog.get_by_text("In your decks", exact=True)).to_be_visible()
    link = dialog.get_by_role("link", name="Japanese")
    assert link.get_attribute("href") == "https://ankiweb.net/shared/decks?search=japanese"
    assert "noopener" in link.get_attribute("rel") and link.get_attribute("target") == "_blank"
    dialog.get_by_label("Look for a topic").fill("sign & language")
    other = dialog.get_by_role("link", name="Search on AnkiWeb")
    assert other.get_attribute("href") == "https://ankiweb.net/shared/decks?search=sign+%26+language"
    assert not [url for url in asked if "ankiweb" in url], "Veil itself asks no one"
    page.keyboard.press("Escape")
    wait_for(lambda: page.get_by_role("button", name=re.compile("Learn Spelling")).count() == 1)
