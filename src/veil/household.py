# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens and closes the spaces of all people, and does what only the owner may do with the profiles.

The space of a member is only open while somebody uses it or something goes on in it. Before it is closed, Veil writes down when
something has to happen there again, such as a reminder, and opens it for that.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.backup.swap import TRYING, Swap
from veil.core.database import Database, DatabaseError
from veil.core.errors import Problem
from veil.core.household.common import Commons, Seat
from veil.core.household.copies import Copies
from veil.core.household.keys import forget_key
from veil.core.household.people import OWNER, People, Profile
from veil.core.i18n import N, speaking, t
from veil.core.job import JobHandler
from veil.core.lifecycle import COLD, RESTING, RETRY, WARM, Rhythm
from veil.core.notifications.host import NoNotes
from veil.core.notifications.notes import Note
from veil.core.services.registry import Services
from veil.core.settings import Settings
from veil.core.sharing import KEEP, TOPIC, Share, Sharing
from veil.core.sharing import OWNER as SHARING
from veil.security.paths import FolderRights, Grant
from veil.security.service_client import ServiceClient
from veil.space import Space

if TYPE_CHECKING:
    from veil.app import Application
    from veil.core.stands import Stand

log = logging.getLogger("veil")
SWITCHED_OFF = N("This profile is switched off. Ask the owner of this Veil.")
NOT_OPEN = N(
    "This profile cannot be opened at the moment. Ask the owner of this Veil to look at it in the settings."
)


class Household:
    """The spaces that are open. The one of the owner always is, those of the others while they are needed."""

    def __init__(self, app: Application, database: Database, own: Space) -> None:
        self._app = app
        self._database = database
        self._people = People(database)
        # Who rests, and when they have something to do again.
        self._resting: dict[str, float | None] = {
            row["profile"]: row["at"] for row in database.read("SELECT profile, at FROM resting")
        }
        self._rested: dict[str, float] = {}  # Since when, by the steady clock.
        self._rhythms: dict[str, Rhythm] = {}
        own.profile = self._people.owner
        self._own = own
        self._spaces = {own.profile.id: own}
        self._trouble: dict[str, str] = {}
        # Opening and closing happen one after another, so nobody meets a space that is only half there.
        self.lock = threading.RLock()
        self._closed = False
        self.commons = Commons(
            app.folders.household / "shared", database, app.host_secrets, app.classes, self._tell_about,
            app.lifecycle.look,
        )  # fmt: skip
        self.sharing = Sharing(
            database, self._people, self.visit, self._tell_person, self._invited, self._settled
        )
        self.copies: Copies  # How everybody gets into a backup of the owner. ``Application`` sets it.
        said = own.swap.read()
        # Whose data came from a backup that the owner tries now.
        self._brought = set(said["about"].get("profiles", [])) if own.swap.state == TRYING else set()

    @property
    def people(self) -> People:
        return self._people

    @property
    def owner(self) -> Space:
        return self._own

    @property
    def open_spaces(self) -> list[Space]:
        return list(self._spaces.values())

    # --- What people show each other, see ``core/sharing.py`` ---

    @contextmanager
    def visit(self, profile_id: str, addon_id: str) -> Iterator[Stand | None]:
        """Keep the space of somebody open and go to one of their addons. Only ``Sharing`` does this for somebody else."""
        space = self.hold(profile_id) or self.enter_and_hold(profile_id)
        try:
            yield space.addons.stands.get(addon_id)
        finally:
            self.release(space)

    def connect(self, space: Space) -> None:
        """Let somebody use what others share with them, and tell the others when something of it changes."""
        me = space.profile.id
        if space.restoring:
            self.sharing.forget_giver(me)

        def heard(kind: str, data: dict[str, Any]) -> None:
            if kind == "addon":
                self.sharing.changed(me, data["addon"])

        space.events.listeners.append(heard)
        space.addons.inputs.find_shared = partial(self.sharing.locate, me)
        space.jobs.register(
            SHARING, {KEEP: JobHandler(lambda job, params: self.sharing.copy(me, params["id"], job), timeout=1800.0, keep=60.0)}
        )  # fmt: skip

    def _tell_person(self, profile_id: str, data: dict[str, Any]) -> None:
        if space := self._spaces.get(profile_id):
            space.events.publish("shares", data)

    def _in_space(self, profile_id: str, work: Callable[[Space], object]) -> None:
        """Do something for somebody who may not be there. What they get to see later is not worth a failure now."""
        try:
            space = self.hold(profile_id) or self.enter_and_hold(profile_id)
        except Problem:
            return
        try:
            with speaking(space.voice()):
                work(space)
        finally:
            self.release(space)

    def _invited(self, share: Share, giver: str) -> None:
        """The title of what is shared may be nobody else's business, so it only appears inside of Veil."""
        self._in_space(share.receiver, lambda space: space.sender.notify(
            Note(TOPIC.id, t("{name} shares something with you", name=giver), private=share.title, path="shared", key=f"share:{share.id}")
        ))  # fmt: skip

    def _settled(self, share: Share) -> None:
        self._in_space(share.receiver, lambda space: space.sender.withdraw(f"share:{share.id}"))

    def _tell_about(self, addon_id: str) -> None:
        """Something that all people share has changed. Every page asks again what it may see of it."""
        for space in self.open_spaces:
            space.events.publish("addon", {"addon": addon_id, "data": {"household": True}})

    def seat(self, profile: Profile) -> Seat:
        return Seat(self.commons, lambda: profile.id, profile.is_owner, self._name_of)

    def _name_of(self, profile_id: str) -> str:
        return next((profile.name for profile in self._people.all() if profile.id == profile_id), "")

    # --- Opening and closing ---

    def find(self, profile_id: str) -> Space | None:
        """Return a space that is open. This never waits."""
        return self._spaces.get(profile_id)

    def enter(self, profile_id: str) -> Space:
        """Return the space of somebody who is allowed in, and open it if necessary."""
        with self.lock:
            if space := self._spaces.get(profile_id):
                return space
            profile = self._people.get(profile_id)
            if not profile.active:
                raise Problem(SWITCHED_OFF, status=403, code="switched_off")
            if self._closed:
                raise Problem("Veil is being closed.", status=503)
            try:
                space = self._open(profile)
            except Exception as exc:
                # The others are not affected. Whoever looks at the profiles sees that something is wrong.
                log.exception("A profile could not be opened")
                self._trouble[profile_id] = str(exc) if isinstance(exc, DatabaseError) else NOT_OPEN
                raise Problem(NOT_OPEN, status=503) from exc
            self._trouble.pop(profile_id, None)
            self._database.write("DELETE FROM resting WHERE profile = ?", profile_id)
            self._resting.pop(profile_id, None)
            self._spaces = {**self._spaces, profile_id: space}
        self._app.space_changed(space)
        return space

    def _open(self, profile: Profile) -> Space:
        """Open a space. If that is impossible with the data of a backup, take the data from before."""
        try:
            return self._build(profile)
        except Exception as exc:
            if not Swap(self._app.folders.of_member(profile.id).data).take_back():
                raise
            log.warning("A profile does not work with the restored backup: %s", type(exc).__name__)
            return self._build(profile)

    def _build(self, profile: Profile) -> Space:
        app = self._app
        space = Space(
            profile, app.folders.of_member(profile.id), app.classes, keepers=app.keepers, lanes=app.lanes,
            rights=FolderRights(partial(self.grants, profile.id)), messages=NoNotes(), lifecycle=app.lifecycle,
            restored=profile.id in self._brought, careful=app.careful,
        )  # fmt: skip
        try:
            client = ServiceClient(app.outbound, app.is_veil, may_stay_home=False)
            services = Services(space.database, space.secrets, client, active=False)
            space.furnish(
                app.outbound,
                app.binaries,
                services,
                self.seat(profile),
                local_models=app.local_models,
                mouth=app.mouth,
            )
            self.connect(space)
            app.community.join(space.guests)
            space.start()
            if space.swap.state == TRYING:
                if not space.answers():
                    raise DatabaseError("The restored data is damaged.")
                space.swap.confirm()
        except BaseException:
            app.community.leave(space.guests)
            space.close()
            raise
        return space

    def _close(self, profile_id: str) -> None:
        """End the sessions and everything that runs for a member. The data stays."""
        self._app.end_session(None, profile_id)
        self._app.pairing.cancel(profile_id)
        self._close_space(profile_id)

    def _close_space(self, profile_id: str) -> None:
        space = self._spaces.get(profile_id)
        if space is None:
            return
        self._spaces = {name: item for name, item in self._spaces.items() if name != profile_id}
        self._app.space_closed(space)
        self._app.community.leave(space.guests)
        space.close()

    def reopen(self, profile_id: str) -> None:
        """Close a space and open it again, such as to put restored data in place. Nobody is logged out."""
        with self.lock:
            self._close_space(profile_id)
            self.enter(profile_id)

    def works(self) -> bool:
        """Whether all people can use what the owner restored. It is asked once, before the data from before may go."""
        for profile in self._people.all():
            if profile.is_owner:
                continue
            try:
                if profile.active:
                    self.enter(profile.id)
                elif profile.id in self._brought:
                    space = self._build(profile)
                    self._app.community.leave(space.guests)
                    space.close()
            except Exception as exc:
                log.warning("The data of a profile does not work: %s", type(exc).__name__)
                if profile.id in self._brought:
                    return False
        self._brought = set()
        return True

    def start(self) -> None:
        """Open the spaces in which something may have to go on, such as after a crash. All others rest until they are needed."""
        waiting = [
            profile.id for profile in self._people.all()
            if profile.active and profile.role != OWNER and profile.id not in self._resting
        ]  # fmt: skip
        if waiting:
            threading.Thread(target=self._open_all, args=(waiting,), daemon=True, name="household").start()

    def _open_all(self, waiting: Sequence[str]) -> None:
        for profile_id in waiting:
            try:
                self.enter(profile_id)
            except Problem:
                continue

    # --- Rest, see ``Lifecycle`` ---

    def hold(self, profile_id: str) -> Space | None:
        """Return an open space that stays open until ``release``. This never waits."""
        space = self._spaces.get(profile_id)
        return space if space is not None and space.hold() else None

    def enter_and_hold(self, profile_id: str) -> Space:
        """Open the space of somebody who came back."""
        while True:
            with self.lock:
                space = self.enter(profile_id)
                if rested := self._rested.pop(profile_id, 0.0):
                    self._rhythm(profile_id).woken_after(
                        time.monotonic() - rested, self._app.lifecycle.usual or 1.0
                    )
                if space.hold():
                    return space

    def release(self, space: Space) -> None:
        space.release()
        if not space.is_owner and (at := self._rest_time(space, self._app.lifecycle.usual)) is not None:
            self._app.lifecycle.look(at)

    def _rhythm(self, profile_id: str) -> Rhythm:
        return self._rhythms.setdefault(profile_id, Rhythm())

    def _rest_time(self, space: Space, usual: float) -> float | None:
        return space.rest_time(self._rhythm(space.profile.id), usual)

    @property
    def _members(self) -> list[Space]:
        return [space for space in self.open_spaces if space is not self._own]

    def next_time(self, usual: float) -> float | None:
        times = [at for at in list(self._resting.values()) if at is not None]
        times += [at for space in self._members if (at := self._rest_time(space, usual)) is not None]
        if (common := self.commons.next_time()) is not None:
            times.append(common)
        return min(times, default=None)

    def work(self, usual: float, *, everything: bool = False) -> int:
        """Open the spaces in which something has to happen now, and close those that nobody uses any more."""
        now, rested = time.time(), 0
        for profile_id, at in list(self._resting.items()):
            if at is not None and at <= now:
                try:
                    self.enter(profile_id)
                except Problem:  # The owner sees the reason in the settings.
                    self._resting[profile_id] = now + RETRY
        for space in self._members:
            if everything:
                space.addons.work(usual, everything=True)
            at = self._rest_time(space, usual)
            if everything or (at is not None and at <= now):
                rested += self._rest(space)
        self.commons.work(now)
        return rested + self.commons.rest(self._is_awake)

    def rests(self) -> list[dict[str, Any]]:
        """Which spaces of members are open. What somebody does in there is nobody else's business."""
        found = []
        for profile in self.people.all():
            if profile.is_owner:
                continue
            space, state = self._spaces.get(profile.id), COLD
            if space is not None:
                state = WARM
            elif profile.id in self._rested:
                state = RESTING
            at = self._rest_time(space, self._app.lifecycle.usual) if space else None
            found.append(
                {
                    **profile.public(),
                    "state": state,
                    "rests_in": None if at is None else max(0, round(at - time.time())),
                }
            )
        return found

    def rest(self, profile_id: str) -> bool:
        """Close the space of a member now, if nobody uses it."""
        space = self._spaces.get(profile_id)
        if space is None or space is self._own:
            return False
        space.addons.work(self._app.lifecycle.usual, everything=True)
        return self._rest(space)

    def _is_awake(self, addon_id: str) -> bool:
        """Whether an addon is loaded for anybody."""
        return any(stand.id == addon_id for space in self.open_spaces for stand in space.addons.awake)

    def _rest(self, space: Space) -> bool:
        with self.lock:
            profile_id = space.profile.id
            if self._spaces.get(profile_id) is not space or not space.leave():
                return False
            self._write_down(space)
            self._rested[profile_id] = time.monotonic()
            self._close_space(profile_id)
            return True

    def _write_down(self, space: Space) -> None:
        """Remember when this space has to be open again."""
        at = self._resting[space.profile.id] = space.next_moment()
        self._database.write("INSERT OR REPLACE INTO resting VALUES (?, ?)", space.profile.id, at)

    def relax(self) -> None:
        self._database.relax()

    def close(self) -> None:
        """Close the spaces of all members. The one of the owner ends together with Veil."""
        with self.lock:
            self._closed = True
            for space in self._members:
                if not space.jobs.is_busy():
                    self._write_down(space)
                self._close(space.profile.id)
            self.commons.close()

    # --- Folders ---

    def shareable(self) -> dict[str, list[Path]]:
        """The folders that the owner chose in addons which show folders to people, by addon."""
        found = {}
        for addon in self._app.classes:
            for setting in addon.settings_schema:
                if setting.kind == "folders" and setting.shared:
                    chosen = Settings(self._own.database, self._own.secrets, addon.id, addon.settings_schema)
                    found[addon.id] = [Path(folder) for folder in chosen.get(setting.name)]
        return found

    def grants(self, profile_id: str) -> list[Grant]:
        """What is open for a member now. A folder that the owner does not use any more is closed for everybody."""
        given = self._people.grants(profile_id)
        there = self.shareable() if given else {}
        return [grant for grant in given if grant.folder in there.get(grant.addon, [])]

    def set_grants(self, profile_id: str, given: Any) -> None:
        """Open exactly these folders for a member. A page knows them by the id that ``public`` gave it."""
        there = {
            (addon, self._own.picker.describe(folder)["id"]): folder
            for addon, folders in self.shareable().items()
            for folder in folders
        }
        if not isinstance(given, list):
            raise Problem("Veil could not read this request.")
        grants = []
        for item in given:
            key = (str(item.get("addon")), str(item.get("folder"))) if isinstance(item, dict) else ("", "")
            if key not in there or not isinstance(item.get("change"), bool):
                raise Problem("This folder is not available any more. Open this page again.", status=409)
            grants.append(Grant(key[0], there[key], item["change"]))
        self._people.set_grants(profile_id, grants)
        self.folders_changed(profile_id)

    def folders_changed(self, profile_id: str = "") -> None:
        """Tell the addons of members that other folders are open for them now."""
        for space in self.open_spaces:
            if not space.is_owner and profile_id in {"", space.profile.id}:
                space.addons.folders_changed()
                space.events.publish("addons", {})

    # --- For the page of the owner ---

    def public(self) -> list[dict[str, Any]]:
        names = {addon.id: addon.name for addon in self._app.classes}
        shareable = self.shareable()
        found = []
        for profile in self._people.all():
            given = {(grant.addon, grant.folder): grant.change for grant in self._people.grants(profile.id)}
            folders = [
                {**self._own.picker.describe(folder), "addon": addon, "addon_name": names[addon],
                 "open": (addon, folder) in given, "change": given.get((addon, folder), False)}
                for addon, chosen in shareable.items() for folder in chosen
            ]  # fmt: skip
            found.append(
                {**profile.public(), "active": profile.active, "waiting": not profile.is_owner and not profile.has_password,
                 "invited": self._people.invited(profile.id), "trouble": self._trouble.get(profile.id, ""),
                 "devices": len(self._app.sessions.all(profile.id)), "folders": [] if profile.is_owner else folders}
            )  # fmt: skip
        return found

    def create(self, name: object, colour: object) -> tuple[Profile, str]:
        """Add a member, and return the code for the first login."""
        with self.lock:
            profile = self._people.create(name, colour)
            return profile, self._people.invite(profile.id)

    def change(self, profile_id: str, name: object, colour: object) -> None:
        with self.lock:
            self._people.change(profile_id, name, colour)
            if space := self._spaces.get(profile_id):
                space.profile = self._people.get(profile_id)

    def renew(self, profile_id: str) -> None:
        """Somebody changed how they look to the others."""
        with self.lock:
            profile = self._people.get(profile_id)
            if space := self._spaces.get(profile_id):
                space.profile = profile
        for space in self.open_spaces:
            space.events.publish("users", {})
            if space.profile.id == profile_id:
                space.events.publish("addons", {})

    def invite(self, profile_id: str) -> str:
        """Take a password away and return a code for a new one. All devices of this member are logged out."""
        with self.lock:
            code = self._people.invite(profile_id)
            self._app.end_session(None, profile_id)
            self._app.pairing.cancel(profile_id)
            return code

    def switch(self, profile_id: str, active: bool) -> None:
        with self.lock:
            self._people.switch(profile_id, active)
            if not active:
                self._close(profile_id)
        if active:
            self.enter(profile_id)

    def delete(self, profile_id: str) -> None:
        """Delete a member with everything that belongs to them. Folders of this computer that were open stay untouched."""
        with self.lock:
            # From here on nobody can log in, even if Veil ends before the rest is done.
            self._people.switch(profile_id, False)
            self._close(profile_id)
            folders = self._app.folders.of_member(profile_id)
            forget_key(folders.data, self._app.keepers)
            for folder in (folders.cache, folders.data):
                shutil.rmtree(folder, ignore_errors=True)
                if folder.exists():
                    raise Problem("Some files of this profile are still in use. No one can log in to it now. Delete it again in a moment.", status=409)  # fmt: skip
            # Also what waits next to the present data after a restore, so that nothing of it can ever come back.
            self._own.swap.leave_out(self.copies.place(profile_id), profile_id)
            self.copies.forget(profile_id, self._own.swap.new, self._own.swap.old)
            self._people.delete(profile_id)
            for kept in (self._resting, self._rested, self._rhythms):
                kept.pop(profile_id, None)
            self._trouble.pop(profile_id, None)
