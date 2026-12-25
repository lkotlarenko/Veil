# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon is, and what Veil gives it. See "How to add an addon" in ARCHITECTURE.md."""

from __future__ import annotations

import inspect
import sys
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol

from veil.core.binaries import OWNER, Binaries
from veil.core.calendar_feeds import CalendarFeeds, DatedItem, Feed, FeedError, check_feeds
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.finding import Found, Query, Shortcut
from veil.core.glances import Glance, Widget
from veil.core.household.common import Common, Seat, Together
from veil.core.inputs import UPLOADS, FilePage, InputFiles, OfferedFile
from veil.core.jobs import SUCCEEDED, Job, JobEngine, JobHandler
from veil.core.learning import KeptCards, Learning, StudyCard
from veil.core.manifest import (
    ADDON_ID,
    CATEGORIES,
    Accepts,
    AcceptsLinks,
    Capabilities,
    Manifest,
    own_manifest,
)
from veil.core.media_types import FILE_KINDS, KINDS
from veil.core.notifications.center import OWNER as NOTIFICATIONS
from veil.core.notifications.center import VEIL, Notifications, Sender
from veil.core.notifications.notes import Note, NoteError, Reminder, Topic, check_topics
from veil.core.packaged import part_command
from veil.core.picker import FolderPicker
from veil.core.process import ProcessError, ProcessResult, RunningProcess, conversation, run
from veil.core.recognition import LIBRARY, TextReader
from veil.core.services.folder import ScopedFolder
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.core.shared import SharedFolders
from veil.core.transcription import LIBRARY as SPEECH
from veil.core.transcription import Transcriber
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import SecretStore
from veil.security.service_client import ServiceClient

SWITCHES = "addons"  # Whose settings tell which addons are on.
# Names that already belong to a part of Veil.
RESERVED = frozenset({OWNER, SWITCHES, UPLOADS, "community", NOTIFICATIONS, VEIL})
MAX_BODY = 64 * 1024
# Where programs look for the files of a person. They get an empty folder instead.
_HOMES = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "DENO_DIR")
MAX_LIST_BODY = 4 * 1024 * 1024  # 1000 saved items with their tags.


class ContractError(TypeError):
    """An addon does not follow the contract. This is a programming mistake."""


@dataclass(frozen=True)
class FileReply:
    """A file of this computer. The path must already be checked."""

    path: Path
    media_type: str
    download_name: str = ""
    immutable: bool = False  # The address changes with the content, so browsers may keep it.


@dataclass(frozen=True)
class StreamReply:
    """Data that is passed on while it arrives."""

    status: int
    media_type: str
    read: Callable[[int], bytes]
    close: Callable[[], None]
    abort: Callable[[], None]  # Called by another thread when the browser has gone.
    length: int | None = None
    content_range: str = ""
    ranges: bool = False
    download_name: str = ""
    immutable: bool = False


class Source(Protocol):
    """A file that is read from another computer."""

    def read(self, count: int, /) -> bytes: ...

    def abort(self) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class RemoteReply:
    """A file at a service. ``open`` gets the first byte, and the one behind the last."""

    size: int
    media_type: str
    open: Callable[[int, int], Source]
    download_name: str = ""


Reply = dict[str, Any] | FileReply | StreamReply | RemoteReply


@dataclass(frozen=True)
class Frame:
    """The page of an addon by other people. It lives at an address with a secret name and never reaches Veil's pages.

    ``read`` returns one of its files with its type. ``entry`` is the name of the first one.
    """

    token: str
    entry: str
    read: Callable[[str], tuple[bytes, str] | None]
    has_style: bool = False
    pad_actions: tuple[
        Mapping[str, str], ...
    ] = ()  # What buttons of a gamepad do there: name, label and button.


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


class Receiver(Protocol):
    """Takes a file while it arrives."""

    def write(self, data: bytes) -> None: ...

    def finish(self) -> Reply: ...

    def close(self) -> None:
        """Called in the end, whatever happened."""


@dataclass(frozen=True)
class Call:
    """A checked request from a logged-in browser.

    ``data`` is the JSON body of a POST, or the query of a GET or an upload. ``state`` is what
    the addon remembers for this browser until it logs out.
    """

    data: dict[str, Any]
    params: dict[str, str] = field(default_factory=dict)
    byte_range: str = ""
    state: Any = None

    def text(self, name: str, limit: int = 500) -> str:
        value = self.data.get(name, "")
        return value[:limit] if isinstance(value, str) else ""

    def number(self, name: str, default: int) -> int:
        try:
            return max(-1, min(int(self.data.get(name, default)), 10**9))
        except (TypeError, ValueError, OverflowError):
            return default


def _only_uploads(call: Call) -> Reply:
    raise Problem("Not found.", status=404)


@dataclass(frozen=True)
class Route:
    """An address below ``/api/addons/<addon id>/``. The last part may be ``{name}``.

    Handlers run in a thread, so they may wait for files and networks. With ``upload``, the
    body is a file instead of JSON. It learns the announced length and must check that itself.
    """

    method: Literal["GET", "POST"]
    path: str
    handler: Callable[[Call], Reply] = _only_uploads
    max_body: int = MAX_BODY
    upload: Callable[[Call, int], Receiver] | None = None


class AddonContext:
    """The services of one addon. It only offers what the addon declared."""

    def __init__(self, addon: type[Addon], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, shared: SharedFolders,
                 inputs: InputFiles, learning: Learning, binaries: Binaries, events: EventBus, storage: Path,
                 services: Services, notifications: Notifications, transcriber: Transcriber,
                 feeds: CalendarFeeds, rights: FolderRights, seat: Seat) -> None:  # fmt: skip
        self._addon = addon
        self._feeds = feeds
        self._transcriber = transcriber
        self._sender = Sender(notifications, addon.id)
        self._events = events
        self._storage = storage / addon.id
        self._shared = shared
        self._inputs = inputs
        self._learning = learning
        self._binaries = binaries
        self._jobs = jobs
        self._outbound = outbound
        self._secrets = secrets
        self._services = services
        self.database = database
        self.rights = rights  # What this person may do in folders of this computer.
        self.seat = seat  # Who this person is in the household.
        self.settings = Settings(database, secrets, addon.id, addon.settings_schema, picker, rights)
        self.cache = jobs.folder.parent / addon.id  # Can be deleted by the user at any time.

    @property
    def outbound(self) -> OutboundClient:
        if not self._addon.capabilities.network:
            raise ContractError(f"{self._addon.id} did not declare network access.")
        return self._outbound

    @property
    def own_servers(self) -> ServiceClient:
        """For servers whose address the owner typed in. The owner can allow each one to be in the home network."""
        if not self._addon.capabilities.own_servers:
            raise ContractError(f"{self._addon.id} did not declare own servers.")
        return self._services.client

    @property
    def storage(self) -> Path:
        """The private folder for files that only this addon knows."""
        if not self._addon.capabilities.storage:
            raise ContractError(f"{self._addon.id} did not declare storage.")
        return private_folder(self._storage).resolve()

    @property
    def common(self) -> Common | None:
        """What this addon keeps for the whole household, as long as the owner wants that. Ask for it every time."""
        if self._addon.together is None:
            raise ContractError(f"{self._addon.id} did not declare anything for the household.")
        return self.seat.commons.find(self._addon.id) if self.seat.commons else None

    def service_folder(self, service_id: str) -> ScopedFolder:
        """The folder of this addon at a service. The owner has to be able to choose the service in its settings."""
        if not any(setting.kind == "service" for setting in self._addon.settings_schema):
            raise ContractError(f"{self._addon.id} did not declare a service.")
        return self._services.folder(service_id, self._addon.service_place or f"veil-{self._addon.id}")

    def service_name(self, service_id: str) -> str:
        """What the owner calls a service, or an empty text if it was removed."""
        return self._services.name_of(service_id)

    def tell_pages(self, data: Any = None) -> None:
        """Let the open pages of this addon, on every device, load their state again. ``data`` is a short message."""
        about = {"addon": self._addon.id}
        self._events.publish("addon", about if data is None else {**about, "data": data})

    def tell_badge(self, text: str) -> None:
        """Say that the sign next to the name of this addon has changed."""
        self._events.publish("badge", {"addon": self._addon.id, "badge": text})

    def _may_say(self, note: Note | None = None) -> Sender:
        known = {topic.id for topic in self._addon.notifies}
        if not known or (note is not None and note.topic not in known):
            raise ContractError(f"{self._addon.id} did not declare this notification.")
        return self._sender

    def notify(self, note: Note) -> bool:
        """Say something now. Return whether the owner wants to hear about it. A note with the same key is replaced."""
        return self._may_say(note).notify(note)

    def remind(self, reminder: Reminder) -> bool:
        """Say something at a certain moment. At that moment, ``reminder_due`` decides what it says.

        While the owner does not want it, nothing is planned. ``plan_reminders`` is called when that changes.
        """
        return self._may_say(reminder).remind(reminder)

    def cancel_reminder(self, key: str) -> None:
        self._may_say().cancel(key)

    def withdraw_note(self, key: str) -> None:
        """Remove a notification that is not true any more. What is planned stays."""
        self._may_say().withdraw(key)

    def folders(self, name: str) -> list[Path]:
        """Return the folders the user chose, as far as they can be used now."""
        if name not in self._addon.capabilities.folders:
            raise ContractError(f"{self._addon.id} did not declare the folder {name}.")
        found = []
        for value in self.settings.get(name) or ():
            try:
                folder = Path(value)
                if folder.is_absolute() and folder.is_dir():
                    found.append(folder.resolve(strict=True))
            except (OSError, RuntimeError):
                continue
        return found

    def folders_to_fill(self, name: str) -> list[Path]:
        """Those of ``folders`` in which this person may also put something."""
        return [folder for folder in self.folders(name) if self.rights.may_change(folder)]

    @property
    def shared(self) -> SharedFolders:
        """The folders of other addons in which new files are welcome."""
        if not self._addon.capabilities.shared_folders:
            raise ContractError(f"{self._addon.id} did not declare shared folders.")
        return self._shared

    @property
    def inputs(self) -> InputFiles:
        """The files that the user handed over."""
        if not self._addon.capabilities.input_files:
            raise ContractError(f"{self._addon.id} did not declare input files.")
        return self._inputs

    def card_keepers(self) -> list[dict[str, str]]:
        """The addons to which this one can give cards for learning."""
        if not self._addon.capabilities.study_cards:
            raise ContractError(f"{self._addon.id} did not declare study cards.")
        return self._learning.keepers()

    def keep_cards(self, keeper_id: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        """Give cards to another addon. Cards with the same key are updated there."""
        if not self._addon.capabilities.study_cards:
            raise ContractError(f"{self._addon.id} did not declare study cards.")
        return self._learning.keep(keeper_id, self._addon.id, deck, cards)

    @property
    def calendar_feeds(self) -> CalendarFeeds:
        """The dates of all other parts of Veil, to read only."""
        if not self._addon.capabilities.calendar_feeds:
            raise ContractError(f"{self._addon.id} did not declare calendar feeds.")
        return self._feeds

    def find_binary(self, name: str) -> Path | None:
        if name not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {name}.")
        return self._binaries.find(name)

    def program_files(self, name: str) -> list[Path]:
        """Return the checked files of a program that is not started directly."""
        package = self._binaries.package_of(name)
        if name not in self._addon.capabilities.required_binaries or package is None:
            raise ContractError(f"{self._addon.id} did not declare the program {name}.")
        return self._binaries.files(package.id)

    @property
    def text_reader(self) -> TextReader:
        """What reads the text in pictures."""
        if LIBRARY not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {LIBRARY}.")
        return TextReader(self._binaries)

    @property
    def transcriber(self) -> Transcriber:
        """What writes down speech. ``Listening.write_down`` in core/media uses it for a file."""
        if SPEECH not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {SPEECH}.")
        return self._transcriber

    def run(self, job: Job | None, binary: Path, options: Sequence[str], values: Sequence[str] = (), *,
            timeout: float, watch: Callable[[bytes], None] | None = None,
            on_start: Callable[[RunningProcess], None] = lambda process: None) -> ProcessResult:  # fmt: skip
        """Run a declared program inside the job's folder. Cancelling the job ends it.

        Only short questions may go without a job. ``watch`` sees the output while it arrives.
        """
        if binary.stem not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {binary.stem}.")
        if job is None:
            return run(binary, options, values, timeout=timeout, watch=watch, on_start=on_start)
        return self._run_in(job, binary, options, values, timeout=timeout, watch=watch, on_start=on_start)

    @staticmethod
    def _run_in(job: Job, binary: Path, options: Sequence[str], values: Sequence[str] = (), *, timeout: float,
                watch: Callable[[bytes], None] | None, on_start: Callable[[RunningProcess], None] = lambda process: None,
                data: bytes | None = None, environment: Mapping[str, str] | None = None,
                memory: int = 0) -> ProcessResult:  # fmt: skip
        withdraw: list[Callable[[], None]] = []

        def started(process: RunningProcess) -> None:
            withdraw.append(job.on_stop(process.stop))
            on_start(process)

        try:
            result = run(
                binary, options, values, timeout=timeout, folder=job.folder, watch=watch,
                on_start=started, data=data, environment=environment, memory=memory,
            )  # fmt: skip
        except ProcessError:
            job.check()  # The job ended the program. Then nothing is wrong with the program or its file.
            raise
        finally:
            for action in withdraw:
                action()
        job.check()
        return result

    @contextmanager
    def talk(self, job: Job | None, binary: Path, options: Sequence[str], *,
             environment: Mapping[str, str] | None = None, memory: int = 0) -> Iterator[RunningProcess]:  # fmt: skip
        """Start a declared program that answers questions, see ``RunningProcess.ask``.

        It ends with the block, and earlier if the job is cancelled. Its home folder is an empty one.
        """
        if binary.stem not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {binary.stem}.")
        home = private_folder(self.cache / "home")
        with conversation(
            binary,
            options,
            folder=home,
            environment={**(environment or {}), **dict.fromkeys(_HOMES, str(home))},
            memory=memory,
        ) as process:
            withdraw = job.on_stop(process.stop) if job else lambda: None
            try:
                yield process
            finally:
                withdraw()

    def run_script(self, job: Job, script: str, question: bytes, *, timeout: float,
                   watch: Callable[[bytes], None], memory: int = 0) -> ProcessResult:  # fmt: skip
        """Run a Python file of the addon in its own process, without any installed packages.

        It gets ``question`` as input, and an empty home folder inside the job's folder.
        """
        path = Path(inspect.getfile(self._addon)).with_name(script)
        home = str(private_folder(job.folder / "home"))
        # -I: no variables, no user packages, nothing from the current folder. -S: no installed packages.
        program, *options = part_command(path, ["-I", "-S", "-B", "-X", "utf8"])
        return self._run_in(job, Path(program), options, timeout=timeout, watch=watch, data=question,
                            environment=dict.fromkeys((*_HOMES, "PATH"), home), memory=memory)  # fmt: skip

    def submit(self, kind: str, params: dict[str, Any], *, title: str, total: int = 0) -> Job:
        return self._jobs.submit(self._addon.id, kind, params, title=title, total=total)

    def job(self, job_id: str) -> Job | None:
        """Return the present state of an own job."""
        job = self._jobs.get(job_id)
        return job if job is not None and job.addon == self._addon.id else None

    def keep_result(self, job_id: str, keeper_id: str) -> str:
        """Give a copy of the finished file of an own job to another addon. Return its name there."""
        job = self.job(job_id)
        if job is None or job.state != SUCCEEDED or not job.file:
            raise Problem("This result is not there any more.", status=404)
        return self._inputs.keep(keeper_id, job.file, job.folder / job.file)

    def get_secret(self, name: str) -> str:
        return self._secrets.get(f"tool/{self._addon.id}/{name}") or ""

    def has_secret(self, name: str) -> bool:
        return self._secrets.has(f"tool/{self._addon.id}/{name}")

    def set_secret(self, name: str, value: str) -> None:
        self._secrets.set(f"tool/{self._addon.id}/{name}", value)


class Addon:
    """Base class of all addons. What it says about itself comes from the file ``veil-addon.json`` next to its module.

    ``icon`` is the name of a Lucide icon. The page of an addon is ``ui/index.js`` next to the module of the class.
    ``category`` is a key of ``CATEGORIES``. With ``accepts``, other addons offer to
    hand over files, which reach ``receive`` of the page. With ``offers_files``,
    the addon answers ``find_files`` and ``locate_file`` for its ``offered_kinds``. With
    ``keeps_files``, it takes new files from other addons in ``keep_file``, and with ``keeps_cards``
    cards for learning in ``keep_cards``. ``own_files`` may go into a backup. ``together`` is what all people of a household share in it. ``stays_here`` names tables that are never
    part of one, because they are about things that only this computer has, and which rows stay after a restore.
    ``notifies`` lists what the owner can hear about in notifications, see ``core/notifications/notes.py``.
    ``calendar_feeds`` lists dates that a calendar may show, see ``core/calendar_feeds.py``.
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
    keeps_cards: ClassVar[bool] = False
    settings_schema: ClassVar[tuple[Setting, ...]] = ()
    widgets: ClassVar[tuple[Widget, ...]] = ()
    shortcuts: ClassVar[tuple[Shortcut, ...]] = ()  # What the search always finds.
    tips: ClassVar[tuple[str, ...]] = ()
    capabilities: ClassVar[Capabilities] = Capabilities()
    migrations: ClassVar[tuple[Migration, ...]] = ()
    own_files: ClassVar[tuple[OwnFiles, ...]] = ()
    stays_here: ClassVar[Mapping[str, str]] = {}
    together: ClassVar[Together | None] = None
    notifies: ClassVar[tuple[Topic, ...]] = ()
    calendar_feeds: ClassVar[tuple[Feed, ...]] = ()
    frame: ClassVar[Frame | None] = None  # Only addons by other people have one.
    service_place: ClassVar[str] = ""  # The name of its folder at a service, if it is not the usual one.

    def __init_subclass__(cls, **options: Any) -> None:
        super().__init_subclass__(**options)
        module = getattr(sys.modules.get(cls.__module__), "__file__", None)
        if "id" not in cls.__dict__ and module and (manifest := own_manifest(Path(module))):
            cls.use(manifest)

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
        cls.keeps_files, cls.keeps_cards = manifest.keeps_files, manifest.keeps_cards
        cls.widgets, cls.shortcuts, cls.tips = manifest.widgets, manifest.shortcuts, manifest.tips

    def __init__(self, context: AddonContext) -> None:
        self.context = context

    @property
    def routes(self) -> Sequence[Route]:
        return ()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {}

    def new_state(self) -> Any:
        """Return an empty memory for one browser."""
        return None

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        """Learn about new files in a folder that this addon shares."""

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        """Return files that the user can hand to other addons."""
        return FilePage([], 0)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Find and check an offered file. ``item_id`` comes from a browser."""
        return None

    def keep_file(self, name: str, path: Path) -> str:
        """Take a copy of a finished file from another addon. Return the name for people."""
        raise NotImplementedError

    def keep_cards(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        """Take cards from another addon, and update those with the same key."""
        raise NotImplementedError

    def glance(self, name: str) -> Glance | None:
        """Return what a widget shows on the homepage, or nothing if there is nothing to say. It has to be quick."""
        return None

    def find_items(self, query: Query) -> Sequence[Found]:
        """Return what fits a search over all of Veil, the best first. It has to be quick, and every path has to open it."""
        return ()

    def plan_reminders(self, now: float) -> None:
        """Plan everything that is to come with ``context.remind``. Doing it twice must do no harm.

        Called after Veil started, after the owner wants to hear about it, and after somebody set the clock back.
        """

    def reminder_due(self, reminder: Reminder) -> Note | None:
        """Return what to say now that a reminder is due, or nothing. This is the place to plan the next one. It has to be quick."""
        return reminder

    def note_action(self, key: str, action: str) -> None:
        """Somebody pressed a button of the notification with this key, such as "done". A Problem brings it back."""

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        """Return what one of the ``calendar_feeds`` has between two days, both included. It has to be quick."""
        return ()

    @property
    def badge(self) -> str:
        """A short sign next to the name in the navigation, such as a number."""
        return ""

    def services_in_use(self) -> Collection[str]:
        """The ids of services that still have something of this addon, besides those chosen in its settings."""
        return ()

    def close(self) -> None:
        """Stop everything. Called once when Veil ends."""

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """Forget what a restored backup mentions but did not bring, such as files. Called before the addon starts."""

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
        except (NoteError, FeedError) as exc:
            raise ContractError(f"{cls.id}: {exc}") from exc
        if any(settings.get(name) != "folders" for name in cls.capabilities.folders):
            raise ContractError(f"{cls.id} declares a folder without a folder setting.")
