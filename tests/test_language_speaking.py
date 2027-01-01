# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Asking a model over the wire: what is sent, what comes back, and everything that can go wrong."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from tests.helpers import wait_for
from tests.models import Task
from tests.speaking import Mouth, open_mouth, says
from veil.app import Application
from veil.core.errors import Problem
from veil.core.language import speaking
from veil.core.language.speaking import Answer, Speaker, SpeakProblem, Turn, Wish
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient, service_address


@pytest.fixture
def mouth() -> Iterator[Mouth]:
    with open_mouth() as found:
        yield found


def speaker(mouth: Mouth, *, key: str = "", here: bool = False) -> Speaker:
    return Speaker(ServiceClient(OutboundClient(), lambda *_: False), service_address(mouth.address, here=True), "small", key, here)  # fmt: skip


def ask(mouth: Mouth, wish: Wish | None = None, *, here: bool = False, task: Task | None = None, turns: list[Turn] | None = None) -> tuple[Answer, list[Any]]:  # fmt: skip
    heard: list[Any] = []
    answer = speaker(mouth, here=here).ask(turns or [Turn("user", "Hi")], wish or Wish(), lambda kind, value: heard.append((kind, value)), (task or Task()).on_stop)  # fmt: skip
    return answer, heard


def test_an_answer_comes_in_pieces(mouth: Mouth) -> None:
    mouth.answers = lambda question: says("Hel", "lo", thought="Hm", end="length")
    answer, heard = ask(mouth, Wish(temperature=0.5, longest=20, seed=3))
    assert (answer.text, answer.thought, answer.end, answer.read, answer.written) == (
        "Hello",
        "Hm",
        "length",
        12,
        2,
    )
    assert heard == [("thought", "Hm"), ("text", "Hel"), ("text", "lo")]
    sent = mouth.asked[0]
    assert sent["messages"] == [{"role": "user", "content": "Hi"}] and sent["stream"] is True
    assert (sent["temperature"], sent["max_tokens"], sent["seed"]) == (0.5, 20, 3) and "top_p" not in sent
    assert "authorization" not in mouth.headers[0]


@pytest.mark.parametrize("pieces", [["<think>a</think>b"], ["<th", "ink>", "a</thi", "nk>", "\n\nb"], [" ", "<think>", "a", "</think>", "b"]])  # fmt: skip
def test_thoughts_inside_the_answer(mouth: Mouth, pieces: list[str]) -> None:
    mouth.answers = lambda question: says(*pieces)
    answer, _ = ask(mouth)
    assert (answer.thought, answer.text) == ("a", "b")


def test_signs_that_are_no_thoughts(mouth: Mouth) -> None:
    for text in ("<thin", "a <think>b</think>", "<b>x</b>"):
        mouth.answers = lambda question, text=text: says(*text)  # type: ignore[misc]
        answer, _ = ask(mouth)
        assert (answer.thought, answer.text) == ("", text)


def test_a_key_is_only_in_the_header(mouth: Mouth) -> None:
    asked = speaker(mouth, key="sk-test")
    assert "sk-test" not in repr(asked)
    asked.ask([Turn("user", "Hi")], Wish(), lambda *_: None, Task().on_stop)
    assert mouth.headers[0]["authorization"] == "Bearer sk-test" and "sk-test" not in json.dumps(mouth.asked)


def test_choices_that_a_service_does_not_know_are_left_out(mouth: Mouth) -> None:
    def answer(question: dict[str, Any]) -> Any:
        for name in ("temperature", "max_tokens", "reasoning_effort"):
            if name in question:
                hint = (
                    "max_tokens is not supported, use max_completion_tokens"
                    if name == "max_tokens"
                    else f"{name} is unknown"
                )
                return 400, {"error": {"message": hint}}
        return says("ok")

    mouth.answers = answer
    assert ask(mouth, Wish(temperature=1, longest=9, think="on"))[0].text == "ok"
    assert mouth.asked[-1]["max_completion_tokens"] == 9 and len(mouth.asked) == 4


def test_only_the_own_program_hears_own_words(mouth: Mouth) -> None:
    ask(mouth, Wish(think="off"), here=True)
    ask(mouth, Wish(think="off"))
    own, other = mouth.asked
    assert own["chat_template_kwargs"] == {"enable_thinking": False} and own["return_progress"] is True
    assert "chat_template_kwargs" not in other and "return_progress" not in other and other["reasoning_effort"] == "low"  # fmt: skip


@pytest.mark.parametrize(("status", "told", "code", "later"), [
    (401, "nobody", "key", False), (400, "API key not valid", "key", False), (400, "context length exceeded", "too_long", False), (413, "", "too_long", False),
    (400, "image input is not supported", "blind", False), (402, "", "credit", False), (429, "You exceeded your current quota", "credit", False),
    (429, "slow down", "", True), (404, "", "model", False), (503, "", "", True), (302, "", "", False), (418, "<script>", "", False),
])  # fmt: skip
def test_errors_are_explained_without_the_words_of_the_service(mouth: Mouth, status: int, told: str, code: str, later: bool) -> None:  # fmt: skip
    mouth.answers = lambda question: (status, {"error": {"message": told, "type": "x"}})  # type: ignore[assignment,return-value]
    with pytest.raises(SpeakProblem) as caught:
        ask(mouth)
    assert (caught.value.code, caught.value.later) == (code, later)
    assert not told or told not in str(caught.value)


def test_an_error_in_the_middle(mouth: Mouth) -> None:
    mouth.answers = lambda question: [*says("Hel")[:1], {"error": {"message": "secret detail"}}]
    with pytest.raises(SpeakProblem) as caught:
        ask(mouth)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("piece", [[], "x", {"choices": []}, {"choices": "x"}, {"choices": [None]}, {"choices": [{"delta": None}]}, {"choices": [{"delta": {"content": 5}}]},
                                   {"usage": {"prompt_tokens": "x", "completion_tokens": -1}}, {"timings": {"predicted_per_second": 1e300}}, {"prompt_progress": {"total": 0}}])  # fmt: skip
def test_pieces_without_sense_are_harmless(mouth: Mouth, piece: Any) -> None:
    mouth.answers = lambda question: [piece, *says("ok")]
    assert ask(mouth)[0].text == "ok"


def test_an_answer_without_an_end_is_stopped(mouth: Mouth, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(speaking, "MAX_TEXT", 1000)
    mouth.answers = lambda question: says(*["x" * 100] * 50)
    with pytest.raises(SpeakProblem, match="never ended"):
        ask(mouth)
    monkeypatch.setattr(speaking, "MAX_LINE", 1000)
    mouth.answers = lambda question: says("x" * 200_000)
    with pytest.raises(SpeakProblem, match="does not understand"):
        ask(mouth)


def test_stopping_hangs_up_and_keeps_what_there_is(mouth: Mouth) -> None:
    wait, task = threading.Event(), Task()
    mouth.answers = lambda question: says("Once", wait, *[" upon"] * 2000)
    found: list[Answer] = []
    thread = threading.Thread(target=lambda: found.append(ask(mouth, task=task)[0]))
    thread.start()
    wait_for(lambda: mouth.asked and task.stops)
    task.stop()
    thread.join(20)
    wait.set()
    assert found and found[0].end == "stopped"


def test_too_many_pictures(mouth: Mouth, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(speaking, "MAX_QUESTION", 1000)
    with pytest.raises(SpeakProblem, match="too much"):
        ask(mouth, turns=[Turn("user", "What?", (b"x" * 2000,))])
    assert not mouth.asked


# --- As a service of the owner ---


def test_a_service_lists_its_models(veil: Application, mouth: Mouth) -> None:
    service = mouth.connect(veil, model="")
    assert veil.services.speaker(service, "").models() == ["large", "small"]


def test_a_wrong_model_is_noticed(veil: Application, mouth: Mouth) -> None:
    with pytest.raises(Problem, match="no model called"):
        mouth.connect(veil, model="other")


def test_a_service_never_reaches_veil_itself(veil: Application, browser: Any) -> None:
    veil.services.client = ServiceClient(OutboundClient(), veil.is_veil)
    for host in ("localhost", "127.0.0.1", "[::1]"):
        with pytest.raises(Problem, match="address of Veil itself"):
            veil.services.save("chat", "Trap", {"url": f"http://{host}:{browser.port}/v1", "here": True, "model": "x"})  # fmt: skip
