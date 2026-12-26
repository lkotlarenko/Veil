# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What can be asked about a picture, and what becomes of the answer."""

from __future__ import annotations

import re
from dataclasses import dataclass

from veil.core.i18n import N
from veil.core.letters import visible

SHORT, FULL, TAGS, NOTE = "short", "full", "tags", "note"
# What a model can write. A note only ever comes from a person.
STYLES = {
    SHORT: (N("Short description"), N("One sentence about what can be seen.")),
    FULL: (N("Alternative text"), N("A few sentences for people who cannot see the picture, ready for a post or a website.")),
    TAGS: (N("Search words"), N("Single words with which you find the picture again.")),
}  # fmt: skip
LANGUAGES = {"en": "English", "pt-BR": "Português do Brasil", "es": "Español"}
MAX_TEXT = 2000
MAX_TAGS, MAX_TAG = 12, 40
LONGEST = {SHORT: 90, FULL: 260, TAGS: 60}  # Pieces of words that a model may write.
_THOUGHTS = re.compile(r"<think>.*?</think>", re.DOTALL)
_MARKS = " \t\n\"'`*#“”«»-"
# In the language of the answer: small models keep to it more often then.
_ASKED = {
    "en": {
        SHORT: "Describe this picture in one short, factual sentence. Answer only with the sentence, in English.",
        FULL: "Write an alternative text for this picture, for people who cannot see it: two or three factual sentences about what is"
        " shown, its colours and any words that can be read. Do not begin with “image of”. Answer only with the text, in English.",
        TAGS: "What can be seen in this picture? Answer with 4 to 9 single words in English, separated by commas.",
    },
    "pt-BR": {
        SHORT: "Descreva esta imagem em uma frase curta e objetiva. Responda somente com a frase, em português do Brasil.",
        FULL: "Escreva um texto alternativo para esta imagem, para pessoas que não podem vê-la: duas ou três frases objetivas sobre o que"
        " aparece, as cores e as palavras que podem ser lidas. Não comece com “imagem de”. Responda somente com o texto, em português do Brasil.",
        TAGS: "O que se vê nesta imagem? Responda com 4 a 9 palavras soltas em português do Brasil, separadas por vírgulas.",
    },
    "es": {
        SHORT: "Describe esta imagen en una frase corta y objetiva. Responde solo con la frase, en español.",
        FULL: "Escribe un texto alternativo para esta imagen, para personas que no pueden verla: dos o tres frases objetivas sobre lo que"
        " aparece, los colores y las palabras que se pueden leer. No empieces con “imagen de”. Responde solo con el texto, en español.",
        TAGS: "¿Qué se ve en esta imagen? Responde con 4 a 9 palabras sueltas en español, separadas por comas.",
    },
}


@dataclass(frozen=True)
class Wish:
    """What somebody wants to know. ``model`` is a part of the local program, or a service as ``service:<id>``."""

    style: str
    language: str
    model: str

    @property
    def question(self) -> str:
        return _ASKED[self.language][self.style]


def split_tags(text: str) -> list[str]:
    """Return single search words. Each of them once, whatever a model repeats."""
    found: dict[str, str] = {}
    for part in re.split(r"[,;\n•·]+", text):
        tag = visible(part, MAX_TAG).strip(_MARKS + ".:")
        if tag and len(tag.split()) <= 4:
            found.setdefault(tag.casefold(), tag)
    return list(found.values())[:MAX_TAGS]


def tidy(style: str, answer: str) -> str:
    """Return plain words, or nothing if the answer has none. It comes from a model that read a picture of a stranger."""
    text = _THOUGHTS.sub(" ", answer).split("<think>")[0]
    if style == TAGS:
        return ", ".join(split_tags(text))
    text = visible(text, MAX_TEXT).strip(_MARKS)
    return text if any(sign.isalnum() for sign in text) else ""
