# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps one language model of this computer ready, and lets it rest when nobody asks it anything.

The model runs in llama.cpp, a program of its own. Only Veil can ask it: it listens on this computer alone, at a port that the
system chooses, and wants a key that is new for each start. It ends with Veil, also if Veil is ended by force, because it
stops as soon as nobody holds the other end of its input.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from veil.core.errors import Problem
from veil.core.governor import Governor
from veil.core.i18n import N
from veil.core.job import Job
from veil.core.language.graphics import ALL, Card, kind_of
from veil.core.language.shelf import Model
from veil.core.language.speaking import LOADING, Answer, Hear, Helped, Speaker, SpeakProblem, Turn, Wish
from veil.core.process import RunningProcess, serve
from veil.core.turns import Turns
from veil.security.files import private_folder
from veil.security.service_client import ServiceClient, service_address

log = logging.getLogger("veil")
PROGRAM = "llama-server"
LOAD_TIME = 900.0  # A large model on an old disk.
ALIAS = "veil"
MAX_LAYERS = 10_000
MAX_LINE = 64 * 1024
TOLD = 3.0  # So long Veil waits, once the model is ready, for the line that says what the card does.
LOOK = 10.0  # Seconds between two looks whether a game needs the computer, while a model waits for the next question.
WEAK = 600.0  # For so long, a card is not tried again in a way that has just failed.
_LISTENS = re.compile(rb"listening on http://127\.0\.0\.1:(\d{2,5})")
_LAYERS = re.compile(rb"offloaded (\d{1,5})/(\d{1,5}) layers to GPU")
_STATE = re.compile(rb"cmd_child_to_router:state:(\{.*\})")
_HOMES = (
    "HOME",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "XDG_CACHE_HOME",
    "LLAMA_CACHE",
    "TMPDIR",
    "TEMP",
    "TMP",
)
WAITING = N("Another answer is being written. Yours comes next.")
FAILED = N("The model could not be started. This computer may have too little free memory for it. Choose a smaller model, or a shorter memory for the chat.")  # fmt: skip
ENDED = N("The model stopped while it was writing. This computer may have too little free memory for it.")


@dataclass(frozen=True)
class Setup:
    """How a model is loaded. Another choice loads it again."""

    length: int  # How much of the chat it remembers, in pieces of words.
    cards: tuple[Card, ...] = ()  # None of them: only the processor works.
    extra: Path | None = None  # The part of llama.cpp for graphics cards.
    layers: int | None = (
        None  # How much of the model goes to the card. None: as much as fits. ALL: everything.
    )

    def easier(self) -> list[Setup]:
        """This, and what to try if the card cannot do it: first as much as fits, and then only the processor."""
        if not self.cards:
            return [self]
        return [self, *([replace(self, layers=None)] if self.layers is not None else []), replace(self, cards=(), layers=None)]  # fmt: skip


_Key = tuple[str, int, tuple[str, ...], int | None]


@dataclass
class _Loaded:
    key: _Key  # What was asked for. ``helped`` says what became of it.
    process: RunningProcess
    speaker: Speaker
    helped: Helped

    @property
    def lives(self) -> bool:
        return self.process.wait(0) is None


class Runner:
    def __init__(self, client: ServiceClient, governor: Governor, folder: Path, patience: Callable[[], float]) -> None:  # fmt: skip
        """``patience`` says for how many seconds a model stays ready after an answer."""
        self._client = client
        self._governor = governor
        self._folder = folder
        self._patience = patience
        self._turns = Turns()
        self._lock = threading.Lock()
        self._now: _Loaded | None = None
        self._timer: threading.Timer | None = None
        self._closed = False
        self._until = 0.0
        self._weak: dict[_Key, tuple[float, int]] = {}  # What failed, when, and what to try instead.

    @property
    def loaded(self) -> str:
        """The id of the model that is ready now, or an empty text."""
        now = self._now
        return now.key[0] if now and now.lives else ""

    @property
    def helped(self) -> Helped | None:
        """What works on the model that is ready now."""
        now = self._now
        return now.helped if now and now.lives else None

    @property
    def rests(self) -> float:
        """In how many seconds the model goes at the latest. 0 while it writes."""
        return max(0.0, self._until - time.monotonic()) if self._now and self._timer else 0.0

    def length_of(self, model_id: str) -> int:
        """How much of a chat the model that is ready remembers, or 0 if it is not this one."""
        now = self._now
        return now.key[1] if now and now.key[0] == model_id else 0

    def speak(self, job: Job, program: Path, model: Model, setup: Setup, turns: Sequence[Turn], wish: Wish, hear: Hear) -> Answer:  # fmt: skip
        with self._turns.take(job, WAITING):
            self._keep()
            try:
                while True:
                    loaded = self._ready(job, program, model, setup, hear)
                    said: list[str] = []  # Whether somebody has read something already.

                    def listen(kind: str, value: object, said: list[str] = said) -> None:
                        if kind != LOADING:
                            said.append(kind)
                        hear(kind, value)  # type: ignore[arg-type]

                    try:
                        answer = loaded.speaker.ask(turns, wish, listen, job.on_stop)
                        return replace(answer, helped=loaded.helped)
                    except SpeakProblem as exc:
                        job.check()
                        if loaded.process.wait(1.0 if exc.later else 0) is None:
                            raise
                        log.warning("The language model ended with %s", loaded.process.wait(0))
                        self.end()
                        # A card that gives up is no reason to give up: the processor can do the same work.
                        if not self._weaken(loaded.key, setup) or said:
                            raise Problem(ENDED) from exc
            finally:
                self._rest_later()

    # --- Starting ---

    def _ready(self, job: Job, program: Path, model: Model, setup: Setup, hear: Hear) -> _Loaded:
        key = model.id, setup.length, tuple(card.id for card in setup.cards), setup.layers
        now = self._now
        if now and now.key == key and now.lives:
            return now
        self.end()
        with self._lock:
            if self._closed:
                raise Problem("Veil is closing.")
        ways = setup.easier()
        since, first = self._weak.get(key, (0.0, 0))
        if time.monotonic() - since > WEAK:
            first = 0
        for at, way in enumerate(ways[first:], first):
            try:
                self._now = self._start(job, program, model, way, key, hear, fell=at > 0)
                return self._now
            except Problem as problem:
                if problem.code != "no_start" or way is ways[-1]:
                    raise
                self._weaken(key, setup, at + 1)
        raise Problem(FAILED, code="no_start")

    def _weaken(self, key: _Key, setup: Setup, to: int = 0) -> bool:
        """Remember that a card could not do this. Return whether there is something easier to try."""
        ways = setup.easier()
        now = self._weak.get(key, (0.0, 0))
        fell = now[1] if time.monotonic() - now[0] <= WEAK else 0
        to = to or fell + 1
        if to >= len(ways):
            return False
        if len(self._weak) >= 50:
            self._weak.clear()
        self._weak[key] = time.monotonic(), to
        return True

    def _options(self, model: Model, setup: Setup) -> list[str]:
        threads = str(self._governor.threads())
        options = [
            "-m", str(model.files[0]), "--alias", ALIAS, "--host", "127.0.0.1", "--port", "0", "--offline", "--no-ui", "--no-slots",
            "-np", "1", "-t", threads, "-tb", threads, "--threads-http", "2", "-c", str(setup.length), "-cram", "0", "--no-warmup",
            "--log-colors", "off", "--sse-ping-interval", "20", "-lv", "4",  # It says how much of the model went to the card.
        ]  # fmt: skip
        if model.eye is not None:
            options += ["--mmproj", str(model.eye)]
        if not setup.cards:
            return [*options, "--device", "none", "--no-mmproj-offload"]
        options += ["--device", ",".join(card.id for card in setup.cards)]
        if setup.layers is None:
            return options
        return [*options, "-ngl", "all" if setup.layers == ALL else str(setup.layers), "-fit", "off"]

    def _start(self, job: Job, program: Path, model: Model, setup: Setup, key: _Key, hear: Hear, *, fell: bool = False) -> _Loaded:  # fmt: skip
        word = secrets.token_urlsafe(32)
        home = str(private_folder(self._folder))
        environment = {
            **dict.fromkeys(_HOMES, home), "GGML_NO_BACKTRACE": "1", "LLAMA_API_KEY": word,
            # As the child of another one, the program ends when its input does. Nothing listens at this port.
            "LLAMA_SERVER_ROUTER_PORT": "1",
            **({"GGML_BACKEND_PATH": str(setup.extra)} if setup.extra and setup.cards else {}),
        }  # fmt: skip
        changed, told, port, layers = threading.Event(), threading.Event(), [0], [0, 0]

        def watcher() -> Callable[[bytes], None]:
            """One for each of the two things that the program writes to."""
            rest = bytearray()

            def watch(data: bytes) -> None:
                rest.extend(data)
                *lines, last = bytes(rest).split(b"\n")
                rest[:] = last[-MAX_LINE:]
                for line in lines:
                    if found := _LISTENS.search(line):
                        port[0] = int(found[1])
                        changed.set()
                    elif part := _LAYERS.search(line):
                        layers[:] = int(part[1]), int(part[2])
                        told.set()
                    elif state := _STATE.search(line):
                        hear(LOADING, _share(state[1]))

            return watch

        hear(LOADING, 0.0)
        process = serve(program, self._options(model, setup), folder=Path(home), environment=environment, watch=watcher(), watch_errors=watcher())  # fmt: skip
        withdraw = job.on_stop(changed.set)
        try:
            end = time.monotonic() + LOAD_TIME
            while not changed.wait(0.2) and process.wait(0) is None and time.monotonic() < end:
                pass
            job.check()
            if not port[0]:
                log.warning("The language model did not start: %s", process.wait(0))
                raise Problem(FAILED, code="no_start")
            if setup.cards:
                # The program writes to two channels, and nothing says which of the two is read first.
                told.wait(TOLD)
            place = service_address(f"http://127.0.0.1:{port[0]}/v1", here=True)
            card = setup.cards[0] if setup.cards and layers[0] else None
            helped = Helped(kind_of(card.id), card.name, layers[0], layers[1], fell) if card else Helped(fell=fell)  # fmt: skip
            return _Loaded(key, process, Speaker(self._client, place, ALIAS, word, here=True), helped)
        except BaseException:
            process.close()
            raise
        finally:
            withdraw()

    # --- Resting ---

    def _keep(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None

    def _rest_later(self) -> None:
        """Nobody may ask again. Then the model gives its memory back, at once if somebody needs the computer."""
        if self._now is None:
            return
        patience = self._patience()
        # Right after an answer, the card is busy with exactly this answer. That says nothing about a game.
        if patience <= 0 or (not self._now.helped.layers and self._governor.look().busy):
            self.end()
            return
        self._until = time.monotonic() + patience
        self._look_later()

    def _look_later(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._timer = threading.Timer(min(LOOK, max(0.01, self._until - time.monotonic())), self._rest)
            self._timer.daemon = True
            self._timer.name = "language"
            self._timer.start()

    def _rest(self) -> None:
        """Whoever asks meanwhile has withdrawn the timer, or waits for the turn. These looks end with the model."""
        if time.monotonic() >= self._until or self._governor.look().busy:
            self.end_if_free()
            return
        if not self._turns.take_now():
            return  # Somebody asks again. That sets the next timer.
        try:
            self._look_later()
        finally:
            self._turns.give()

    def end_if_free(self) -> bool:
        """Give the memory back, unless an answer is being written. Return whether it is free now."""
        if not self._turns.take_now():
            return False
        try:
            self._keep()
            self.end()
        finally:
            self._turns.give()
        return True

    def end(self) -> None:
        """Give the memory back now."""
        with self._lock:
            now, self._now = self._now, None
        if now:
            now.process.close()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._keep()
        self.end()


def _share(state: bytes) -> float:
    """How much of a model is loaded, from 0 to 1."""
    try:
        told = json.loads(state)["payload"]
        stages = list(told["stages"])
        return float(min(1.0, max(0.0, (stages.index(told["current"]) + float(told["value"])) / len(stages))))
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        return 1.0
