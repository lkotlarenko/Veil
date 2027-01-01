# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts one running Veil together. There are no global variables."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil import __version__
from veil.addons.books.about import AboutBooks
from veil.addons.booru.about import AboutBooru
from veil.addons.calendar.about import AboutCalendar
from veil.addons.caption.about import AboutCaption
from veil.addons.cards.about import AboutCards
from veil.addons.chat.about import AboutChat
from veil.addons.compressor.about import AboutCompressor
from veil.addons.converter.about import AboutConverter
from veil.addons.creator.about import AboutCreator
from veil.addons.docs.about import AboutDocs
from veil.addons.downloader.about import AboutDownloader
from veil.addons.drop.about import AboutDrop
from veil.addons.editor.about import AboutEditor
from veil.addons.feeds.about import AboutFeeds
from veil.addons.fetch.about import AboutFetch
from veil.addons.finances.about import AboutFinances
from veil.addons.folio.about import AboutFolio
from veil.addons.gallery.about import AboutGallery
from veil.addons.guide.about import AboutGuide
from veil.addons.health.about import AboutHealth
from veil.addons.kana.about import AboutKana
from veil.addons.math.about import AboutMath
from veil.addons.meds.about import AboutMeds
from veil.addons.notes.about import AboutNotes
from veil.addons.pdf.about import AboutPdf
from veil.addons.scan.about import AboutScan
from veil.addons.seek.about import AboutSeek
from veil.addons.text.about import AboutText
from veil.addons.tunes.about import AboutTunes
from veil.core.addresses import network_addresses
from veil.core.backup.swap import TRYING, Swap
from veil.core.binaries import Binaries
from veil.core.community import library as community
from veil.core.described import Described
from veil.core.diagnostics.crash import CrashBook
from veil.core.diagnostics.faults import FaultBook, Listener
from veil.core.diagnostics.watch import watch_faults
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.governor import LIMITS, MAX_NAMES, Governor
from veil.core.governor import USUAL as USUAL_ROOM
from veil.core.household.activity import Activity
from veil.core.household.copies import Copies
from veil.core.household.host import open_host
from veil.core.i18n import N
from veil.core.jobs import Lanes
from veil.core.language import work as models
from veil.core.lifecycle import PATIENCE, USUAL, Lifecycle
from veil.core.notifications import host as host_notes
from veil.core.services import registry as services
from veil.core.settings import Setting, Settings
from veil.core.shortcut import DesktopIcon
from veil.core.start_options import StartOptions
from veil.core.startup import BackgroundService
from veil.core.tailnet import Tailnet
from veil.core.updates import Updates
from veil.core.versions import Versions
from veil.household import Household
from veil.legacy import OldInstallation
from veil.network import EVERYWHERE, LOOPBACK, Network, computer_names, known_as
from veil.security import secrets, tls
from veil.security.auth import LoginLimiter, OwnerPassword, SessionStore, SetupCode
from veil.security.outbound import OutboundClient
from veil.security.pairing import PairingStore
from veil.security.paths import FolderRights
from veil.security.requests import RequestPolicy, is_loopback
from veil.security.secrets import KeyKeeper, SecretStore
from veil.security.service_client import ServiceClient
from veil.security.tls import CertificateManager
from veil.security.trusted_keys import TRUSTED_KEYS, TrustedKey
from veil.space import Space
from veil.tunnel import Tunnel
from veil.web.guard import Guard
from veil.web.server import WebServer

if TYPE_CHECKING:
    from veil.core.language.center import LocalModels
    from veil.core.media.playback import Playback
    from veil.core.subtitles import Subtitles
    from veil.core.tts import Mouth

log = logging.getLogger("veil")

# To add an addon, write it and name it here. Nothing else changes.
ADDONS: tuple[type[Described], ...] = (
    AboutGallery,
    AboutBooru,
    AboutDrop,  # The bar of a phone only has room for the first few.
    AboutFetch,
    AboutNotes,
    AboutTunes,
    AboutBooks,
    AboutFeeds,
    AboutDocs,
    AboutScan,
    AboutSeek,
    AboutMeds,
    AboutFinances,
    AboutHealth,
    AboutCalendar,
    AboutFolio,
    AboutChat,
    AboutText,
    AboutCards,
    AboutKana,
    AboutMath,
    AboutCompressor,
    AboutConverter,
    AboutEditor,
    AboutPdf,
    AboutCaption,
    AboutDownloader,
    AboutCreator,
    AboutGuide,
)
SETTINGS = (
    Setting("network", "switch", N("Network access"), default=False),
    Setting("tunnel", "text", N("Private way from outside"), default=""),
    Setting("look_for_updates", "switch", N("Look for new versions once a day"), default=False),
    Setting("rest", "choice", N("Put unused parts to rest"), default=USUAL, choices=tuple(PATIENCE)),
    Setting(
        "room",
        "choice",
        N("Give way to other programs"),
        default=USUAL_ROOM,
        choices=tuple(LIMITS),
    ),
    Setting("room_for", "text", N("Priority programs"), default=""),
    Setting("model_rest", "choice", N("Keep a chat model ready"), default="5", choices=models.RESTS),
    Setting("model_cards", "switch", N("Use the graphics card for chats"), default=True),
    # How much the card does: what fits, everything, or a share in percent. Empty: the card with the most free memory.
    Setting(
        "model_power",
        "choice",
        N("Help from the graphics card"),
        default="auto",
        choices=("auto", "full", "part"),
    ),
    Setting("model_share", "number", N("Share of the graphics card"), default=50, minimum=5, maximum=95),
    Setting("model_card", "text", N("Graphics card"), default=""),
)
SETUP_LINK_PAUSE = 5.0
RESTORE_PATIENCE = 90.0  # Seconds in which Veil has to answer with the data of a backup.


class Application:
    def __init__(
        self,
        folders: Folders,
        *,
        old: Path | None = None,
        addons: Sequence[type[Described]] = ADDONS,
        outbound: OutboundClient | None = None,
        keepers: list[KeyKeeper] | None = None,
        announce: Callable[[str], None] = print,
        open_browser: Callable[[str], None] | None = None,
        background: BackgroundService | None = None,
        desktop_icon: DesktopIcon | None = None,
        versions: Versions | None = None,
        keys: Mapping[str, TrustedKey] = TRUSTED_KEYS,
        careful: bool = False,
        tailnet: Tailnet | None = None,
    ) -> None:
        """Load everything. ``old`` is a folder that may hold files of version 0.10.0 or older.

        With ``open_browser``, first-time setup opens by itself. Without it,
        ``announce`` receives a code to type. ``versions`` is only there if an installer
        installed Veil. ``careful`` starts only what is needed, after a few crashes in a row.
        """
        self.folders = folders.create()
        self.careful = careful
        self.crashes = CrashBook(folders.logs)
        self.classes = tuple(addons)
        self.keepers: Callable[[Path], list[KeyKeeper]] = (
            secrets.system_keepers if keepers is None else lambda folder: keepers
        )
        self.governor = Governor(lambda: LIMITS[self.settings.get("room")], lambda: self.settings.get("room_for").split(",")[:MAX_NAMES])  # fmt: skip
        self.lanes = Lanes(governor=self.governor)
        # Lets everything rest that nobody uses. It waits until ``start``.
        self.lifecycle = Lifecycle(lambda: PATIENCE[self.settings.get("rest")])
        self.started = time.monotonic()
        self._models: LocalModels | None = None
        self._mouth: Mouth | None = None
        self._models_lock = threading.Lock()
        self.has_icon = False  # Whether a program with an icon next to the clock started Veil.
        # Whoever wants to know when the network, an update or the start at login changes.
        self.listeners: list[Callable[[], None]] = []
        # What to do after Veil has ended: start the newest version, or remove Veil.
        self.restarting = False
        self.removing = ""
        own = self.own = self._open_own(folders)
        self.options = StartOptions.read(folders.data)
        # What the owner has in Veil. The other people have the same in their own spaces, see ``household``.
        self.database, self.secrets, self.events, self.jobs = own.database, own.secrets, own.events, own.jobs
        self.swap, self.themes, self.picker, self.notifications = (
            own.swap,
            own.themes,
            own.picker,
            own.notifications,
        )
        try:
            self.host_database = open_host(folders.household, own.database)
        except BaseException:
            self.database.close()
            raise
        try:
            self.host_secrets = SecretStore(self.host_database, [], own.secrets)
            self.settings = Settings(self.host_database, self.host_secrets, "veil", SETTINGS)
            before = OldInstallation(old, folders)
            before.move_password()
            self.owner = OwnerPassword(folders.data)
            self.sessions = SessionStore[dict[str, Any]](dict)
            self.pairing = PairingStore()
            self.limiter = LoginLimiter()
            self.activity = Activity(self.host_database)
            self.faults = FaultBook(self.host_database, __version__)
            self._listener: Listener | None = None
            self.governor.on_hold = lambda why: self.faults.soon("waiting", detail=why)
            self.outbound = outbound or OutboundClient()
            self.binaries = Binaries(folders.data / "programs", self.outbound, self.jobs, keys=keys)
            self.services = services.Services(
                self.host_database, self.host_secrets, ServiceClient(self.outbound, self.is_veil)
            )
            self.updates = Updates(versions, self.outbound, self.jobs, self._update_changed, keys=keys)
            self.household = Household(self, self.host_database, own)
            copies = self.household.copies = Copies(
                self.host_database, self.host_secrets, self.household.people, folders, self.keepers, own.contents, own.steps,
            )  # fmt: skip
            self.jobs.register(models.OWNER, {models.KIND: models.handler(lambda: self.local_models().shelf)})
            own.furnish(self.outbound, self.binaries, self.services, self.household.seat(own.profile), copies, self.local_models, self.mouth)  # fmt: skip
            self.household.connect(own)
            self.addons, self.backups, self.navigation, self.home = (
                own.addons,
                own.backups,
                own.navigation,
                own.home,
            )
            self.community = community.Community(
                self.host_database,
                self.host_secrets,
                self.jobs,
                self.outbound,
                own.guests,
                folders.addons,
                addons,
            )
            self.community.careful = careful
            self.community.load()
            self.notes = before.import_into(self)
        except BaseException:
            self.host_database.close()
            self.database.close()
            raise
        self.tls = CertificateManager(self.host_secrets, folders.data, known_as)
        self.background = background or BackgroundService(None, [])
        self.desktop_icon = desktop_icon or DesktopIcon(None, [])
        self.binaries.card_for = lambda memory: self.local_models().graphics.help_for(memory)
        self.binaries.goes_with = lambda wanted: self.local_models().graphics.goes_with(wanted)
        self.network = Network(self)
        self.tunnel = Tunnel(self, tailnet or Tailnet())
        self._open_browser = open_browser
        self._guard: Guard | None = None
        self._setup_opened = -SETUP_LINK_PAUSE
        self._setup_lock = threading.Lock()
        self.setup_code = SetupCode(self._show_setup_page if open_browser else announce)

    def local_models(self) -> LocalModels:
        """The language models of this computer, for everybody. They are only loaded when somebody asks for them."""
        with self._models_lock:
            if self._models is None:
                from veil.core.language.center import open_models

                client = ServiceClient(self.outbound, self.is_veil)
                self._models = open_models(self.folders, self.binaries, self.jobs, self.outbound, client, self.governor, self.settings)  # fmt: skip
            return self._models

    def mouth(self) -> Mouth:
        """The voices of this computer, for everybody. Nothing of them is there until somebody wants to hear something."""
        with self._models_lock:
            if self._mouth is None:
                from veil.core.tts import Mouth

                self._mouth = Mouth(self.binaries)
            return self._mouth

    def _open_own(self, folders: Folders) -> Space:
        """Open the space of the owner, in the folder where Veil always kept its data."""
        return Space(
            None, folders, self.classes, keepers=self.keepers, lanes=self.lanes, rights=FolderRights(),
            messages=host_notes.for_this_system(), lifecycle=self.lifecycle, careful=self.careful,
        )  # fmt: skip

    @property
    def subtitles(self) -> Subtitles:
        return self.own.subtitles

    @property
    def playback(self) -> Playback:
        return self.own.playback

    # --- Web ---

    def listen(self, port: int, host: str = "", names: Sequence[str] = ()) -> WebServer:
        """Open the port. ``host`` is only for people who chose an address themselves."""
        self.network.fixed_host = host
        self._guard = Guard(self)
        self.server = WebServer(self._guard, self.tls, self.network.host, port)
        try:
            self._policy = RequestPolicy.build(self.server.port, names, self._is_own_name)
        except BaseException:
            self.server.close()
            raise

        for space in self.household.open_spaces:
            self.space_changed(space)
        self.server.before_stop = self._end_streams
        return self.server

    def space_changed(self, space: Space) -> None:
        """Answer in a space from now on, and again whenever its addons change."""
        if self._guard is None:
            return
        guard = self._guard
        guard.use(space)

        def addons_changed() -> None:
            guard.use(space)
            space.events.publish("addons", {})

        space.addons.on_change = addons_changed

    def space_closed(self, space: Space) -> None:
        space.addons.on_change = lambda: None
        if self._guard is not None:
            self._guard.forget(space)

    def _end_streams(self) -> None:
        for space in self.household.open_spaces:
            space.events.close()

    def tell_everybody(self, kind: str, data: dict[str, Any]) -> None:
        """Tell the open pages of all people something about the computer that is no secret."""
        for space in self.household.open_spaces:
            space.events.publish(kind, data)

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

    def is_veil(self, address: str, port: int) -> bool:
        """Whether this is Veil itself. A service must never be a way to talk to it."""
        server = getattr(self, "server", None)
        if server is None or port not in {server.port, server.old_port}:
            return False
        return is_loopback(address) or address in network_addresses()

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

    def end_session(self, session_id: str | None, profile_id: str) -> bool:
        """Log out one device of a profile, or all of them. The devices of other people do not exist here."""
        found = True
        if session_id is None:
            self.sessions.end_all(profile_id)
        else:
            found = self.sessions.end(session_id, profile_id)
        if space := self.household.find(profile_id):
            space.events.wake_all()
            if not space.is_owner:
                self.events.publish("household", {})  # The owner sees who is logged in.
        return found

    def wake_all(self) -> None:
        """Let all open event streams look whether they may go on."""
        for space in self.household.open_spaces:
            space.events.wake_all()

    def may_listen(self, exchange: Any) -> bool:
        """Tell whether an open event stream may go on."""
        session = exchange.session_or_none
        return (self.tunnel.is_open if exchange.tunnel else is_loopback(exchange.address) or self.network.allowed) and session is not None and self.sessions.is_open(session.id)  # fmt: skip

    # --- Life ---

    def _update_changed(self) -> None:
        """The pages of the owner show a sign as long as a newer version waits."""
        self.events.publish("addons", {})
        self.changed()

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
            raise Problem("Veil can only restart automatically if it was installed with an installer.")
        self.start_again()

    def start_differently(self, *, careful: bool) -> None:
        """Leave the safe mode, or go into it."""
        self.crashes.next_start(safe=careful)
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
            if answers() and self.own.answers():
                if not self.household.works():
                    break
                self.swap.confirm()
                self.events.publish("backup", {})
                return
            time.sleep(0.1)
        self.start_again()  # This start did not confirm it, so the next one goes back.

    def remove(self, *, delete_data: bool) -> None:
        """End Veil, so that it can be removed from this computer."""
        if self.background.state() == "on":
            self.background.switch(False)
        self.desktop_icon.remove()
        self.tunnel.leave()
        self.removing = "everything" if delete_data else "program"
        self.server.stop()

    def look_for_updates(self, enabled: bool) -> None:
        self.settings.set("look_for_updates", enabled)
        self.updates.look_regularly(enabled)

    def change_rest(self, values: Mapping[str, Any]) -> None:
        """Change when parts of Veil rest, and when Veil steps back."""
        for name, value in values.items():
            self.settings.set_from_page(name, value)
        self.governor.forget()
        self.lifecycle.look()

    def start(self) -> None:
        self._listener = watch_faults(self.faults, self.crashes.all(), self.updates, self.jobs)
        self.binaries.clean_up()
        self.updates.clean_up()
        self.community.clean_up()
        if self.careful:
            log.warning("Veil starts in safe mode")
            self.own.start()
            return
        self.updates.look_regularly(bool(self.settings.get("look_for_updates")))
        self.own.start()
        self.tunnel.follow()
        self.household.start()
        self.lifecycle.join(self.household)
        self.lifecycle.start()

    def close(self) -> None:
        if self._listener:
            log.removeHandler(self._listener)
        self._end_streams()
        self.governor.close()
        if self._models is not None:
            self._models.runner.close()
        if self._mouth is not None:
            self._mouth.close()
        self.lifecycle.close()
        self.updates.close()
        self.household.close()
        self.own.close()
        self.faults.settle()
        self.host_database.close()
