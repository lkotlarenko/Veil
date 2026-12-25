# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cards that one addon gives to another. Neither knows the other."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from tests.cards import Clock, cards_of, png
from tests.helpers import Browser
from veil.addons.cards.addon import CardsAddon
from veil.app import Application
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.learning import MAX_CARDS, KeptCards, StudyCard

A = StudyCard("h-a", "あ", "**a**", ("kana",), png())
I = StudyCard("h-i", "い", "**i**")  # noqa: E741


@pytest.fixture
def cards(veil: Application) -> CardsAddon:
    return cards_of(veil, Clock())


def keep(
    veil: Application, *cards: StudyCard, deck: str = "Kana::Hiragana", source: str = "kana"
) -> KeptCards:
    return veil.addons.learning.keep("cards", source, deck, cards)


def rows(veil: Application, table: str) -> list[dict[str, Any]]:
    return [dict(row) for row in veil.database.read(f"SELECT * FROM cards_{table} ORDER BY 1")]  # noqa: S608


def decks(cards: CardsAddon) -> dict[str, int]:
    """How many cards lie in each deck."""
    count = "SELECT COUNT(*) AS n FROM cards_cards WHERE deck = ?"
    return {deck.name: cards.context.database.read(count, deck.id)[0]["n"] for deck in cards.decks.all()}


def test_new_cards_get_a_deck_and_a_picture(veil: Application, cards: CardsAddon, browser: Browser) -> None:
    assert keep(veil, A, I) == KeptCards(added=2)
    assert decks(cards) == {"Kana": 0, "Kana::Hiragana": 2}
    note = cards.notes.for_editing(rows(veil, "notes")[0]["id"])
    assert note["fields"][0] == "あ" and note["fields"][1].startswith("**a**") and note["tags"] == ["kana"]
    media = rows(veil, "media")
    assert len(media) == 1 and f"![]({media[0]['name']})" in note["fields"][1]
    assert browser.get(f"/api/addons/cards/media/{media[0]['id']}").body == png()


def test_the_same_card_is_never_added_twice(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A, I)
    before = [rows(veil, table) for table in ("notes", "cards", "media")]
    assert keep(veil, A, I) == KeptCards(same=2)
    assert [rows(veil, table) for table in ("notes", "cards", "media")] == before


def test_a_new_text_keeps_what_was_learned(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A)
    card = rows(veil, "cards")[0]
    cards.study.answer(card["id"], card["revision"], 4, 1000)
    cards.notes.tag([card["note"]], add="mine")
    learned = rows(veil, "cards")
    assert learned[0]["reps"] == 1
    assert keep(veil, replace(A, back="**a**, like in “father”")) == KeptCards(changed=1)
    assert rows(veil, "cards") == learned
    note = cards.notes.for_editing(card["note"])
    assert "father" in note["fields"][1] and note["tags"] == ["kana", "mine"]


def test_what_a_person_wrote_is_never_replaced(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A, I)
    note_id = rows(veil, "notes")[0]["id"]
    cards.notes.change(note_id, ["あ", "my own words"], "", remove=False)
    for _ in range(2):
        assert keep(veil, replace(A, back="new"), replace(I, back="new")).own == 1
        assert cards.notes.for_editing(note_id)["fields"] == ["あ", "my own words"]


def test_cards_move_but_never_away_from_where_a_person_put_them(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A, I)
    assert keep(veil, A, deck="Kana::Weakest") == KeptCards(changed=1)
    assert decks(cards) == {"Kana": 0, "Kana::Hiragana": 1, "Kana::Weakest": 1}
    mine = cards.decks.create("Mine")
    cards.context.database.write("UPDATE cards_cards SET deck = ?", mine)
    assert keep(veil, A, I) == KeptCards(same=2)
    assert decks(cards)["Mine"] == 2


def test_a_deleted_card_comes_back_when_it_is_sent_again(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A)
    cards.notes.delete([rows(veil, "notes")[0]["id"]])
    assert rows(veil, "received") == []
    assert keep(veil, A) == KeptCards(added=1)


def test_two_addons_can_use_the_same_key(veil: Application, cards: CardsAddon) -> None:
    keep(veil, A)
    assert keep(veil, A, source="other") == KeptCards(added=1)
    assert len(rows(veil, "notes")) == 2


@pytest.mark.parametrize(
    "card",
    [replace(A, key=""), replace(A, key="../x"), replace(A, key="a:b"), replace(A, front=" "), replace(A, back=""),
     replace(A, back="x" * 6000), replace(A, tags=("x",) * 11), replace(A, picture=b"x" * 70_000)],
)  # fmt: skip
def test_incomplete_cards_are_refused(veil: Application, cards: CardsAddon, card: StudyCard) -> None:
    with pytest.raises(Problem, match="not complete"):
        keep(veil, I, card)
    assert rows(veil, "notes") == [] and decks(cards) == {}


def test_the_number_of_cards_is_limited(veil: Application) -> None:
    for wrong in ([], [A, A], [replace(I, key=f"k{number}") for number in range(MAX_CARDS + 1)]):
        with pytest.raises(Problem):
            keep(veil, *wrong)


def test_something_that_is_no_picture_leaves_nothing_behind(veil: Application, cards: CardsAddon) -> None:
    drawing = replace(I, picture=b"<svg onload='alert(1)'></svg>")
    with pytest.raises(Problem):
        keep(veil, A, drawing)
    assert rows(veil, "notes") == rows(veil, "media") == []
    assert list(cards.context.storage.iterdir()) == []


def test_code_in_a_card_is_only_text(veil: Application, cards: CardsAddon) -> None:
    keep(veil, replace(I, back="<script>alert(1)</script><img src=x onerror=alert(1)>text"))
    shown = json.dumps(cards.notes.show(cards.notes.sides_of(rows(veil, "cards")[0]["id"])))
    assert '["script"' not in shown and '["img"' not in shown and "<script>alert(1)</script>" in shown


def test_the_offer_ends_when_the_addon_is_off(veil: Application) -> None:
    assert veil.addons.learning.keepers() == [{"id": "cards", "name": "Cards"}]
    veil.addons.switch("cards", False)
    assert veil.addons.learning.keepers() == []
    with pytest.raises(Problem, match="switched off"):
        keep(veil, A)
    veil.addons.switch("cards", True)
    assert keep(veil, A) == KeptCards(added=1)


def test_an_addon_must_declare_that_it_makes_cards(veil: Application) -> None:
    context = veil.addons.addons["text"].context
    with pytest.raises(ContractError):
        context.card_keepers()
    with pytest.raises(ContractError):
        context.keep_cards("cards", "Deck", [A])


def test_other_addons_cannot_go_beyond_the_room_for_notes(
    veil: Application, cards: CardsAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.addons.cards.notes.MAX_NOTES", 1)
    with pytest.raises(Problem, match="up to 1 notes"):
        keep(veil, A, I)
    assert rows(veil, "notes") == [] and decks(cards) == {}
