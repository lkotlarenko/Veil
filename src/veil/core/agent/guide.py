# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lets a model show somebody around in Veil. It only names places that exist: those of the addons that are switched on, and the
settings in ``places.json``. That file is the map of the settings page, and ``tests/test_ui_settings.py`` keeps both the same."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.agent.schema import fields, text
from veil.core.agent.tools import AgentTool, ToolAnswer, ToolSource
from veil.core.i18n import N, shell_text, t

if TYPE_CHECKING:
    from veil.core.described import Described
    from veil.core.job import Job

GUIDE = "~guide"
FOUND = 8
_LEAST = 3  # Letters. Shorter words are in everything.
_EMPTY = frozenset(("the", "and", "for", "with", "how", "can", "where", "what", "which", "change", "does", "into", "from", "this", "that", "veil", "uma", "uno", "una", "para", "por", "com", "con", "como", "onde", "donde", "que"))  # fmt: skip
TOOLS = (
    AgentTool("find_place", N("Look for a place in Veil"), "Use this for every question about Veil itself: where a setting is, how to do something, or which tool is the right one."
              " It knows all tools and settings that this person has. Answer only with what it returns, never with menus that you remember. Copy its links as Markdown, exactly as they are:"
              " the person gets buttons from them.",
              fields("words", words=text("What the person wants, in two to eight words, such as: pair phone, compress folder, dark theme.", 200, minLength=1))),
    AgentTool("list_tools", N("Look at all tools of Veil"), "All tools of Veil that this person has, with what each is good for.", fields()),
)  # fmt: skip


@dataclass(frozen=True)
class Place:
    title: str
    path: str
    about: str
    where: str
    names: str  # What counts most.
    words: str
    how: str = ""


# What people ask most often, and what one place alone does not tell. The names in quotation marks are those of the page.
def _ways() -> dict[str, str]:
    def name(text: str) -> str:
        return f"“{shell_text(text)}”"

    return {
        "security/devices": f"On the computer that runs Veil, switch on {name('Allow devices on my Wi-Fi')}. Then choose {name('Connect a phone')}, and point the camera of the phone at the code. It works once, for two minutes. Both have to be in the same Wi-Fi.",
        "general/veil-as-an-app": "On a phone, first trust the certificate of Veil, then choose “Install app” or “Add to Home Screen” in the menu of the browser.",
        "users/people": f"Choose {name('Add a person')}. Everybody gets an own password and own things. The owner decides which folders each of them may see.",
        "backup/make-a-backup": "Choose the kind of backup and a password for it. Veil makes one file. Keep it on another device.",
        "addons/built-in-addons": "Each tool has a switch. One that is off needs nothing and appears nowhere, and keeps what it has stored. Its settings are below its name.",
        "folders/your-folders": "Add a folder by clicking. Each tool says for itself which of them it uses, and the owner chooses who may see each one.",
        "advanced/helper-programs": "Veil downloads and checks free programs such as FFmpeg with one click. Nothing else has to be installed.",
        "gamepad/buttons": "Press the button that should do something, and choose what it does.",
    }  # fmt: skip


@cache
def _map() -> Sequence[Mapping[str, Any]]:
    return tuple(json.loads((Path(__file__).parent / "places.json").read_text("utf-8")))


def plain(words: str) -> str:
    """Words without capitals and accents."""
    return "".join(one for one in unicodedata.normalize("NFKD", words.casefold()) if not unicodedata.combining(one))  # fmt: skip


def slug(title: str) -> str:
    """The part of an address for a title, as the settings page makes it."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _fits(words: frozenset[str], one: str) -> float:
    """A word also fits a little if it only begins like the wanted one, as in “compress” and “compressor”."""
    stem = one[: max(4, len(one) - 2)]
    return 1.0 if one in words else 0.7 if any(word.startswith(stem) or (len(word) >= 4 and one.startswith(word)) for word in words) else 0.0  # fmt: skip


def _ranked(places: Sequence[Place], wanted: Sequence[str]) -> list[tuple[float, Place]]:
    """The best places first. Words in a name count most, and a word that fits few places says more than one that fits many."""
    split = [(frozenset(re.findall(r"\w+", place.names)), frozenset(re.findall(r"\w+", place.words))) for place in places]  # fmt: skip
    scores = [0.0] * len(places)
    for one in wanted:
        found = [max(3 * _fits(names, one), _fits(words, one)) for names, words in split]
        rare = math.log(1 + len(places) / max(1, sum(score > 0 for score in found)))
        scores = [score + more * rare for score, more in zip(scores, found, strict=True)]
    return sorted(((score, place) for score, place in zip(scores, places, strict=True) if score), key=lambda one: -one[0])  # fmt: skip


class VeilGuide:
    """``addons`` are those that are on, and ``asleep`` those that somebody switched off."""

    def __init__(self, addons: Callable[[], Sequence[type[Described]]], asleep: Callable[[], Sequence[type[Described]]], *, owner: bool) -> None:  # fmt: skip
        self._addons = addons
        self._asleep = asleep
        self._owner = owner

    def source(self) -> ToolSource:
        return ToolSource(GUIDE, N("Help with Veil"), "compass", TOOLS, self.use, note=N("Knows every tool and setting of this Veil, and shows buttons that lead there."), prefix="veil")  # fmt: skip

    def use(self, job: Job, name: str, given: Mapping[str, Any]) -> ToolAnswer:
        return ToolAnswer(self.find_place(**given) if name == "find_place" else self.list_tools())

    def list_tools(self) -> str:
        return "\n".join(
            f"- [{addon.name}](#/{addon.id}): {t(addon.description)}" for addon in self._addons()
        )

    def find_place(self, words: str) -> str:
        wanted = [one for one in dict.fromkeys(re.findall(r"\w+", plain(words))) if len(one) >= _LEAST and one not in _EMPTY][:8]  # fmt: skip
        found = _ranked(self._places(), wanted)
        chosen = [place for score, place in found if score >= found[0][0] / 3][:FOUND]
        if not chosen:
            return "There is no such place in Veil. Say so, and do not invent one. Other words may help, or list_tools."
        return "\n".join(f"- [{one.title}](#/{one.path}) ({one.where}): {one.about}{' ' + one.how if one.how else ''}" for one in chosen)  # fmt: skip

    def _places(self) -> list[Place]:
        return [*self._tools(), *self._settings()]

    def _tools(self) -> list[Place]:
        found = []
        for addon in self._addons():
            about, words = t(addon.description), f"{addon.description} {addon.words} {t(addon.words)} {' '.join(addon.tips)}"  # fmt: skip
            found.append(Place(addon.name, addon.id, about, t("Addon"), plain(f"{addon.name} {addon.id}"), plain(f"{about} {words}"), " ".join(t(tip) for tip in addon.tips)))  # fmt: skip
            found += [
                Place(t(one.title), f"{addon.id}/{one.path}", t(one.text), addon.name, plain(f"{one.title} {t(one.title)}"), plain(f"{one.words} {one.text} {t(one.text)} {addon.name}"))
                for one in addon.shortcuts
            ]  # fmt: skip
            found += [
                Place(t(one.label), f"settings/addons/built-in-addons/{addon.id}/{slug(str(one.label))}", t(one.help) if one.help else t("A setting of {name}.", name=addon.name),
                      addon.name, plain(f"{one.label} {t(one.label)}"), plain(f"{addon.name} {one.help}"))
                for one in addon.settings_schema if not addon.frame and (self._owner or one.kind not in {"folders", "service"})
            ]  # fmt: skip
        for addon in self._asleep():
            found.append(Place(addon.name, f"settings/addons/built-in-addons/{addon.id}", f"{t(addon.description)} {t('This addon is switched off. You can switch it on here.')}",
                               t("Settings"), plain(addon.name), plain(f"{addon.description} {t(addon.description)} {addon.words}")))  # fmt: skip
        return found

    def _settings(self) -> list[Place]:
        found = []
        ways = _ways()
        for part in _map():
            if part["owner"] and not self._owner:
                continue
            name, about = shell_text(part["name"]), shell_text(part["text"])
            found.append(Place(name, f"settings/{part['id']}", about, t("Settings"), plain(f"{part['name']} {name}"), plain(f"{part['text']} {about}")))  # fmt: skip
            for card in part["cards"]:
                if card["owner"] and not self._owner:
                    continue
                path, title = f"{part['id']}/{slug(card['title'])}", shell_text(card["title"])
                options = [one for one in card["options"] if self._owner or one not in card["hidden"]]
                inside = ", ".join(shell_text(one) for one in options)
                found.append(Place(title, f"settings/{path}", f"{inside or about}.", f"{t('Settings')} › {name}", plain(f"{card['title']} {title}"),
                                   plain(f"{card['words']} {shell_text(card['words'])} {part['name']} {name}"), ways.get(path, "")))  # fmt: skip
                found += [Place(shell_text(one), f"settings/{path}/{slug(one)}", title, f"{t('Settings')} › {name}", plain(f"{one} {shell_text(one)}"), plain(f"{title} {card['words']}"), ways.get(path, "")) for one in options]  # fmt: skip
        return found
