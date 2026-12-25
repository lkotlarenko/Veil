# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts one running Veil together. There are no global variables."""

from __future__ import annotations

import logging
import re
import socket
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from veil.addons.booru.addon import BooruAddon
from veil.addons.calendar.addon import CalendarAddon
from veil.addons.cards.addon import CardsAddon
from veil.addons.compressor.addon import CompressorAddon
from veil.addons.converter.addon import ConverterAddon
from veil.addons.downloader.addon import DownloaderAddon
from veil.addons.drop.addon import DropAddon
from veil.addons.editor.addon import EditorAddon
from veil.addons.fetch.addon import FetchAddon
from veil.addons.folio.addon import FolioAddon
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.guide.addon import GuideAddon
from veil.addons.kana.addon import KanaAddon
from veil.addons.math.addon import MathAddon
from veil.addons.meds.addon import MedsAddon
from veil.addons.notes.addon import NotesAddon
from veil.addons.pdf.addon import PdfAddon
from veil.addons.scan.addon import ScanAddon
from veil.addons.text.addon import TextAddon
from veil.core import home, jobs, navigation, settings, themes
from veil.core.addresses import network_addresses
from veil.core.backup import center as backup
from veil.core.backup.contents import Contents
from veil.core.backup.swap import TRYING, Swap
from veil.core.binaries import Binaries
from veil.core.calendar_feeds import FeedSource
from veil.core.community import library as community
from veil.core.contract import Addon
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.events import EventBus
from veil.core.folders import Folders
from veil.core.home import Home
from veil.core.jobs import JobEngine
from veil.core.media.playback import Playback
from veil.core.navigation import Navigation
from veil.core.notifications import host as host_notes
from veil.core.notifications import store as notes
from veil.core.notifications import tasks
from veil.core.notifications.center import VEIL, Notifications
from veil.core.notifications.notes import Source
from veil.core.picker import FolderPicker
from veil.core.registry import AddonRegistry
from veil.core.services import registry as services
from veil.core.settings import Setting, Settings
from veil.core.start_options import DEFAULT_PORT, StartOptions, check_port
from veil.core.startup import BackgroundService
from veil.core.subtitles import Subtitles
from veil.core.themes import Themes
from veil.core.updates import Updates
from veil.core.versions import Versions
from veil.legacy import OldInstallation
from veil.security import secrets, tls
from veil.security.auth import LoginLimiter, OwnerPassword, SessionStore, SetupCode
from veil.security.outbound import OutboundClient
from veil.security.pairing import PairingStore
from veil.security.requests import RequestPolicy, is_loopback
from veil.security.secrets import KeyKeeper, SecretStore
from veil.security.service_client import ServiceClient
from veil.security.tls import CertificateManager
from veil.security.trusted_keys import TRUSTED_KEYS, TrustedKey
from veil.web.endpoints import all_endpoints
from veil.web.guard import Guard
from veil.web.server import PortTakenError, WebServer, open_socket

log = logging.getLogger("veil")

# To add an addon, write it and name it here. Nothing else changes.
ADDONS: tuple[type[Addon], ...] = (
    GalleryAddon,
    BooruAddon,
    DropAddon,
    FetchAddon,
    NotesAddon,
    ScanAddon,
    MedsAddon,
    CalendarAddon,
    FolioAddon,
    TextAddon,
    CardsAddon,
    KanaAddon,
    MathAddon,
    CompressorAddon,
    ConverterAddon,
    EditorAddon,
    PdfAddon,
    DownloaderAddon,
    GuideAddon,
)
SETTINGS = (
    Setting("network", "switch", "Network access", default=False),
    Setting("look_for_updates", "switch", "Look for new versions once a day", default=False),
)
LOOPBACK, EVERYWHERE = "127.0.0.1", "0.0.0.0"  # noqa: S104 - used only after an opt-in
SETUP_LINK_PAUSE = 5.0
KEEP_OLD_PORT = 600.0  # Seconds in which the old address still leads to the new one.
OTHER_PORTS = 20
RESTORE_PATIENCE = 90.0  # Seconds in which Veil has to answer with the data of a backup.
_NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def computer_names() -> list[str]:
    """Return the names under which other devices may know this computer."""
    name = socket.gethostname().split(".", 1)[0].lower()
    return [name, f"{name}.local"] if _NAME.fullmatch(name) and name != "localhost" else []


class Network:
    """The switch that lets other devices in. It is off until the owner turns it on."""

    def __init__(self, app: Application) -> None:
        self._app = app
        self._lock = threading.Lock()
        # An address from the command line wins over the switch.
        self.fixed_host = ""
        self.fixed_port = False

    @property
    def allowed(self) -> bool:
        if self.fixed_host:
            return not is_loopback(self.fixed_host)
        return self._app.owner.is_set and bool(self._app.settings.get("network"))

    @property
    def host(self) -> str:
        return self.fixed_host or (EVERYWHERE if self.allowed else LOOPBACK)

    def switch(self, enabled: bool) -> None:
        with self._lock:
            if self.fixed_host:
                raise Problem("This was chosen when Veil was started and cannot be changed here.")
            if enabled and not self._app.owner.is_set:
                raise Problem("Choose an owner password first.")
            before = self.allowed
            self._app.settings.set("network", enabled)
            self._app.pairing.cancel()
            try:
                self._app.server.listen_on(self.host)
            except Exception:
                self._app.settings.set("network", before)
                raise
        self._app.events.wake_all()
        self._app.changed()

    # --- The port ---

    @property
    def usual_port(self) -> int:
        """The port that Veil wants. If another program has it, Veil uses a different one."""
        return self._app.server.port if self.fixed_port else self._app.options.usual_port

    def use_port(self, port: object) -> None:
        """Move Veil to another port, now and for later starts."""
        with self._lock:
            if self.fixed_port or self.fixed_host:
                raise Problem("This was chosen when Veil was started and cannot be changed here.")
            wanted, before = check_port(port), self._app.options
            self._app.options = before.write(
                self._app.folders.data, port=0 if wanted == DEFAULT_PORT else wanted
            )
            try:
                self._app.server.listen_on(self.host, wanted, KEEP_OLD_PORT)
            except PortTakenError as exc:
                self._app.options = before.write(self._app.folders.data)
                free = self._free_port(wanted)
                raise Problem(f"{exc} {f'{free} is free.' if free else ''}".strip(), status=409) from None
            except Exception:
                self._app.options = before.write(self._app.folders.data)
                raise
            self._app.pairing.cancel()
        self._app.events.publish("moved", {"port": self._app.server.port})
        self._app.changed()

    def _free_port(self, taken: int) -> int:
        for port in range(taken + 1, taken + 1 + OTHER_PORTS):
            try:
                check_port(port)
                open_socket(self.host, port).close()
            except (Problem, OSError):
                continue
            return port
        return 0

    def links(self) -> list[str]:
        """Return where other devices can open Veil, the most likely address first."""
        if not self.allowed:
            return []
        hosts = network_addresses() if self.host in {EVERYWHERE, "::"} else [self.host]
        shown = (f"[{host}]" if ":" in host else host for host in hosts)
        return [f"https://{host}:{self._app.server.port}/" for host in shown]

    def public(self) -> dict[str, Any]:
        links = self.links()
        return {
            "enabled": self.allowed,
            "can_change": not self.fixed_host,
            "address": links[0] if links else "",
            "port": self._app.server.port,
            "usual_port": self.usual_port,
            "can_change_port": not (self.fixed_port or self.fixed_host),
        }


class Application:
    def __init__(
        self,
        folders: Folders,
        *,
        old: Path | None = None,
        addons: Sequence[type[Addon]] = ADDONS,
        outbound: OutboundClient | None = None,
        keepers: list[KeyKeeper] | None = None,
        announce: Callable[[str], None] = print,
        open_browser: Callable[[str], None] | None = None,
        background: BackgroundService | None = None,
        versions: Versions | None = None,
        keys: Mapping[str, TrustedKey] = TRUSTED_KEYS,
    ) -> None:
        """Load everything. ``old`` is a folder that may hold files of version 0.10.0 or older.

        With ``open_browser``, first-time setup opens by itself. Without it,
        ``announce`` receives a code to type. ``versions`` is only there if an installer
        installed Veil.
        """
        self.folders = folders.create()
        # A backup changes places with the present data before anything is opened.
        self.swap = Swap(folders.data)
        restoring = self.swap.apply() == TRYING
        self.options = StartOptions.read(folders.data)
        self.has_icon = False  # Whether a program with an icon next to the clock started Veil.
        # Whoever wants to know when the network, an update or the start at login changes.
        self.listeners: list[Callable[[], None]] = []
        # What to do after Veil has ended: start the newest version, or remove Veil.
        self.restarting = False
        self.removing = ""
        self.database = Database(folders.data / "veil.db")
        try:
            steps: dict[str, Sequence[Migration]] = {
                "secrets": secrets.MIGRATIONS,
                "settings": settings.MIGRATIONS,
                "jobs": jobs.MIGRATIONS,
                "themes": themes.MIGRATIONS,
                "navigation": navigation.MIGRATIONS,
                "home": home.MIGRATIONS,
                "services": services.MIGRATIONS,
                "community": community.MIGRATIONS,
                "backup": backup.MIGRATIONS,
                "notifications": notes.MIGRATIONS,
                **AddonRegistry.migrations(addons),
            }  # fmt: skip
            self.database.migrate(steps)
            if restoring:
                for addon in addons:
                    addon.restored(self.database, folders.files / addon.id)
            self.secrets = SecretStore(self.database, keepers or secrets.system_keepers(folders.data))
            self.settings = Settings(self.database, self.secrets, "veil", SETTINGS)
            self.themes = Themes(self.database)
            self.events = EventBus()
            self.jobs = JobEngine(self.database, self.events, folders.cache / "jobs")
            before = OldInstallation(old, folders)
            before.move_password()
            self.owner = OwnerPassword(folders.data)
            self.picker = FolderPicker()
            outbound = outbound or OutboundClient()
            self.binaries = Binaries(folders.data / "programs", outbound, self.jobs, keys=keys)
            self.services = services.Services(
                self.database, self.secrets, ServiceClient(outbound, self._is_veil)
            )
            self.notifications = Notifications(
                self.database, self.secrets, self.events, host_notes.for_this_system()
            )
            sender = self.notifications.take(
                Source(
                    VEIL, "Veil", "house", (backup.TOPIC, tasks.TOPIC), usual=True, page=False, kind="veil"
                )
            )
            self.jobs.on_end.append(tasks.TaskNews(sender, self._place_of))
            contents = Contents(addons, folders.data, folders.files)
            self.backups = backup.Backups(
                self.database, self.secrets, self.jobs, self.services, self.events, contents, steps, self.swap, sender,
            )  # fmt: skip
            self.updates = Updates(versions, outbound, self.jobs, self.changed, keys=keys)
            self.addons = AddonRegistry(
                addons, self.database, self.secrets, self.jobs, outbound, self.picker, self.binaries,
                self.events, folders.files, self.services, self.notifications,
            )  # fmt: skip
            self.addons.calendar_feeds.take(
                FeedSource(VEIL, "Veil", "house", (backup.FEED,), self.backups.dated_items, page=False, kind="veil")
            )  # fmt: skip
            self.navigation = Navigation(self.database, self.addons.known)
            self.home = Home(self.database, self.addons, folders.data, self.jobs.active)
            self.community = community.Community(
                self.database,
                self.secrets,
                self.jobs,
                outbound,
                self.addons,
                folders.addons,
                folders.files,
                addons,
            )
            contents.copiers["community/databases"] = self.community.places.databases.copy_file
            self.community.load()
            self.subtitles = Subtitles(self.addons.inputs)
            self.playback = Playback(self.addons.inputs, folders.cache / "frames")
            self.notes = before.import_into(self)
        except BaseException:
            self.database.close()
            raise
        self.tls = CertificateManager(self.secrets, folders.data, computer_names)
        self.limiter = LoginLimiter()
        self.pairing = PairingStore()
        self.background = background or BackgroundService(None, [])
        self.sessions = SessionStore[dict[str, Any]](dict)
        self.network = Network(self)
        self.event_streams = 0
        self._open_browser = open_browser
        self._setup_opened = -SETUP_LINK_PAUSE
        self._setup_lock = threading.Lock()
        self.setup_code = SetupCode(self._show_setup_page if open_browser else announce)

    def _place_of(self, worker: str) -> tuple[str, str]:
        """The name of whoever runs a job, and where its page is."""
        if addon := self.addons.addons.get(worker):
            return addon.name, addon.id
        return ("Backups", "settings/backup") if worker == backup.OWNER else ("Veil", "settings/program")

    # --- Web ---

    def listen(self, port: int, host: str = "", names: Sequence[str] = ()) -> WebServer:
        """Open the port. ``host`` is only for people who chose an address themselves."""
        self.network.fixed_host = host
        guard = Guard(self, all_endpoints(self))
        self.server = WebServer(guard, self.tls, self.network.host, port)
        try:
            self._policy = RequestPolicy.build(self.server.port, names, self._is_own_name)
        except BaseException:
            self.server.close()
            raise

        def addons_changed() -> None:
            guard.use(all_endpoints(self))
            self.events.publish("addons", {})

        self.addons.on_change = addons_changed
        self.server.before_stop = self.events.close
        return self.server

    @property
    def policy(self) -> RequestPolicy:
        return replace(self._policy, port=self.server.port)

    @property
    def old_policy(self) -> RequestPolicy | None:
        """What belongs to the address that Veil just left, as long as it still answers there."""
        old = self.server.old_port
        return replace(self._policy, port=old) if old else None

    def show_icon(self, shown: bool) -> None:
        self.options = self.options.write(self.folders.data, icon=shown)
        self.changed()

    def _is_veil(self, address: str, port: int) -> bool:
        """Whether this is Veil itself. A service must never be a way to talk to it."""
        server = getattr(self, "server", None)
        return (
            server is not None and port in {server.port, server.old_port} and address in network_addresses()
        )

    def _is_own_name(self, name: str) -> bool:
        """Names that only count together with a valid certificate."""
        return name in computer_names() or tls.matches(name, self.tls.custom_names())

    @property
    def local_url(self) -> str:
        host = self.network.host
        host = LOOPBACK if host == EVERYWHERE else "[::1]" if host == "::" else host
        if is_loopback(host.strip("[]")):
            # Without a trusted certificate, HTTPS would start with a warning.
            return f"http://{f'[{host}]' if ':' in host and '[' not in host else host}:{self.server.port}/"
        return f"https://{f'[{host}]' if ':' in host else host}:{self.server.port}/"

    # --- First start ---

    @property
    def opens_browser(self) -> bool:
        return self._open_browser is not None

    def _show_setup_page(self, code: str) -> None:
        self._setup_opened = time.monotonic()
        # The part after # is never sent over the network.
        if self._open_browser is not None:
            self._open_browser(f"{self.local_url}#{'reset' if self.owner.is_set else 'setup'}={code}")

    def open_setup(self) -> None:
        """Open the page for the first or a new password on this computer, with a one-time code."""
        if not self.opens_browser:
            raise Problem("Veil cannot open a browser on this computer.")
        with self._setup_lock:
            wait = self._setup_opened + SETUP_LINK_PAUSE - time.monotonic()
            if wait > 0:
                raise Problem("The page was just opened.", status=429, retry_after=wait)
            self._setup_opened = time.monotonic()
        self.setup_code.renew()

    # --- Sessions ---

    def end_session(self, session_id: str | None) -> bool:
        """Log out one device, or all of them."""
        found = True
        if session_id is None:
            self.sessions.end_all()
        else:
            found = self.sessions.end(session_id)
        self.events.wake_all()
        return found

    def may_listen(self, exchange: Any) -> bool:
        """Tell whether an open event stream may go on."""
        session = exchange.session_or_none
        allowed = is_loopback(exchange.address) or self.network.allowed
        return allowed and session is not None and self.sessions.is_open(session.id)

    # --- Life ---

    def changed(self) -> None:
        for listener in self.listeners:
            listener()

    @classmethod
    def open(cls, folders: Folders, **options: Any) -> Application:
        """Load everything. If that is impossible with the data of a backup, take the data from before."""
        try:
            return cls(folders, **options)
        except Exception as exc:
            if not Swap(folders.data).take_back():
                raise
            log.warning("Veil does not work with the restored backup: %s", type(exc).__name__)
            return cls(folders, **options)

    def restart(self) -> None:
        """End Veil, so that the launcher starts the newest version."""
        if not self.updates.public()["installed"]:
            raise Problem("Veil can only restart by itself after an installation with an installer.")
        self.start_again()

    def start_again(self) -> None:
        """End Veil and start it again, with a new version or other data if there is any."""
        self.restarting = True
        self.server.stop()

    def check_restored(self, answers: Callable[[], bool]) -> None:
        """Keep restored data if Veil works with it. Otherwise start again with the data from before."""
        if self.swap.state != TRYING:
            return
        end = time.monotonic() + RESTORE_PATIENCE
        while time.monotonic() < end:
            if answers() and self.database.read("PRAGMA quick_check(1)")[0][0] == "ok":
                self.swap.confirm()
                self.events.publish("backup", {})
                return
            time.sleep(0.1)
        self.start_again()  # This start did not confirm it, so the next one goes back.

    def remove(self, *, delete_data: bool) -> None:
        """End Veil, so that it can be removed from this computer."""
        if self.background.state() == "on":
            self.background.switch(False)
        self.removing = "everything" if delete_data else "program"
        self.server.stop()

    def look_for_updates(self, enabled: bool) -> None:
        self.settings.set("look_for_updates", enabled)
        self.updates.look_regularly(enabled)

    def start(self) -> None:
        self.binaries.clean_up()
        self.updates.clean_up()
        self.community.clean_up()
        self.updates.look_regularly(bool(self.settings.get("look_for_updates")))
        self.jobs.start()
        self.backups.start()
        self.notifications.start()

    def close(self) -> None:
        self.events.close()
        self.backups.close()
        self.updates.close()
        self.jobs.close()
        self.notifications.close()
        self.addons.close()
        self.playback.close()
        self.community.close()
        self.database.close()
