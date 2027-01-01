# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What one person can ask: the models on this computer, and the services of the owner."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.binary_catalog import CHAT, GRAPHICS_TASK
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.governor import Governor
from veil.core.i18n import N, t
from veil.core.job import Job
from veil.core.jobs import JobEngine
from veil.core.language.graphics import NOWHERE, Card, Space, cards
from veil.core.language.runner import MAX_LAYERS, PROGRAM, Runner, Setup
from veil.core.language.shelf import LIBRARY, Shelf
from veil.core.language.speaking import Answer, Hear, Speaker, Turn, Wish
from veil.core.memory import free_memory
from veil.core.services.registry import Services
from veil.core.settings import Settings
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

SERVICE = "service:"
HERE, HOME, CLOUD = "here", "home", "cloud"  # How far a question travels.
GRAPHICS = "ggml-vulkan"
_USEFUL = ("", CHAT, GRAPHICS_TASK)  # What describes pictures can also talk.
FRESH = 600.0  # For so long, Veil remembers which graphics cards there are. How much of them is free is asked each time.
MIN_LENGTH, MAX_LENGTH = 1024, 1_048_576
_NOT_OWNER = N("Only the owner of this Veil can add and remove models.")
_LITTLE = N("This computer has too little free memory for the model “{name}”. Close other programs or choose a smaller model.")  # fmt: skip


@dataclass(frozen=True)
class Way:
    """How far a question travels."""

    where: str
    name: str = ""  # Of the service.
    goal: str = ""  # To whom somebody agrees. A service with another address is somebody else.


class LocalModels:
    """The language models of this computer. There is one for everybody who uses this Veil."""

    def __init__(self, binaries: Binaries, shelf: Shelf, runner: Runner, use_cards: Callable[[], bool], free: Callable[[], int | None] = free_memory) -> None:  # fmt: skip
        self.shelf, self.runner = shelf, runner
        self._binaries = binaries
        self._use_cards = use_cards
        self._free = free
        self._seen: tuple[float, bool] = (-FRESH, False)

    def offered(self) -> list[dict[str, Any]]:
        """The models of the catalogue, with the memory that each needs, and whether that is there."""
        space, _ = self.space()
        found = []
        for part in self._binaries.public({}):
            if part["part_of"] != LIBRARY or part["task"] not in _USEFUL:
                continue
            memory = self._binaries.memory_of(part["id"])
            found.append({
                **{name: part[name] for name in ("id", "name", "purpose", "licence", "homepage", "size", "state", "offered", "unavailable", "job", "from", "task")},
                "memory": memory, "fits": space.place(part["size"]) if memory else "",
            })  # fmt: skip
        return found

    def set_up(self, parts: Sequence[str]) -> Job:
        self.forget_cards()
        return self._binaries.install(list(parts))

    @property
    def program(self) -> Path | None:
        return self._binaries.find(PROGRAM)

    @property
    def extra(self) -> Path | None:
        """The part for graphics cards. A Mac has it in llama.cpp itself."""
        return self._binaries.find(GRAPHICS)

    def cards(self) -> list[Card]:
        """The graphics cards that may help now, the one with the most free memory first."""
        program = self.program
        if program is None or not self._use_cards():
            return []
        at, any_there = self._seen
        if not any_there and time.monotonic() - at < FRESH:
            return []
        extra = self.extra
        found = cards(program, {"GGML_BACKEND_PATH": str(extra)} if extra else {})
        self._seen = time.monotonic(), bool(found)
        return sorted(found, key=lambda card: -card.free)

    def forget_cards(self) -> None:
        self._seen = (-FRESH, False)

    def space(self) -> tuple[Space, list[Card]]:
        found = self.cards()
        return Space(self._free(), found[0].free if found else 0), found

    def speak(self, job: Job, model_id: str, turns: Sequence[Turn], wish: Wish, hear: Hear, *, length: int = 0,
              layers: int | None = None) -> Answer:  # fmt: skip
        """Ask a model of this computer. ``length`` 0 and ``layers`` None let Veil choose what fits."""
        model, program = self.shelf.find(model_id), self.program
        if program is None:
            raise Problem("Chatting on this computer is not set up yet.", code="no_program")
        if layers is not None and not 0 <= layers <= MAX_LAYERS:
            raise Problem("Choose a number of layers between 0 and 10,000.")
        awake = self.runner.loaded == model_id
        space, found = self.space()
        if not awake and space.place(model.size) == NOWHERE:
            raise Problem(t(_LITTLE, name=model.name), code="no_memory")
        chosen = self.runner.length_of(model_id) if awake and not length else length or space.length(model.size, model.facts.each, model.facts.remembers)  # fmt: skip
        setup = Setup(chosen, tuple(found[:1]) if layers != 0 else (), self.extra, layers)
        return self.runner.speak(job, program, self.shelf.ready(model), setup, turns, wish, hear)


class Language:
    """The same for one person. Services belong to the owner, so nobody else has any."""

    def __init__(self, local: LocalModels, services: Services, *, owner: bool) -> None:
        self._local = local
        self._services = services
        self.owner = owner

    # --- What there is ---

    def models(self) -> list[dict[str, Any]]:
        """Everything that can be asked. What stays on this computer comes first."""
        here = [{**model.public(), "where": HERE} for model in self._local.shelf.all()] if self._local.program else []  # fmt: skip
        return here + [
            {"id": f"{SERVICE}{one['id']}/{one['model']}", "name": one["model"] or one["name"], "note": one["name"], "service": one["id"],
             "where": one["where"], "sees": True}
            for one in self._services.speakers()
        ]  # fmt: skip

    def of_service(self, service_id: str) -> list[str]:
        """The names of all models of a service. This asks it."""
        return self._services.speaker(service_id, "").models()

    def where(self, model_id: str) -> Way:
        """How far a question to this model travels."""
        if not model_id.startswith(SERVICE):
            return Way(HERE)
        wanted = model_id.removeprefix(SERVICE).partition("/")[0]
        found = next((one for one in self._services.speakers() if one["id"] == wanted), None)
        if found is None:
            raise Problem("This service no longer exists.", status=404, code="no_service")
        return Way(found["where"], found["name"], f"{SERVICE}{wanted}@{found['host']}")

    def knows_tools(self, model_id: str) -> bool:
        """Whether a model learned to use tools by itself. Of a service, this only shows when somebody asks."""
        return model_id.startswith(SERVICE) or self._local.shelf.find(model_id).facts.tools

    def state(self) -> dict[str, Any]:
        """What this computer can do, for the page with the models."""
        space, found = self._local.space()
        models = [
            {**model.public(), "fits": space.place(model.size), "length": space.length(model.size, model.facts.each, model.facts.remembers)}
            for model in self._local.shelf.all()
        ]  # fmt: skip
        return {
            "program": self._local.program is not None, "graphics": self._local.extra is not None, "loaded": self._local.runner.loaded,
            "cards": [{"name": card.name, "size": card.size, "free": card.free} for card in found],
            "memory": space.computer, "models": models, "owner": self.owner,
        }  # fmt: skip

    def end(self) -> None:
        """Give the memory of the model back at once."""
        self._local.runner.end_if_free()

    # --- Asking ---

    def speak(self, job: Job, model_id: str, turns: Sequence[Turn], wish: Wish, hear: Hear, *, length: int = 0,
              layers: int | None = None) -> Answer:  # fmt: skip
        """Ask, and wait for the whole answer. ``hear`` is told every piece as it comes."""
        if length and not MIN_LENGTH <= length <= MAX_LENGTH:
            raise Problem("Choose a length between 1,024 and 1,048,576.")
        if not model_id.startswith(SERVICE):
            return self._local.speak(job, model_id, turns, wish, hear, length=length, layers=layers)
        service_id, _, model = model_id.removeprefix(SERVICE).partition("/")
        speaker: Speaker = self._services.speaker(service_id, model)
        if not speaker.model:
            raise Problem("Choose a model of this service first.", code="no_model")
        return speaker.ask(turns, wish, hear, job.on_stop)

    # --- Adding and removing ---

    def _only_owner(self) -> Shelf:
        if not self.owner:
            raise Problem(_NOT_OWNER, status=403)
        return self._local.shelf

    def look(self, address: str) -> dict[str, Any]:
        """What somebody could download from an address, and whether it fits."""
        page = self._only_owner().look(address)
        space, _ = self._local.space()
        return {
            "title": page.title, "licence": page.licence, "home": page.home,
            "offers": [
                {"name": one.name, "quant": one.quant, "size": one.size, "sees": one.sees, "parts": len(one.pieces),
                 "checked": all(piece.sha256 for piece in one.pieces), "fits": space.place(one.size)}
                for one in page.offers
            ],
        }  # fmt: skip

    def add(self, address: str, name: str, eye: str = "") -> Job:
        return self._only_owner().add(address, name, eye)

    def remove(self, model_id: str) -> None:
        shelf = self._only_owner()
        if self._local.runner.loaded == model_id and not self._local.runner.end_if_free():
            raise Problem("This model is writing an answer at the moment. Stop it first.", status=409)
        shelf.remove(model_id)

    def set_up(self, parts: Sequence[str]) -> Job:
        """Fetch llama.cpp and models from the catalogue."""
        self._only_owner()
        known = {part["id"] for part in self.offered()} | {LIBRARY}
        if not parts or set(parts) - known:
            raise Problem("Unknown program.")
        return self._local.set_up(parts)

    def offered(self) -> list[dict[str, Any]]:
        """What the catalogue has for chatting, with the memory that each needs and whether it fits."""
        return self._local.offered()


def open_models(folders: Folders, binaries: Binaries, jobs: JobEngine, outbound: OutboundClient, client: ServiceClient,
                governor: Governor, settings: Settings) -> LocalModels:  # fmt: skip
    """Put together what belongs to the whole computer. ``client`` only has to reach programs on this computer."""
    shelf = Shelf(folders.models, binaries, jobs, outbound)
    shelf.clean_up()
    runner = Runner(
        client, governor, folders.cache / "language", lambda: float(settings.get("model_rest")) * 60
    )
    return LocalModels(binaries, shelf, runner, lambda: bool(settings.get("model_cards")))
