# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What can be asked about a picture, and what becomes of the answer."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from veil.core.errors import Problem
from veil.core.i18n import N
from veil.core.letters import visible

SHORT, FULL, TAGS, NOTE = "short", "full", "tags", "note"
# What a model can write. A note only ever comes from a person.
STYLES = {
    SHORT: (N("Short description"), N("A sentence or two about what can be seen.")),
    FULL: (N("Alternative text"), N("A few sentences for people who cannot see the picture, ready for a post or a website.")),
    TAGS: (N("Search words"), N("Single words with which you find the picture again.")),
}  # fmt: skip
LANGUAGES = {"en": "English", "pt-BR": "Português do Brasil", "es": "Español"}
MAX_TEXT = 4000
MAX_TAGS, MAX_TAG = 30, 40
MAX_QUESTION = 1000  # Characters of a question that somebody writes.
BRIEF, RICH, WHOLE = "short", "rich", "whole"
DETAILS = {BRIEF: N("Short"), RICH: N("Rich"), WHOLE: N("Exhaustive")}
# Pieces of words that a model may write.
LONGEST = {
    SHORT: {BRIEF: 80, RICH: 150, WHOLE: 260}, FULL: {BRIEF: 180, RICH: 420, WHOLE: 900}, TAGS: {BRIEF: 60, RICH: 110, WHOLE: 220},
}  # fmt: skip
MOST_TAGS = {BRIEF: 9, RICH: 16, WHOLE: 28}
_THOUGHTS = re.compile(r"<think>.*?</think>", re.DOTALL)
_MARKS = " \t\n\"'`*#“”«»-"
# In the language of the answer: small models keep to it more often then. Each question says what to look for, and that a
# description neither judges nor leaves something out. Otherwise models say little and rather warn than describe.
_PLAINLY = {
    "en": "Say plainly what can be seen, without judging, guessing or leaving anything out.",
    "pt-BR": "Diga claramente o que se vê, sem julgar, sem adivinhar e sem omitir nada.",
    "es": "Di claramente lo que se ve, sin juzgar, sin adivinar y sin omitir nada.",
}
_ANSWER = {
    "en": "Answer only with the text, in English.",
    "pt-BR": "Responda somente com o texto, em português do Brasil.",
    "es": "Responde solo con el texto, en español.",
}
_ASKED = {
    "en": {
        SHORT: {
            BRIEF: "Describe this picture in one short, concrete sentence: who or what it shows, and where.",
            RICH: "Describe this picture in one or two concrete sentences: the main subject and how it looks, what it does, the place, and the"
            " most striking colours.",
            WHOLE: "Describe this picture in three or four concrete sentences: everyone and everything important in it with looks, clothes and"
            " pose, the place and the background, colours and light, and whether it is a photo, a drawing or something else.",
        },
        FULL: {
            BRIEF: "Write an alternative text for this picture, for people who cannot see it: two concrete sentences about the subject and the"
            " place, with the words that can be read if there are any. Do not begin with “image of”.",
            RICH: "Write an alternative text for this picture, for people who cannot see it: four to six concrete sentences. Describe the subjects"
            " with their looks, clothes, pose and expression, then the place, the colours, the light and the style of the picture. If words can"
            " be read, quote them. Do not begin with “image of”.",
            WHOLE: "Describe this picture completely, for someone who cannot see it, in eight to twelve concrete sentences. Begin with the main"
            " subjects: looks, body, hair, clothes, pose, expression and what they do. Go on with every other object and where it is, the place,"
            " the background, the framing and the angle, the colours, the light, and the medium or style of art. If words can be read, quote"
            " all of them. Do not begin with “image of”.",
        },
        TAGS: {
            BRIEF: "What can be seen in this picture? Answer with 4 to 9 single words in English, separated by commas.",
            RICH: "Which 10 to 16 different search words in English fit this picture? Name who and what is in it, how it looks, what happens and where."
            " Answer only with the words, separated by commas.",
            WHOLE: "Which 20 to 28 different search words in English fit this picture? Name who and what is in it, how it looks, what happens and where."
            " Answer only with the words, separated by commas.",
        },
    },
    "pt-BR": {
        SHORT: {
            BRIEF: "Descreva esta imagem em uma frase curta e concreta: quem ou o que ela mostra, e onde.",
            RICH: "Descreva esta imagem em uma ou duas frases concretas: o assunto principal e sua aparência, o que faz, o lugar e as cores que"
            " mais chamam a atenção.",
            WHOLE: "Descreva esta imagem em três ou quatro frases concretas: todas as pessoas e coisas importantes com aparência, roupas e pose, o"
            " lugar e o fundo, as cores e a luz, e se é uma foto, um desenho ou outra coisa.",
        },
        FULL: {
            BRIEF: "Escreva um texto alternativo para esta imagem, para pessoas que não podem vê-la: duas frases concretas sobre o assunto, o lugar"
            " e as palavras que podem ser lidas. Não comece com “imagem de”.",
            RICH: "Escreva um texto alternativo para esta imagem, para pessoas que não podem vê-la: de quatro a seis frases concretas. Descreva os"
            " assuntos com aparência, roupas, pose e expressão, depois o lugar, as cores, a luz e o estilo da imagem. Se houver palavras"
            " legíveis, cite-as. Não comece com “imagem de”.",
            WHOLE: "Descreva esta imagem por completo, para alguém que não pode vê-la, em oito a doze frases concretas. Comece pelos assuntos"
            " principais: aparência, corpo, cabelo, roupas, pose, expressão e o que fazem. Continue com todos os outros objetos e onde estão, o"
            " lugar, o fundo, o enquadramento e o ângulo, as cores, a luz e a técnica ou o estilo artístico. Se houver palavras legíveis,"
            " cite todas. Não comece com “imagem de”.",
        },
        TAGS: {
            BRIEF: "O que se vê nesta imagem? Responda com 4 a 9 palavras soltas em português do Brasil, separadas por vírgulas.",
            RICH: "O que se vê nesta imagem, até nos detalhes? Responda com 10 a 16 palavras soltas e diferentes em português do Brasil, separadas por"
            " vírgulas.",
            WHOLE: "O que se vê nesta imagem, até nos detalhes? Responda com 20 a 28 palavras soltas e diferentes em português do Brasil, separadas por"
            " vírgulas.",
        },
    },
    "es": {
        SHORT: {
            BRIEF: "Describe esta imagen en una frase corta y concreta: a quién o qué muestra, y dónde.",
            RICH: "Describe esta imagen en una o dos frases concretas: el tema principal y su aspecto, lo que hace, el lugar y los colores que más"
            " llaman la atención.",
            WHOLE: "Describe esta imagen en tres o cuatro frases concretas: todas las personas y cosas importantes con su aspecto, ropa y postura,"
            " el lugar y el fondo, los colores y la luz, y si es una foto, un dibujo u otra cosa.",
        },
        FULL: {
            BRIEF: "Escribe un texto alternativo para esta imagen, para personas que no pueden verla: dos frases concretas sobre el tema, el lugar"
            " y las palabras que se pueden leer. No empieces con “imagen de”.",
            RICH: "Escribe un texto alternativo para esta imagen, para personas que no pueden verla: de cuatro a seis frases concretas. Describe los"
            " temas con su aspecto, ropa, postura y expresión, luego el lugar, los colores, la luz y el estilo de la imagen. Si hay palabras"
            " legibles, cítalas. No empieces con “imagen de”.",
            WHOLE: "Describe esta imagen por completo, para alguien que no puede verla, en ocho a doce frases concretas. Empieza por los temas"
            " principales: aspecto, cuerpo, pelo, ropa, postura, expresión y lo que hacen. Sigue con todos los demás objetos y dónde están, el"
            " lugar, el fondo, el encuadre y el ángulo, los colores, la luz y la técnica o el estilo artístico. Si hay palabras legibles,"
            " cítalas todas. No empieces con “imagen de”.",
        },
        TAGS: {
            BRIEF: "¿Qué se ve en esta imagen? Responde con 4 a 9 palabras sueltas en español, separadas por comas.",
            RICH: "¿Qué se ve en esta imagen, hasta en los detalles? Responde con 10 a 16 palabras sueltas y distintas en español, separadas por comas.",
            WHOLE: "¿Qué se ve en esta imagen, hasta en los detalles? Responde con 20 a 28 palabras sueltas y distintas en español, separadas por comas.",
        },
    },
}  # fmt: skip

# One look at a picture is enough for a text and search words. So this asks for both at once.
_BOTH = {
    "en": 'Do two things in one answer. First, the text: {asked} Second, the search words: {count} different single words in English for who and what is in'
    ' the picture, how it looks, what happens, where it is, its colours and its style. Answer only with JSON in this form: {{"caption": "the text", "tags": ["word", "word"]}}.'
    " Write everything in English.",
    "pt-BR": 'Faça duas coisas em uma só resposta. Primeiro, o texto: {asked} Segundo, as palavras de busca: {count} palavras soltas e diferentes em português do Brasil para'
    ' quem e o que está na imagem, sua aparência, o que acontece, onde é, suas cores e seu estilo. Responda somente com JSON nesta forma: {{"caption": "o texto", "tags": ["palavra",'
    ' "palavra"]}}. Escreva tudo em português do Brasil.',
    "es": 'Haz dos cosas en una sola respuesta. Primero, el texto: {asked} Segundo, las palabras de búsqueda: {count} palabras sueltas y distintas en español para'
    ' quién y qué hay en la imagen, su aspecto, lo que ocurre, dónde es, sus colores y su estilo. Responde solo con JSON de esta forma: {{"caption": "el texto", "tags": ["palabra",'
    ' "palabra"]}}. Escribe todo en español.',
}  # fmt: skip


def clean_question(text: object) -> str:
    """Return what somebody wants to ask instead, as one line. It never looks like an option or like a place for a picture."""
    if not isinstance(text, str) or len(text) > MAX_QUESTION * 2:
        raise Problem("This question is too long. Please make it shorter.")
    return visible(text.replace("<__", "").replace("<|", ""), MAX_QUESTION).strip().lstrip("-").strip()


@dataclass(frozen=True)
class Wish:
    """What somebody wants to know. ``model`` is a part of the local program, or a service as ``service:<id>``.

    ``own`` is a question in place of Veil's. Search words always need Veil's own one.
    """

    style: str
    language: str
    model: str
    detail: str = RICH
    own: str = ""
    also: bool = False  # Search words, too, from the same look at the picture.

    @property
    def both(self) -> bool:
        return self.also and self.style != TAGS

    @property
    def styles(self) -> tuple[str, ...]:
        """All texts that somebody wants."""
        return (self.style, TAGS) if self.both else (self.style,)

    @property
    def question(self) -> str:
        if self.style == TAGS:
            return _ASKED[self.language][TAGS][self.detail]
        asked = self.own or f"{_ASKED[self.language][self.style][self.detail]} {_PLAINLY[self.language]}"
        if self.both:
            return _BOTH[self.language].format(asked=asked, count=MOST_TAGS[self.detail])
        return f"{asked} {_ANSWER[self.language]}"

    @property
    def longest(self) -> int:
        return LONGEST[self.style][self.detail] + (LONGEST[TAGS][self.detail] * 2 if self.both else 0)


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


def _string(text: str) -> str:
    """Read the inside of a JSON text, also if a model wrote it in a wrong way."""
    try:
        return str(json.loads(f'"{text}"', strict=False))
    except ValueError:
        return text.replace('\\"', '"').replace("\\n", " ")


def read_both(answer: str) -> tuple[str, str]:
    """Take a text and search words apart. An answer may end too early or be no JSON at all, and then what is there counts."""
    text = _THOUGHTS.sub(" ", answer).split("<think>")[0]
    caption = re.search(r'"caption"\s*:\s*"((?:[^"\\]|\\.)*)', text, re.DOTALL)
    tags = re.search(r'"tags"\s*:\s*(?:\[([^\]]*)|"([^"]*))', text, re.DOTALL)
    if caption is None and tags is None:
        return ("", "") if text.lstrip(" `\njson").startswith("{") else (text, "")
    words = (tags[1] if tags[1] is not None else tags[2]) if tags else ""
    return _string(caption[1]) if caption else "", ", ".join(_string(part.strip(' \n"')) for part in words.split(","))  # fmt: skip


def texts_of(wish: Wish, answer: str) -> dict[str, str]:
    """Return what was written for each kind of text. What has no words is missing."""
    found = dict(zip(wish.styles, read_both(answer), strict=True)) if wish.both else {wish.style: answer}
    return {style: text for style, given in found.items() if (text := tidy(style, given))}
