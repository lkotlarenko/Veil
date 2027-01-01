# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an addon is, and what Veil gives it. See "How to add an addon" in docs/architecture/addons.md."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.agent.tools import ToolAnswer, ToolBox
from veil.core.binaries import Binaries
from veil.core.calendar_feeds import CalendarFeeds, DatedItem
from veil.core.database import Database
from veil.core.described import ContractError, Described
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.figures import Details, Figures
from veil.core.finding import Found, Query
from veil.core.glances import Glance
from veil.core.household.common import Common, Seat
from veil.core.inputs import FilePage, InputFiles, OfferedFile, OfferedFolder, Seen
from veil.core.job import SUCCEEDED, UNFINISHED, Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.learning import KeptCards, Learning, StudyCard
from veil.core.link_finders import FoundFile, LinkFinders
from veil.core.measures import Measures, OtherMeasures
from veil.core.notifications.center import Notifications, Sender
from veil.core.notifications.notes import Note, Reminder
from veil.core.picker import FolderPicker
from veil.core.process import ProcessError, ProcessResult, RunningProcess, conversation, run
from veil.core.routes import Route
from veil.core.services.folder import ScopedFolder
from veil.core.services.registry import Services
from veil.core.settings import Settings
from veil.core.shared import SharedFolders
from veil.core.sharing import Parcel, SharedItem
from veil.core.sounds import KeptSound, SoundFacts, SoundPlace, Sounds
from veil.core.stands import Alarms
from veil.core.transcription import LIBRARY as SPEECH
from veil.core.transcription import Transcriber
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.paths import FolderRights
from veil.security.secrets import SecretStore
from veil.security.service_client import ServiceClient

if TYPE_CHECKING:
    from veil.core.captions.center import Captions
    from veil.core.community.workshop import Workshop
    from veil.core.language.center import Language
    from veil.core.recognition import TextReader
    from veil.core.web.search import WebSearch

# Where programs look for the files of a person. They get an empty folder instead.
_HOMES = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "DENO_DIR")


class AddonContext:
    """The services of one addon. It only offers what the addon declared."""

    def __init__(self, addon: type[Described], database: Database, secrets: SecretStore, jobs: JobEngine,
                 outbound: OutboundClient, picker: FolderPicker, shared: SharedFolders,
                 inputs: InputFiles, learning: Learning, binaries: Binaries, events: EventBus, storage: Path,
                 services: Services, notifications: Notifications, transcriber: Transcriber, captions: Captions,
                 feeds: CalendarFeeds, measures: Measures, rights: FolderRights, seat: Seat, alarms: Alarms,
                 language: Callable[[], Language], tools: ToolBox, link_finders: LinkFinders, sounds: Sounds,
                 workshop: Callable[[], Workshop], web: Callable[[], WebSearch]) -> None:  # fmt: skip
        self._addon = addon
        self._alarms = alarms
        self._feeds = feeds
        self._measures = measures
        self._transcriber = transcriber
        self._captions = captions
        self._language = language
        self._tools = tools
        self._link_finders = link_finders
        self._sounds = sounds
        self._workshop = workshop
        self._web = web
        self._sender = Sender(notifications, addon.id)
        self._events = events
        self._storage = storage / addon.id
        self._shared = shared
        self._picker = picker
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

    def count(self, measure: str, times: int = 1) -> None:
        """Add to one of the ``measures`` that Veil counts for this addon. Nothing happens if the person does not want that."""
        if not any(one.id == measure and one.counted for one in self._addon.measures):
            raise ContractError(f"{self._addon.id} did not declare that {measure} is counted.")
        if times > 0:
            self._measures.count(self._addon.id, measure, times)

    def tell_badge(self, text: str) -> None:
        """Say that the sign next to the name of this addon has changed."""
        self._events.publish("badge", {"addon": self._addon.id, "badge": text})

    def wake_at(self, at: float | None) -> None:
        """Call ``time_has_come`` at this moment, also if the addon rests by then or Veil was started again. ``None`` means never.

        There is one such moment, and the last word counts.
        """
        if not self._addon.own_times:
            raise ContractError(f"{self._addon.id} did not declare that it does something by itself.")
        self._alarms.set(self._addon.id, at)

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

    def folder_name(self, folder: Path) -> str:
        """What this person calls one of the folders in the settings of the addon."""
        return self._picker.name_of(folder)

    def describe_folder(self, folder: Path) -> dict[str, str]:
        """An id and a name for pages. Nothing in them tells where the folder is."""
        return self._picker.describe(folder)

    def is_main_folder(self, folder: Path) -> bool:
        """Whether new files go there if somebody chose nothing else."""
        return self._shared.is_main(folder)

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

    @property
    def other_measures(self) -> OtherMeasures:
        """Numbers of each day that other parts of Veil can tell, to show them beside the own ones."""
        if not self._addon.capabilities.other_measures:
            raise ContractError(f"{self._addon.id} did not declare the numbers of others.")
        return OtherMeasures(self._measures, self._addon.id, stranger=self._addon.frame is not None)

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
        from veil.core.recognition import LIBRARY, TextReader

        if LIBRARY not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {LIBRARY}.")
        return TextReader(self._binaries)

    @property
    def transcriber(self) -> Transcriber:
        """What writes down speech. ``Listening.write_down`` in core/media uses it for a file."""
        if SPEECH not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {SPEECH}.")
        return self._transcriber

    @property
    def captions(self) -> Captions:
        """Descriptions of pictures. ``CaptionDesk`` in core/captions/desk.py offers them on the page of an addon."""
        if not self._addon.capabilities.captions:
            raise ContractError(f"{self._addon.id} did not declare captions.")
        return self._captions

    @property
    def language(self) -> Language:
        """The language models that this person can ask. It is only loaded when somebody needs it."""
        if not self._addon.capabilities.language_models:
            raise ContractError(f"{self._addon.id} did not declare language models.")
        return self._language()

    @property
    def tools(self) -> ToolBox:
        """What a model can do with other parts of Veil. Whoever uses it has to ask the person first, see ``core/agent``."""
        if not self._addon.capabilities.agent_tools:
            raise ContractError(f"{self._addon.id} did not declare the tools of others.")
        return self._tools

    @property
    def workshop(self) -> Workshop:
        """What checks, packs and tries the addons that people write."""
        if not self._addon.capabilities.make_addons:
            raise ContractError(f"{self._addon.id} did not declare that it makes addons.")
        return self._workshop()

    @property
    def sounds(self) -> Sounds:
        """Addons that load songs from web pages, and those that keep a library of them."""
        if not self._addon.loads_sounds and not self._addon.keeps_sounds:
            raise ContractError(f"{self._addon.id} did not declare anything about songs.")
        return self._sounds

    @property
    def web(self) -> WebSearch:
        """The search engines of this person. Whoever uses them sends words to the internet."""
        if not self._addon.capabilities.web_search:
            raise ContractError(f"{self._addon.id} did not declare that it searches the web.")
        return self._web()

    @property
    def link_finders(self) -> LinkFinders:
        """Other addons that know where the files behind some links are."""
        if not self._addon.capabilities.link_finders:
            raise ContractError(f"{self._addon.id} did not declare that others find files for it.")
        return self._link_finders

    def run(self, job: Job | None, binary: Path, options: Sequence[str], values: Sequence[str] = (), *,
            timeout: float, watch: Callable[[bytes], None] | None = None,
            on_start: Callable[[RunningProcess], None] = lambda process: None) -> ProcessResult:  # fmt: skip
        """Run a declared program inside the job's folder. Cancelling the job ends it.

        Only short questions may go without a job. ``watch`` sees the output while it arrives.
        """
        if binary.stem not in self._addon.capabilities.required_binaries:
            raise ContractError(f"{self._addon.id} did not declare the program {binary.stem}.")
        if job is None:
            return run(binary, options, values, timeout=timeout, watch=watch, on_start=on_start, polite=True)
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
                on_start=started, data=data, environment=environment, memory=memory, polite=True,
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
        from veil.core.packaged import part_command

        path = Path(inspect.getfile(self._addon)).with_name(script)
        home = str(private_folder(job.folder / "home"))
        # -I: no variables, no user packages, nothing from the current folder. -S: no installed packages.
        program, *options = part_command(path, ["-I", "-S", "-B", "-X", "utf8"])
        return self._run_in(job, Path(program), options, timeout=timeout, watch=watch, data=question,
                            environment=dict.fromkeys((*_HOMES, "PATH"), home), memory=memory)  # fmt: skip

    def submit(self, kind: str, params: dict[str, Any], *, title: str, total: int = 0,
               background: bool = False) -> Job:  # fmt: skip
        """Start work. ``background`` is for what Veil does by itself: it waits while somebody needs the whole computer."""
        return self._jobs.submit(
            self._addon.id, kind, params, title=title, total=total, background=background
        )

    def is_busy(self) -> bool:
        """Whether somebody needs the whole computer now, such as for a game. Then whatever nobody waits for is left for later."""
        return self._jobs.governor.look().busy

    def hurry(self, job: Job) -> Job:
        """Somebody asks for work that may be waiting in the background."""
        self._jobs.hurry(job.id)
        return self.job(job.id) or job

    def job(self, job_id: str) -> Job | None:
        """Return the present state of an own job."""
        job = self._jobs.get(job_id)
        return job if job is not None and job.addon == self._addon.id else None

    def stop_job(self, job_id: str) -> None:
        """Stop an own job that is waiting or running. A finished one stays."""
        job = self.job(job_id)
        if job is not None and job.state in UNFINISHED:
            self._jobs.cancel(job_id)

    def keep_result(self, job_id: str, keeper_id: str) -> str:
        """Give a copy of the finished file of an own job to another addon. Return its name there."""
        job = self.job(job_id)
        if job is None or job.state != SUCCEEDED or not job.file:
            raise Problem("This result is no longer available.", status=404)
        return self._inputs.keep(keeper_id, job.file, job.folder / job.file)

    def get_secret(self, name: str) -> str:
        return self._secrets.get(f"tool/{self._addon.id}/{name}") or ""

    def has_secret(self, name: str) -> bool:
        return self._secrets.has(f"tool/{self._addon.id}/{name}")

    def set_secret(self, name: str, value: str) -> None:
        self._secrets.set(f"tool/{self._addon.id}/{name}", value)


class Addon(Described):
    """Base class of all addons. It is loaded when somebody uses it, and may be put to rest again, see ``core/lifecycle.py``."""

    @classmethod
    def load(cls) -> type[Addon]:
        return cls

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

    def same_state(self, state: Any) -> Any:
        """Go on with the memory of a browser that was made before the addon rested."""
        return state

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        """Learn about new files in a folder that this addon shares."""

    def page_of_file(self, folder: Path, file: Path) -> str:
        """The part of the address behind the name of the addon that shows a file of such a folder. Empty is the first page."""
        return ""

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        """Return files that the user can hand to other addons."""
        return FilePage([], 0)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Find and check an offered file. ``item_id`` comes from a browser."""
        return None

    def add_beside(self, item_id: str, ending: str, data: bytes) -> str:
        """Put a new file next to an offered one, such as its subtitles, and return its name. Nothing is ever replaced."""
        raise Problem("Nothing can be saved next to this file.")

    def offered_folders(self) -> Sequence[OfferedFolder]:
        """The outermost folders whose files others can use as a whole. Usually none."""
        return []

    def offered_folder(self, folder_id: str) -> OfferedFolder | None:
        """One of them, or a folder inside, if it is there now."""
        return None

    def files_below(self, folder_id: str, kinds: Sequence[str], deep: bool, limit: int) -> FilePage:
        """The files in such a folder, with ``deep`` also those in the folders inside. An item also has ``inside``."""
        return FilePage([], 0)

    def swap_file(self, item_id: str, made: Path, ending: str, seen: Seen) -> str:
        """Put a copy of ``made`` in the place of an offered file, whose original stays in a recycle bin. Refuse if
        the file is not as it was ``seen``, or if this person may not change it. Return the name of the new file."""
        raise Problem("This file cannot be replaced.")

    def keep_file(self, name: str, path: Path) -> str:
        """Take a copy of a finished file from another addon. Return the name for people."""
        raise NotImplementedError

    def keep_to_share(self, name: str, path: Path) -> str:
        """Like ``keep_file``, but return the id under which people can share it. It is of the kind ``lends``."""
        raise NotImplementedError

    def keep_cards(self, source: str, deck: str, cards: Sequence[StudyCard]) -> KeptCards:
        """Take cards from another addon, and update those with the same key."""
        raise NotImplementedError

    # --- What people show each other, see ``core/sharing.py``. The item was checked to be shared, and never comes from the other person.

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        """Say how something looks that is or will be shared, or nothing if it is gone for good. If it is only out of reach, raise a
        Problem. It has to be quick."""
        raise NotImplementedError

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        """Find a file that ``shared_item`` has just named. With ``small``, a small picture of it."""
        return None

    def change_shared(self, kind: str, item: str, values: Mapping[str, Any], version: str) -> None:
        """Change some of the ``fields`` of a shared thing. If ``version`` is not the present one, raise a Problem."""
        raise NotImplementedError

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        """Make a copy for somebody else, without anything that is only about the giver, such as folders or progress."""
        raise NotImplementedError

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """Keep a copy that the same addon of somebody else has packed. Return the path that opens it."""
        raise NotImplementedError

    def use_tool(self, job: Job, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """Do what a model asked for with one of the ``agent_tools``. The arguments fit its schema, and the person agreed if it changes something.

        Each tool is a method, such as ``tool_read`` for ``read``."""
        answer = getattr(self, f"tool_{name}")(job, **arguments)
        return answer if isinstance(answer, ToolAnswer) else ToolAnswer(str(answer))

    def find_links(self, url: str) -> Sequence[FoundFile]:
        """Return the files behind a link of one of the websites in ``finds_links``."""
        return ()

    # --- Songs from web pages, see ``core/sounds.py`` ---

    def sound_library(self) -> dict[str, Any]:
        """The ``folders`` and ``playlists`` into which somebody can put a song, each with an ``id`` and a ``name``."""
        raise NotImplementedError

    def check_sound_place(self, place: SoundPlace) -> None:
        """Refuse a place that does not exist."""
        raise NotImplementedError

    def keep_sound(self, path: Path, facts: SoundFacts, place: SoundPlace) -> KeptSound:
        """Take a copy of a finished song, and show it at once."""
        raise NotImplementedError

    def sound_loader(self) -> dict[str, Any]:
        """Whether this addon is ``ready`` to load songs."""
        raise NotImplementedError

    def look_for_sounds(self, url: str) -> dict[str, Any]:
        """Start to look what a page offers, and return the job."""
        raise NotImplementedError

    def load_sounds(self, order: Mapping[str, Any]) -> dict[str, Any]:
        """Start to load songs into a library, and return the job."""
        raise NotImplementedError

    def glance(self, name: str) -> Glance | None:
        """Return what a widget shows on the homepage, or nothing if there is nothing to say. It has to be quick."""
        return None

    def figures(self) -> Figures | None:
        """Return numbers for the statistics of this person, see ``core/figures.py``. Called only while somebody looks at them."""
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

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        """Return the values of one of the ``measures`` between two days, both included. Days without anything are left out.

        ``first`` can be very long ago, for "all time". It has to be quick.
        """
        return {}

    def insight(self, first: date, last: date) -> Details | None:
        """Return more about the days between two dates, both included, for somebody who looks closer at the statistics.

        Only addons with ``measures`` are asked. As there, ``first`` can be very long ago.
        """
        return None

    def services_in_use(self) -> Collection[str]:
        """The ids of services that still have something of this addon, besides those chosen in its settings."""
        return ()

    def time_has_come(self) -> None:
        """The moment is there that ``context.wake_at`` asked for. Say there when the next one is."""

    def may_rest(self) -> bool:
        """Whether nothing goes on that would be lost. Work of tasks and open answers is known without asking."""
        return True

    def carry_over(self) -> Any:
        """Return what must not be forgotten while the addon rests, such as something that can still be undone. It has to be small."""
        return None

    def carry_on(self, kept: Any) -> None:
        """Go on with what ``carry_over`` returned."""

    def close(self) -> None:
        """Stop everything, and let go of helpers. Called when the addon goes to rest, is switched off, or when Veil ends."""
