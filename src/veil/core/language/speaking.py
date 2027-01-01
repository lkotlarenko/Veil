# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One question to a model and its answer, piece by piece, in the language that nearly all programs and clouds speak.

What comes back is text, or the wish to use a tool. Nothing here fulfils such a wish, see ``core/agent``.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.language.calls import ToolCall, take_calls
from veil.security.outbound import OutboundError, OutboundResponse
from veil.security.service_client import ServiceAddress, ServiceClient

SYSTEM, PERSON, MODEL, TOOL = "system", "user", "assistant", "tool"
TEXT, THOUGHT, READING, LOADING = "text", "thought", "reading", "loading"  # What ``hear`` is told.
PATIENCE = 3600.0  # For a whole answer. An old computer writes for a long time.
SILENCE = 300.0  # A model that is still being loaded somewhere else says nothing for a while.
MAX_ANSWER = 64 * 1024**2  # Bytes on the wire. Every word comes with a lot around it.
MAX_TEXT = 1_000_000  # Characters of one answer.
MAX_LINE = 1024**2
MAX_QUESTION = 64 * 1024**2  # Bytes, with all pictures.
MAX_TOLD = 2000
STOPPED, TOO_LONG, DONE = "stopped", "length", "stop"
NO_TOOLS = "no_tools"  # The code of a Problem: somebody has to ask in another way.
THINKING = {"on": True, "off": False}
_OPEN, _CLOSE = "<think>", "</think>"
_NOT_UNDERSTOOD = N("Veil does not understand the answer of this model. Check the address, which often ends with /v1.")  # fmt: skip

Hear = Callable[[str, "str | float"], None]
OnStop = Callable[[Callable[[], None]], Callable[[], None]]


class SpeakProblem(Problem):
    """The model did not answer. ``later`` says whether it is worth trying again."""

    status = 502

    def __init__(self, message: str, *, later: bool = False, code: str = "") -> None:
        super().__init__(message, code=code)
        self.later = later


@dataclass(frozen=True)
class Turn:
    """What somebody said. ``pictures`` are plain JPGs that Veil wrote itself."""

    role: str
    text: str
    pictures: tuple[bytes, ...] = ()
    calls: tuple[ToolCall, ...] = ()  # What the model wanted to do.
    answers: str = ""  # The call that a tool answers here.
    thought: str = ""

    def sent(self) -> dict[str, Any]:
        if self.calls:
            return {"role": self.role, "content": self.text or None, "tool_calls": [call.sent() for call in self.calls]}  # fmt: skip
        if self.answers:
            return {"role": self.role, "content": self.text, "tool_call_id": self.answers}
        if not self.pictures:
            return {"role": self.role, "content": self.text}
        shown = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(one).decode('ascii')}"}}
            for one in self.pictures
        ]  # fmt: skip
        return {"role": self.role, "content": [*shown, {"type": "text", "text": self.text}]}


@dataclass(frozen=True)
class Wish:
    """How to answer. What is None is left to the model."""

    temperature: float | None = None
    top_p: float | None = None
    longest: int = 0  # In pieces of words. 0: as long as it takes.
    seed: int | None = None
    think: str = ""  # "on", "off", or empty for what is usual for the model.
    tools: tuple[Mapping[str, Any], ...] = ()  # What the model may ask for, in the words of these services.
    grammar: str = ""  # What an answer looks like. Only Veil's own program knows this.

    def sent(self) -> dict[str, Any]:
        found: dict[str, Any] = {"temperature": self.temperature, "top_p": self.top_p, "seed": self.seed, "max_tokens": self.longest or None}  # fmt: skip
        if self.tools:
            found["tools"] = list(self.tools)
        return {name: value for name, value in found.items() if value is not None}


@dataclass(frozen=True)
class Helped:
    """What worked on an answer of a model on this computer."""

    kind: str = ""  # Such as "Vulkan" or "Metal". Empty: only the processor.
    card: str = ""
    layers: int = 0  # How many of them the card had, and how many there are.
    of: int = 0
    fell: bool = False  # Whether the card could do less than somebody asked for.

    def public(self) -> dict[str, Any]:
        return {"kind": self.kind, "card": self.card, "layers": self.layers, "of": self.of, "fell": self.fell}


@dataclass
class Answer:
    text: str = ""
    thought: str = ""
    end: str = ""  # DONE, TOO_LONG or STOPPED.
    read: int = 0  # Pieces of words in the question, and in the answer.
    written: int = 0
    speed: float = 0.0  # Pieces in a second.
    model: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    helped: Helped | None = None  # Only for a model of this computer.


@dataclass(frozen=True)
class Speaker:
    """Somebody who can be asked: a program on this computer or a service."""

    client: ServiceClient
    place: ServiceAddress
    model: str
    key: str = field(default="", repr=False)
    here: bool = False  # Whether it is Veil's own program, which knows a few words more.

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
            if self.place.host == "api.anthropic.com":  # Its list of models knows no other way.
                headers |= {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
        return headers

    def open(
        self, method: str, name: str, body: bytes = b"", *, limit: int, timeout: float
    ) -> OutboundResponse:
        target = f"{urlsplit(self.place.url).path}/{name}"
        try:
            return self.client.open(
                self.place, method, target, headers=self._headers(), body=(body,) if body else (), size=len(body),
                max_bytes=limit, total_timeout=timeout, idle_timeout=SILENCE,
            )  # fmt: skip
        except OutboundError as exc:
            raise SpeakProblem(str(exc), later=True) from None

    def ask(self, turns: Sequence[Turn], wish: Wish, hear: Hear, on_stop: OnStop) -> Answer:
        """Ask, and tell ``hear`` every piece as it comes. Whoever stops the work gets what there is so far."""
        question: dict[str, Any] = {
            "model": self.model, "messages": [turn.sent() for turn in turns], "stream": True,
            "stream_options": {"include_usage": True}, **wish.sent(),
        }  # fmt: skip
        if self.here:
            question["return_progress"] = True
            if wish.grammar:
                question["grammar"] = wish.grammar
            if wish.think in THINKING:
                question["chat_template_kwargs"] = {"enable_thinking": THINKING[wish.think]}
        elif wish.think:
            question["reasoning_effort"] = "medium" if wish.think == "on" else "low"
        thoughts = {place: turn.thought for place, turn in enumerate(turns) if turn.calls and turn.thought}
        return self._ask(question, hear, on_stop, thoughts)

    def _ask(self, question: dict[str, Any], hear: Hear, on_stop: OnStop, thoughts: dict[int, str]) -> Answer:  # fmt: skip
        stopped: list[bool] = []
        for _ in range(4):
            body = json.dumps(question).encode()
            if len(body) > MAX_QUESTION:
                raise SpeakProblem("This is too much for one question. Attach fewer files.", code="too_much")
            response = self.open("POST", "chat/completions", body, limit=MAX_ANSWER, timeout=PATIENCE)
            with response:
                if response.status != 200:
                    told = _told(response)
                    # Newer models refuse some choices. What somebody asked is more important than these.
                    if response.status == 400 and _leave_out(question, told):
                        continue
                    # Some models want to see again what they thought before they used a tool.
                    if response.status == 400 and "reasoning_content" in told and thoughts:
                        for place, thought in thoughts.items():
                            question["messages"][place]["reasoning_content"] = thought
                        thoughts = {}
                        continue
                    if "tools" in question and _knows_no_tools(response.status, told):
                        raise SpeakProblem("This model cannot use tools by itself.", code=NO_TOOLS)
                    raise refused(response.status, told)

                def stop(response: OutboundResponse = response) -> None:
                    stopped.append(True)
                    response.abort()

                withdraw = on_stop(stop)
                answer = Answer(model=self.model)
                try:
                    _listen(response, answer, hear)
                except OutboundError as exc:
                    if not stopped:
                        raise SpeakProblem(str(exc), later=True) from None
                finally:
                    withdraw()
                if stopped:
                    answer.end = STOPPED
                return answer
        raise SpeakProblem(_NOT_UNDERSTOOD)

    def models(self, timeout: float = 30.0) -> list[str]:
        """The names of everything that can be asked there."""
        with self.open("GET", "models", limit=16 * 1024**2, timeout=timeout) as response:
            if response.status != 200:
                raise refused(response.status, _told(response))
            try:
                listed = json.loads(response.read_decoded(16 * 1024**2))["data"]
                names = [str(item["id"]).removeprefix("models/") for item in listed]
            except OutboundError as exc:
                raise SpeakProblem(str(exc), later=True) from None
            except (ValueError, KeyError, TypeError, RecursionError):
                raise SpeakProblem(_NOT_UNDERSTOOD) from None
        return sorted(
            {name for name in names if 0 < len(name) <= 200 and name.isprintable()}, key=str.casefold
        )


def _leave_out(question: dict[str, Any], told: str) -> bool:
    """Take away a choice that the model does not know. Return whether there was one."""
    if "max_completion_tokens" in told and "max_tokens" in question:
        question["max_completion_tokens"] = question.pop("max_tokens")
        return True
    named = [name for name in ("temperature", "top_p", "seed", "reasoning_effort", "stream_options") if name in told and name in question]  # fmt: skip
    for name in named:
        del question[name]
    return bool(named)


def _knows_no_tools(status: int, told: str) -> bool:
    words = told.casefold()
    return status in {400, 404, 422, 500, 501} and any(word in words for word in ("tool", "function call", "functions"))  # fmt: skip


def _told(response: OutboundResponse) -> str:
    """What a service says about an error, if it is short and readable."""
    try:
        found = json.loads(response.read_decoded(256 * 1024))
    except (OutboundError, ValueError, RecursionError):
        return ""
    if isinstance(found, list) and found:
        found = found[0]
    about = found.get("error", found) if isinstance(found, dict) else ""
    text = about.get("message", "") if isinstance(about, dict) else about
    kind = str(about.get("type") or "") if isinstance(about, dict) else ""
    return f"{kind} {text}".strip()[:MAX_TOLD] if isinstance(text, str) else ""


def refused(status: int, told: str) -> SpeakProblem:
    """Say calmly what is wrong. The words of the service itself are never shown: they may contain anything."""
    words = told.casefold()
    if status in {401, 403} or "api key not valid" in words or "api_key_invalid" in words:
        return SpeakProblem("The service refused the API key, or does not allow this.", code="key")
    if (
        "context" in words and ("exceed" in words or "length" in words or "too long" in words)
    ) or status == 413:
        return SpeakProblem("This chat has become too long for the model. Start a new one, attach less, or choose a larger memory for the chat.", code="too_long")  # fmt: skip
    if "image" in words or "vision" in words or "multimodal" in words or "mmproj" in words:
        return SpeakProblem("This model cannot see pictures. Choose another one, or remove the pictures.", code="blind")  # fmt: skip
    if status == 402 or "quota" in words or "billing" in words or "credit" in words:
        return SpeakProblem("The account at this service has no credit left. You can change that there.", code="credit")  # fmt: skip
    if status == 404:
        return SpeakProblem("There is no such service or model at this address. Check the address, which often ends with /v1, and the model.", code="model")  # fmt: skip
    if 300 <= status < 400:
        return SpeakProblem("The server sends Veil to another address. Enter the right address.")
    if status == 429:
        return SpeakProblem("The service gets too many questions at the moment. Wait a little and try again.", later=True)  # fmt: skip
    if status >= 500:
        return SpeakProblem("The service is busy or out of order. Try again later.", later=True)
    return SpeakProblem(t("The service answered with an error ({status}).", status=status))


def _lines(response: OutboundResponse) -> Iterator[bytes]:
    """The lines of a stream. An endless line ends it."""
    rest = b""
    while chunk := response.read(64 * 1024):
        *lines, rest = (rest + chunk).split(b"\n")
        yield from lines
        if len(rest) > MAX_LINE:
            raise SpeakProblem(_NOT_UNDERSTOOD)
    if rest:
        yield rest


class _Thoughts:
    """Some models write their thoughts into the answer, between two signs at its beginning."""

    def __init__(self, say: Callable[[str, str], None]) -> None:
        self._say = say
        self._held = ""
        self._state = "start"

    def add(self, text: str) -> None:
        self._held += text
        if self._state == "start":
            begun = self._held.lstrip()
            if begun.startswith(_OPEN):
                self._state, self._held = "inside", begun[len(_OPEN) :]
            elif begun and not _OPEN.startswith(begun):
                self._state = "after"
            else:
                return
        if self._state == "inside":
            thought, sign, after = self._held.partition(_CLOSE)
            if sign:
                self._say(THOUGHT, thought)
                self._state, self._held = "gap", after
            else:  # The end of it may be the beginning of the sign.
                keep = next((size for size in range(len(_CLOSE) - 1, 0, -1) if self._held.endswith(_CLOSE[:size])), 0)  # fmt: skip
                cut = len(self._held) - keep
                self._say(THOUGHT, self._held[:cut])
                self._held = self._held[cut:]
                return
        if self._state == "gap":  # The empty lines after the thoughts.
            self._held = self._held.lstrip()
            self._state = "after" if self._held else "gap"
        self._say(TEXT, self._held)
        self._held = ""

    def end(self) -> None:
        if self._held:
            self._say(THOUGHT if self._state == "inside" else TEXT, self._held)
            self._held = ""


def _listen(response: OutboundResponse, answer: Answer, hear: Hear) -> None:
    """Read a stream to its end."""
    if response.media_type != "text/event-stream":
        raise SpeakProblem(_NOT_UNDERSTOOD)

    def say(kind: str, text: str) -> None:
        if not text:
            return
        if len(answer.text) + len(answer.thought) + len(text) > MAX_TEXT:
            raise SpeakProblem("The answer never ended, so Veil stopped it.")
        if kind == TEXT:
            answer.text += text
        else:
            answer.thought += text
        hear(kind, text)

    thoughts = _Thoughts(say)
    calls: dict[int, ToolCall] = {}
    asked = 0
    try:
        for line in _lines(response):
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            try:
                piece = json.loads(data)
            except (ValueError, RecursionError):
                raise SpeakProblem(_NOT_UNDERSTOOD) from None
            if isinstance(piece, dict):
                asked += take_calls(_take(piece, answer, hear, thoughts, say), calls)
                if asked > MAX_TEXT:
                    raise SpeakProblem("The answer never ended, so Veil stopped it.")
    finally:
        thoughts.end()
    answer.calls = [call for _, call in sorted(calls.items()) if call.name]
    answer.end = answer.end or DONE


def _number(value: object) -> float:
    return (
        float(value)
        if isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value < 1e12
        else 0.0
    )


def _part(value: object, name: str) -> Mapping[str, Any]:
    found = value.get(name) if isinstance(value, Mapping) else None
    return found if isinstance(found, Mapping) else {}


def _take(piece: dict[str, Any], answer: Answer, hear: Hear, thoughts: _Thoughts, say: Callable[[str, str], None]) -> Mapping[str, Any]:  # fmt: skip
    """Keep one piece. Return it, in case that there is the wish for a tool in it."""
    if piece.get("error"):
        text = piece["error"].get("message") if isinstance(piece["error"], dict) else piece["error"]
        raise refused(500, str(text)[:MAX_TOLD])
    if progress := _part(piece, "prompt_progress"):
        total = _number(progress.get("total"))
        hear(READING, min(1.0, _number(progress.get("processed")) / total) if total else 0.0)
    if usage := _part(piece, "usage"):
        answer.read = int(_number(usage.get("prompt_tokens")))
        answer.written = int(_number(usage.get("completion_tokens")))
    if timings := _part(piece, "timings"):
        answer.speed = round(_number(timings.get("predicted_per_second")), 1)
    choices = piece.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    delta = _part(choice, "delta")
    thought = delta.get("reasoning_content") or delta.get("reasoning")
    if isinstance(thought, str):
        say(THOUGHT, thought)
    if isinstance(text := delta.get("content"), str):
        thoughts.add(text)
    if choice.get("finish_reason"):
        answer.end = TOO_LONG if choice["finish_reason"] == "length" else DONE
    return delta
