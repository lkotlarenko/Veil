# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes the cards of an Anki package, completely or not at all.

``reader.py`` opens the package in a process of its own and leaves plain lines of JSON. They are checked
like the words of any stranger, prepared, and then written into the database in one step.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from veil.addons.cards.content import media_names
from veil.addons.cards.decks import Decks, clean_deck_name
from veil.addons.cards.media import MAX_FILE, MediaStore
from veil.addons.cards.notes import Notes, clean_tags, write
from veil.addons.cards.schema import BUILT_IN, CLOZE, NORMAL, TIMEOUT, Model
from veil.addons.cards.stage import Stage
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.i18n import N, t
from veil.core.jobs import Job, Stopped
from veil.core.process import ProcessError

MEMORY = 2 * 1024**3  # The same as in reader.py.
MAX_WRITTEN = 12 * 1024**3
MAX_LINE = 100_000
PROBLEMS = {
    "strange": N(
        "This package contains something that a package of cards never has, so Veil did not open it."
    ),
    "large": N("This package is too large, or there is not enough room for its pictures and sounds."),
    "many": N("This package has too many cards. Veil takes up to 1,000,000 at once."),
    "damaged": N("This package is damaged and could not be read."),
    "other": N("This file is not a package of cards from Anki."),
    "modern": N(
        "This package uses a newer format that this Veil cannot open. In Anki, export it again and"
        " switch on “Support older Anki versions”."
    ),
    "disk": N("There is not enough free disk space."),
}
_WORDS = re.compile(r"\s+id=\"?answer\"?|\s+")


def shape(kind: str, fields: tuple[str, ...], templates: tuple[tuple[str, str, str], ...]) -> str:
    """Describe what a kind of note does, whatever its fields are called."""
    numbers = {name: str(number) for number, name in enumerate(fields)}

    def side(text: str) -> str:
        def place(found: re.Match[str]) -> str:
            *before, name = found[1].split(":")
            return "{{" + ":".join([*before, numbers.get(name.strip(), name.strip())]) + "}}"

        return _WORDS.sub("", re.sub(r"\{\{([^{}]{1,300})\}\}", place, text))

    return json.dumps([kind, len(fields), [[side(front), side(back)] for _, front, back in templates]])


_KNOWN = {shape(kind, fields, templates): number for number, _, kind, fields, templates in BUILT_IN}


@dataclass
class Result:
    added: int = 0
    updated: int = 0
    same: int = 0
    skipped: int = 0
    cards: int = 0
    media: int = 0
    left_out: int = 0
    decks: list[str] = field(default_factory=list)


class Importer:
    def __init__(
        self,
        context: AddonContext,
        decks: Decks,
        notes: Notes,
        media: MediaStore,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._context = context
        self._database: Database = context.database
        self._decks = decks
        self._notes = notes
        self._media = media
        self._clock = clock

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return self.take(job, self._context.inputs.open(params["ref"]).path, progress=bool(params["progress"]))  # fmt: skip

    def take(self, job: Job, package: Path, *, progress: bool) -> dict[str, Any]:
        job.progress(total=100, current="Opening the package")
        self._open(job, package, progress)
        head = json.loads((job.folder / "head.json").read_text(encoding="utf-8"))
        result = Result(skipped=head["damaged"], left_out=head["missing"])
        added: list[str] = []
        stage = Stage(job.folder / "stage.db", head["created"], progress, self._clock())
        try:
            names = self._take_media(job, head["media"], result, added)
            models = self._prepare(job, head, names, stage, result)
            job.progress(done=95, current="Saving the cards")
            rename = _renamer(names)
            taken = stage.pour(
                self._database,
                lambda key: models[key].id or self._own_model(models[key], rename),
                lambda key: self._deck(head["decks"].get(str(key), ""), result),
                job.check,
            )
        except BaseException:
            self._media.forget(added)
            raise
        finally:
            stage.close()
        result.added, result.updated, result.same, result.cards = (
            taken.added,
            taken.updated,
            taken.same,
            taken.cards,
        )
        if not result.added and not result.updated and not result.same:
            raise Problem("Veil found no cards that it can show in this package.")
        job.progress(done=100)
        return {**result.__dict__, "decks": result.decks[:20], "deck_count": len(result.decks)}

    # --- The other process ---

    def _open(self, job: Job, package: Path, progress: bool) -> None:
        last: dict[str, Any] = {}
        waiting = bytearray()

        def hear(data: bytes) -> None:
            waiting.extend(data)
            while (end := waiting.find(b"\n")) >= 0:
                line = bytes(waiting[:end])
                del waiting[: end + 1]
                self._hear(job, line, last)
            if len(waiting) > MAX_LINE:
                job.stop(PROBLEMS["damaged"])

        room = min(self._media.room() + MAX_FILE, MAX_WRITTEN)
        question = {"package": str(package), "room": room, "progress": progress}
        try:
            self._context.run_script(
                job,
                "reader.py",
                json.dumps(question).encode() + b"\n",
                timeout=TIMEOUT,
                watch=hear,
                memory=MEMORY,
            )
        except ProcessError as exc:
            job.check()
            raise Problem("Opening this package took too long, so Veil stopped.") from exc
        if last.get("finished") is not True:
            raise Problem(PROBLEMS.get(str(last.get("problem")), PROBLEMS["damaged"]))

    @staticmethod
    def _hear(job: Job, line: bytes, last: dict[str, Any]) -> None:
        try:
            answer = json.loads(line)
        except ValueError:
            return
        if not isinstance(answer, dict):
            return
        last.clear()
        last.update(answer)
        try:
            if isinstance(needs := answer.get("needs"), int) and not has_room(job.folder, needs):
                raise Stopped(PROBLEMS["disk"])
            if isinstance(wrote := answer.get("wrote"), int):
                job.check(max(0, wrote))
        except Stopped as exc:
            job.stop(str(exc))
        total = answer.get("total")
        if isinstance(total, int) and total > 0:
            for name, start in (("notes", 0), ("media", 20)):
                if isinstance(done := answer.get(name), int):
                    job.progress(done=start + min(20, 20 * done // total))

    # --- Media ---

    def _take_media(
        self, job: Job, listed: list[list[Any]], result: Result, added: list[str]
    ) -> dict[str, str]:
        """Keep all pictures and sounds. Return those that got another name."""
        names: dict[str, str] = {}
        for count, (number, name) in enumerate(listed):
            job.check()
            if count % 20 == 0:
                job.progress(done=40 + 20 * count // len(listed), current="Pictures and sounds")
            path = job.folder / f"media-{int(number)}"
            try:
                kept, new = self._media.add(path, str(name), job.check, move=True)
            except Problem as exc:
                if exc.status != 415:
                    raise
                result.left_out += 1  # Neither a picture nor a sound, such as a font or a script.
                path.unlink(missing_ok=True)
                continue
            result.media += 1
            if new:
                added.append(kept)
            if kept != name:
                names[str(name)] = kept
        return names

    # --- Preparing ---

    def _prepare(
        self, job: Job, head: dict[str, Any], names: dict[str, str], stage: Stage, result: Result
    ) -> dict[str, Model]:
        """Do everything that takes time before Veil's own database is touched."""
        models = {
            key: found for key, value in head["models"].items() if (found := self._model(value)) is not None
        }
        rename = _renamer(names)
        total = max(1, head["notes"])
        with (job.folder / "notes.jsonl").open(encoding="utf-8") as lines:
            for count, line in enumerate(lines):
                if count % 200 == 0:
                    job.check()
                    job.progress(done=60 + 35 * count // total, current="Reading the cards")
                note = json.loads(line)
                key = str(note["model"])
                try:
                    if key not in models or not note["guid"]:
                        raise Problem("unknown")
                    size = len(models[key].fields)
                    fields = [rename(text) for text in note["fields"]][:size]
                    fields += [""] * (size - len(fields))
                    written = write(models[key], fields, True, clean_tags(note["tags"].split()[:50]))
                    kept = stage.add(note["guid"], key, note["changed"], written, note["cards"])
                except Problem:
                    kept = False
                result.skipped += not kept
        return models

    @staticmethod
    def _model(value: Any) -> Model | None:
        if value is None:
            return None
        kind = CLOZE if value["gaps"] else NORMAL
        fields = tuple(str(name) for name in value["fields"])
        templates = tuple((str(name), str(front), str(back)) for name, front, back in value["templates"])
        if len(set(fields)) != len(fields):
            return None
        known = _KNOWN.get(shape(kind, fields, templates), 0)
        return Model(known, str(value["name"]), kind, fields, templates)

    def _own_model(self, model: Model, rename: Callable[[str], str]) -> int:
        model = replace(
            model,
            templates=tuple((name, rename(front), rename(back)) for name, front, back in model.templates),
        )
        mark = hashlib.sha256(
            json.dumps([model.name, model.kind, model.fields, model.templates]).encode()
        ).hexdigest()
        self._database.write(
            "INSERT OR IGNORE INTO cards_models (name, kind, fields, templates, mark) VALUES (?, ?, ?, ?, ?)",
            model.name, model.kind, json.dumps(model.fields), json.dumps(model.templates), mark,
        )  # fmt: skip
        model_id = int(self._database.read("SELECT id FROM cards_models WHERE mark = ?", mark)[0]["id"])
        # Pictures of a kind of note, such as a logo, are used as long as the kind is there.
        files = {name for _, front, back in model.templates for name in media_names(front + back)}
        self._media.use(-model_id, files)
        return model_id

    def _deck(self, name: str, result: Result) -> int:
        try:
            cleaned = clean_deck_name(name)
        except Problem:
            cleaned = t("Imported")
        result.decks.append(cleaned)
        return self._decks.ensure(cleaned)


def _renamer(names: dict[str, str]) -> Callable[[str], str]:
    """Return a function that writes the new names of files into a text."""
    ways = {way: new for old, new in names.items() for way in (old, quote(old), old.replace("&", "&amp;"))}
    if not ways:
        return lambda text: text
    pattern = re.compile(
        r"""(\[sound:|src\s{0,5}=\s{0,5}["']?)([^"'\]<>]{1,1000}?)(?=["'\]>]|\s*/?>)""", re.IGNORECASE
    )
    return lambda text: pattern.sub(lambda found: found[1] + ways.get(found[2], found[2]), text)
