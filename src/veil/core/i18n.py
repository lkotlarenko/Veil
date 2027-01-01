# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The languages of Veil.

The English text in the code is the key of every translation, so English loads nothing at all. The other languages lie in
``locales/<language>.json`` of Veil and of every addon. A text without a translation stays in English.

- ``t`` returns a text in the language of the person who gets the answer. Texts with values name them: ``t("Saved to {name}", name=name)``.
- ``many`` does the same for texts about a number.
- ``N`` marks a text that is written down before anybody asks for it, such as a constant. It becomes a translation when it leaves
  Veil, because ``t`` takes it, too. Messages of a ``Problem`` and what addons say about themselves need no mark.

``scripts/i18n_check.py`` finds all of them. See docs/TRANSLATING.md.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

log = logging.getLogger("veil")
ENGLISH = "en"
AUTOMATIC = "auto"
VEIL = Path(__file__).resolve().parent.parent
LOCALES = VEIL / "locales"
MAX_CATALOG = 4 * 1024**2
MAX_WISHES = 20

Words = str | dict[str, str]
Catalogs = Mapping[str, Mapping[str, Words]]  # The words of an addon by other people, for each language.
P = ParamSpec("P")
R = TypeVar("R")
_current: ContextVar[str] = ContextVar("language", default=ENGLISH)
_loading = threading.Lock()


class Text(str):
    """An English text that remembers what it was made from, so that it can be translated later."""

    __slots__ = ("catalogs", "key", "values")
    key: str
    values: Mapping[str, Any]
    catalogs: Catalogs | None


def N(text: str, **values: Any) -> Text:
    made = Text(_put(text, values))
    made.key, made.values, made.catalogs = text, values, None
    return made


def by_others(text: str, catalogs: Catalogs) -> Text:
    """Mark a text of an addon by other people. Only its own words translate it, never those of Veil."""
    made = N(text)
    made.catalogs = catalogs
    return made


def glossary(text: str) -> dict[str, Text]:
    """Read a list of words with their meanings, such as ``neko cat|inu dog``. Only the meanings are translated."""
    pairs = (pair.partition(" ") for pair in text.replace("\n", "|").split("|") if pair)
    return {word: N(meaning) for word, _, meaning in pairs}


def t(text: str, /, **values: Any) -> str:
    """Return the text in the language of whoever is asking."""
    key: str = text
    language, catalogs = _current.get(), None
    if isinstance(text, Text):
        key, values, catalogs = text.key, {**text.values, **values}, text.catalogs
    if language == ENGLISH:
        return _put(key, values)
    if found := (program_words(language) if catalogs is None else catalogs.get(language, {})).get(key):
        key = found if isinstance(found, str) else found.get("other", key)
    return _put(key, values)


def many(count: int | float, one: str, other: str, /, **values: Any) -> str:
    """Return a text about a number, which stands where the text has ``{n}``. The key is the text for many."""
    language = _current.get()
    text = one if count == 1 else other
    if language != ENGLISH and (found := program_words(language).get(other)):
        text = (
            found if isinstance(found, str) else found.get(form(language, count)) or found.get("other", other)
        )
    return _put(text, {"n": number_text(count), **values})


def together(names: Sequence[str]) -> str:
    """Return names as people list them, such as "Tea, milk and bread"."""
    *first, last = names or [""]
    return t("{names} and {last}", names=", ".join(first), last=last) if first else last


def _put(text: str, values: Mapping[str, Any]) -> str:
    if not values:
        return text
    # Only whole names: a translation can never reach into a value, as ``str.format`` would allow.
    return re.sub(r"\{(\w+)\}", lambda match: said(values.get(match[1], match[0])), text)


def said(value: Any) -> str:
    """Return a value as people read it. What Veil itself says is translated, everything else stays as it is."""
    if isinstance(value, Text):
        return t(value)
    if isinstance(value, Exception) and value.args and isinstance(value.args[0], str):
        return t(value.args[0])
    return str(value)


def spoken(data: Any) -> Any:
    """Return an answer with a translation for every ``N`` in it, on its way to a page."""
    if _current.get() == ENGLISH:
        return data
    if isinstance(data, Text):
        return t(data)
    if isinstance(data, dict):
        return {key: spoken(value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [spoken(value) for value in data]
    return data


# --- Which language ---


def language() -> str:
    return _current.get()


@contextmanager
def speaking(language: str) -> Iterator[None]:
    """Everything inside happens for somebody who reads this language."""
    token = _current.set(language if language in languages() else ENGLISH)
    try:
        yield
    finally:
        _current.reset(token)


def in_this_language(work: Callable[P, R]) -> Callable[P, R]:
    """Return ``work`` for another thread, which would speak English otherwise."""
    language = _current.get()

    def working(*args: P.args, **options: P.kwargs) -> R:
        with speaking(language):
            return work(*args, **options)

    return working


@cache
def languages() -> Mapping[str, str]:
    """All languages of Veil with their own names."""
    found: dict[str, str] = json.loads((LOCALES / "languages.json").read_text("utf-8"))
    return found


def choose(wishes: str) -> str:
    """Return the best language for the ``Accept-Language`` of a browser."""
    ranked = []
    for index, wish in enumerate(wishes.split(",")[:MAX_WISHES]):
        name, _, rank = wish.strip().partition(";q=")
        try:
            ranked.append((-float(rank or 1), index, name.strip().lower()))
        except ValueError:
            continue
    known = {code.lower(): code for code in languages()}
    for _, _, name in sorted(ranked):
        if name in known:
            return known[name]
        for code in known:
            if code.split("-")[0] == name.split("-")[0]:
                return known[code]
    return ENGLISH


# --- Words ---


def read_catalog(file: Path) -> dict[str, dict[str, Words]]:
    """Read the words of one language. They have parts, such as ``page`` and ``program``."""
    if file.stat().st_size > MAX_CATALOG:
        raise ValueError(f"{file.name} is too large")
    return clean_catalog(json.loads(file.read_text("utf-8")))


def clean_catalog(value: Any) -> dict[str, dict[str, Words]]:
    """Keep only what is a text, or one text for every form of a number."""
    if not isinstance(value, dict):
        raise ValueError("A catalog is an object.")
    return {
        str(part): {
            key: word
            for key, word in words.items()
            if isinstance(word, str)
            or (isinstance(word, dict) and all(isinstance(one, str) for one in word.values()))
        }
        for part, words in value.items()
        if isinstance(words, dict)
    }


@cache
def page_words(language: str, part: str) -> bytes | None:
    """Return the words for a part of the page as a script: ``home``, ``shell`` or the id of an addon."""
    if language not in languages() or not re.fullmatch(r"[a-z0-9-]{1,40}", part):
        return None
    own = part in {"home", "shell"}
    file = LOCALES / f"{language}.json" if own else VEIL / "addons" / part / "locales" / f"{language}.json"
    if not file.is_file():
        return None
    return words_script(read_catalog(file).get(part if own else "page", {}))


def words_script(words: Mapping[str, Words]) -> bytes:
    """Words as a module that a page can load."""
    return f"export default {json.dumps(words, ensure_ascii=False, separators=(',', ':'))};\n".encode()


@cache
def _program_words(language: str) -> Mapping[str, Words]:
    found: dict[str, Words] = {}
    for file in (*sorted((VEIL / "addons").glob(f"*/locales/{language}.json")), LOCALES / f"{language}.json"):
        try:
            found.update(read_catalog(file).get("program", {}))
        except (OSError, ValueError):
            log.exception("The words of %s cannot be read", file.name)
    return found


def program_words(language: str) -> Mapping[str, Words]:
    """All words that Veil and its addons say themselves. They are read when somebody needs this language for the first time."""
    if language == ENGLISH or language not in languages():
        return {}  # The code has the English texts.
    with _loading:
        return _program_words(language)


@cache
def _shell_words(language: str) -> Mapping[str, Words]:
    return read_catalog(LOCALES / f"{language}.json").get("shell", {})


def shell_text(text: str) -> str:
    """What the page calls something, in the language of whoever asks."""
    now = language()
    said_there = _shell_words(now).get(text) if now != ENGLISH and now in languages() else None
    return said_there if isinstance(said_there, str) else text


# --- Numbers and days ---


def _east_slavic(count: float) -> str:
    if count % 1:
        return "other"
    if count % 10 == 1 and count % 100 != 11:
        return "one"
    return "few" if count % 10 in {2, 3, 4} and count % 100 not in {12, 13, 14} else "many"


def _polish(count: float) -> str:
    return "one" if count == 1 else "many" if _east_slavic(count) == "one" else _east_slavic(count)


def _arabic(count: float) -> str:
    if count in {0, 1, 2}:
        return ("zero", "one", "two")[int(count)]
    rest = count % 100
    return "other" if count % 1 else "few" if 3 <= rest <= 10 else "many" if rest >= 11 else "other"


_FORMS: dict[str, Callable[[float], str]] = {
    **dict.fromkeys(("pt", "fr"), lambda count: "one" if 0 <= count < 2 else "other"),
    **dict.fromkeys(("ja", "zh", "ko", "vi", "th", "id"), lambda count: "other"),
    **dict.fromkeys(("ru", "uk", "be"), _east_slavic),
    "pl": _polish,
    "ar": _arabic,
}


def form(language: str, count: float) -> str:
    """Return which form of a text this number needs. These are the rules of Unicode, as in the browser."""
    rule = _FORMS.get(language.split("-")[0])
    return rule(count) if rule else "one" if count == 1 else "other"


_SEPARATORS = {"en": (",", "."), "ja": (",", "."), "zh": (",", "."), "ko": (",", "."), "th": (",", "."), "he": (",", "."),
               "fr": ("\u202f", ","), "ru": ("\u00a0", ","), "uk": ("\u00a0", ","), "pl": ("\u00a0", ",")}  # fmt: skip


def number_text(value: int | float, digits: int = 3) -> str:
    """Write a number as people do in the current language, with up to so many digits behind the point."""
    thousands, point = _SEPARATORS.get(_current.get().split("-")[0], (".", ","))
    text = f"{value:,}" if isinstance(value, int) else f"{value:,.{digits}f}".rstrip("0").rstrip(".")
    if _current.get().split("-")[0] in {"es", "pl"} and abs(value) < 10_000:
        text = text.replace(",", "")
    return text.translate({ord(","): thousands, ord("."): point})


def day_text(day: date, *, year: bool = False) -> str:
    """Write a day such as "March 9" with words from the catalog."""
    month = t(_MONTHS[day.month - 1])
    if year:
        return t("{month} {day}, {year}", month=month, day=day.day, year=day.year)
    return t("{month} {day}", month=month, day=day.day)


_MONTHS = (N("January"), N("February"), N("March"), N("April"), N("May"), N("June"), N("July"), N("August"),
           N("September"), N("October"), N("November"), N("December"))  # fmt: skip
