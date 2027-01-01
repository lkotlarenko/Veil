# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon says about itself, after every word of it was checked, see manifest.py."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from veil.core.calendar_feeds import Feed
from veil.core.finding import Shortcut
from veil.core.glances import Widget
from veil.core.measures import Measure
from veil.core.notifications.notes import Topic
from veil.core.settings import Setting

EVERYWHERE = "*"
# The programs that addons by other people may use, and only through checks of Veil. The names are for people.
GUEST_PROGRAMS = {"ffmpeg": "FFmpeg"}


@dataclass(frozen=True)
class Capabilities:
    """Everything an addon may touch. Whatever is missing here is refused.

    ``folders`` names settings of kind "folders". ``network`` lists the names of servers that it may ask, and
    ``*`` stands for every public one. ``shared_folders`` allows new files in
    folders that other addons share, and ``input_files`` the files that the user
    hands over. ``study_cards`` allows to give cards to an addon that keeps them,
    ``calendar_feeds`` to read the dates of all others, ``other_measures`` their numbers of each day, and ``own_servers`` to ask servers that
    the owner typed in, which may be at home. ``captions`` allows to describe pictures in words, and to read these words, and
    ``language_models`` to ask a model in words, on this computer or at a service of the owner. ``storage`` allows files of
    its own, which are kept until the addon deletes them. ``required_binaries`` are other programs that it
    starts. Veil offers to fetch those that are in ``core/binary_catalog.py``.

    The rest is for addons by other people. ``database`` allows a database of its own, ``library`` a folder for
    files, ``offer_files`` names the kinds of these that other addons may use, ``keep_files`` lets
    others put files in, ``services`` allows a folder at a service that the owner chooses in the
    settings, and ``badge`` a small sign next to its name. ``notifications`` lets it say something outside of its page,
    ``dates`` show something in a calendar, ``search`` be found by the search of Veil, ``measures`` have numbers in the statistics,
    ``sharing`` offer something to other people who use this Veil, and ``stay_awake`` ask not to be put to rest for a while.
    ``tools`` lets it offer something that a language model can do, ``resolve_links`` names the websites behind whose links it finds
    files, ``speech`` allows to write down what is said, ``read_text`` to read the text in pictures, ``voice_input``
    to get the words that somebody speaks into a field, and ``own_times`` to do something
    by itself at certain moments.
    """

    folders: tuple[str, ...] = ()
    network: tuple[str, ...] = ()
    shared_folders: bool = False
    input_files: bool = False
    study_cards: bool = False
    calendar_feeds: bool = False
    other_measures: bool = False
    own_servers: bool = False
    captions: bool = False
    language_models: bool = False
    agent_tools: bool = False  # Whether it lets a model use the tools of all others, after asking.
    make_addons: bool = (
        False  # Whether it lets people write addons and try them, see core/community/workshop.py.
    )
    storage: bool = False
    required_binaries: tuple[str, ...] = ()
    database: bool = False
    library: bool = False
    offer_files: tuple[str, ...] = ()
    keep_files: bool = False
    services: bool = False
    badge: bool = False
    notifications: bool = False
    dates: bool = False
    search: bool = False
    measures: bool = False
    sharing: bool = False
    stay_awake: bool = False
    tools: bool = False
    resolve_links: tuple[str, ...] = ()
    speech: bool = False
    read_text: bool = False
    voice_input: bool = False
    own_times: bool = False
    web_search: bool = (
        False  # Only for addons of Veil: whether it searches the web with the engines of this person.
    )
    link_finders: bool = (
        False  # Only for addons of Veil: whether others may find the files behind a link for it.
    )

    def reaches(self, host: str) -> bool:
        """Tell whether the addon may ask this server."""
        host = host.lower().rstrip(".")
        return any(
            name in {EVERYWHERE, host} or (name.startswith("*.") and host.endswith(name[1:]))
            for name in self.network
        )


@dataclass(frozen=True)
class Accepts:
    """What other addons can hand over. ``action`` is a verb for a button, such as "Compress"."""

    action: str
    kinds: tuple[str, ...]
    endings: tuple[str, ...] = ()  # Of a kind that is named here, only files with these endings.
    actions: Mapping[str, str] = field(
        default_factory=dict
    )  # Another text of the button for some of the kinds.


@dataclass(frozen=True)
class AcceptsLinks:
    """An address that other addons can hand over. ``needs`` names a switch that has to be on.

    ``what`` says what is behind the address: a page, a podcast or a file. Addons by other people take pages.
    """

    action: str
    needs: str = ""
    what: str = "page"


@dataclass(frozen=True)
class GuestTool:
    """What a language model can do with an addon by other people. ``schema`` describes its arguments as JSON Schema."""

    name: str
    title: str
    description: str
    schema: Mapping[str, Any]
    changes: bool = False


@dataclass(frozen=True)
class PadAction:
    """What a button of a gamepad does on the page of an addon by other people."""

    name: str
    label: str
    button: str

    def public(self) -> dict[str, str]:
        return {"name": self.name, "label": self.label, "button": self.button}


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version: str
    author: str
    license: str
    description: str
    icon: str
    homepage: str = ""
    category: str = "browse"
    short_name: str = ""  # Where there is little room, such as in the navigation of a phone.
    entry_frontend: str = "ui/index.js"
    entry_backend: str = ""
    capabilities: Capabilities = Capabilities()
    accepts: Accepts | None = None
    accepts_links: AcceptsLinks | None = None
    settings: tuple[Setting, ...] = ()
    widgets: tuple[Widget, ...] = ()
    tools: tuple[GuestTool, ...] = ()
    shortcuts: tuple[Shortcut, ...] = ()
    tips: tuple[str, ...] = ()  # What people may not find by themselves, for a page that explains the tools.
    words: str = ""  # Other names for it, which only the search knows.
    aside: bool = (
        False  # Few people need it, so it waits in the settings until somebody puts it into the bar.
    )
    migrations: tuple[str, ...] = ()  # Files with SQL, one for each step of its own database.
    pad_actions: tuple[PadAction, ...] = ()
    notifications: tuple[Topic, ...] = ()
    dates: tuple[Feed, ...] = ()
    measures: tuple[Measure, ...] = ()
    offered_kinds: tuple[str, ...] = ()
    keeps_files: bool = False
    kept_kinds: tuple[str, ...] = ()  # Without any, all kinds are welcome.
    keeps_cards: bool = False
    settings_part: bool = (
        False  # Whether its page has something to add to its settings, in ``settings-part.js``.
    )
    data: Mapping[str, Any] = field(default_factory=dict)  # What the file says, word for word.
