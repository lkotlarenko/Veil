# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a part of Veil can say to people, and what it declares for that."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, TypeVar

from veil.core.glances import shorten
from veil.core.i18n import N

MAX_TITLE, MAX_BODY = 120, 300
MAX_ACTIONS = 3
LATEST = 2.0**38  # Far in the future, but every part of Veil can still count with it.
TOPIC_ID = re.compile(r"[a-z][a-z0-9-]{0,30}")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,99}")
_PATH = re.compile(r"[A-Za-z0-9/_.~%-]{0,200}")


class NoteError(TypeError):
    """A part of Veil says something in a wrong way. This is a programming mistake."""


@dataclass(frozen=True)
class Topic:
    """Something that an addon can tell about. The owner switches each one on or off.

    ``usual`` tells whether it is on as soon as the owner wants to hear from this addon at all. ``settings`` names settings
    of the addon that belong to it, such as a time of the day. The page for notifications shows them next to the switch.
    ``outside`` is for what is nobody else's business at all: calm words without the name of the addon, such as "Medicine
    reminder". Screens outside of Veil then only show these, until somebody chooses otherwise.
    """

    id: str
    label: str
    help: str = ""
    usual: bool = True
    settings: tuple[str, ...] = ()
    outside: str = ""


@dataclass(frozen=True)
class Action:
    """A button of a notification. The addon hears about it in ``note_action``."""

    id: str
    label: str


DONE = Action("done", N("Done"))


@dataclass(frozen=True)
class Note:
    """A notification.

    ``title`` and ``text`` may also appear outside of Veil, on the screen of this computer or on a locked phone. Whatever is
    nobody else's business belongs into ``private``, which only the list in Veil shows. ``path`` is the place in the addon to
    open. A new note with the same ``key`` replaces the old one. A ``silent`` note only appears in the list. ``told`` means that open
    pages say the same already, so they do not say it twice.
    """

    topic: str
    title: str
    text: str = ""
    private: str = ""
    path: str = ""
    key: str = ""
    actions: tuple[Action, ...] = ()
    silent: bool = False
    told: bool = False


@dataclass(frozen=True)
class Reminder(Note):
    """A note for a certain moment, in seconds since 1970. It needs a ``key``, and a new one with the same key replaces it."""

    actions: tuple[Action, ...] = (DONE,)
    at: float = 0.0


Told = TypeVar("Told", bound=Note)


@dataclass(frozen=True)
class Source:
    """A part of Veil that can say something.

    ``due`` is asked at the moment of a reminder, and returns what to say now, or nothing. ``act`` hears which button was
    pressed. ``plan`` is called when reminders may be missing, such as after the owner switched them on.
    """

    id: str
    name: str
    icon: str
    topics: tuple[Topic, ...]
    due: Callable[[Reminder], Note | None] = lambda reminder: reminder
    act: Callable[[str, str], None] = lambda key, action: None
    plan: Callable[[float], None] = lambda now: None
    usual: bool = False  # Whether it is on as soon as notifications are.
    page: bool = True  # Whether paths are inside of the page of an addon.
    kind: Literal["veil", "addon"] = "addon"

    def topic(self, topic_id: str) -> Topic | None:
        return next((topic for topic in self.topics if topic.id == topic_id), None)

    def href(self, path: str) -> str:
        """The place in Veil that belongs to a path of this source."""
        return f"{self.id}/{path}".rstrip("/") if self.page else path


def check_topics(topics: tuple[Topic, ...], settings: set[str]) -> None:
    if len({topic.id for topic in topics}) != len(topics):
        raise NoteError("Two topics have the same id.")
    for topic in topics:
        if not TOPIC_ID.fullmatch(topic.id) or not topic.label or set(topic.settings) - settings:
            raise NoteError(f"The topic {topic.id!r} is not declared correctly.")


def check_key(key: str) -> str:
    if not _KEY.fullmatch(key):
        raise NoteError("The key of a notification is up to 100 letters, digits and the signs : . _ -")
    return key


def clean(note: Told, name: str) -> Told:
    """Return a note whose texts are short and harmless. Keys, paths and actions come from the program and have to be right."""
    if note.key or isinstance(note, Reminder):
        check_key(note.key)
    if not _PATH.fullmatch(note.path):
        raise NoteError("The path of a notification has signs that do not belong into an address.")
    if len(note.actions) > MAX_ACTIONS or any(
        not TOPIC_ID.fullmatch(item.id) or not item.label for item in note.actions
    ):
        raise NoteError("The actions of a notification are not right.")
    if isinstance(note, Reminder) and not (math.isfinite(note.at) and 0 <= note.at <= LATEST):
        raise NoteError("There is no such moment.")
    return replace(
        note,
        title=shorten(note.title, MAX_TITLE) or name,
        text=shorten(note.text, MAX_BODY),
        private=shorten(note.private, MAX_BODY),
        actions=tuple(Action(item.id, shorten(item.label, 30)) for item in note.actions),
    )
