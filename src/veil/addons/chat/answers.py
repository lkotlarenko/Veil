# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asks a model for one answer, shows it while it is written, and keeps it."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from veil.addons.chat.agent import Agent, needs_tools
from veil.addons.chat.characters import Characters
from veil.addons.chat.files import ChatFiles
from veil.addons.chat.looking import Looked, look_up
from veil.addons.chat.store import DONE, FAILED, STOPPED, WAITING, ChatStore
from veil.addons.chat.tools import ALOUD
from veil.core.agent.adapter import Way
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import Job, Stopped
from veil.core.language.center import SERVICE, Language
from veil.core.language.speaking import (
    MODEL,
    PERSON,
    SYSTEM,
    TEXT,
    THOUGHT,
    Answer,
    Hear,
    Turn,
    Wish,
)
from veil.core.language.speaking import STOPPED as INTERRUPTED
from veil.core.web.search import WebSearch

LOOKING = "looking"  # What a page shows while Veil searches.
TELL = 0.1  # Seconds between two pieces for the pages.
KEEP = 5.0  # Seconds after which an unfinished answer is written down again, in case of a loss of power.
TRIES = 6  # How often the beginning of a chat is left out, if it is too long.
EARLIER = 1000  # Characters of each answer of a tool from before the newest question.
MAX_PICTURES = 20  # The newest ones. Each one takes as much room as many words.


class Writing:
    """One answer on its way. ``state`` is for a page that opens in the middle."""

    def __init__(self, message: int, tell: Callable[[dict[str, Any]], None]) -> None:
        self.message = message
        self._tell = tell
        self._lock = threading.Lock()
        self._parts = {TEXT: "", THOUGHT: ""}
        self._told = {TEXT: 0, THOUGHT: 0}
        self._stage, self._share = "waiting", 0.0
        self._fresh = False

    def hear(self, kind: str, value: str | float) -> None:
        """Called for every piece, often many times a second. The pages learn of it a little later, see ``tell``."""
        with self._lock:
            if kind in self._parts:
                self._parts[kind] += str(value)
            else:
                self._share = float(value)
            self._stage = kind
            self._fresh = True

    def tell(self) -> None:
        """Tell the pages what is new, if there is anything."""
        with self._lock:
            if not self._fresh:
                return
            self._fresh = False
            news = self._news()
        self._tell(news)

    def _news(self) -> dict[str, Any]:
        """What is new, with the place where it belongs. Whoever missed something notices that, and asks for all of it."""
        news: dict[str, Any] = {"message": self.message, "stage": self._stage, "share": round(self._share, 3)}
        for kind, text in self._parts.items():
            if len(text) > self._told[kind]:
                news[kind] = [self._told[kind], text[self._told[kind] :]]
                self._told[kind] = len(text)
        return news

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "message": self.message,
                "stage": self._stage,
                "share": round(self._share, 3),
                **self._parts,
            }

    def so_far(self) -> tuple[str, str]:
        with self._lock:
            return self._parts[TEXT], self._parts[THOUGHT]

    def settle(self, text: str) -> None:
        """Nothing more comes, and this is the whole text."""
        with self._lock:
            self._parts[TEXT] = text

    def start_again(self) -> None:
        with self._lock:
            self._parts, self._told = {TEXT: "", THOUGHT: ""}, {TEXT: 0, THOUGHT: 0}


class Answers:
    def __init__(self, store: ChatStore, files: ChatFiles, characters: Characters, language: Callable[[], Language], agent: Agent,
                 tell: Callable[[dict[str, Any]], None], web: Callable[[], WebSearch]) -> None:  # fmt: skip
        self._web = web
        self._agent = agent
        self._store, self._files, self._characters = store, files, characters
        self._language = language
        self._tell = tell
        self._ending = threading.Lock()  # So that what is kept in between never comes after the end.
        self._now: dict[int, tuple[Writing, Job]] = {}

    def state(self, message: int) -> dict[str, Any] | None:
        now = self._now.get(message)
        return now[0].state() if now else None

    def stop(self, message: int) -> str:
        """The id of the job that writes this answer, or an empty text."""
        now = self._now.get(message)
        return now[1].id if now else ""

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        number, model = params["message"], params["model"]
        writing = Writing(number, self._tell)
        self._now[number] = writing, job
        try:
            return self._run(job, writing, number, model, params)
        finally:
            self._now.pop(number, None)
            self._tell({"message": number, "stage": "end"})

    def _run(
        self, job: Job, writing: Writing, number: int, model: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        ended = threading.Event()
        threading.Thread(
            target=self._keep_going, args=(writing, number, ended), daemon=True, name="keep"
        ).start()
        name = params["name"]
        way = ""
        looked: Looked | None = None
        try:
            chat = self._store.get(self._store.message(number)["chat"])
            if chat["agent"].get("on"):
                waits, answer, way, left_out = self._as_agent(job, writing, number, model, params, chat)
                if waits or answer is None:
                    self._end(ended, writing, number, WAITING, name, "", {"way": way})
                    return {"message": number}
            else:
                looked = self._look_up(job, writing, number, model, params)
                answer, left_out = self._ask(job, writing, number, model, params, looked=looked)
        except Stopped:
            self._end(ended, writing, number, STOPPED, name, "", looked.facts() if looked else None)
            raise
        except Problem as problem:
            self._end(ended, writing, number, FAILED, name, needs_tools(problem), {"code": problem.code})
            raise
        except BaseException:
            self._end(ended, writing, number, FAILED, name, t("Something went wrong. Please try again."))
            raise
        facts = {"read": answer.read, "written": answer.written, "speed": answer.speed, "end": answer.end, "left_out": left_out, **({"way": way} if way else {}), **(looked.facts() if looked else {}), **({"helped": answer.helped.public()} if answer.helped else {})}  # fmt: skip
        state = STOPPED if answer.end == INTERRUPTED else DONE
        if state == DONE and not answer.text.strip():
            empty = t("The model only thought, and then had no room left for an answer. Allow longer answers, or switch the thinking off.") if answer.thought else t("The model gave no answer. Try again, or choose another model.")  # fmt: skip
            self._end(ended, writing, number, FAILED, name, empty, facts)
            return {"message": number}
        self._end(ended, writing, number, state, name, "", facts)
        return {"message": number}

    def _keep_going(self, writing: Writing, number: int, ended: threading.Event) -> None:
        kept = time.monotonic()
        while not ended.wait(TELL):
            writing.tell()
            if time.monotonic() - kept < KEEP:
                continue
            kept = time.monotonic()
            text, thought = writing.so_far()
            with self._ending:
                if not ended.is_set() and (text or thought):
                    self._store.write(number, text, thought, "writing")

    def _end(self, ended: threading.Event, writing: Writing, number: int, state: str, name: str, error: str = "",
             facts: dict[str, Any] | None = None) -> None:  # fmt: skip
        with self._ending:
            ended.set()
            writing.tell()
            text, thought = writing.so_far()
            if state != WAITING:
                self._store.steps.end_all(number)
            self._store.write(
                number, text.strip(), thought.strip(), state, model=name, error=error, facts=facts
            )

    def _as_agent(self, job: Job, writing: Writing, number: int, model: str, params: dict[str, Any], chat: dict[str, Any]) -> tuple[bool, Answer | None, str, int]:  # fmt: skip
        """Let the model work in steps. Each time that it is asked, this is an ordinary question with a little more around it."""
        left_out = 0

        def ask(turns: Sequence[Turn], way: Way, hear: Hear) -> Answer:
            nonlocal left_out
            writing.start_again()
            answer, left_out = self._ask(job, writing, number, model, params, turns, way, hear)
            return answer

        def tell() -> None:
            writing.start_again()
            self._tell({"message": number, "stage": "step"})

        waits, answer, way = self._agent.run(job, chat, number, ask, writing.hear, tell)
        if answer is not None:
            writing.settle(answer.text)
        return waits, answer, way, left_out

    def _look_up(self, job: Job, writing: Writing, number: int, model: str, params: dict[str, Any]) -> Looked | None:  # fmt: skip
        """Search the web first, if this chat should."""
        options = params["options"]
        if not (mode := options.get("web")):
            return None

        def speak(turns: Sequence[Turn], wish: Wish) -> Answer:
            return self._language().speak(job, model, turns, wish, lambda kind, value: None, length=options.get("length", 0), layers=options.get("layers"))  # fmt: skip

        return look_up(job, self._web(), mode, self._turns(number, False), speak, lambda: writing.hear(LOOKING, 0.0))  # fmt: skip

    def _ask(self, job: Job, writing: Writing, number: int, model: str, params: dict[str, Any], more: Sequence[Turn] = (),
             way: Way | None = None, hear: Hear | None = None, looked: Looked | None = None) -> tuple[Answer, int]:  # fmt: skip
        """``more`` is what an agent adds: its rules, and what it did so far for this answer."""
        options = params["options"]
        wish = Wish(
            temperature=options.get("temperature"), top_p=options.get("top_p"), longest=options.get("longest", 0), seed=options.get("seed"),
            think=options.get("think") or ("off" if params.get("live") and not model.startswith(SERVICE) else ""), tools=way.tools if way else (), grammar=way.grammar if way else "",
        )  # fmt: skip
        turns = self._turns(number, params["sees"], way)
        if looked and turns:
            turns[-1] = replace(turns[-1], text=f"{turns[-1].text}\n\n{looked.told()}".strip())
        told = self._characters.rules(params["character"], params["prompt"]) if params.get("character") else params["prompt"]  # fmt: skip
        aloud = ALOUD if params.get("aloud") else ""
        rules = "\n\n".join(filter(None, [told, aloud, *(turn.text for turn in more if turn.role == SYSTEM)]))  # fmt: skip
        first = [Turn(SYSTEM, rules)] if rules else []
        after = [turn for turn in more if turn.role != SYSTEM]
        left_out = 0
        for _ in range(TRIES):
            try:
                answer = self._language().speak(job, model, [*first, *_asked(turns[left_out:]), *after], wish, hear or writing.hear,
                                                length=options.get("length", 0), layers=options.get("layers"))  # fmt: skip
                return answer, left_out
            except Problem as problem:
                start = _later_start(turns, left_out) if problem.code == "too_long" else left_out
                if start == left_out:
                    raise
                left_out = start
                writing.start_again()
        raise Problem("This chat has become too long for the model. Start a new one, attach less, or choose a larger memory for the chat.", code="too_long")  # fmt: skip

    def _turns(self, number: int, sees: bool, way: Way | None = None) -> list[Turn]:
        """Everything that was said before this answer. Veil tells the model where the words of a file begin and end."""
        found: list[Turn] = []
        pictures = 0
        for row in reversed(self._store.branch(number)[:-1]):
            shown: list[bytes] = []
            words: list[str] = []
            for file in self._files_of(row):
                if file["kind"] != "image":
                    words.append(_with_words(file))
                elif sees and pictures < MAX_PICTURES:
                    shown.append(self._files.path(file["id"]).read_bytes())
                    pictures += 1
                else:
                    words.append(f"[A picture called “{file['name']}”, which is not shown here.]")
            text = "\n\n".join([*words, row["text"]]).strip()
            if text or shown:
                found.append(Turn(PERSON if row["role"] == PERSON else MODEL, text, tuple(shown)))
            if way and row["role"] != PERSON:
                # What an agent found for an earlier question may still help, but only the beginning of it.
                found += reversed([*way.turns(self._store.steps.finished(row["id"]), EARLIER)])
        return found[::-1]

    def _files_of(self, row: Any) -> Sequence[Any]:
        return self._store.files_of(row["id"]) if row["role"] == PERSON else ()


def _asked(turns: Sequence[Turn]) -> list[Turn]:
    """Many models only answer if somebody else spoke first. In a story, the character does."""
    begins = not turns or turns[0].role == MODEL
    return [*([Turn(PERSON, "[The story begins.]")] if begins else []), *turns]


def _with_words(file: Any) -> str:
    text = file["text"]
    mark = "`" * max(3, _longest_run(text) + 1)
    cut = "\n[The rest of this file was left out.]" if file["whole"] > len(text) else ""
    return f"File “{file['name']}”:\n{mark}\n{text}{cut}\n{mark}"


def _longest_run(text: str) -> int:
    """How many backticks follow each other, so that a file cannot end its own frame."""
    longest = run = 0
    for letter in text:
        run = run + 1 if letter == "`" else 0
        longest = max(longest, run)
    return longest


def _later_start(turns: Sequence[Turn], start: int) -> int:
    """Leave out about half of what is left, but never the newest question. It begins with a question again."""
    left = len(turns) - start
    at = start + max(1, left // 2)
    while at < len(turns) and turns[at].role != PERSON:
        at += 1
    return at if at < len(turns) else start


def parameters(
    chat: dict[str, Any], message: int, name: str, sees: bool, *, live: bool = False, aloud: bool = False
) -> dict[str, Any]:
    return json.loads(json.dumps({"message": message, "model": chat["model"], "prompt": chat["prompt"], "options": chat["options"], "character": (chat["character"] or {}).get("id"), "name": name, "sees": sees, "live": live, "aloud": aloud}))  # type: ignore[no-any-return]  # fmt: skip
