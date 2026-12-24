# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Backups of Veil: making them here or at a service, on request or by themselves, and restoring them."""

from __future__ import annotations

import logging
import os
import secrets as random
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from veil.core.backup import archive, cloud, rebuild
from veil.core.backup.archive import DATABASE, ENDING, Archive
from veil.core.backup.arriving import MAX_FILE, NO_SPACE, Arriving
from veil.core.backup.contents import OWN_ROWS, PRIVATE_SECRETS, Contents
from veil.core.backup.schedule import OFTEN, PAUSES, SOON, Alarm, following, is_time
from veil.core.backup.swap import DONE, FAILED, READY, UNDONE, Swap
from veil.core.calendar_feeds import DatedItem, Feed
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.filing import has_room
from veil.core.jobs import UNFINISHED, Job, JobEngine, JobHandler
from veil.core.notifications.center import Sender
from veil.core.notifications.notes import Note, Topic
from veil.core.services.folder import ScopedFolder
from veil.core.services.registry import Services
from veil.core.settings import Setting, Settings
from veil.security.files import private_folder
from veil.security.paths import new_file_flags
from veil.security.sealed import MAX_PASSPHRASE, check_passphrase
from veil.security.secrets import SecretStore

log = logging.getLogger("veil")
OWNER = "backup"
MIGRATIONS: tuple[Migration, ...] = (
    # ``since`` is when the owner switched automatic backups on. ``last`` is the last one that worked.
    ("CREATE TABLE backup_state (only INTEGER PRIMARY KEY CHECK (only = 1), since REAL NOT NULL, last REAL NOT NULL,"
     " tried REAL NOT NULL, failures INTEGER NOT NULL, problem TEXT NOT NULL)",),
)  # fmt: skip
KEEP = (3, 5, 10, 30)
SCHEMA = (
    Setting("often", "choice", "Automatic backups", default="off", choices=tuple(OFTEN)),
    Setting("at", "text", "Preferred time", default=""),
    Setting("service", "service", "Where to keep them", default=""),
    Setting("files", "text", "Files of addons", default="-"),
    Setting("encrypted", "switch", "Encrypted", default=True),
    Setting("passphrase", "secret", "Passphrase", default=""),
    Setting("keep", "number", "How many to keep", default=5, minimum=min(KEEP), maximum=max(KEEP)),
)
MAKE, SEND, RESTORE = "make", "send", "restore"
MAX_PHRASES = 20
MOST_PLANNED = 1100  # How many backups the calendar looks ahead, which are three years of daily ones.
TOPIC = Topic("backups", "Backups that did not work", "When a backup could not be stored at your service. Veil tries again by itself.")  # fmt: skip
FEED = Feed("backups", "Automatic backups", "When Veil makes the next backups at your service.")
_NOTHING = {"since": 0.0, "last": 0.0, "tried": 0.0, "failures": 0, "problem": ""}


class Backups:
    """All methods may be called by any thread. Nothing here runs by itself unless the owner wants automatic backups."""

    def __init__(self, database: Database, store: SecretStore, jobs: JobEngine, services: Services, events: EventBus,
                 contents: Contents, steps: Mapping[str, Sequence[Migration]], swap: Swap,
                 sender: Sender, clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._sender = sender
        self._secrets = store
        self._jobs = jobs
        self._services = services
        self._events = events
        self._contents = contents
        self._steps = steps
        self._swap = swap
        self._clock = clock
        self._lock = threading.Lock()
        self._closing = False
        self._phrases: dict[str, str] = {}  # Never written down, not even for a waiting job.
        self._incoming = jobs.folder.parent / "restore" / f"incoming{ENDING}"
        self.settings = Settings(database, store, OWNER, SCHEMA)
        self.alarm = Alarm(self._ring, clock)
        services.tell_use(OWNER, "Backups", self._in_use)
        jobs.register(
            OWNER,
            {
                MAKE: JobHandler(run=self._make, timeout=4 * 3600.0, max_bytes=MAX_FILE, keep=3600.0),
                SEND: JobHandler(run=self._send, timeout=12 * 3600.0, max_bytes=MAX_FILE),
                RESTORE: JobHandler(run=self._restore, timeout=12 * 3600.0, max_bytes=2 * MAX_FILE),
            },
        )

    # --- For the page ---

    def public(self) -> dict[str, Any]:
        state = self._state()
        said = self._swap.read()
        shown = said.get("state") if said.get("state") in {READY, DONE, UNDONE, FAILED} else ""
        return {
            "plan": {
                "often": self.settings.get("often"), "at": self.settings.get("at"),
                "service": self.settings.get("service"), "files": self._automatic_files(),
                "encrypted": self.settings.get("encrypted"), "keep": self.settings.get("keep"),
                "has_passphrase": self._secrets.has(f"setting/{OWNER}/passphrase"),
            },
            "choices": {"often": list(OFTEN), "keep": list(KEEP)},
            "last": state["last"], "next": self.alarm.at or 0.0,
            "problem": state["problem"], "failures": state["failures"],
            "restore": {
                "state": shown, "about": said.get("about", {}), "at": said.get("at", 0.0),
                "size": self._swap.size() if shown == DONE else 0,
            },
            "own": self._services.installation,
        }  # fmt: skip

    def contents(self) -> dict[str, Any]:
        """Measure everything that could go into a backup."""
        pages = self._database.read("PRAGMA page_count")[0][0] * self._database.read("PRAGMA page_size")[0][0]
        return self._contents.public(int(pages))

    def _changed(self) -> None:
        self._events.publish("backup", {})

    # --- The plan for automatic backups ---

    def _state(self) -> dict[str, Any]:
        rows = self._database.read("SELECT * FROM backup_state")
        return {name: rows[0][name] for name in _NOTHING} if rows else dict(_NOTHING)

    def _remember(self, **values: Any) -> None:
        state = {**self._state(), **values}
        self._database.write(
            "INSERT OR REPLACE INTO backup_state VALUES (1, ?, ?, ?, ?, ?)",
            *(state[name] for name in _NOTHING),
        )

    def _automatic_files(self) -> list[str]:
        value = str(self.settings.get("files"))
        return (
            self._contents.usual()
            if value == "-"
            else [name for name in self._contents.files if name in value.split(",")]
        )

    def _in_use(self) -> list[str]:
        return [str(self.settings.get("service"))] if self.settings.get("often") != "off" else []

    def save_plan(self, given: Any) -> None:
        """Change how automatic backups work. A new passphrase only counts for new backups."""
        if not isinstance(given, dict) or set(given) != {
            "often",
            "at",
            "service",
            "files",
            "encrypted",
            "passphrase",
            "keep",
        }:
            raise Problem("Veil could not read this request.")
        files, phrase = self._contents.check(given["files"]), given["passphrase"]
        clean = {
            name: self.settings.schema[name].check(given[name])
            for name in ("often", "at", "service", "encrypted", "keep")
        }
        if not is_time(clean["at"]):
            raise Problem("Enter a time such as 03:30, or leave it empty.")
        if clean["keep"] not in KEEP:
            raise Problem("Choose how many backups to keep.")
        self._services.check(clean["service"])
        if not isinstance(phrase, str):
            raise Problem("Enter a passphrase.")
        if phrase:
            check_passphrase(phrase)
        if clean["often"] != "off":
            if not clean["service"]:
                raise Problem("Choose the service where the backups go.")
            if clean["encrypted"] and not phrase and not self.settings.get("passphrase"):
                raise Problem("Choose a passphrase for the backups.")
        before = self.settings.get("often")
        with self._database.transaction():
            for name, value in {**clean, "files": ",".join(files)}.items():
                self.settings.set(name, value)
            if phrase:
                self.settings.set("passphrase", phrase)
            if before == "off" and clean["often"] != "off":
                self._remember(since=self._clock(), failures=0, problem="")
            elif clean["often"] == "off":
                self._remember(failures=0, problem="")
        self.plan()
        self._changed()

    def plan(self) -> None:
        """Set the alarm to the next backup. Without automatic backups there is no timer at all."""
        self.alarm.set(self._next())

    def dated_items(self, feed: str, first: date, last: date) -> list[DatedItem]:
        """The regular times of automatic backups between two days. The first one is the time that the alarm waits for."""
        often, at = self.alarm.at, self.settings.get("at")
        every = self.settings.get("often")
        found: list[DatedItem] = []
        for _ in range(MOST_PLANNED):
            if often is None or every == "off" or (when := datetime.fromtimestamp(often)).date() > last:
                break
            if when.date() >= first:
                found.append(DatedItem("Automatic backup", when.date(), when.strftime("%H:%M"), path="settings/backup", icon="archive"))  # fmt: skip
            often = following(often, every, at)
        return found

    def _next(self) -> float | None:
        often, at, now = str(self.settings.get("often")), str(self.settings.get("at")), self._clock()
        if often == "off" or not self.settings.get("service"):
            return None
        state = self._state()
        if 0 < state["failures"] <= len(PAUSES):
            return max(now + SOON, min(state["tried"], now) + PAUSES[state["failures"] - 1])
        # After too many failures, the next regular time counts from the last try.
        before = min(now, max(state["last"], state["tried"] if state["failures"] else 0.0))
        if before <= 0:
            if not at:
                return now + SOON
            first = following(min(now, state["since"] or now), "daily", at)
            return max(now + SOON, first - 24 * 3600.0 if first - 24 * 3600.0 > now else first)
        return max(now + SOON, following(before, often, at))

    def _ring(self) -> None:
        if not any(job.kind == SEND and job.state in UNFINISHED for job in self._own_jobs()):
            try:
                self._submit_send(automatic=True)
            except Problem as exc:
                self._failed(str(exc))

    def _own_jobs(self) -> list[Job]:
        return [job for job in self._jobs.all() if job.addon == OWNER]

    def look(self) -> None:
        """A page was opened. If the computer slept through a backup, it is made now."""
        self.alarm.look()

    # --- Making one ---

    def _keep_phrase(self, phrase: str) -> str:
        token = random.token_hex(16)
        with self._lock:
            while len(self._phrases) >= MAX_PHRASES:
                del self._phrases[next(iter(self._phrases))]
            self._phrases[token] = phrase
        return token

    def _take_phrase(self, token: Any) -> str:
        with self._lock:
            found = self._phrases.pop(str(token), None)
        if found is None:
            raise Problem("Veil was closed before this was finished. Please start it again.")
        return found

    def make(self, files: Any, encrypted: Any, phrase: Any) -> Job:
        """Make a backup that the owner can download."""
        chosen = self._contents.check(files)
        if not isinstance(encrypted, bool) or not isinstance(phrase, str):
            raise Problem("Choose what kind of backup you want.")
        token = self._keep_phrase(check_passphrase(phrase) if encrypted else "")
        return self._jobs.submit(OWNER, MAKE, {"files": chosen, "phrase": token}, title="Backup")

    def send_now(self) -> Job:
        """Store a backup at the service of the plan now."""
        self._folder()
        if any(job.kind == SEND and job.state in UNFINISHED for job in self._own_jobs()):
            raise Problem("A backup is on its way already.", status=409)
        return self._submit_send(automatic=False)

    def _submit_send(self, automatic: bool) -> Job:
        return self._jobs.submit(OWNER, SEND, {"automatic": automatic}, title="Backup to the cloud")

    def _make(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        name = f"Veil backup {datetime.fromtimestamp(self._clock()):%Y-%m-%d %H-%M}{ENDING}"
        self._write(job, job.folder / name, params["files"], self._take_phrase(params["phrase"]))
        job.file = name
        return {"size": (job.folder / name).stat().st_size}

    def _write(self, job: Job, target: Path, chosen: Sequence[str], phrase: str) -> None:
        job.progress(current="Looking at what belongs to Veil")
        listed = [entry for name in chosen for entry in self._whole(job, name)]
        if len(listed) > archive.MAX_FILES:
            raise Problem("There are too many files for one backup. Choose fewer.")
        copy = job.folder / DATABASE
        os.close(os.open(copy, new_file_flags(), 0o600))
        self._database.copy_to(copy)
        rebuild.strip(copy, self._contents.left_out())
        size = copy.stat().st_size + sum(size for _, _, size in listed)
        if copy.stat().st_size > archive.MAX_DATABASE:
            raise Problem("The saved data is too large for a backup.")
        if not has_room(job.folder, size):
            raise Problem(NO_SPACE, status=507)
        found = {}
        if phrase:
            names = [name for name in self._secrets.names() if not name.startswith(PRIVATE_SECRETS)]
            found = {name: value for name in names if (value := self._secrets.get(name))}
        done = 0

        def check(count: int) -> None:
            nonlocal done
            done += count
            job.check(count)
            job.progress(part=done / max(1, size), current="Writing the backup")

        archive.write(
            target, copy, ((name, path) for name, path, _ in listed),
            secrets=found if phrase else None, passphrase=phrase, check=check,
        )  # fmt: skip
        copy.unlink()

    def _whole(self, job: Job, name: str) -> Iterator[tuple[str, Path, int]]:
        """The files of one kind. Those that change while they are in use are copied first."""
        copier = self._contents.copiers.get(name)
        for number, (title, path, size) in enumerate(self._contents.files[name].walk()):
            if copier:
                job.check()
                if not has_room(job.folder, size):
                    raise Problem(NO_SPACE, status=507)
                copy = job.folder / f"copy-{number}"
                copier(path, copy)
                path, size = copy, copy.stat().st_size
            yield title, path, size

    # --- At a service ---

    def _folder(self, service: str = "") -> ScopedFolder:
        service = service or str(self.settings.get("service"))
        if not service:
            raise Problem("Choose the service where the backups go.")
        return self._services.folder(service, cloud.FOLDER, shared=True)

    def _send(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Store a new backup, and only then delete old ones."""
        job.told = bool(params.get("automatic"))
        try:
            files, encrypted = self._automatic_files(), bool(self.settings.get("encrypted"))
            phrase = str(self.settings.get("passphrase")) if encrypted else ""
            if encrypted and not phrase:
                raise Problem("Enter the passphrase for automatic backups again.")
            folder, owner = self._folder(), self._services.installation
            name = cloud.new_name(owner, bool(files), encrypted, self._clock())
            path = job.folder / name
            self._write(job, path, files, phrase)
            size, sent = path.stat().st_size, 0
            job.progress(part=0.0, current="Sending the backup")

            def tell(count: int) -> None:
                nonlocal sent
                sent += count
                job.check()
                job.progress(part=min(1.0, sent / max(1, size)))

            cloud.send(folder, name, path, tell)
        except Exception as exc:
            if self._closing:
                raise  # The next start notices that it is still due.
            # Whoever cancels a backup does not want it again in a few minutes.
            self._failed(
                str(exc) if isinstance(exc, Problem) else "The backup could not be made.",
                again=not job.stopping, tell=job.told and not job.cancelled,
            )  # fmt: skip
            raise
        self._remember(last=self._clock(), tried=self._clock(), failures=0, problem="")
        self._sender.withdraw(TOPIC.id)
        self.plan()
        self._changed()
        removed = 0
        try:
            removed = cloud.prune(folder, name, owner, int(self.settings.get("keep")))
        except Problem as exc:  # The new backup is safe. The old ones go the next time.
            log.debug("Old backups could not be deleted: %s", type(exc).__name__)
        return {"name": name, "size": size, "removed": removed}

    def _failed(self, problem: str, again: bool = True, *, tell: bool = True) -> None:
        failures = self._state()["failures"] + 1 if again else len(PAUSES) + 1
        if tell:
            # The first time and the last time count. What happens in between only changes the list.
            text = "Veil tries again soon." if failures <= len(PAUSES) else "Look at it in the settings. Veil tries again at the next regular time."  # fmt: skip
            self._sender.notify(
                Note(TOPIC.id, "An automatic backup did not work", text, private=problem, path="settings/backup", key=TOPIC.id,
                     silent=1 < failures <= len(PAUSES), told=True)
            )  # fmt: skip
        self._remember(tried=self._clock(), failures=failures, problem=problem[:500])
        self.plan()
        self._changed()

    def snapshots(self, service: str) -> list[dict[str, Any]]:
        own = self._services.installation
        return [found.public(own) for found in cloud.snapshots(self._folder(service))]

    def open(self, service: str, name: str) -> tuple[ScopedFolder, cloud.Snapshot]:
        """Find one backup at a service."""
        folder, entry = self._folder(service), None
        if cloud.read_name(name) and (entry := folder.stat(name)):
            found = cloud.read_name(name, entry.size)
            assert found is not None  # noqa: S101 - checked above
            return folder, found
        raise Problem("This backup is no longer at the service.", status=404)

    # --- Restoring ---

    def receive(self, length: int) -> Arriving:
        return Arriving(self._incoming, length)

    def restore(self, service: str, name: str, phrase: Any) -> Job:
        """Check a backup and prepare everything. Nothing changes before the owner says so in ``apply``."""
        if not isinstance(phrase, str) or len(phrase) > MAX_PASSPHRASE:
            raise Problem("Enter the passphrase of this backup.")
        if any(job.kind == RESTORE and job.state in UNFINISHED for job in self._own_jobs()):
            raise Problem("Veil is preparing a backup already.", status=409)
        if name:
            self.open(service, name)
        elif not self._incoming.is_file():
            raise Problem("Choose the file of a backup first.")
        params = {"service": service, "name": name, "phrase": self._keep_phrase(phrase)}
        return self._jobs.submit(OWNER, RESTORE, params, title="Checking a backup")

    def _restore(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        phrase, path = self._take_phrase(params["phrase"]), self._incoming
        if params["name"]:
            path = job.folder / f"backup{ENDING}"
            folder, snapshot = self.open(params["service"], params["name"])
            if not has_room(job.folder, snapshot.size):
                raise Problem(NO_SPACE, status=507)
            job.progress(current="Loading the backup")
            loaded = 0

            def load(count: int) -> None:
                nonlocal loaded
                loaded += count
                job.check(count)
                job.progress(part=min(1.0, loaded / max(1, snapshot.size)))

            cloud.fetch(folder, params["name"], path, load)
        try:
            with Archive(path, phrase) as found:
                about = self._prepare(job, found)
        except BaseException:
            self._swap.abandon()
            raise
        path.unlink(missing_ok=True)
        self._changed()
        return about

    def _prepare(self, job: Job, found: Archive) -> dict[str, Any]:
        """Build everything next to the present data, so that a restart only has to change places."""
        about, new = found.about.public(), self._swap.begin()
        media = [entry for entry in found.media() if f"{entry[1]}/{entry[2]}" in self._contents.files]
        brought = {f"{addon}/{kind}" for _, addon, kind in media}
        total = found.about.size
        # The database is there three times for a moment.
        if not has_room(new, total + 2 * found.about.files[DATABASE][0]):
            raise Problem(NO_SPACE, status=507)
        done = 0

        def check(count: int) -> None:
            nonlocal done
            done += count
            job.check(count)
            job.progress(part=min(1.0, done / max(1, total)), current="Checking the backup")

        source = job.folder / DATABASE
        found.unpack(DATABASE, source, check)
        rebuild.rebuild(job, source, new / DATABASE, self._steps, self._contents.left_out())
        source.unlink()
        sealed = {
            name: self._secrets.seal(name, value) for name, value in found.secrets().items()
            if value and not name.startswith(PRIVATE_SECRETS) and len(name) <= 200
        }  # fmt: skip
        rebuild.finish(new / DATABASE, self._database.path, self._contents.stays(brought), OWN_ROWS, sealed)
        groups = self._contents.groups(brought)
        places = {group.name: group for group in groups}
        for name, addon, kind in media:
            inside = name.removeprefix(f"files/{addon}/{kind}/")
            if places[f"{addon}/{kind}"].flat and "/" in inside:
                raise archive.Damaged
            target = new / places[f"{addon}/{kind}"].place / inside
            private_folder(target.parent)
            found.unpack(name, target, check)
        about = {**about, "brought": sorted(brought), "secrets": bool(sealed)}
        self._swap.ready(groups, about)
        return about

    def apply(self) -> None:
        """Use the prepared backup at the next start."""
        if not self._swap.go():
            raise Problem("This backup is no longer ready. Choose it again.", status=409)

    def go_back(self) -> None:
        """Use the data from before the last restore at the next start."""
        if not self._swap.go_back():
            raise Problem("The data from before is no longer there.", status=409)

    def dismiss(self) -> None:
        """Delete a prepared backup, or the data from before the last restore."""
        if self._swap.state in {READY, DONE, UNDONE, FAILED}:
            self._swap.forget()
        self._changed()

    # --- Life ---

    def start(self) -> None:
        self._incoming.unlink(missing_ok=True)
        self.plan()

    def close(self) -> None:
        self._closing = True
        self.alarm.close()
