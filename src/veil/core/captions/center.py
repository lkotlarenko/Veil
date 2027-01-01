# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything about descriptions for one person: what is kept, who writes, and what they usually want."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.binaries import Binaries
from veil.core.captions.engine import SERVICE, Engine
from veil.core.captions.spoken import Spoken
from veil.core.captions.store import CaptionStore
from veil.core.captions.translator import TARGETS, Translators
from veil.core.captions.words import DETAILS, LANGUAGES, RICH, SHORT, STYLES, Wish, clean_question
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import N, language, t
from veil.core.inputs import RESULTS, SHARED, UPLOADS
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from veil.core.transcription import Transcriber

OWNER = "captions"
PASSING = {UPLOADS, RESULTS, SHARED}  # Files of these sources are gone tomorrow.
AUTOMATIC = "auto"  # The language of the page.
_USUAL = (
    Setting("style", "choice", "", default=SHORT, choices=tuple(STYLES)),
    Setting("language", "choice", "", default=AUTOMATIC, choices=(AUTOMATIC, *LANGUAGES)),
    Setting("model", "text", "", default=""),
    Setting("detail", "choice", "", default=RICH, choices=tuple(DETAILS)),
    Setting("own", "text", "", default=""),
    Setting("also", "switch", "", default=False),
    Setting("speech_model", "text", "", default=""),
    Setting("speech_language", "text", "", default=AUTOMATIC),
    Setting("translate_to", "text", "", default=""),
    Setting("translate_model", "text", "", default=""),
    Setting("subtitles_auto", "switch", "", default=False),
)

LISTENS = "whisper"
_SPEECH = {"model": "speech_model", "language": "speech_language", "translator": "translate_model"}


class Captions:
    def __init__(
        self, database: Database, secrets: SecretStore, binaries: Binaries, services: Services
    ) -> None:
        self.store = CaptionStore(database)
        self.spoken = self.store.spoken
        self.engine = Engine(binaries, services)
        self.translators = Translators(binaries, services)
        self.turns = binaries.looking
        self._usual = Settings(database, secrets, OWNER, _USUAL)
        services.tell_use(OWNER, N("Picture descriptions"), self._services)

    def _services(self) -> list[str]:
        used = {str(self._usual.get(name)) for name in ("model", "translate_model")}
        return [model.removeprefix(SERVICE) for model in sorted(used) if model.startswith(SERVICE)]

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
            "details": [{"id": key, "name": t(name)} for key, name in DETAILS.items()],
            "languages": [{"id": key, "name": name} for key, name in LANGUAGES.items()],
            "chosen": {
                "style": self._usual.get("style"),
                "language": self._language(self._usual.get("language")),
                "model": model if any(one["id"] == model for one in models) else (models[0]["id"] if models else ""),
                "detail": self._usual.get("detail"),
                "own": self._usual.get("own"),
                "also": self._usual.get("also"),
            },
        }  # fmt: skip

    def choose(self, given: dict[str, Any]) -> dict[str, Any]:
        """Remember what somebody usually wants."""
        for name in ("style", "language", "detail", "also"):
            if name in given:
                self._usual.set(name, given[name])
        if "own" in given:
            self._usual.set("own", clean_question(given["own"]))
        if "model" in given:
            if not any(one["id"] == given["model"] for one in self.engine.models()):
                raise Problem("Choose a model that is set up.")
            self._usual.set("model", given["model"])
        return self.options()

    def wish(self, given: dict[str, Any]) -> Wish:
        """Return what a page asks for. What it does not say is as usual."""
        chosen = {**self.options()["chosen"], **{name: given[name] for name in ("style", "language", "model", "detail") if name in given}}  # fmt: skip
        also = given.get("also") is True
        if any(not isinstance(value, str) for name, value in chosen.items() if name != "also"):
            raise Problem("Choose what kind of text it is.")
        if (
            chosen["style"] not in STYLES
            or chosen["language"] not in LANGUAGES
            or chosen["detail"] not in DETAILS
        ):
            raise Problem("Choose what kind of text it is.")
        if not chosen["model"]:
            raise Problem("Describing pictures is not set up yet.", code="no_model")
        if not any(one["id"] == chosen["model"] for one in self.engine.models()):
            raise Problem("Choose a model that is set up.")
        return Wish(
            chosen["style"], chosen["language"], chosen["model"], chosen["detail"], chosen["own"], also
        )

    # --- Subtitles ---

    def subtitle_options(self, transcriber: Transcriber) -> dict[str, Any]:
        """Return with which models Veil listens and translates, into which languages, and what was chosen the last time."""
        known = transcriber.options()
        # The program that listens can also write down English at once, whatever is spoken.
        direct = [{"id": LISTENS, "name": "whisper.cpp", "help": t("Listens to the video once more and writes English directly. Quick, but often less exact."),
                   "here": True, "only": "en"}] if known["models"] else []  # fmt: skip
        return {
            **known,
            "targets": [{"id": key, "name": name} for key, (name, _) in TARGETS.items()],
            "translators": [{**one, "only": ""} for one in self.translators.models()] + direct,
            "chosen": {name: self._usual.get(key) for name, key in _SPEECH.items()} | {"to": self._usual.get("translate_to") or self._language("")},
            "auto": self._usual.get("subtitles_auto"),
        }  # fmt: skip

    def set_automatic(self, on: object) -> None:
        """Make subtitles whenever somebody opens a video that has none."""
        self._usual.set("subtitles_auto", on)

    def speech(self, transcriber: Transcriber, model: object, spoken: object) -> tuple[str, str]:
        """Return with which model to listen, and for which language. What nobody says is as the last time."""
        known = [one["id"] for one in transcriber.options()["models"]]
        if model is None:
            usual = self._usual.get("speech_model")
            model = usual if usual in known else next(iter(known), None)
            spoken = self._usual.get("speech_language") if spoken is None else spoken
            return transcriber.check(model, spoken)
        model, spoken = transcriber.check(model, spoken)
        self._usual.set("speech_model", model)
        self._usual.set("speech_language", spoken)
        return model, spoken

    def translation(self, model: object, to: object) -> tuple[str, str]:
        """Return with what to translate and into which language, and remember it."""
        if model == LISTENS:
            if to != "en":
                raise Problem("whisper.cpp only translates into English. Choose another model.")
            model, to = LISTENS, "en"
        else:
            model, to = self.translators.check(model, to)
        self._usual.set("translate_model", model)
        self._usual.set("translate_to", to)
        return model, to

    def subtitles_of(self, ref: str, path: Path) -> list[Spoken]:
        """Return the subtitles that Veil made for a file, whichever addon it belongs to."""
        if self.spoken.is_empty():
            return []
        source, _, item = ref.partition(":")
        try:
            return self.spoken.all(self.store.print_of(source, item, path, keep=source not in PASSING))
        except OSError:
            return []
