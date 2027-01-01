# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A service that describes pictures. Many programs and clouds speak this language, also ones on an own computer at home."""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from veil.core.i18n import N, t
from veil.core.services.base import (
    BUSY,
    HERE,
    HOME,
    PLAIN,
    SHORT,
    VISION,
    Field,
    Preset,
    Service,
    ServiceProblem,
)
from veil.security.outbound import OutboundError

OnStop = Callable[[Callable[[], None]], Callable[[], None]]
PATIENCE = 300.0  # A computer at home may need a while for one picture.
MAX_WORDS = 1024**2  # Bytes of an answer.
MAX_PICTURE = 4 * 1024**2


class VisionService(Service):
    type = "vision"
    purpose = VISION
    name = N("Picture descriptions")
    note = N("A program or a cloud that looks at pictures and speaks the language of OpenAI.")
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://api.example.com/v1"),
              help=N("It usually ends with /v1.")),
        Field("model", "text", N("Model"), help=N("The name of a model that can see pictures, exactly as the service writes it.")),
        Field("key", "secret", N("API key"), required=False, help=N("Leave it empty if the service needs none.")),
        HERE, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "vision-here", N("Program on this computer"),
            N("For programs such as Ollama, LM Studio or llama-server that run next to Veil."),
            {"here": True, "url": "http://localhost:11434/v1"},
            helps={"url": N("The number is that of the program: often 11434 for Ollama, 1234 for LM Studio and 8080 for llama-server.")},
        ),
        Preset(
            "vision-home", N("Program on another computer at home"),
            N("For programs such as Ollama or LM Studio. Allow access from the network in that program first."),
            {"home": True, "plain": True},
            helps={"url": N(
                "Use the address of that computer in your network, for example http://192.168.1.20:11434/v1."
            )},
        ),
        Preset("vision-cloud", N("Cloud that describes pictures"), N("Every picture that you let it describe is sent there.")),
    )  # fmt: skip

    def _call(self, method: str, name: str, body: bytes, timeout: float) -> Any:
        """Ask one question and return the answer, which is JSON."""
        headers = {"Accept": "application/json"}
        if key := str(self.values.get("key") or ""):
            headers["Authorization"] = f"Bearer {key}"
        if body:
            headers["Content-Type"] = "application/json"
        target = f"{urlsplit(self.place.url).path}/{name}"
        try:
            with self._client.open(self.place, method, target, headers=headers, body=(body,) if body else (),
                                   size=len(body), max_bytes=MAX_WORDS, total_timeout=timeout) as response:  # fmt: skip
                if response.status != 200:
                    raise self._refused(response.status)
                answer = json.loads(response.read_decoded(MAX_WORDS))
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None
        except (ValueError, RecursionError):
            raise ServiceProblem(_NOT_UNDERSTOOD) from None
        if not isinstance(answer, dict):
            raise ServiceProblem(_NOT_UNDERSTOOD)
        return answer

    @staticmethod
    def _refused(status: int) -> ServiceProblem:
        if status in {401, 403}:
            return ServiceProblem("The service refused the API key, or does not allow this.")
        if status == 404:
            return ServiceProblem("There is no such service or model at this address. Check the address, which often ends with /v1, and the model.")  # fmt: skip
        if 300 <= status < 400:
            return ServiceProblem("The server sends Veil to another address. Enter the right address.")
        if status in BUSY:
            return ServiceProblem("The service is busy or out of order. Try again later.", later=True)
        if status in {400, 413, 415, 422}:
            return ServiceProblem(
                "The service does not take this picture. Check that the model can see pictures."
            )
        return ServiceProblem(t("The service answered with an error ({status}).", status=status))

    def test_connection(self) -> None:
        """Ask for the list of models. That costs nothing, and shows whether address, key and model are right."""
        listed = self._call("GET", "models", b"", SHORT).get("data")
        if not isinstance(listed, list):
            raise ServiceProblem(_NOT_UNDERSTOOD)
        names = {str(item.get("id")) for item in listed if isinstance(item, dict)}
        wanted = str(self.values["model"])
        if names and not names & {wanted, f"{wanted}:latest"}:
            raise ServiceProblem(t("The service has no model called “{name}”. Check how it is written there.", name=wanted[:80]))  # fmt: skip

    def describe(self, picture: bytes, question: str, longest: int, on_stop: OnStop) -> str:
        """Return what the service says about a JPG. Whoever stops the job does not wait for the answer."""
        if len(picture) > MAX_PICTURE:
            raise ServiceProblem("This picture is too large.")
        address = f"data:image/jpeg;base64,{base64.b64encode(picture).decode('ascii')}"
        content = [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": address}}]
        return self._ask(content, longest * 4, on_stop)

    def write(self, question: str, longest: int, on_stop: OnStop) -> str:
        """Return what the service answers to a question without a picture."""
        return self._ask(question, longest, on_stop)

    def _ask(self, content: Any, longest: int, on_stop: OnStop) -> str:
        body = json.dumps(
            {
                "model": self.values["model"], "stream": False, "temperature": 0.1, "max_tokens": longest,
                "messages": [{"role": "user", "content": content}],
            }
        ).encode()  # fmt: skip
        found: list[Any] = []
        ready = threading.Event()

        def ask() -> None:
            try:
                found.append(self._call("POST", "chat/completions", body, PATIENCE))
            except Exception as exc:  # Whoever waits gets it.
                found.append(exc)
            ready.set()

        withdraw = on_stop(ready.set)
        try:
            threading.Thread(target=ask, name="describe", daemon=True).start()
            ready.wait()
        finally:
            withdraw()
        if not found:
            return ""  # Stopped. The job knows that itself.
        if isinstance(found[0], Exception):
            raise found[0]
        try:
            text = found[0]["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if not isinstance(text, str):
            raise ServiceProblem(_NOT_UNDERSTOOD)
        return text


_NOT_UNDERSTOOD = N(
    "Veil does not understand the answer of this service. Check the address, which often ends with /v1."
)
