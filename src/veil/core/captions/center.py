# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything about descriptions for one person: what is kept, who writes, and what they usually want."""

from __future__ import annotations

from typing import Any

from veil.core.binaries import Binaries
from veil.core.captions.engine import SERVICE, Engine
from veil.core.captions.store import CaptionStore
from veil.core.captions.words import LANGUAGES, SHORT, STYLES, Wish
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, language
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.security.secrets import SecretStore

OWNER = "captions"
AUTOMATIC = "auto"  # The language of the page.
_USUAL = (
    Setting("style", "choice", "", default=SHORT, choices=tuple(STYLES)),
    Setting("language", "choice", "", default=AUTOMATIC, choices=(AUTOMATIC, *LANGUAGES)),
    Setting("model", "text", "", default=""),
)


class Captions:
    def __init__(
        self, database: Database, secrets: SecretStore, binaries: Binaries, services: Services
    ) -> None:
        self.store = CaptionStore(database)
        self.engine = Engine(binaries, services)
        self.turns = binaries.looking
        self._usual = Settings(database, secrets, OWNER, _USUAL)
        services.tell_use(OWNER, N("Picture descriptions"), self._services)

    def _services(self) -> list[str]:
        model = str(self._usual.get("model"))
        return [model.removeprefix(SERVICE)] if model.startswith(SERVICE) else []

    def _language(self, wanted: str) -> str:
        if wanted in LANGUAGES:
            return wanted
        return language() if language() in LANGUAGES else "en"

    def options(self) -> dict[str, Any]:
        """Return what a page can offer, and what this person chose the last time."""
        models = self.engine.models()
        model = self._usual.get("model")
        return {
            "models": models,
            "styles": [{"id": key, "name": name, "help": note} for key, (name, note) in STYLES.items()],
            "languages": [{"id": key, "name": name} for key, name in LANGUAGES.items()],
            "chosen": {
                "style": self._usual.get("style"),
                "language": self._language(self._usual.get("language")),
                "model": model if any(one["id"] == model for one in models) else (models[0]["id"] if models else ""),
            },
        }  # fmt: skip

    def choose(self, given: dict[str, Any]) -> dict[str, Any]:
        """Remember what somebody usually wants."""
        for name in ("style", "language"):
            if name in given:
                self._usual.set(name, given[name])
        if "model" in given:
            if not any(one["id"] == given["model"] for one in self.engine.models()):
                raise Problem("Choose a model that is set up.")
            self._usual.set("model", given["model"])
        return self.options()

    def wish(self, given: dict[str, Any]) -> Wish:
        """Return what a page asks for. What it does not say is as usual."""
        chosen = {**self.options()["chosen"], **{name: given[name] for name in ("style", "language", "model") if name in given}}  # fmt: skip
        if any(not isinstance(value, str) for value in chosen.values()):
            raise Problem("Choose what kind of text it is.")
        if chosen["style"] not in STYLES or chosen["language"] not in LANGUAGES:
            raise Problem("Choose what kind of text it is.")
        if not chosen["model"]:
            raise Problem("Describing pictures is not set up yet.", code="no_model")
        if not any(one["id"] == chosen["model"] for one in self.engine.models()):
            raise Problem("Choose a model that is set up.")
        return Wish(chosen["style"], chosen["language"], chosen["model"])
