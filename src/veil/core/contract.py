# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon is, and what Veil gives it. See "How to add an addon" in ARCHITECTURE.md."""

from __future__ import annotations

import inspect
import re
import sys
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol

from veil.core.binaries import OWNER, Binaries
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.inputs import UPLOADS, FilePage, InputFiles, OfferedFile
from veil.core.jobs import Job, JobEngine, JobHandler
from veil.core.learning import KeptCards, Learning, StudyCard
from veil.core.media_types import FILE_KINDS, KINDS
from veil.core.packaged import part_command
from veil.core.picker import FolderPicker
from veil.core.process import ProcessResult, RunningProcess, conversation, run
from veil.core.settings import Setting, Settings
from veil.core.shared import SharedFolders
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.secrets import SecretStore

SWITCHES = "addons"  # Whose settings tell which addons are on.
# Names that already belong to a part of Veil.
RESERVED = frozenset({OWNER, SWITCHES, UPLOADS})
_ID = re.compile(r"[a-z][a-z0-9-]{1,30}")
_ROUTE = re.compile(r"[a-z0-9-]+(/[a-z0-9-]+)*(/\{[a-z]+\})?")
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


Reply = dict[str, Any] | FileReply | StreamReply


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
        except (TypeError, ValueError):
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


@dataclass(frozen=True)
class Capabilities:
    """Everything an addon may touch. Whatever is missing here is refused.

    ``folders`` names settings of kind "folders". ``network`` allows public
    addresses through ``context.outbound``. ``shared_folders`` allows new files in
    folders that other addons share, and ``input_files`` the files that the user
    hands over. ``study_cards`` allows to give cards to an addon that keeps them. ``storage`` allows files of its own, which are kept until the addon deletes
    them. ``required_binaries`` are other programs that it starts. Veil offers to fetch those
    that are in ``core/binary_catalog.py``.
    """

    folders: tuple[str, ...] = ()
    network: bool = False
    shared_folders: bool = False
    input_files: bool = False
    study_cards: bool = False
    storage: bool = False
    required_binaries: tuple[str, ...] = ()


# Shown as groups on the homepage, in this order, as soon as addons use more than one.
CATEGORIES = {
    "browse": "Browse", "devices": "Between your devices", "words": "Words, numbers and learning", "media-tools": "Media tools",
}  # fmt: skip


@dataclass(frozen=True)
class Accepts:
    """What other addons can hand over. ``action`` is a verb for a button, such as "Compress"."""

    action: str
    kinds: tuple[str, ...]


class AddonContext:
    """The services of one addon. It only offers what the addon declared."""

    def __init__(self, addon: type[Addon], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, shared: SharedFolders,
                 inputs: InputFiles, learning: Learning, binaries: Binaries, events: EventBus, storage: Path) -> None:  # fmt: skip
        self._addon = addon
        self._events = events
        self._storage = storage / addon.id
        self._shared = shared
        self._inputs = inputs
        self._learning = learning
        self._binaries = binaries
        self._jobs = jobs
        self._outbound = outbound
        self._secrets = secrets
        self.database = database
        self.settings = Settings(database, secrets, addon.id, addon.settings_schema, picker)
        self.cache = jobs.folder.parent / addon.id  # Can be deleted by the user at any time.

    @property
    def outbound(self) -> OutboundClient:
        if not self._addon.capabilities.network:
            raise ContractError(f"{self._addon.id} did not declare network access.")
        return self._outbound

    @property
    def storage(self) -> Path:
        """The private folder for files that only this addon knows."""
        if not self._addon.capabilities.storage:
            raise ContractError(f"{self._addon.id} did not declare storage.")
        return private_folder(self._storage).resolve()

    def tell_pages(self) -> None:
        """Let the open pages of this addon, on every device, load their state again."""
        self._events.publish("addon", {"addon": self._addon.id})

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

    def get_secret(self, name: str) -> str:
        return self._secrets.get(f"tool/{self._addon.id}/{name}") or ""

    def has_secret(self, name: str) -> bool:
        return self._secrets.has(f"tool/{self._addon.id}/{name}")

    def set_secret(self, name: str, value: str) -> None:
        self._secrets.set(f"tool/{self._addon.id}/{name}", value)


class Addon:
    """Base class of all addons. ``icon`` is the name of a Lucide icon.

    The page of an addon is ``ui/index.js`` next to the module of the class.
    ``category`` is a key of ``CATEGORIES``. With ``accepts``, other addons offer to
    hand over files, which reach ``receive`` of the page. With ``offers_files``,
    the addon answers ``find_files`` and ``locate_file`` for its ``offered_kinds``. With
    ``keeps_files``, it takes new files from other addons in ``keep_file``, and with ``keeps_cards``
    cards for learning in ``keep_cards``.
    """

    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    icon: ClassVar[str]
    category: ClassVar[str] = "browse"
    accepts: ClassVar[Accepts | None] = None
    offers_files: ClassVar[bool] = False
    offered_kinds: ClassVar[tuple[str, ...]] = KINDS
    keeps_files: ClassVar[bool] = False
    keeps_cards: ClassVar[bool] = False
    settings_schema: ClassVar[tuple[Setting, ...]] = ()
    capabilities: ClassVar[Capabilities] = Capabilities()
    migrations: ClassVar[tuple[Migration, ...]] = ()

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

    def close(self) -> None:
        """Stop everything. Called once when Veil ends."""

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
        if not _ID.fullmatch(cls.id) or cls.id in RESERVED:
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
        if any(settings.get(name) != "folders" for name in cls.capabilities.folders):
            raise ContractError(f"{cls.id} declares a folder without a folder setting.")


class AddonRegistry:
    """All addons of this Veil. Nothing else in the core or web layer knows them.

    ``addons`` holds those that are switched on. An addon that is off does not exist for the
    rest of Veil: nothing of it is started, but its settings and its data stay.
    """

    def __init__(self, addons: Sequence[type[Addon]], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, binaries: Binaries, events: EventBus,
                 storage: Path) -> None:  # fmt: skip
        self.addons: dict[str, Addon] = {}
        self.binaries = binaries
        self.shared = SharedFolders(picker)
        self.inputs = InputFiles(jobs.folder.parent / "uploads")
        self.learning = Learning()
        # Called after an addon appeared or disappeared, and before the old one ends.
        self.on_change: Callable[[], None] = lambda: None
        self._jobs = jobs
        self._known = {addon.id: addon for addon in addons}
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._switches = Settings(
            database, secrets, SWITCHES, [Setting(addon.id, "switch", addon.name, default=True) for addon in addons]
        )  # fmt: skip
        self._make: Callable[[type[Addon]], AddonContext] = lambda addon: AddonContext(
            addon, database, secrets, jobs, outbound, picker, self.shared, self.inputs, self.learning, binaries, events, storage
        )  # fmt: skip
        for addon in addons:
            if self._switches.get(addon.id):
                self._start(addon)

    def _start(self, addon: type[Addon]) -> None:
        context = self._make(addon)
        instance = addon(context)
        seen = set()
        for route in instance.routes:
            if not _ROUTE.fullmatch(route.path) or (route.method, route.path) in seen:
                raise ContractError(f"{addon.id} has an invalid route: {route.path}")
            seen.add((route.method, route.path))
        self._jobs.register(addon.id, instance.job_handlers)
        if addon.offers_files:
            self.inputs.offer(addon.id, addon.name, instance, addon.offered_kinds)
        if addon.keeps_files:
            self.inputs.take(addon.id, addon.name, instance)
        if addon.keeps_cards:
            self.learning.take(addon.id, addon.name, instance)
        for setting in addon.settings_schema:
            if setting.shared:
                owner = {"id": addon.id, "name": addon.name}
                self.shared.offer(owner, partial(context.folders, setting.name), instance.files_added)
        self._arrange({**self.addons, addon.id: instance})

    def _arrange(self, addons: dict[str, Addon]) -> None:
        """Show exactly these addons, in the usual order. Others may be reading the old list."""
        self.addons = {name: addons[name] for name in self._known if name in addons}
        self.inputs.arrange(list(self.addons))
        self.learning.arrange(list(self.addons))
        self.shared.arrange(list(self.addons))

    def switch(self, addon_id: str, enabled: bool) -> None:
        """Switch an addon on or off, now and for later starts."""
        with self._lock:
            if addon_id not in self._known:
                raise Problem("This addon does not exist any more.", status=404)
            if enabled == (addon_id in self.addons):
                return
            if enabled:
                try:
                    self._start(self._known[addon_id])
                except Exception:
                    self._jobs.withdraw(addon_id)
                    self._arrange(self.addons)
                    raise
                self._switches.set(addon_id, True)
                self.on_change()
                return
            self._switches.set(addon_id, False)
            old = self.addons[addon_id]
            self._arrange({name: addon for name, addon in self.addons.items() if name != addon_id})
            self.on_change()
            self._jobs.withdraw(addon_id)
            old.close()

    def overview(self) -> list[dict[str, Any]]:
        """Describe all addons for the settings, also those that are off."""
        return [
            {"id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon,
             "enabled": addon.id in self.addons}
            for addon in self._known.values()
        ]  # fmt: skip

    @staticmethod
    def migrations(addons: Sequence[type[Addon]]) -> dict[str, Sequence[Migration]]:
        """Check all addons and return their database changes."""
        for addon in addons:
            addon.check()
        if len({addon.id for addon in addons}) != len(addons):
            raise ContractError("Two addons have the same id.")
        return {f"tool/{addon.id}": addon.migrations for addon in addons}

    def programs(self) -> list[dict[str, Any]]:
        """Describe the other programs and which addons use them."""
        needed: dict[str, list[str]] = {}
        for addon in self.addons.values():
            for program in addon.capabilities.required_binaries:
                needed.setdefault(program, []).append(addon.name)
        return self.binaries.public(needed)

    def state_of(self, memory: dict[str, Any], addon_id: str) -> Any:
        """Return what an addon remembers about one browser. ``memory`` belongs to the session."""
        addon = self.addons.get(addon_id)
        if addon is None:
            raise Problem("This addon is switched off.", status=404)
        with self._state_lock:
            owner, state = memory.get(addon_id, (None, None))
            if owner is not addon:  # The addon was switched off in between, or this is the first time.
                state = addon.new_state()
                memory[addon_id] = addon, state
        return state

    def public(self) -> list[dict[str, Any]]:
        return [
            {
                "id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon,
                "category": addon.category, "has_page": (addon.ui() / "index.js").is_file(),
                "has_style": (addon.ui() / "style.css").is_file(),
                "accepts": addon.accepts and {"action": addon.accepts.action, "kinds": addon.accepts.kinds},
                "programs": self.binaries.packages_of(addon.capabilities.required_binaries),
                "settings": [setting.public() for setting in addon.settings_schema],
                "values": addon.context.settings.public(),
            }
            for addon in self.addons.values()
        ]  # fmt: skip

    def close(self) -> None:
        for addon in self.addons.values():
            addon.close()
