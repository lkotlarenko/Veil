# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes cards as a package that every version of Anki can open."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from veil.addons.cards import markdown
from veil.addons.cards.content import Media, build, plain
from veil.addons.cards.content import to_html as as_html
from veil.addons.cards.decks import Decks
from veil.addons.cards.media import MediaStore, key_of
from veil.addons.cards.notes import Notes
from veil.addons.cards.schedule import LEARNING, NEW, RELEARNING, REVIEW, State, day_of, start_of
from veil.addons.cards.schema import CLOZE, Model
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.zipping import safe_name
from veil.security.paths import open_regular

PAGE = 500
CHUNK = 1024 * 1024
STORED = {"image/bmp", "audio/wav"}  # Everything else is packed already.
STYLE = ".card { font-family: arial; font-size: 20px; text-align: center; }\n.cloze { font-weight: bold; color: blue; }"
_TABLES = (
    "CREATE TABLE col (id integer PRIMARY KEY, crt integer NOT NULL, mod integer NOT NULL, scm integer NOT NULL,"
    " ver integer NOT NULL, dty integer NOT NULL, usn integer NOT NULL, ls integer NOT NULL, conf text NOT NULL,"
    " models text NOT NULL, decks text NOT NULL, dconf text NOT NULL, tags text NOT NULL)",
    "CREATE TABLE notes (id integer PRIMARY KEY, guid text NOT NULL, mid integer NOT NULL, mod integer NOT NULL,"
    " usn integer NOT NULL, tags text NOT NULL, flds text NOT NULL, sfld integer NOT NULL, csum integer NOT NULL,"
    " flags integer NOT NULL, data text NOT NULL)",
    "CREATE TABLE cards (id integer PRIMARY KEY, nid integer NOT NULL, did integer NOT NULL, ord integer NOT NULL,"
    " mod integer NOT NULL, usn integer NOT NULL, type integer NOT NULL, queue integer NOT NULL,"
    " due integer NOT NULL, ivl integer NOT NULL, factor integer NOT NULL, reps integer NOT NULL,"
    " lapses integer NOT NULL, left integer NOT NULL, odue integer NOT NULL, odid integer NOT NULL,"
    " flags integer NOT NULL, data text NOT NULL)",
    "CREATE TABLE revlog (id integer PRIMARY KEY, cid integer NOT NULL, usn integer NOT NULL, ease integer NOT NULL,"
    " ivl integer NOT NULL, lastIvl integer NOT NULL, factor integer NOT NULL, time integer NOT NULL,"
    " type integer NOT NULL)",
    "CREATE TABLE graves (usn integer NOT NULL, oid integer NOT NULL, type integer NOT NULL)",
    "CREATE INDEX ix_notes_usn ON notes (usn)",
    "CREATE INDEX ix_cards_usn ON cards (usn)",
    "CREATE INDEX ix_revlog_usn ON revlog (usn)",
    "CREATE INDEX ix_cards_nid ON cards (nid)",
    "CREATE INDEX ix_cards_sched ON cards (did, queue, due)",
    "CREATE INDEX ix_revlog_cid ON revlog (cid)",
    "CREATE INDEX ix_notes_csum ON notes (csum)",
)
_DECK = {"mod": 0, "usn": 0, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0],
         "collapsed": False, "browserCollapsed": False, "desc": "", "dyn": 0, "conf": 1, "extendNew": 0,
         "extendRev": 0}  # fmt: skip
_OPTIONS = {
    "id": 1, "mod": 0, "name": "Default", "usn": 0, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True,
    "new": {"bury": True, "delays": [1, 10], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20},
    "rev": {"bury": True, "ease4": 1.3, "ivlFct": 1, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2},
    "lapse": {"delays": [10], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0}, "dyn": False,
}  # fmt: skip


class Exporter:
    def __init__(
        self,
        context: AddonContext,
        decks: Decks,
        notes: Notes,
        media: MediaStore,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._context = context
        self._database = context.database
        self._decks = decks
        self._notes = notes
        self._media = media
        self._clock = clock

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return _Package(
            job, params, self._context, self._decks, self._notes, self._media, self._clock()
        ).make()


class _Package:
    """One package while it is written."""

    def __init__(self, job: Job, params: dict[str, Any], context: AddonContext, decks: Decks, notes: Notes,
                 media: MediaStore, now: float) -> None:  # fmt: skip
        self._job = job
        self._context = context
        self._database = context.database
        self._media = media
        self._now = now
        self._progress = bool(params["progress"])
        self._with_media = bool(params["media"])
        self._to = str(params["to"])
        chosen = int(params["deck"])
        self._decks = decks.family(chosen) if chosen else decks.all()
        self._name = self._decks[0].name.replace("::", " - ") if chosen else t("All cards")
        self._models = {model.id: model for model in notes.models()}
        self._created = start_of(day_of(now))
        self._base = int(now * 1000)  # Anki takes times in milliseconds as ids.
        self._used_media: dict[str, str] = {}  # Name in the cards, and id.

    def make(self) -> dict[str, Any]:
        marks = ", ".join("?" * len(self._decks))
        ids = [deck.id for deck in self._decks]
        total = self._database.read(
            f"SELECT COUNT(DISTINCT note) AS n FROM cards_cards WHERE deck IN ({marks})", *ids  # noqa: S608
        )[0]["n"]  # fmt: skip
        if not total:
            raise Problem("There are no cards to export yet.")
        self._job.progress(done=0, total=total, current="Cards")
        path = self._job.folder / "collection.anki2"
        base = sqlite3.connect(path, isolation_level=None)
        try:
            base.execute("PRAGMA journal_mode = OFF")
            for statement in _TABLES:
                base.execute(statement)
            base.execute("BEGIN")
            counts = self._write(base, marks, ids)
            base.execute("COMMIT")
        finally:
            base.close()
        self._job.check(path.stat().st_size)
        name = f"{safe_name(self._name, 'Cards')}.apkg"
        self._pack(path, self._job.folder / "unfinished.zip")
        (self._job.folder / "unfinished.zip").replace(self._job.folder / name)
        path.unlink()
        if self._to:
            kept = self._context.inputs.keep(self._to, name, self._job.folder / name)
            (self._job.folder / name).unlink()
            return {**counts, "media": len(self._used_media), "name": kept, "to": self._to}
        self._job.file = name
        return {**counts, "media": len(self._used_media), "name": name, "to": ""}

    # --- The database of the package ---

    def _write(self, base: sqlite3.Connection, marks: str, ids: list[int]) -> dict[str, int]:
        last = done = cards = reviews = 0
        used_models: set[int] = set()
        while True:
            self._job.check()
            notes = self._database.read(
                "SELECT * FROM cards_notes WHERE id > ? AND EXISTS (SELECT 1 FROM cards_cards"  # noqa: S608
                f" WHERE note = cards_notes.id AND deck IN ({marks})) ORDER BY id LIMIT {PAGE}", last, *ids,
            )  # fmt: skip
            if not notes:
                break
            for note in notes:
                last = note["id"]
                used_models.add(note["model"])
                self._write_note(base, note)
            first = notes[0]["id"]
            for card in self._database.read(
                f"SELECT * FROM cards_cards WHERE note BETWEEN ? AND ? AND deck IN ({marks})", first, last, *ids  # noqa: S608
            ):  # fmt: skip
                self._write_card(base, card)
                cards += 1
            if self._progress:
                for review in self._database.read(
                    "SELECT * FROM cards_reviews WHERE card IN (SELECT id FROM cards_cards"  # noqa: S608
                    f" WHERE note BETWEEN ? AND ? AND deck IN ({marks})) ORDER BY id", first, last, *ids,
                ):  # fmt: skip
                    reviews += self._write_review(base, review)
            done += len(notes)
            self._job.progress(done=done)
        self._write_head(base, used_models)
        return {"notes": done, "cards": cards, "reviews": reviews}

    def _write_note(self, base: sqlite3.Connection, note: Any) -> None:
        fields = json.loads(note["fields"])
        if not note["html"]:
            fields = [self._as_html(text) for text in fields]
        if self._with_media:
            for row in self._database.read(
                "SELECT id, name FROM cards_media JOIN cards_uses ON media = id WHERE note = ?", note["id"]
            ):
                self._used_media[row["name"]] = row["id"]
        words = plain(build(fields[0]))
        base.execute(
            "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
            (self._base + note["id"], note["guid"], self._model_id(note["model"]), int(note["changed"]), note["tags"],
             "\x1f".join(fields), words, int(hashlib.sha1(words.encode(), usedforsecurity=False).hexdigest()[:8], 16)),
        )  # fmt: skip

    def _as_html(self, text: str) -> str:
        """Write the simple way as HTML. Files get the name under which they lie in the package."""

        def find(name: str, kind: str) -> Media:
            rows = self._database.read("SELECT name FROM cards_media WHERE key = ?", key_of(name))
            return Media(rows[0]["name"] if rows else name, kind)

        html = as_html(build(markdown.to_html(text), find))
        single = re.fullmatch(r"<div>((?:(?!</?div).)*)</div>", html, re.DOTALL)
        return single[1] if single else html

    def _write_card(self, base: sqlite3.Connection, card: Any) -> None:
        state = State.from_row(card) if self._progress else State()
        kind, due = state.state, card["position"]
        queue = kind
        if kind == REVIEW:
            due = day_of(state.due + 1) - day_of(self._created + 1)
        elif kind in {LEARNING, RELEARNING}:
            due, queue = int(state.due), 1
        known: dict[str, float] = {"lrt": int(state.last)} if state.last else {}
        if state.memory is not None:
            known |= {"s": round(state.memory.stability, 4), "d": round(state.memory.difficulty, 3)}
        base.execute(
            "INSERT INTO cards VALUES (?, ?, ?, ?, ?, -1, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)",
            (self._base + card["id"], self._base + card["note"], self._deck_id(card["deck"]), card["number"] - 1,
             int(self._now), kind, -1 if state.suspended else queue, due, state.days, 0 if kind == NEW else 2500,
             state.reps, state.lapses, 1001 if kind in {LEARNING, RELEARNING} else 0,
             card["flag"] if self._progress else 0, json.dumps(known)),
        )  # fmt: skip

    def _write_review(self, base: sqlite3.Connection, review: Any) -> int:
        kind = {NEW: 0, LEARNING: 0, REVIEW: 1, RELEARNING: 2}[review["state"]]
        moment = int(review["at"] * 1000)
        for attempt in range(50):  # The moment is the id, so two of them must not be the same.
            try:
                base.execute(
                    "INSERT INTO revlog VALUES (?, ?, -1, ?, ?, ?, 2500, ?, ?)",
                    (moment + attempt, self._base + review["card"], review["rating"], review["next"], review["days"],
                     review["took"], kind),
                )  # fmt: skip
                return 1
            except sqlite3.IntegrityError:
                continue
        return 0

    def _model_id(self, model_id: int) -> int:
        """The same kind of note always has the same id, so that Anki does not make a second one."""
        model = self._models[model_id]
        text = json.dumps([model.name, model.kind, model.fields, model.templates])
        return 1_600_000_000_000 + int(hashlib.sha256(text.encode()).hexdigest()[:9], 16)

    def _deck_id(self, deck_id: int) -> int:
        return self._base + deck_id

    def _write_head(self, base: sqlite3.Connection, used: set[int]) -> None:
        decks = {"1": {**_DECK, "id": 1, "name": "Default"}}
        for deck in self._decks:
            decks[str(self._deck_id(deck.id))] = {**_DECK, "id": self._deck_id(deck.id), "name": deck.name}
        models = {str(self._model_id(key)): self._describe(self._models[key]) for key in used}
        conf = {"nextPos": 1, "estTimes": True, "activeDecks": [1], "sortType": "noteFld", "timeLim": 0,
                "sortBackwards": False, "addToCur": True, "curDeck": 1, "newSpread": 0, "dueCounts": True,
                "curModel": None, "collapseTime": 1200}  # fmt: skip
        base.execute(
            "INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, 0, 0, ?, ?, ?, ?, '{}')",
            (int(self._created), self._base, self._base, json.dumps(conf), json.dumps(models), json.dumps(decks),
             json.dumps({"1": _OPTIONS})),
        )  # fmt: skip

    def _describe(self, model: Model) -> dict[str, Any]:
        fields = [
            {
                "name": name,
                "ord": number,
                "sticky": False,
                "rtl": False,
                "font": "Arial",
                "size": 20,
                "media": [],
            }
            for number, name in enumerate(model.fields)
        ]
        templates = [
            {"name": name, "ord": number, "qfmt": front, "afmt": back.replace("<hr>", "<hr id=answer>"), "did": None,
             "bqfmt": "", "bafmt": ""}
            for number, (name, front, back) in enumerate(model.templates)
        ]  # fmt: skip
        return {
            "id": self._model_id(model.id), "name": model.name, "type": int(model.kind == CLOZE), "mod": 0, "usn": -1,
            "sortf": 0, "did": None, "tmpls": templates, "flds": fields, "css": STYLE, "latexPre": "",
            "latexPost": "", "latexsvg": False, "tags": [], "vers": [],
            "req": [[number, "any", [0]] for number in range(len(templates))],
        }  # fmt: skip

    # --- The archive ---

    def _pack(self, database: Path, target: Path) -> None:
        files = sorted(self._used_media.items())
        needed = database.stat().st_size
        for _, media_id in files:
            needed += self._database.read("SELECT size FROM cards_media WHERE id = ?", media_id)[0]["size"]
        if not has_room(self._job.folder, needed):
            raise Problem("There is not enough free disk space.")
        self._job.progress(current="Pictures and sounds")
        with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for part in self._add(archive, "collection.anki2", database, zipfile.ZIP_DEFLATED):
                self._job.check(part)
            listed: dict[str, str] = {}
            for name, media_id in files:
                try:
                    path, media_type = self._media.path(media_id)
                except Problem:
                    continue
                packing = zipfile.ZIP_DEFLATED if media_type in STORED else zipfile.ZIP_STORED
                number = str(len(listed))
                listed[number] = name
                for part in self._add(archive, number, path, packing):
                    self._job.check(part)
            archive.writestr("media", json.dumps(listed, ensure_ascii=False))

    @staticmethod
    def _add(archive: zipfile.ZipFile, name: str, path: Path, packing: int) -> Iterator[int]:
        file, _ = open_regular(path)
        entry = zipfile.ZipInfo(name, time.localtime()[:6])
        entry.compress_type = packing
        with file, archive.open(entry, "w", force_zip64=False) as out:
            while chunk := file.read(CHUNK):
                out.write(chunk)
                yield len(chunk)
