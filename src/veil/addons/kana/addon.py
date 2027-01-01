# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kana: learn Japanese, from the first character to reading whole texts."""

from __future__ import annotations

import base64
import binascii
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, replace
from datetime import date
from typing import TYPE_CHECKING, Any

from veil.addons.kana.about import STREAK, AboutKana
from veil.addons.kana.progress import STRONG, Progress
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.figures import Details, Figures, Number, Part, Ranking
from veil.core.finding import Found, Query
from veil.core.glances import Glance
from veil.core.i18n import many, number_text, t
from veil.core.learning import MAX_PICTURE, StudyCard
from veil.core.notifications.notes import Note, Reminder
from veil.core.routes import Call, Reply, Route
from veil.core.times import DAYS, EVERY_DAY, check_time, next_time, read_time

if TYPE_CHECKING:
    from veil.addons.kana.walked import Walk

MAX_SENT = 40  # Characters in one request. The page sends more in parts, so it can show how far it is.
MAX_BODY = MAX_SENT * (MAX_PICTURE * 4 // 3 + 100) + 10_000


class KanaAddon(AboutKana, Addon):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        self.progress = Progress(context.database, clock)
        context.settings.checks["remind_at"] = check_time
        context.settings.on_change.append(self._setting_changed)

    # --- The daily reminder ---

    def _setting_changed(self, name: str) -> None:
        if name in {"remind_at", "remind_days"}:
            self.plan_reminders(self._clock())

    def plan_reminders(self, now: float) -> None:
        at = read_time(self.context.settings.get("remind_at")) or (19, 0)
        on = DAYS.get(self.context.settings.get("remind_days"), DAYS[EVERY_DAY])
        self.context.remind(Reminder(STREAK, t("Time for a few characters"), t("Five are enough for today."), key=STREAK, at=next_time(now, at, on)))  # fmt: skip

    def reminder_due(self, reminder: Reminder) -> Note | None:
        """Whoever has practised today already is not disturbed."""
        self.plan_reminders(self._clock())
        days, done = self.progress.streak()
        if done:
            return None
        said = [many(days, "You practised yesterday. Five characters keep it going.", "You practised on {n} days in a row. Five characters keep it going.")] if days else []  # fmt: skip
        if waiting := len(self.progress.due()):
            said.insert(
                0, many(waiting, "{n} character waits for a review.", "{n} characters wait for a review.")
            )
        return replace(
            reminder, text=" ".join(said) or reminder.text, path="practise/review" if waiting else ""
        )

    def glance(self, name: str) -> Glance:
        days, done = self.progress.streak()
        waiting = len(self.progress.due())
        text = t("Done for today") if done else t("Five characters keep it going") if days else t("Five characters are a good start")  # fmt: skip
        if waiting:
            text = many(waiting, "{n} character waits for a review.", "{n} characters wait for a review.")
        return Glance(many(days, "One day in a row", "{n} days in a row") if days else t("Ready when you are"), text, "practise/review" if waiting else "practise")  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        """A character by its sign or its sound, and words by their sound or meaning."""
        from veil.addons.kana.content import KANA, SCRIPTS
        from veil.addons.kana.content import words as all_words
        from veil.addons.kana.vocabulary import all_kanji, entries

        signs = [
            Found(f"{kana.sign} · {kana.romaji}", f"chart/{kana.id}", SCRIPTS[kana.script])
            for kana in KANA.values()
            if query.text.strip() == kana.sign or query.words[0] in kana.answers
        ]
        words = [
            Found(f"{word.kana} · {word.romaji}", f"words/{word.romaji}", word.meaning)
            for word in all_words()
            if query.fits(word.kana, word.romaji, word.meaning)
        ]
        words += [
            Found(f"{entry.text} · {entry.reading}", f"library/{entry.text}", entry.meaning)
            for entry in entries().values()
            if query.fits(entry.text, entry.reading, entry.romaji, entry.meaning)
        ]
        words += [
            Found(kanji.sign, f"library/{kanji.sign}", kanji.meaning)
            for kanji in all_kanji().values()
            if query.text.strip() == kanji.sign or query.fits(kanji.meaning)
        ]
        return [*signs, *sorted(words, key=lambda word: query.words[0] not in word.text.casefold().split())]

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        if measure == "points":
            return self._walk().points(first, last)
        return self.progress.daily(measure, first, last)

    def insight(self, first: date, last: date) -> Details:
        numbers = [Number(t("Streak in days"), number_text(self.progress.streak()[0]))]
        if best := self.progress.speed()["best"]:
            numbers.append(Number(t("Fastest typing, characters in a minute"), number_text(round(best))))
        return Details(
            numbers,
            (Ranking(t("Characters you know well"), self._mastered()),),
            {"right": self.progress.right(first, last)},
        )

    def _mastered(self) -> list[Part]:
        """How much of each script somebody knows well."""
        from veil.addons.kana.content import HIRAGANA, KANA, KATAKANA

        known = self.progress.all()
        parts = []
        for script, name in ((HIRAGANA, t("Hiragana")), (KATAKANA, t("Katakana"))):
            all_ = [kana for kana, info in KANA.items() if info.script == script]
            strong = sum(kana in known and known[kana]["score"] >= STRONG for kana in all_)
            parts.append(
                Part(name, strong / len(all_), t("{done} of {all} mastered", done=strong, all=len(all_)))
            )
        return parts

    def figures(self) -> Figures | None:
        known = self.progress.all()
        if not known:
            return None
        seen, right = (sum(entry[name] for entry in known.values()) for name in ("seen", "correct"))
        return Figures(
            (Number(t("Total answers"), f"{seen:,}"), Number(t("Right answers"), f"{100 * right // max(1, seen)} %")), parts=self._mastered()
        )  # fmt: skip

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "content", self._content),
            Route("GET", "state", lambda call: self._state()),
            Route("POST", "answer", self._answer),
            Route("POST", "practised", self._practised),
            Route("POST", "lesson", self._lesson),
            Route("POST", "open", self._open),
            Route("POST", "prefs", self._prefs),
            Route("POST", "reset", self._reset),
            Route("POST", "cards", self._cards, max_body=MAX_BODY),
        )

    def _walk(self) -> Walk:
        from veil.addons.kana.walked import Walk

        return Walk(self.progress)

    def _content(self, call: Call) -> Reply:
        """Everything there is to learn. It only changes with a new version of Veil."""
        from veil.addons.kana import conjugation, content, grammar, material, path, vocabulary

        parts = (content, material, vocabulary, grammar, conjugation, path)
        return {name: value for part in parts for name, value in part.public().items()}

    def _state(self) -> dict[str, Any]:
        return {
            "progress": self.progress.all(), "weakest": self.progress.weakest(), "mixups": self.progress.mixups(),
            "reviews": self.progress.reviews(), "speed": self.progress.speed(), "prefs": self.progress.prefs(), "keepers": self.context.card_keepers(),
            "walk": self._walk().state(),
        }  # fmt: skip

    def _changed(self) -> dict[str, Any]:
        self.context.tell_pages()
        return self._state()

    def _answer(self, call: Call) -> Reply:
        self.progress.answer(call.data.get("answers"))
        self.context.withdraw_note(STREAK)
        return self._changed()

    def _practised(self, call: Call) -> Reply:
        self.progress.practised(call.data.get("answers"), call.data.get("right"), call.data.get("speed", 0))
        self.context.withdraw_note(STREAK)
        return self._changed()

    def _lesson(self, call: Call) -> Reply:
        """The end of a lesson on the learning path."""
        result = self._walk().finish(call.data.get("lesson"), call.data.get("answers"), call.data.get("kana"))
        self.context.withdraw_note(STREAK)
        return self._changed() | {"result": result}

    def _open(self, call: Call) -> Reply:
        self._walk().open_unit(call.data.get("unit"))
        return self._changed()

    def _prefs(self, call: Call) -> Reply:
        self.progress.set_prefs(call.data.get("prefs"))
        return self._changed()

    def _reset(self, call: Call) -> Reply:
        self.progress.reset()
        return self._changed()

    def _cards(self, call: Call) -> Reply:
        """Give characters, words or sentences to an addon that keeps cards. The pictures were drawn by the page."""
        from veil.addons.kana.cards import cards_for, cards_of_words

        if "words" in call.data:
            return self._keep(
                call.text("to", 50), cards_of_words(call.text("set", 20), call.data["words"], MAX_SENT)
            )
        ids, pictures = call.data.get("ids"), call.data.get("pictures", {})
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SENT or not isinstance(pictures, dict):
            raise Problem(t("Choose between 1 and {most} characters.", most=MAX_SENT))
        drawn = {name: _picture(value) for name, value in pictures.items()}
        decks = cards_for(
            ids, drawn, weak=call.data.get("weak") is True, writing=call.data.get("writing") is True
        )
        return self._keep(call.text("to", 50), decks)

    def _keep(self, keeper: str, decks: dict[str, list[StudyCard]]) -> dict[str, int]:
        kept = {"added": 0, "changed": 0, "same": 0, "own": 0}
        for deck, cards in decks.items():
            done = asdict(self.context.keep_cards(keeper, deck, cards))
            kept = {name: count + done[name] for name, count in kept.items()}
        return kept


def _picture(value: object) -> bytes:
    try:
        data = base64.b64decode(value if isinstance(value, str) else b"!", validate=True)
    except (binascii.Error, ValueError):
        data = b""
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > MAX_PICTURE:
        raise Problem("One of the pictures is not complete.")
    return data
