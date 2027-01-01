# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cards: learn with cards that come back right before they would be forgotten."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.addons.cards.about import DAILY
from veil.addons.cards.given import SharedDecks
from veil.addons.cards.schema import MAX_FIELDS, TIMEOUT
from veil.addons.cards.tools import CardTools
from veil.core.calendar_feeds import DatedItem
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Number, Part, Point, Ranking
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import many, number_text, t
from veil.core.job import JobHandler
from veil.core.learning import KeptCards, StudyCard
from veil.core.notifications.notes import Note, Reminder
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.times import DAYS as WEEKDAYS
from veil.core.times import EVERY_DAY, check_time, next_time, read_time

if TYPE_CHECKING:
    from veil.addons.cards.browse import CardBrowser
    from veil.addons.cards.decks import Decks
    from veil.addons.cards.desk import Desk
    from veil.addons.cards.exporting import Exporter
    from veil.addons.cards.importing import Importer
    from veil.addons.cards.media import MediaStore
    from veil.addons.cards.notes import Notes
    from veil.addons.cards.stats import Stats
    from veil.addons.cards.study import Study

MAX_NOTE_BODY = 1024 * 1024
MAX_FILES = 20  # For one card at once.
DAYS = 30  # In the statistics.


TABLES = (".csv", ".tsv", ".txt")  # The same as in tables.py, which is only loaded when somebody needs it.


class CardsAddon(SharedDecks, CardTools):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        # Without its row, a missing picture can be added again.
        for row in database.read("SELECT id FROM cards_media"):
            if not (storage / row["id"]).is_file():
                database.write("DELETE FROM cards_media WHERE id = ?", row["id"])

    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        self._lock = threading.Lock()
        self._desk: Desk | None = None
        context.settings.checks["remind_at"] = check_time
        context.settings.on_change.append(self._setting_changed)

    def _parts(self) -> Desk:
        """Load everything at the first use. The parts have locks of their own, so there is only one of each."""
        with self._lock:
            if self._desk is None:
                from veil.addons.cards.desk import Desk

                self._desk = Desk(self.context, self._clock)
            return self._desk

    @property
    def media(self) -> MediaStore:
        return self._parts().media

    @property
    def decks(self) -> Decks:
        return self._parts().decks

    @property
    def notes(self) -> Notes:
        return self._parts().notes

    @property
    def study(self) -> Study:
        return self._parts().study

    @property
    def browser(self) -> CardBrowser:
        return self._parts().browser

    @property
    def stats(self) -> Stats:
        return self._parts().stats

    @property
    def importer(self) -> Importer:
        return self._parts().importer

    @property
    def exporter(self) -> Exporter:
        return self._parts().exporter

    def _waiting(self) -> int:
        due = self.study.due()
        return due.new + due.learning + due.review

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return self.stats.daily(measure, first, last)

    def insight(self, first: date, last: date) -> Details:
        found, kept = self.stats.read(), self.stats.kept(first, last)
        cards = found["cards"]
        stages = [(t("Known well"), cards["mature"]), (t("Known for a short time"), cards["young"]), (t("Being learned"), cards["learning"]), (t("New"), cards["new"])]  # fmt: skip
        return Details(
            (Number(t("Streak in days"), number_text(found["streak"])), Number(t("Total cards"), number_text(cards["total"]))),
            (Ranking(t("Your cards now"), [Part(name, count / max(1, cards["total"]), number_text(count)) for name, count in stages if count]),),
            {"remembered": kept},
        )  # fmt: skip

    def figures(self) -> Figures | None:
        from veil.addons.cards.schedule import days_text

        found = self.stats.read()
        if not found["answers"]:
            return None
        retention = found["retention"]["all"]
        last = date.fromisoformat(found["today"])
        recent = found["days"][-DAYS:]
        return Figures(
            (
                Number(t("Streak in days"), str(found["streak"])),
                Number(t("Longest streak"), days_text(found["longest"])),
                Number(t("Remembered in the last 30 days"), t("Nothing to say yet") if retention is None else f"{retention:.0f} %"),
                Number(t("Total answers"), f"{found['answers']:,}"),
            ),
            Columns(t("Answers on each day"), [
                Point((last - timedelta(days=len(recent) - 1 - index)).isoformat(), count) for index, count in enumerate(recent)
            ], "answers"),
        )  # fmt: skip

    def glance(self, name: str) -> Glance | None:
        """The cards that are waiting now."""
        count = self._waiting()
        if not count:
            return Glance(t("All done"), t("Nothing to learn right now"))
        return Glance(many(count, "{n} card", "{n} cards"), t("Ready to learn"))

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        days = self.stats.due_days(first.toordinal(), last.toordinal())
        return [DatedItem(many(count, "{n} card to learn", "{n} cards to learn"), date.fromordinal(day), icon="layers") for day, count in sorted(days.items())]  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        """Decks first, and then cards. Several cards of one note are one result."""
        decks = [
            Found(deck.name.replace("::", " › "), f"browse/{deck.id}", t("Deck"), "layers")
            for deck in self.decks.all()
            if query.fits(deck.name)
        ]
        cards = {
            row["note"]: Found(
                row["title"], f"edit/{row['note']}", row["deck"].replace("::", " › "), "square"
            )
            for row in self.browser.find({"search": " ".join(query.words)}, 0)["items"]
        }
        return [*best_first(decks, query)[:3], *best_first(cards.values(), query)]

    # --- The daily reminder ---

    def _setting_changed(self, name: str) -> None:
        if name in {"remind_at", "remind_days"}:
            self.plan_reminders(self._clock())

    def plan_reminders(self, now: float) -> None:
        at = read_time(self.context.settings.get("remind_at")) or (19, 0)
        on = WEEKDAYS.get(self.context.settings.get("remind_days"), WEEKDAYS[EVERY_DAY])
        self.context.remind(Reminder(DAILY, t("Time to learn"), t("Cards are waiting."), key=DAILY, at=next_time(now, at, on)))  # fmt: skip

    def reminder_due(self, reminder: Reminder) -> Note | None:
        """The cards are only counted now. If there are none, nobody is disturbed."""
        self.plan_reminders(self._clock())
        due = self.study.due()
        again = due.learning + due.review
        count = again + due.new
        if count < max(1, int(self.context.settings.get("remind_least"))):
            return None
        said = [many(count, "{n} card is waiting.", "{n} cards are waiting.")]
        if again and due.new:
            said = [
                t(
                    "{all} cards are waiting: {again} to repeat and {new} new.",
                    all=count,
                    again=again,
                    new=due.new,
                )
            ]
        if minutes := self.study.minutes_for(count):
            said.append(many(minutes, "That takes about {n} minute.", "That takes about {n} minutes."))
        return replace(reminder, text=" ".join(said))

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "overview", lambda call: self.study.overview()),
            Route("GET", "next/{id}", self._next),
            Route("POST", "answer", self._changing(self._answer)),
            Route("POST", "undo", self._changing(lambda call: self.study.undo())),
            Route("POST", "check", lambda call: self.study.check(_id(call.data), call.text("typed", 2000))),
            Route(
                "POST",
                "deck",
                self._changing(lambda call: {"id": self.decks.create(call.text("name", 2000))}),
            ),
            Route("POST", "pin", self._changing(self._pin)),
            Route(
                "GET",
                "deck-tags",
                lambda call: {"tags": {str(deck): tags for deck, tags in self.decks.tags().items()}},
            ),
            Route("GET", "starters", self._starters),
            Route("POST", "starter", self._add_starter),
            Route("POST", "rename", self._changing(self._rename)),
            Route("POST", "delete", self._changing(self._delete)),
            Route("GET", "options/{id}", lambda call: self.decks.options_of(_id(call.params))),
            Route("POST", "options", self._changing(self._options)),
            Route("GET", "kinds", self._kinds),
            Route("GET", "note/{id}", lambda call: self.notes.for_editing(_id(call.params))),
            Route("POST", "preview", self._preview, max_body=MAX_NOTE_BODY),
            Route("POST", "add", self._changing(self._add), max_body=MAX_NOTE_BODY),
            Route("POST", "change", self._changing(self._change), max_body=MAX_NOTE_BODY),
            Route("GET", "find", self._find),
            Route("GET", "card/{id}", lambda call: self.notes.show(self.notes.sides_of(_id(call.params)))),
            Route("POST", "chosen", self._changing(self._chosen)),
            Route("GET", "stats", lambda call: self.stats.read(max(0, call.number("deck", 0)))),
            Route("GET", "media/{id}", self._media),
            Route("POST", "media", self._add_media),
            Route("POST", "import", self._import),
            Route("POST", "export", self._export),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "import": JobHandler(self._run_import, timeout=TIMEOUT * 2, max_bytes=16 * 1024**3),
            "export": JobHandler(
                lambda job, params: self.exporter.run(job, params), timeout=TIMEOUT, max_bytes=16 * 1024**3
            ),
        }

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        """After a change, the pages on other devices show the new state."""

        def handle(call: Call) -> Reply:
            reply = handler(call)
            self.context.tell_pages()
            return reply

        return handle

    # --- Learning ---

    def _next(self, call: Call) -> Reply:
        reply = self.study.next(_id(call.params), max(0, call.number("card", 0)))
        if reply["card"] is None and not self._waiting():
            self.context.withdraw_note(DAILY)
        return reply

    def _answer(self, call: Call) -> Reply:
        return self.study.answer(
            _id(call.data), call.number("revision", -1), call.number("rating", 0), call.number("took", 0)
        )

    # --- Decks ---

    def _rename(self, call: Call) -> Reply:
        self.decks.rename(_id(call.data), call.text("name", 2000))
        return {}

    def _pin(self, call: Call) -> Reply:
        self.decks.pin(_id(call.data), call.data.get("pinned") is True)
        return {}

    def _starters(self, call: Call) -> Reply:
        """The small decks that come with Veil, and which of them are here."""
        from veil.addons.cards.starters import starters

        def here(name: str) -> bool:
            guid = f"starter-{name}:"  # The guids of these cards begin like this, see Receiver.keep.
            return bool(self.context.database.read("SELECT 1 FROM cards_notes WHERE guid > ? AND guid < ? LIMIT 1", guid, guid[:-1] + ";"))  # fmt: skip

        return {"items": [{"id": one.id, "name": one.name, "text": one.text, "icon": one.icon, "cards": len(one.cards()), "here": here(one.id)} for one in starters()]}  # fmt: skip

    def _add_starter(self, call: Call) -> Reply:
        from veil.addons.cards.starters import starters

        for one in starters():
            if one.id == call.text("id", 50):
                kept = self.keep_cards(f"starter-{one.id}", one.name, one.cards())
                return {"name": one.name, "cards": kept.added}
        raise Problem("Not found.", status=404)

    def _delete(self, call: Call) -> Reply:
        count = self.decks.delete(_id(call.data))
        self.media.tidy()
        return {"cards": count}

    def _options(self, call: Call) -> Reply:
        self.decks.set_options(_id(call.data), call.data.get("options"))
        return {}

    # --- Cards ---

    def _kinds(self, call: Call) -> Reply:
        """Everything that the page needs for a new card."""
        return {
            "kinds": [model.public() for model in self.notes.models() if model.own],
            "tags": self.notes.tags()[:1000],
        }

    def _preview(self, call: Call) -> Reply:
        return {"cards": self.notes.preview(_id(call.data, "kind"), _fields(call))}

    def _add(self, call: Call) -> Reply:
        return self.notes.add(
            _id(call.data, "kind"), _id(call.data, "deck"), _fields(call), call.data.get("tags") or ""
        )

    def _change(self, call: Call) -> Reply:
        return self.notes.change(
            _id(call.data), _fields(call), call.data.get("tags") or "", remove=call.data.get("remove") is True
        )

    def _find(self, call: Call) -> Reply:
        names = ("deck", "state", "tag", "search", "order")
        return self.browser.find({name: call.text(name) for name in names}, call.number("start", 0))

    def _chosen(self, call: Call) -> Reply:
        action = call.text("action", 20)
        count = self.browser.change(action, call.data)
        if action == "delete":
            self.media.tidy()
        return {"count": count}

    # --- Pictures and sound ---

    def _media(self, call: Call) -> Reply:
        path, media_type = self.media.path(call.params["id"])
        return FileReply(path, media_type, immutable=True)

    def _add_media(self, call: Call) -> Reply:
        """Keep a copy of files that the user chose. The card then names them."""
        files = self.context.inputs.open_all(call.data.get("files"), ("image", "audio"))
        if len(files) > MAX_FILES:
            raise Problem(t("Choose up to {most} files at once.", most=MAX_FILES))
        self.media.tidy()
        return {
            "files": [{"name": self.media.add(file.path, file.name)[0], "kind": file.kind} for file in files]
        }

    # --- Packages ---

    def _import(self, call: Call) -> Reply:
        (file, *_) = self.context.inputs.open_all(call.data.get("files"), ("deck", "text"))
        if file.kind == "text" and not file.name.lower().endswith(TABLES):
            raise Problem("Veil takes packages from Anki, and tables that end with .csv or .tsv.")
        params = {"ref": file.ref, "progress": call.data.get("progress") is True}
        return {
            "job": self.context.submit(
                "import", params, title=t("Import “{name}”", name=file.name[:100])
            ).snapshot()
        }

    def keep_cards(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        kept = self._parts().receiver.keep(source, deck, cards)
        self.context.tell_pages()
        return kept

    def _run_import(self, job: Any, params: dict[str, Any]) -> dict[str, Any]:
        self.media.tidy()
        try:
            file = self.context.inputs.open(params["ref"])
            if file.kind == "text":
                return self._parts().tables.take(job, file.path, file.name)
            return self.importer.run(job, params)
        finally:
            self.context.tell_pages()

    def _export(self, call: Call) -> Reply:
        deck = max(0, call.number("deck", 0))
        name = self.decks.get(deck).name if deck else t("all cards")
        params = {
            "deck": deck, "progress": call.data.get("progress") is True, "media": call.data.get("media") is not False,
            "to": call.text("to", 50),
        }  # fmt: skip
        return {
            "job": self.context.submit("export", params, title=t("Export {name}", name=name[:100])).snapshot()
        }


def _id(data: Mapping[str, Any], name: str = "id") -> int:
    """Read a number of the database. Anything else cannot exist."""
    value = data.get(name)
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        return int(value)
    return value if type(value) is int and 0 < value < 10**15 else 0


def _fields(call: Call) -> list[str]:
    fields = call.data.get("fields")
    if (
        not isinstance(fields, list)
        or len(fields) > MAX_FIELDS
        or not all(isinstance(text, str) for text in fields)
    ):
        raise Problem("Veil could not read this card.")
    return fields
