# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A service that answers questions in words: a cloud, or a program at home or next to Veil."""

from __future__ import annotations

from veil.core.i18n import N, t
from veil.core.language.speaking import Speaker, SpeakProblem
from veil.core.services.base import CHAT, HERE, HOME, PLAIN, SHORT, Field, Preset, Service, ServiceProblem

_CLOUD = N("Everything that you write in a chat with it is sent there, also the files that you attach.")
_KEY = N("You make a key on the website of this service, in your account there. It may cost money there.")


def _cloud(name: str, title: str, url: str) -> Preset:
    return Preset(name, title, _CLOUD, {"url": url}, helps={"key": _KEY})


class ChatService(Service):
    type = "chat"
    purpose = CHAT
    name = N("Chat")
    note = N("A program or a cloud with a language model, for the addon Chat.")
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://api.example.com/v1"),
              help=N("It usually ends with /v1.")),
        Field("key", "secret", N("API key"), required=False, help=N("Leave it empty if the service needs none.")),
        Field("model", "text", N("Usual model"), required=False, help=N("You can also leave this empty, and choose a model in the chat.")),
        HERE, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "chat-here", N("Program on this computer"),
            N("For programs such as Ollama, LM Studio or llama-server that run next to Veil."),
            {"here": True, "url": "http://localhost:11434/v1"},
            helps={"url": N("The number is that of the program: often 11434 for Ollama, 1234 for LM Studio and 8080 for llama-server.")},
        ),
        Preset(
            "chat-home", N("Program on another computer at home"),
            N("For programs such as Ollama or LM Studio. Allow access from the network in that program first."),
            {"home": True, "plain": True},
            helps={"url": N("Use the address of that computer in your network, for example http://192.168.1.20:11434/v1.")},
        ),
        # The names of companies only say what this connects to. They do not belong to Veil.
        _cloud("chat-openai", "OpenAI (ChatGPT)", "https://api.openai.com/v1"),
        _cloud("chat-anthropic", "Anthropic (Claude)", "https://api.anthropic.com/v1"),
        _cloud("chat-gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
        _cloud("chat-groq", "Groq", "https://api.groq.com/openai/v1"),
        _cloud("chat-openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
        Preset("chat-cloud", N("Another cloud"), N("For every service that speaks the language of OpenAI. Everything that you write is sent there.")),
    )  # fmt: skip

    def speaker(self, model: str) -> Speaker:
        return Speaker(self._client, self.place, model, str(self.values.get("key") or ""))

    def test_connection(self) -> None:
        """Ask for the list of models. That costs nothing, and shows whether address, key and model are right."""
        try:
            speaker = self.speaker("")
            if (
                self.place.host == "openrouter.ai"
            ):  # Its list is open to everybody, so it says nothing about the key.
                with speaker.open("GET", "key", limit=64 * 1024, timeout=SHORT) as response:
                    if response.status != 200:
                        raise ServiceProblem("The service refused the API key, or does not allow this.")
            names = speaker.models(SHORT)
        except SpeakProblem as exc:
            raise ServiceProblem(str(exc), later=exc.later) from None
        wanted = str(self.values.get("model") or "")
        if wanted and names and not {wanted, f"{wanted}:latest"} & set(names):
            raise ServiceProblem(t("The service has no model called “{name}”. Check how it is written there.", name=wanted[:80]))  # fmt: skip
