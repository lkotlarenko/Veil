# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When cards come back, which one is next, and taking an answer back."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest

from tests.cards import NOON, Clock, cards_of
from veil.addons.cards import fsrs
from veil.addons.cards.addon import CardsAddon
from veil.addons.cards.fsrs import AGAIN, EASY, GOOD, HARD, Memory
from veil.addons.cards.schedule import (
    LEARNING,
    MINUTE,
    NEW,
    RELEARNING,
    REVIEW,
    Options,
    Scheduler,
    State,
    day_of,
    read_steps,
    start_of,
)
from veil.app import Application
from veil.core.errors import Problem


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cards(veil: Application, clock: Clock) -> CardsAddon:
    return cards_of(veil, clock)


@pytest.fixture
def deck(cards: CardsAddon) -> int:
    return cards.decks.create("Words")


def add(cards: CardsAddon, deck: int, *words: str, kind: int = 1, tags: str = "") -> list[int]:
    return [cards.notes.add(kind, deck, [word, f"{word} back"], tags)["id"] for word in words]


def show(cards: CardsAddon, deck: int) -> dict[str, Any]:
    card = cards.study.next(deck)["card"]
    assert isinstance(card, dict)
    return card


def answer(cards: CardsAddon, deck: int, rating: int, took: int = 1000) -> int:
    card = show(cards, deck)
    cards.study.answer(card["id"], card["revision"], rating, took)
    return int(card["id"])


def everything(cards: CardsAddon) -> list[list[tuple[Any, ...]]]:
    """All that learning can change. ``revision`` only counts how often something changed."""
    read = cards.context.database.read
    rows = read("SELECT * FROM cards_cards ORDER BY id")
    kept = [tuple(row[name] for name in row.keys() if name != "revision") for row in rows]  # noqa: SIM118
    notes = read("SELECT * FROM cards_notes ORDER BY id")
    reviews = read(
        "SELECT id, card, deck, at, day, rating, state, days, next, took FROM cards_reviews ORDER BY id"
    )
    return [kept, [tuple(row) for row in notes], [tuple(row) for row in reviews]]


# --- FSRS ---


# Made with the official library py-fsrs 6.3.4: ratings with the days before them, and what comes out.
@pytest.mark.parametrize(
    ("history", "stability", "difficulty", "days"),
    [
        ([(3, 0)], 2.3065, 2.1181, 2),
        ([(1, 0), (3, 0), (3, 1)], 2.0215, 6.3909, 2),
        ([(3, 0), (3, 2), (3, 11), (3, 46)], 162.8622, 2.0975, 163),
        ([(4, 0), (1, 8), (2, 1), (3, 5)], 8.2633, 7.9988, 8),
        ([(2, 0), (2, 0), (2, 3), (1, 9), (1, 0), (3, 4), (4, 30)], 8.1803, 9.6256, 8),
        ([(3, 0), (3, 2), (1, 400), (4, 1), (4, 60)], 76.2152, 5.3238, 76),
    ],
)
def test_the_memory_is_that_of_the_official_library(
    history: list[tuple[int, int]], stability: float, difficulty: float, days: int
) -> None:
    memory = None
    for rating, gap in history:
        memory = fsrs.first(rating) if memory is None else fsrs.after(memory, rating, gap)
    assert memory is not None
    assert memory.stability == pytest.approx(stability, abs=1e-4)
    assert memory.difficulty == pytest.approx(difficulty, abs=1e-4)
    assert fsrs.interval(memory.stability, 0.9) == days


def test_the_chance_to_remember_is_90_percent_after_the_stability() -> None:
    memory = Memory(12.5, 5.0)
    assert fsrs.retrievability(memory, 12.5) == pytest.approx(0.9)
    assert fsrs.retrievability(memory, 0) == 1
    assert fsrs.interval(100, 0.8) > fsrs.interval(100, 0.9) > fsrs.interval(100, 0.97) >= 1
    assert fsrs.interval(36500, 0.7) == fsrs.MAX_INTERVAL and fsrs.interval(36500, 0.7, 30) == 30


def test_an_old_schedule_becomes_a_memory_with_the_same_pause() -> None:
    memory = fsrs.from_old_schedule(40, 2.5)
    assert fsrs.interval(memory.stability, 0.9) == 40 and 1 <= memory.difficulty <= 10
    assert fsrs.from_old_schedule(40, 1.3).difficulty > memory.difficulty


# --- States ---


def test_a_new_card_goes_through_its_steps_into_the_reviews() -> None:
    scheduler = Scheduler(Options(steps="1m 10m"), NOON)
    first = scheduler.answer(State(), GOOD)
    assert (first.state, first.step, first.due) == (LEARNING, 1, NOON + 10 * MINUTE)
    again = scheduler.answer(first, AGAIN)
    assert (again.state, again.step, again.due) == (LEARNING, 0, NOON + MINUTE)
    assert scheduler.answer(State(), HARD).due == NOON + 5.5 * MINUTE  # Between "Again" and "Good".
    done = scheduler.answer(first, GOOD)
    assert done.state == REVIEW and done.reps == 2 and done.lapses == 0
    assert done.due == start_of(day_of(NOON) + done.days) and done.days >= 1
    easy = scheduler.answer(State(), EASY)
    assert easy.state == REVIEW and easy.days > done.days


def test_a_forgotten_card_is_learned_again() -> None:
    known = State(REVIEW, NOON, days=30, memory=Memory(30, 5), last=NOON - 30 * 86400, reps=5)
    scheduler = Scheduler(Options(again_steps="10m"), NOON)
    forgotten = scheduler.answer(known, AGAIN)
    assert (forgotten.state, forgotten.lapses, forgotten.due) == (RELEARNING, 1, NOON + 10 * MINUTE)
    assert forgotten.memory is not None and forgotten.memory.stability < 30
    back = scheduler.answer(forgotten, GOOD)
    assert back.state == REVIEW and 1 <= back.days < 30 and back.lapses == 1
    at_once = Scheduler(Options(again_steps=""), NOON).answer(known, AGAIN)
    assert at_once.state == REVIEW and at_once.lapses == 1


@pytest.mark.parametrize("seed", range(40))
def test_a_better_answer_never_gives_a_shorter_pause(seed: int) -> None:
    known = State(REVIEW, NOON, days=20, memory=Memory(20 + seed, 5), last=NOON - 20 * 86400, reps=seed)
    scheduler = Scheduler(Options(), NOON, seed)
    days = [scheduler.answer(known, rating).days for rating in (HARD, GOOD, EASY)]
    assert days == sorted(days)
    assert scheduler.answer(known, GOOD) == scheduler.answer(known, GOOD)  # Always the same.


def test_cards_that_were_learned_together_spread_out() -> None:
    known = State(REVIEW, NOON, days=40, memory=Memory(40, 5), last=NOON - 40 * 86400, reps=3)
    days = {Scheduler(Options(), NOON, seed).answer(known, GOOD).days for seed in range(50)}
    assert len(days) > 5
    assert (
        max(Scheduler(Options(longest=50), NOON, seed).answer(known, EASY).days for seed in range(50)) <= 50
    )


def test_a_study_day_begins_at_four_in_the_morning() -> None:
    late, early = datetime(2026, 3, 11, 3, 59).timestamp(), datetime(2026, 3, 11, 4, 0).timestamp()
    assert day_of(NOON) == day_of(late) == day_of(early) - 1
    assert start_of(day_of(early)) == early


@pytest.mark.parametrize("text", ["soon", "0m", "-1m", "31d", "1m " * 11, "9" * 9, "1m;10m"])
def test_steps_that_make_no_sense_are_refused(text: str) -> None:
    with pytest.raises(Problem):
        read_steps(text)


def test_steps() -> None:
    assert read_steps("1m, 10 2h 1d") == (60, 600, 7200, 86400)
    assert read_steps("") == ()


@pytest.mark.parametrize(
    "data",
    [{"new": -1}, {"new": "5"}, {"new": True}, {"retention": 99}, {"steps": "x"}, {"other": 1}, [], None,
     {"longest": 0}, {"bury": 1}],
)  # fmt: skip
def test_options_that_make_no_sense_are_refused(data: object) -> None:
    with pytest.raises(Problem):
        Options.read(data)


# --- Studying ---


def test_a_whole_card_from_new_to_review(cards: CardsAddon, deck: int, clock: Clock) -> None:
    add(cards, deck, "sun")
    card = show(cards, deck)
    assert card["state"] == "new" and card["waits"][:3] == ["1 min", "6 min", "10 min"]
    answer(cards, deck, GOOD)
    # Nothing else is left, so a card that is due soon comes at once.
    assert show(cards, deck)["state"] == "learning"
    answer(cards, deck, GOOD)
    done = cards.study.next(deck)
    assert done["card"] is None and done["counts"] == {"new": 0, "learning": 0, "review": 0}
    clock.tomorrow(4)
    assert show(cards, deck)["state"] == "review"
    assert cards.study.next(deck)["counts"]["review"] == 1


def test_a_learning_card_waits_while_there_are_others(cards: CardsAddon, deck: int, clock: Clock) -> None:
    one, two = add(cards, deck, "one", "two")
    first = answer(cards, deck, GOOD)
    assert show(cards, deck)["id"] != first
    clock.now += 11 * MINUTE
    assert show(cards, deck)["id"] == first  # Now it is due, and comes before new ones.
    assert one != two


def test_the_end_says_when_it_goes_on(cards: CardsAddon, deck: int, clock: Clock) -> None:
    cards.decks.set_options(deck, {"steps": "60m 90m", "new": 1})
    add(cards, deck, "one", "two")
    answer(cards, deck, AGAIN)
    later = cards.study.next(deck)["later"]
    assert later["wait"] == 3600 and later["new"] == 1


def test_limits_hold_for_a_day_and_for_the_decks_inside(cards: CardsAddon, clock: Clock) -> None:
    outer = cards.decks.create("Language")
    inner = cards.decks.create("Language::Verbs")
    cards.decks.set_options(outer, {"new": 3})
    cards.decks.set_options(inner, {"new": 2})
    add(cards, inner, "a", "b", "c", "d")
    add(cards, outer, "e", "f", "g", "h")

    def fresh() -> dict[str, int]:
        return {deck["name"]: deck["new"] for deck in cards.study.overview()["decks"]}

    assert fresh() == {"Language": 3, "Language::Verbs": 2}
    for _ in range(2):
        answer(cards, inner, EASY)
    assert fresh() == {"Language": 1, "Language::Verbs": 0}
    assert cards.study.next(inner)["card"] is None
    answer(cards, outer, EASY)
    assert cards.study.next(outer)["card"] is None
    clock.tomorrow()
    assert fresh() == {"Language": 3, "Language::Verbs": 2}


def test_the_limit_of_reviews(cards: CardsAddon, deck: int, clock: Clock) -> None:
    cards.decks.set_options(deck, {"reviews": 2, "steps": "", "bury": False})
    add(cards, deck, "a", "b", "c")
    for _ in range(3):
        answer(cards, deck, GOOD)
    clock.tomorrow(20)
    assert cards.study.next(deck)["counts"]["review"] == 2
    answer(cards, deck, EASY)
    answer(cards, deck, EASY)
    assert cards.study.next(deck)["card"] is None


def test_new_cards_come_between_the_reviews(cards: CardsAddon, deck: int, clock: Clock) -> None:
    cards.decks.set_options(deck, {"steps": ""})
    add(cards, deck, *"abcdef")
    for _ in range(6):
        answer(cards, deck, GOOD)
    clock.tomorrow(20)
    add(cards, deck, "x", "y")
    seen = []
    while card := cards.study.next(deck)["card"]:
        seen.append(card["state"])
        cards.study.answer(card["id"], card["revision"], EASY, 0)
    assert sorted(seen) == ["new"] * 2 + ["review"] * 6
    assert seen[0] == "review" and "new" in seen[1:6]


def test_the_other_side_of_a_card_waits_until_tomorrow(cards: CardsAddon, deck: int, clock: Clock) -> None:
    add(cards, deck, "sun", kind=2)
    assert cards.study.next(deck)["counts"]["new"] == 2
    answer(cards, deck, EASY)
    assert cards.study.next(deck)["card"] is None
    clock.tomorrow()
    assert show(cards, deck)["state"] == "new"


def test_an_answer_counts_only_once(cards: CardsAddon, deck: int) -> None:
    """Two devices show the same card. The second answer must not count."""
    add(cards, deck, "sun")
    card = show(cards, deck)
    cards.study.answer(card["id"], card["revision"], GOOD, 0)
    before = everything(cards)
    with pytest.raises(Problem) as caught:
        cards.study.answer(card["id"], card["revision"], AGAIN, 0)
    assert caught.value.code == "changed" and everything(cards) == before
    for rating in (0, 5, -1):
        with pytest.raises(Problem):
            cards.study.answer(card["id"], card["revision"] + 1, rating, 0)


# --- Taking back ---


@pytest.mark.parametrize("rating", [AGAIN, HARD, GOOD, EASY])
def test_undo_restores_everything(cards: CardsAddon, deck: int, clock: Clock, rating: int) -> None:
    cards.decks.set_options(deck, {"leech": 1, "leech_stops": True, "steps": ""})
    add(cards, deck, "sun", kind=2, tags="sky")
    answer(cards, deck, GOOD)
    clock.tomorrow(9)
    states = [everything(cards)]
    card = answer(cards, deck, rating)
    assert everything(cards) != states[0]
    assert cards.study.undo() == {"card": card, "deck": deck}
    assert everything(cards) == states[0]
    assert cards.study.next(deck, card)["card"]["id"] == card  # The same card comes back.


def test_undo_goes_back_step_by_step(cards: CardsAddon, deck: int) -> None:
    add(cards, deck, "a", "b", "c")
    states = []
    for rating in (GOOD, AGAIN, EASY, HARD, GOOD):
        states.append(everything(cards))
        answer(cards, deck, rating)
    for before in reversed(states):
        cards.study.undo()
        assert everything(cards) == before
    with pytest.raises(Problem):
        cards.study.undo()


def test_undo_does_not_skip_a_change_between_two_answers(cards: CardsAddon, deck: int) -> None:
    add(cards, deck, "sun")
    card = answer(cards, deck, GOOD)
    cards.browser.change("reset", {"ids": [card]})
    answer(cards, deck, GOOD)
    cards.study.undo()
    with pytest.raises(Problem):
        cards.study.undo()


def test_undo_never_overwrites_a_later_change(cards: CardsAddon, deck: int) -> None:
    add(cards, deck, "sun")
    card = answer(cards, deck, GOOD)
    cards.browser.change("reset", {"ids": [card]})
    before = everything(cards)
    with pytest.raises(Problem):
        cards.study.undo()
    assert everything(cards) == before


def test_only_the_newest_answers_can_be_taken_back(
    cards: CardsAddon, deck: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.addons.cards.study.UNDO_STEPS", 2)
    add(cards, deck, *"abcd")
    for _ in range(4):
        answer(cards, deck, EASY)
    cards.study.undo()
    cards.study.undo()
    assert not cards.study.can_undo()


# --- Difficult cards ---


def test_a_card_that_is_forgotten_often_gets_a_tag(cards: CardsAddon, deck: int, clock: Clock) -> None:
    cards.decks.set_options(deck, {"leech": 2, "leech_stops": True, "again_steps": "", "steps": ""})
    (note,) = add(cards, deck, "sun", tags="sky")
    answer(cards, deck, GOOD)
    found = []
    for _ in range(2):
        clock.tomorrow(5)
        card = show(cards, deck)
        found.append(cards.study.answer(card["id"], card["revision"], AGAIN, 0))
    assert found == [{"leech": False, "stopped": False}, {"leech": True, "stopped": True}]
    assert cards.notes.for_editing(note)["tags"] == ["leech", "sky"]
    clock.tomorrow(50)
    assert cards.study.next(deck)["card"] is None


def test_the_warning_comes_again_after_half_as_many() -> None:
    scheduler = Scheduler(Options(leech=8), NOON)
    found = [
        lapses
        for lapses in range(1, 20)
        if scheduler.is_leech(State(lapses=lapses - 1), State(lapses=lapses))
    ]
    assert found == [8, 12, 16]
    assert not Scheduler(Options(leech=0), NOON).is_leech(State(lapses=7), State(lapses=8))


# --- Statistics ---


def test_statistics(cards: CardsAddon, deck: int, clock: Clock) -> None:
    cards.decks.set_options(deck, {"steps": "", "again_steps": ""})
    other = cards.decks.create("Other")
    add(cards, other, "z")
    add(cards, deck, "a", "b")
    answer(cards, deck, GOOD, 2000)
    clock.tomorrow()
    answer(cards, deck, GOOD, 3000)
    found = cards.stats.read()
    assert (found["streak"], found["longest"], found["answers"], found["seconds"]) == (2, 2, 2, 5)
    assert found["days"][-2:] == [1, 1] and found["today_answers"] == 1
    clock.tomorrow()
    assert cards.stats.read()["streak"] == 2  # Today is not over yet.
    clock.tomorrow()
    assert cards.stats.read()["streak"] == 0 and cards.stats.read()["longest"] == 2
    clock.tomorrow(10)
    answer(cards, deck, AGAIN)
    answer(cards, deck, GOOD)
    found = cards.stats.read(deck)
    assert found["retention"]["all"] == 50.0 and found["retention"]["reviews"] == 2
    assert found["cards"]["total"] == 2 and cards.stats.read()["cards"] == found["cards"] | {
        "total": 3,
        "new": 1,
    }
    assert sum(found["forecast"]) == 2 and len(found["forecast"]) == 30
    figures = cards.figures()
    assert figures and figures.columns and len(figures.columns.points) == 30
    assert [number.value for number in figures.numbers[1:]] == ["2 days", "50 %", "4"]


def test_nothing_was_learned_yet(cards: CardsAddon) -> None:
    found = cards.stats.read()
    assert found["streak"] == 0 and found["retention"]["all"] is None and found["cards"]["total"] == 0


def test_waits_are_written_for_people() -> None:
    scheduler = Scheduler(Options(), NOON)
    review = State(REVIEW)
    texts = [scheduler.wait_text(replace(review, days=days)) for days in (1, 12, 30, 76, 365, 900)]
    assert texts == ["1 day", "12 days", "1 month", "2.5 months", "1 year", "2.5 years"]
    assert scheduler.wait_text(State(NEW, NOON + 7200)) == "2 h"
