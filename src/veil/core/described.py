# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Veil knows about an addon without loading it.

Veil only reads these descriptions when it starts. The addon itself, with everything that it needs, is loaded when somebody
uses it for the first time. An addon of Veil describes itself in ``about.py``, next to its ``veil-addon.json``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, overload

from veil.core.calendar_feeds import Feed, FeedError, check_feeds
from veil.core.capabilities import Accepts, AcceptsLinks, Capabilities, Manifest
from veil.core.database import Database, Migration
from veil.core.finding import Shortcut
from veil.core.glances import Widget
from veil.core.household.common import Together
from veil.core.i18n import N
from veil.core.manifest import ADDON_ID, CATEGORIES, own_manifest
from veil.core.measures import Measure, MeasureError, check_measures
from veil.core.media_types import FILE_KINDS, KINDS
from veil.core.notifications.notes import NoteError, Topic, check_topics
from veil.core.settings import Setting
from veil.core.sharing import Shareable

if TYPE_CHECKING:
    from veil.core.agent.tools import AgentTool
    from veil.core.contract import Addon

SWITCHES = "addons"  # Whose settings tell which addons are on.
# Names that already belong to a part of Veil: its programs, addons, uploads, addons by others, notifications and Veil itself.
RESERVED = frozenset(
    {"programs", SWITCHES, "upload", "community", "notifications", "veil", "shared", "sharing", "settings"}
)


class ContractError(TypeError):
    """An addon does not follow the contract. This is a programming mistake."""


class Later(Sequence[Migration]):
    """The steps of a database, which are only loaded if one of them is missing. ``count`` says how many there are."""

    def __init__(self, count: int, load: Callable[[], Sequence[Migration]]) -> None:
        self._count = count
        self._load = load

    def __len__(self) -> int:
        return self._count

    def _all(self) -> Sequence[Migration]:
        steps = self._load()
        if len(steps) != self._count:
            raise ContractError(
                f"There are {len(steps)} steps for the database, but {self._count} were announced."
            )
        return steps

    @overload
    def __getitem__(self, index: int) -> Migration: ...

    @overload
    def __getitem__(self, index: slice) -> Sequence[Migration]: ...

    def __getitem__(self, index: int | slice) -> Migration | Sequence[Migration]:
        return self._all()[index]

    def __iter__(self) -> Iterator[Migration]:
        return iter(self._all())


@dataclass(frozen=True)
class Frame:
    """The page of an addon by other people. It lives at an address with a secret name and never reaches Veil's pages.

    ``read`` returns one of its files with its type. ``entry`` is the name of the first one.
    """

    token: str
    entry: str
    read: Callable[[str], tuple[bytes, str] | None]
    has_style: bool = False
    words: Callable[[str], bytes] = lambda _language: b"export default {};"  # Its own translations.
    pad_actions: tuple[
        Mapping[str, str], ...
    ] = ()  # What buttons of a gamepad do there: name, label and button.
    needs: tuple[str, ...] = ()  # The programs without which it cannot open.
    listens: bool = False  # Whether people can speak into its fields.


@dataclass(frozen=True)
class OwnFiles:
    """Files in the storage of an addon that may go into a backup of Veil.

    Without a ``folder``, they lie in the storage itself, and folders next to them are not meant. ``large`` ones are only
    part of a backup if the owner wants that. Without the files, the rows of ``tables`` would make no sense.
    """

    name: str
    label: str
    folder: str = ""
    large: bool = False
    tables: tuple[str, ...] = ()


def in_every_language(manifest: Manifest, name: Callable[[str], str] = N) -> Manifest:
    """Mark what an addon says about itself with ``name``, so that it gets translated on its way to a page."""

    def mark(text: str) -> str:
        return name(text) if text else ""

    accepts, links = manifest.accepts, manifest.accepts_links

    return replace(
        manifest, name=mark(manifest.name), description=mark(manifest.description), short_name=mark(manifest.short_name),
        settings=tuple(replace(item, label=mark(item.label), help=mark(item.help), choices=tuple(map(mark, item.choices)), unit=mark(item.unit)) for item in manifest.settings),
        widgets=tuple(replace(item, name=mark(item.name)) for item in manifest.widgets),
        shortcuts=tuple(replace(item, title=mark(item.title), text=mark(item.text), words=mark(item.words)) for item in manifest.shortcuts),
        tips=tuple(map(mark, manifest.tips)), words=mark(manifest.words),
        pad_actions=tuple(replace(item, label=mark(item.label)) for item in manifest.pad_actions),
        accepts=accepts and replace(accepts, action=mark(accepts.action), actions={kind: mark(action) for kind, action in accepts.actions.items()}),
        tools=tuple(replace(item, title=mark(item.title)) for item in manifest.tools),
        accepts_links=links and replace(links, action=mark(links.action)),
        notifications=tuple(replace(item, label=mark(item.label), help=mark(item.help)) for item in manifest.notifications),
        dates=tuple(replace(item, label=mark(item.label), help=mark(item.help)) for item in manifest.dates),
        measures=tuple(replace(item, label=mark(item.label), unit=mark(item.unit)) for item in manifest.measures),
    )  # fmt: skip


class Described:
    """What an addon says about itself. Most of it comes from the file ``veil-addon.json`` next to its module.

    ``icon`` is the name of a Lucide icon. The page of an addon is ``ui/index.js`` next to the module of the class.
    ``category`` is a key of ``CATEGORIES``. With ``accepts``, other addons offer to
    hand over files, which reach ``receive`` of the page. With ``offers_files``,
    the addon answers ``find_files`` and ``locate_file`` for its ``offered_kinds``. With
    ``keeps_files``, it takes new files of the ``kept_kinds`` from other addons in ``keep_file``, and with ``keeps_cards``
    cards for learning in ``keep_cards``. ``lends`` is a kind of its ``shares`` that such a file becomes, so that every tool can
    hand its result to somebody through ``keep_to_share``. ``own_files`` may go into a backup. ``together`` is what all people of a household share in it. ``stays_here`` names tables that are never
    part of one, because they are about things that only this computer has, and which rows stay after a restore.
    ``notifies`` lists what the owner can hear about in notifications, see ``core/notifications/notes.py``.
    ``calendar_feeds`` lists dates that a calendar may show, see ``core/calendar_feeds.py``. ``own_times`` says that the addon
    does something by itself at certain moments, see ``AddonContext.wake_at``. With ``tells_figures``, it has ``figures`` for the statistics.
    With ``can_search``, it has ``find_items``. The search wakes no other addon. ``shares`` lists what people can share with each
    other, see ``core/sharing.py``.
    """

    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    icon: ClassVar[str]
    version: ClassVar[str] = ""
    author: ClassVar[str] = ""
    category: ClassVar[str] = "browse"
    short_name: ClassVar[str] = ""  # For the navigation, where there is little room.
    accepts: ClassVar[Accepts | None] = None
    accepts_links: ClassVar[AcceptsLinks | None] = None
    offers_files: ClassVar[bool] = False
    offered_kinds: ClassVar[tuple[str, ...]] = KINDS
    keeps_files: ClassVar[bool] = False
    kept_kinds: ClassVar[tuple[str, ...]] = ()  # Without any, all kinds are welcome.
    keeps_cards: ClassVar[bool] = False
    settings_part: ClassVar[bool] = False
    lends: ClassVar[str] = ""
    aside: ClassVar[bool] = False  # Only in the settings, until somebody puts it into the bar.
    settings_schema: ClassVar[tuple[Setting, ...]] = ()
    widgets: ClassVar[tuple[Widget, ...]] = ()
    shortcuts: ClassVar[tuple[Shortcut, ...]] = ()  # What the search always finds.
    tips: ClassVar[tuple[str, ...]] = ()
    words: ClassVar[str] = ""  # Other names for it, such as an earlier one.
    capabilities: ClassVar[Capabilities] = Capabilities()
    migrations: ClassVar[Sequence[Migration]] = ()
    own_files: ClassVar[tuple[OwnFiles, ...]] = ()
    stays_here: ClassVar[Mapping[str, str]] = {}
    together: ClassVar[Together | None] = None
    notifies: ClassVar[tuple[Topic, ...]] = ()
    calendar_feeds: ClassVar[tuple[Feed, ...]] = ()
    measures: ClassVar[
        tuple[Measure, ...]
    ] = ()  # Numbers of each day, see core/measures.py. Then it has ``measured``.
    own_times: ClassVar[bool] = False
    tells_figures: ClassVar[bool] = False
    can_search: ClassVar[bool] = False
    shares: ClassVar[tuple[Shareable, ...]] = ()
    # Whether files that others put into its folders can be seen in it. Then it has ``files_added``.
    shows_new_files: ClassVar[bool] = False
    # What a model can do with it, see core/agent/tools.py. It is only asked for when somebody needs it. Then the addon has ``use_tool``.
    agent_tools: ClassVar[Callable[[], Sequence[AgentTool]] | None] = None
    # The websites behind whose links it finds files for others, see core/link_finders.py. Then it has ``find_links``.
    finds_links: ClassVar[tuple[str, ...]] = ()
    # Whether it loads songs from web pages, or keeps a library for them, see core/sounds.py.
    loads_sounds: ClassVar[bool] = False
    keeps_sounds: ClassVar[bool] = False
    private: ClassVar[bool] = (
        False  # Whether it is about health or money. Models see nothing of it until somebody wants that.
    )
    frame: ClassVar[Frame | None] = None  # Only addons by other people have one.
    service_place: ClassVar[str] = ""  # The name of its folder at a service, if it is not the usual one.

    _described_in: ClassVar[Path | None] = None

    def __init_subclass__(cls, **options: Any) -> None:
        super().__init_subclass__(**options)
        module = getattr(sys.modules.get(cls.__module__), "__file__", None)
        if "id" in cls.__dict__ or not module or cls._described_in == Path(module).parent:
            return  # The addon itself knows everything from its class in ``about.py``.
        if manifest := own_manifest(Path(module)):
            cls.use(in_every_language(manifest))
            cls._described_in = Path(module).parent

    @classmethod
    def load(cls) -> type[Addon]:
        """Import the addon and return its class."""
        raise NotImplementedError

    @classmethod
    def use(cls, manifest: Manifest) -> None:
        """Take over what the description of the addon says."""
        cls.id, cls.name, cls.description, cls.icon = (
            manifest.id,
            manifest.name,
            manifest.description,
            manifest.icon,
        )
        cls.version, cls.author, cls.category = manifest.version, manifest.author, manifest.category
        cls.short_name = manifest.short_name or manifest.name
        cls.accepts, cls.accepts_links, cls.capabilities, cls.settings_schema = (
            manifest.accepts,
            manifest.accepts_links,
            manifest.capabilities,
            manifest.settings,
        )
        cls.offers_files, cls.offered_kinds = bool(manifest.offered_kinds), manifest.offered_kinds or KINDS
        cls.keeps_files, cls.kept_kinds, cls.keeps_cards = (
            manifest.keeps_files,
            manifest.kept_kinds,
            manifest.keeps_cards,
        )
        cls.widgets, cls.shortcuts, cls.tips = manifest.widgets, manifest.shortcuts, manifest.tips
        cls.words, cls.aside, cls.settings_part = manifest.words, manifest.aside, manifest.settings_part

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """Forget what a restored backup mentions but did not bring, such as files. Called before the addon starts."""
        addon = cls.load()
        if addon is not cls:
            addon.restored(database, storage)

    @classmethod
    def sign(cls) -> str:
        """A short sign next to the name in the navigation, such as a number."""
        return ""

    @classmethod
    def ui(cls) -> Path:
        """Return the folder with the page. Everything in it is public."""
        return Path(str(sys.modules[cls.__module__].__file__)).resolve().parent / "ui"

    @classmethod
    def check(cls) -> None:
        """Refuse an addon that does not follow the contract."""
        for name in ("id", "name", "description", "icon"):
            if not isinstance(getattr(cls, name, None), str) or not getattr(cls, name):
                raise ContractError(f"{cls.__name__} has no {name}.")
        if not ADDON_ID.fullmatch(cls.id) or cls.id in RESERVED:
            raise ContractError(f"{cls.id!r} is not a valid addon id.")
        if cls.category not in CATEGORIES:
            raise ContractError(f"{cls.id} has the unknown category {cls.category}.")
        if cls.accepts and (
            not cls.capabilities.input_files
            or not cls.accepts.kinds
            or set(cls.accepts.kinds) - set(FILE_KINDS)
        ):
            raise ContractError(f"{cls.id} accepts files without declaring them correctly.")
        settings = {setting.name: setting.kind for setting in cls.settings_schema}
        if len(settings) != len(cls.settings_schema):
            raise ContractError(f"{cls.id} has two settings with the same name.")
        try:
            check_topics(cls.notifies, set(settings))
            check_feeds(cls.calendar_feeds)
            check_measures(cls.measures)
        except (NoteError, FeedError, MeasureError) as exc:
            raise ContractError(f"{cls.id}: {exc}") from exc
        if any(settings.get(name) != "folders" for name in cls.capabilities.folders):
            raise ContractError(f"{cls.id} declares a folder without a folder setting.")
