# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Language models for addons by other people. An addon only reaches the models that somebody chose for it in a dialog of Veil.

That choice is also the agreement to send what one writes to the service behind a model. A service with another address
is somebody else, so then nobody has agreed yet.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Mapping
from typing import Any

from veil.core.amounts import is_number
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job
from veil.core.language.speaking import MODEL, PERSON, SYSTEM, Answer, Turn, Wish

MAX_TURNS, MAX_TEXT, MAX_PICTURES, MAX_CHOSEN = 400, 2_000_000, 8, 20
LONGEST = 32_768
EDGE = 1280
TELL_EVERY = 0.1
STREAM = "$model"  # How the page around a model knows that a message is a part of an answer.
_ROLES = {"system": SYSTEM, "person": PERSON, "model": MODEL}

ReadPicture = Callable[[Mapping[str, Any], Collection[str], Job], bytes]


class GuestModels:
    def __init__(self, addon: str, context: AddonContext, database: Database, picture: ReadPicture) -> None:
        self._addon = addon
        self._context = context
        self._database = database
        self._picture = picture

    def offered(self, service: str = "") -> dict[str, Any]:
        """For the dialog of Veil. An addon never sees this list. With ``service``, the names of all its models: this asks it."""
        language = self._context.language
        if service:
            return {"names": language.of_service(service)}
        return {"models": language.models()}

    def _find(self, model_id: str) -> dict[str, Any] | None:
        """A model that is there now. A service has more of them than the one that the owner wrote down."""
        models = self._context.language.models()
        found = next((model for model in models if model["id"] == model_id), None)
        if found is not None:
            return found
        service, _, name = model_id.partition("/")
        known = (
            next((model for model in models if model["id"].partition("/")[0] == service), None)
            if name
            else None
        )
        return {**known, "id": model_id, "name": name} if known else None

    def choose(self, model_id: str) -> dict[str, Any]:
        """Only the page of Veil calls this, after somebody pressed a button that says where the words go."""
        found = self._find(model_id)
        if found is None:
            raise Problem(
                "This model is not there any more. Choose another one.", status=404, code="no_model"
            )
        goal = self._context.language.where(model_id).goal
        count = self._database.read("SELECT COUNT(*) AS n FROM community_models WHERE addon = ? AND model != ?", self._addon, model_id)  # fmt: skip
        if count[0]["n"] >= MAX_CHOSEN:
            raise Problem(t("An addon can use up to {most} models.", most=MAX_CHOSEN))
        self._database.write("INSERT OR REPLACE INTO community_models VALUES (?, ?, ?)", self._addon, model_id, goal)  # fmt: skip
        return _public(found)

    def forget(self, model_id: str) -> None:
        self._database.write(
            "DELETE FROM community_models WHERE addon = ? AND model = ?", self._addon, model_id
        )

    def chosen(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT model, goal FROM community_models WHERE addon = ? ORDER BY model", self._addon)  # fmt: skip
        language = self._context.language if rows else None
        return [
            _public(model) for row in rows
            if language and (model := self._find(row["model"])) and language.where(row["model"]).goal == row["goal"]
        ]  # fmt: skip

    def check(self, model: object) -> dict[str, Any]:
        found = next((one for one in self.chosen() if one["id"] == model), None)
        if found is None:
            raise Problem("Nobody chose this model for the addon.", status=403, code="no_model")
        return found

    def ask(self, given: Mapping[str, Any], files: Collection[str], job: Job) -> dict[str, Any]:
        """Ask one of the chosen models. With ``stream``, the open pages get the answer while it comes."""
        model = self.check(given.get("model"))
        turns, wish = self._turns(given.get("turns"), bool(model["sees"]), files, job), _wish(given)
        stream = given.get("stream")
        said, told, last = "", 0, 0.0
        key = stream[:60] if isinstance(stream, str) else ""

        def hear(kind: str, value: str | float) -> None:
            nonlocal said, told, last
            job.check()
            if kind != "text" or not isinstance(value, str):
                return
            said += value
            if key and time.monotonic() - last >= TELL_EVERY:
                self._context.tell_pages({STREAM: key, "at": told, "text": said[told : told + 3000]})
                told, last = min(len(said), told + 3000), time.monotonic()

        answer: Answer = self._context.language.speak(job, str(model["id"]), turns, wish, hear)
        return {"text": answer.text, "end": answer.end, "read": answer.read, "written": answer.written}

    def _turns(self, turns: object, sees: bool, files: Collection[str], job: Job) -> list[Turn]:
        if not isinstance(turns, list) or not 0 < len(turns) <= MAX_TURNS:
            raise Problem(t("Give the model 1 to {most} turns.", most=MAX_TURNS))
        found, size, pictures = [], 0, 0
        for turn in turns:
            role, text = (turn.get("role"), turn.get("text", "")) if isinstance(turn, dict) else (None, "")
            shown = turn.get("pictures", []) if isinstance(turn, dict) else []
            if role not in _ROLES or not isinstance(text, str) or not isinstance(shown, list) or any(not isinstance(one, dict) for one in shown):  # fmt: skip
                raise Problem("A turn has a role, which is system, person or model, and a text.")
            size, pictures = size + len(text), pictures + len(shown)
            if size > MAX_TEXT or pictures > MAX_PICTURES:
                raise Problem("This is too much for one question.", status=413)
            if shown and not sees:
                raise Problem("This model cannot look at pictures. Choose another one.", code="no_eyes")
            found.append(Turn(_ROLES[role], text, tuple(self._picture(one, files, job) for one in shown)))
        return found


def _public(model: Mapping[str, Any]) -> dict[str, Any]:
    """An addon learns the name of a model and how far its words travel, but not where the service is."""
    return {
        "id": model["id"],
        "name": model["name"],
        "where": model["where"],
        "sees": bool(model.get("sees")),
    }


def _wish(given: Mapping[str, Any]) -> Wish:
    temperature, longest, seed = given.get("temperature"), given.get("longest") or 0, given.get("seed")
    if temperature is not None and (not is_number(temperature) or not 0 <= temperature <= 2):
        raise Problem("The temperature is a number from 0 to 2.")
    if type(longest) is not int or not 0 <= longest <= LONGEST or (seed is not None and type(seed) is not int):  # fmt: skip
        raise Problem("One of the wishes for the model is not possible.")
    return Wish(temperature=temperature, longest=longest, seed=seed, think="on" if given.get("think") is True else "off" if given.get("think") is False else "")  # fmt: skip
