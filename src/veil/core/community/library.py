# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addons by other people on this computer: allowing, installing, updating, blocking and removing them.

They are off until the owner allows them, and each one is confirmed with everything it wants. A damaged one is
blocked and explained. It never keeps Veil from starting, because nothing of it runs inside Veil. This part belongs to
the whole household. What each person has of an addon is in ``guests.py``.
"""

from __future__ import annotations

import json
import logging
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.capabilities import Manifest
from veil.core.community.guests import MAX_CRASHES, Guests, Installed
from veil.core.community.tables import MAX_PACKAGE, MAX_UNPACKED, OWNER
from veil.core.database import Database
from veil.core.described import Described
from veil.core.errors import Problem
from veil.core.i18n import N, languages, program_words, t
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.jobs import JobEngine
from veil.core.manifest import check_manifest, version_number
from veil.core.permissions import describe
from veil.core.settings import Setting, Settings
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.secrets import SecretStore

if TYPE_CHECKING:
    from veil.core.community.packages import Package
    from veil.core.community.sources import Index, Offer
    from veil.core.community.workshop import House

log = logging.getLogger("veil")

KIND = "install"
MAX_REPOSITORIES = 30
MAX_ADDONS = 50
MAX_ALL = 400 * 1024**2
KEEP_INDEX = 10 * 60.0
COMMUNITY_PAGE = "https://github.com/lkotlarenko/Veil/tree/main/docs/community"
NOT_ALLOWED = N("Allow addons by other people in the settings first.")
QUARANTINED = N("You put it into quarantine. Nothing of it runs until you let it out.")
CRASHING = N("It stopped working {most} times in a row, so Veil switched it off.", most=MAX_CRASHES)


class Community:
    def __init__(
        self, database: Database, secret_store: SecretStore, jobs: JobEngine, outbound: OutboundClient,
        owner: Guests, folder: Path, own: Sequence[type[Described]],
        clock: Callable[[], float] = time.time,
    ) -> None:  # fmt: skip
        self._database = database
        self._jobs = jobs
        self._outbound = outbound
        # Everybody whose addons run now. The first one is the owner.
        self._people = [owner]
        self.careful = False  # In safe mode, no addon by others starts.
        owner.equip(self._house)
        owner.on_crash = lambda addon_id: self.block(addon_id, CRASHING)
        self._folder = folder
        self._own = [(addon.id, addon.name) for addon in own]
        self._clock = clock
        self._settings = Settings(database, secret_store, OWNER, (
            Setting("allowed", "switch", N("Third-party addons"), default=False),
            Setting("discover", "switch", N("Community list"), default=False),
        ))  # fmt: skip
        self._known: dict[str, tuple[float, Index]] = {}
        self._lock = threading.RLock()
        jobs.register(OWNER, {KIND: JobHandler(run=self._install, needs_space=MAX_PACKAGE + MAX_UNPACKED, keep=3600.0, max_bytes=MAX_PACKAGE + MAX_UNPACKED)})  # fmt: skip

    # --- Starting ---

    @property
    def taken(self) -> list[str]:
        """The names that belong to Veil, in every language that it speaks. Only looked up when an addon by others is there."""
        found = [text for pair in self._own for text in pair]
        for language in languages():
            words = program_words(language)
            found += [word for _, name in self._own if isinstance(word := words.get(name), str)]
        return found

    @property
    def allowed(self) -> bool:
        return bool(self._settings.get("allowed"))

    def _installed(self) -> list[Installed]:
        """Return all addons in the database. A row that cannot be read is no reason to fail."""
        found: list[Installed] = []
        rows = self._database.read("SELECT * FROM community_addons ORDER BY installed")
        if not rows:
            return found
        from veil.core.community.packages import Package

        for row in rows:
            try:
                files = {
                    name: (int(size), str(digest))
                    for name, (size, digest) in json.loads(row["files"]).items()
                }
                package = Package(
                    self._folder / row["folder"], check_manifest(json.loads(row["about"])), files
                )
                found.append(Installed(row["id"], row["source"], row["sha256"], row["trouble"], package))
            except (ValueError, TypeError, AttributeError):
                log.warning("The entry of the addon %s is damaged", row["id"])
                self._database.write("DELETE FROM community_addons WHERE id = ?", row["id"])
        return found

    def load(self) -> None:
        """Start everything that is installed and allowed. Called once, and after the owner allowed it."""
        with self._lock:
            for guests in self._people:
                self._load_for(guests)

    def _load_for(self, guests: Guests) -> None:
        for item in self._installed():
            guests.claim(item)
            if not item.trouble and self.allowed and not self.careful:
                self._start(item, guests)

    def _start(self, item: Installed, guests: Guests) -> None:
        """What does not work for the owner works for nobody. Trouble of somebody else stays theirs."""
        trouble = guests.start(item, self.taken, self.revoked(item.id))
        if trouble and guests is self._people[0]:
            self._set_trouble(item.id, trouble)

    def _start_for_all(self, item: Installed) -> None:
        for guests in self._people:
            if guests is self._people[0] or not self._find(item.id).trouble:
                self._start(item, guests)

    def _stop_for_all(self, addon_id: str) -> None:
        for guests in self._people:
            guests.stop(addon_id)

    def join(self, guests: Guests) -> None:
        """Somebody else of the household has arrived and gets the installed addons."""
        with self._lock:
            known = {item.id for item in self._installed()} | set(self._people[0].kept())
            for addon_id in set(guests.kept()) - known:  # The owner deleted this while this person was away.
                guests.forget(addon_id)
            self._people = [*self._people, guests]
            guests.equip(self._house)
            self._load_for(guests)

    def leave(self, guests: Guests) -> None:
        with self._lock:
            self._people = [item for item in self._people if item is not guests]

    def _house(self) -> House:
        from veil.core.community.workshop import House

        return House(lambda: self.allowed and not self.careful, lambda: self.taken, self.facts)

    def _set_trouble(self, addon_id: str, text: str) -> None:
        self._database.write("UPDATE community_addons SET trouble = ? WHERE id = ?", text, addon_id)

    def clean_up(self) -> None:
        """Remove folders that no addon uses, such as those of an interrupted installation."""
        if not self._folder.is_dir():
            return
        used = {row["folder"] for row in self._database.read("SELECT folder FROM community_addons")}
        for folder in self._folder.iterdir():
            if folder.name not in used:
                shutil.rmtree(folder, ignore_errors=True)

    def block(self, addon_id: str, text: str) -> None:
        with self._lock:
            self._find(addon_id)
            self._set_trouble(addon_id, text)
            self._stop_for_all(addon_id)

    # --- What the owner decides ---

    def allow(self, allowed: bool) -> None:
        with self._lock:
            if allowed == self.allowed:
                return
            self._settings.set("allowed", allowed)
            if allowed:
                self.load()
                return
            for item in self._installed():
                self._stop_for_all(item.id)

    @property
    def discovers(self) -> bool:
        """Whether the owner wants to see the community list."""
        return bool(self._settings.get("discover"))

    def discover(self, wanted: bool) -> None:
        """Show the community list, or do not. Addons that came from it stay, but get no updates without it."""
        self._need_permission()
        self._settings.set("discover", wanted)

    def _need_permission(self) -> None:
        if not self.allowed:
            raise Problem(NOT_ALLOWED, status=403)

    def _find(self, addon_id: str) -> Installed:
        for item in self._installed():
            if item.id == addon_id:
                return item
        raise Problem("This addon is no longer installed.", status=404)

    def retry(self, addon_id: str) -> None:
        """Give a blocked addon another chance."""
        self._need_permission()
        with self._lock:
            item = self._find(addon_id)
            self._stop_for_all(addon_id)
            self._set_trouble(addon_id, "")
            self._start_for_all(item)
            if trouble := self._find(addon_id).trouble:
                raise Problem(
                    t(
                        "“{name}” still does not work. {trouble}",
                        name=item.package.manifest.name,
                        trouble=trouble,
                    )
                )

    def remove(self, addon_id: str, *, keep_data: bool) -> None:
        with self._lock:
            item = self._find(addon_id)
            for guests in self._people:
                guests.leave(addon_id, keep_data=keep_data)
                shutil.rmtree(guests.cache / addon_id, ignore_errors=True)
            self._database.write("DELETE FROM community_addons WHERE id = ?", addon_id)
            self._database.write("DELETE FROM community_revoked WHERE addon = ?", addon_id)
            shutil.rmtree(item.package.folder, ignore_errors=True)

    def _kept(self) -> dict[str, tuple[str, str]]:
        """The names and sources of everything that somebody has saved data of."""
        return {name: found for guests in reversed(self._people) for name, found in guests.kept().items()}

    def forget_kept(self, addon_id: str) -> None:
        """Delete what a removed addon had saved for everybody."""
        with self._lock:
            if addon_id not in {item.id for item in self._installed()} and addon_id in self._kept():
                for guests in self._people:
                    guests.forget(addon_id)

    # --- What an addon may do, and what it did ---

    def revoked(self, addon_id: str) -> set[str]:
        rows = self._database.read("SELECT permission FROM community_revoked WHERE addon = ?", addon_id)
        return {row["permission"] for row in rows}

    def set_permission(self, addon_id: str, permission: str, allowed: bool) -> None:
        """Take a permission away from an addon, or give it back. It starts again with what is left, for everybody."""
        self._need_permission()
        with self._lock:
            item = self._find(addon_id)
            wants = describe(item.package.manifest)
            if not any(want["permission"] == permission and want["optional"] for want in wants):
                raise Problem("This addon never asked for that.", status=404)
            if allowed == (permission not in self.revoked(addon_id)):
                return
            if allowed:
                self._database.write("DELETE FROM community_revoked WHERE addon = ? AND permission = ?", addon_id, permission)  # fmt: skip
            else:
                self._database.write("INSERT OR IGNORE INTO community_revoked VALUES (?, ?)", addon_id, permission)  # fmt: skip
            self._stop_for_all(addon_id)
            if not item.trouble and not self.careful:
                self._start_for_all(item)

    def quarantine(self, addon_id: str) -> None:
        """Stop an addon for everybody at once. Its data and its files stay, so that somebody can look at them."""
        self.block(addon_id, QUARANTINED)

    def safety(self) -> list[dict[str, Any]]:
        """What every installed addon may do, what it uses, and what it tried without being allowed to. This wakes none of them."""
        found = []
        owner = self._people[0]
        for item in self._installed():
            manifest, places = item.package.manifest, owner.places
            tried = {(one["permission"], one["detail"]): one for one in places.refused.all(item.id)}
            crashes = places.refused.crashes(item.id)
            for guests in self._people[1:]:
                more = guests.places.refused.crashes(item.id)
                crashes = {"times": crashes["times"] + more["times"], "at": max(crashes["at"], more["at"])}
                for one in guests.places.refused.all(item.id):
                    # Which websites somebody else came across is not for the owner.
                    old = tried.get((one["permission"], ""), {**one, "detail": "", "times": 0, "at": 0})
                    tried[one["permission"], ""] = {**old, "times": old["times"] + one["times"], "at": max(old["at"], one["at"])}  # fmt: skip
            found.append({
                **self.facts(manifest), "wants": describe(manifest, off=self.revoked(item.id)), "hosts": list(manifest.capabilities.network),
                "trouble": item.trouble, "quarantined": item.trouble == QUARANTINED, "listed": False, "repository": item.source, "address": "",
                "state": owner.state(item.id), "crashes": crashes, "refused": sorted(tried.values(), key=lambda one: -one["at"])[:20],
                "sizes": {
                    "package": sum(size for size, _ in item.package.files.values()), "data": places.data.size(item.id),
                    "database": places.databases.size(item.id), "library": places.library.find(item.id, limit=1)["size"],
                },
            })  # fmt: skip
        return found

    # --- Lists ---

    def repositories(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM community_repositories ORDER BY name COLLATE NOCASE")
        return [{"url": row["url"], "name": row["name"], "address": row["address"]} for row in rows]

    def _sources(self) -> list[dict[str, Any]]:
        """All lists that the owner wants to see. The community list comes first."""
        from veil.core.community.sources import CATALOG

        own = {"url": CATALOG, "name": t("Community list"), "address": COMMUNITY_PAGE}
        return [*([own] if self.discovers else []), *self.repositories()]

    def add_repository(self, address: str) -> str:
        from veil.core.community.sources import CATALOG, candidates, find_index

        self._need_permission()
        if CATALOG in candidates(address):
            raise Problem("This is the community list. Switch it on above instead.")
        if len(self.repositories()) >= MAX_REPOSITORIES:
            raise Problem(
                t("Veil can remember up to {most} repositories. Remove one first.", most=MAX_REPOSITORIES)
            )
        index = find_index(self._outbound, address, self.taken)
        self._remember(index)
        shown = address.strip() if "://" in address else f"https://{address.strip()}"
        self._database.write(
            "INSERT INTO community_repositories VALUES (?, ?, ?, ?) ON CONFLICT (url) DO UPDATE SET name = excluded.name",
            index.url, index.name, shown, self._clock(),
        )  # fmt: skip
        return index.url

    def remove_repository(self, url: str) -> None:
        """Remove a list. Addons that came from it stay, but get no updates."""
        self._database.write("DELETE FROM community_repositories WHERE url = ?", url)
        with self._lock:
            self._known.pop(url, None)

    def _remember(self, index: Index) -> None:
        with self._lock:
            self._known[index.url] = time.monotonic(), index

    def _index(self, url: str, *, fresh: bool = False) -> Index:
        from veil.core.community.sources import find_index

        with self._lock:
            known = self._known.get(url)
        if known and not fresh and time.monotonic() - known[0] < KEEP_INDEX:
            return known[1]
        index = find_index(self._outbound, url, self.taken)
        self._remember(index)
        return index

    def offers(self, *, fresh: bool = False) -> dict[str, Any]:
        """Return what all repositories offer. Only called when the owner looks at the list."""
        from veil.core.community.guest import PREFIX

        self._need_permission()
        found, problems = [], []
        installed = {item.id: item for item in self._installed()}
        for repository in self._sources():
            try:
                index = self._index(repository["url"], fresh=fresh)
            except Problem as exc:
                problems.append(f"{repository['name']}: {exc}")
                continue
            problems += [f"{repository['name']}: {text}" for text in index.problems]
            found += [self._describe(offer, repository, installed.get(PREFIX + offer.manifest.id)) for offer in index.offers]  # fmt: skip
        return {"offers": found, "problems": problems[:20]}

    @staticmethod
    def facts(manifest: Manifest, before: Manifest | None = None) -> dict[str, Any]:
        """Everything about an addon that the owner sees before confirming it."""
        from veil.core.community.guest import PREFIX

        return {
            "id": PREFIX + manifest.id, "name": manifest.name, "version": manifest.version, "author": manifest.author,
            "license": manifest.license, "homepage": manifest.homepage, "description": manifest.description, "icon": manifest.icon, "category": manifest.category, "words": manifest.words,
            "has_program": bool(manifest.entry_backend), "new_program": bool(before and manifest.entry_backend and not before.entry_backend),
            "wants": describe(manifest, before.capabilities if before else None),
        }  # fmt: skip

    def _describe(self, offer: Offer, repository: Mapping[str, Any], old: Installed | None) -> dict[str, Any]:
        from veil.core.community.sources import CATALOG

        state = "new"
        if old and old.source != repository["url"]:
            state = "other"  # Another author uses the same id.
        elif old:
            newer = version_number(offer.manifest.version) > version_number(old.package.manifest.version)
            state = "update" if newer else "installed"
        return {
            **self.facts(offer.manifest, old.package.manifest if old and state == "update" else None),
            "repository": repository["url"], "address": repository["address"], "listed": repository["url"] == CATALOG, "sha256": offer.sha256, "size": offer.size, "state": state,
            "before": old.package.manifest.version if old else "",
        }  # fmt: skip

    def public(self) -> dict[str, Any]:
        from veil.core.community.sources import CATALOG

        installed: list[dict[str, Any]] = []
        for item in self._installed():
            listed = item.source == CATALOG
            address = COMMUNITY_PAGE if listed else next((row["address"] for row in self.repositories() if row["url"] == item.source), item.source)  # fmt: skip
            installed.append({**self.facts(item.package.manifest), "trouble": item.trouble, "repository": item.source, "address": address, "listed": listed})  # fmt: skip
        running = [
            job.snapshot() for job in self._jobs.all() if job.addon == OWNER and job.state in UNFINISHED
        ]
        return {
            "allowed": self.allowed, "discover": self.discovers, "installed": installed, "repositories": self.repositories(),
            "kept": [{"id": name, "name": kept[0]} for name, kept in sorted(self._kept().items(), key=lambda item: item[1][0].casefold()) if name not in {item["id"] for item in installed}],
            "jobs": running,
        }  # fmt: skip

    # --- Installing ---

    def _check_new(self, manifest: Manifest, source: str, *, again: bool = False) -> None:
        """Refuse what must not replace an installed addon or read the data of a removed one."""
        from veil.core.community.guest import PREFIX

        addon_id = PREFIX + manifest.id
        items = self._installed()
        old = next((item for item in items if item.id == addon_id), None)
        if old and old.source != source:
            raise Problem(t("“{name}” with the same id came from another place. Uninstall it first.", name=old.package.manifest.name))  # fmt: skip
        if (
            old
            and not again
            and version_number(manifest.version) <= version_number(old.package.manifest.version)
        ):
            raise Problem(
                t(
                    "“{name}” {version} is installed already.",
                    name=manifest.name,
                    version=old.package.manifest.version,
                )
            )
        if not old and len(items) >= MAX_ADDONS:
            raise Problem(t("Veil can hold up to {most} addons by other people.", most=MAX_ADDONS))
        kept = self._kept().get(addon_id)
        if kept and kept[1] != source:
            raise Problem(t("There is still saved data of “{name}”, which has the same id but came from another place. Delete that data first.", name=kept[0]))  # fmt: skip

    def install(self, repository: str, addon_id: str, sha256: str) -> Job:
        """Install or update exactly the package that the owner saw and confirmed."""
        from veil.core.community.guest import PREFIX

        self._need_permission()
        if repository not in {row["url"] for row in self._sources()}:
            raise Problem("This repository is not in the list any more.", status=404)
        offer = next((item for item in self._index(repository).offers if PREFIX + item.manifest.id == addon_id), None)  # fmt: skip
        if offer is None or offer.sha256 != sha256:
            raise Problem("The repository changed in the meantime. Look at the addon again.", status=409, code="changed")  # fmt: skip
        self._check_new(offer.manifest, repository)
        return self._submit(offer.manifest, {
            "source": repository, "sha256": sha256, "package": offer.package, "size": offer.size, "path": "",
        })  # fmt: skip

    def look_at_file(self, path: Path) -> dict[str, Any]:
        """Read the package that the owner chose on this device. Nothing is installed yet."""
        from veil.core.community.guest import PREFIX
        from veil.core.community.packages import open_package
        from veil.core.community.sources import check_stranger

        self._need_permission()
        folder = private_folder(self._jobs.folder.parent / OWNER) / secrets.token_hex(8)
        try:
            package = open_package(path, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        check_stranger(package.manifest, self.taken)
        old = next((item for item in self._installed() if item.id == PREFIX + package.manifest.id), None)
        return {
            **self.facts(package.manifest, old.package.manifest if old else None), "sha256": _digest(path),
            "size": path.stat().st_size, "state": "update" if old else "new", "repository": "", "address": "", "listed": False,
            "before": old.package.manifest.version if old else "",
        }  # fmt: skip

    def install_file(self, path: Path, sha256: str) -> Job:
        from veil.core.community.packages import open_package

        self._need_permission()
        found = self.look_at_file(path)
        if found["sha256"] != sha256:
            raise Problem("The file changed in the meantime. Choose it again.", status=409, code="changed")
        folder = private_folder(self._jobs.folder.parent / OWNER) / "check"
        shutil.rmtree(folder, ignore_errors=True)
        manifest = open_package(path, folder).manifest
        shutil.rmtree(folder, ignore_errors=True)
        self._check_new(manifest, "", again=True)
        return self._submit(manifest, {"source": "", "sha256": sha256, "package": "", "size": found["size"], "path": str(path)})  # fmt: skip

    def _submit(self, manifest: Manifest, params: dict[str, Any]) -> Job:
        with self._lock:
            for job in self._jobs.all():
                if job.addon == OWNER and job.state in UNFINISHED:
                    raise Problem("Another addon is being installed. Wait until that is done.", status=409)
            return self._jobs.submit(
                OWNER, KIND, params, title=t("Installing {name}", name=manifest.name), total=params["size"]
            )

    def _install(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        from veil.core.community.guest import PREFIX, read_steps
        from veil.core.community.packages import open_package
        from veil.core.community.sources import check_stranger
        from veil.core.fetch import fetch_exactly

        file, source, sha256 = job.folder / "package", params["source"], params["sha256"]
        if params["package"]:
            received = 0
            for size in fetch_exactly(job, self._outbound, params["package"], file, name=t("The addon"), size=params["size"], sha256=sha256, allow=lambda _url: True):  # fmt: skip
                received += size
                job.progress(received, current="Downloading")
        else:
            shutil.copyfile(params["path"], file)
            if _digest(file) != sha256:
                raise Problem("The file changed in the meantime. Choose it again.")
        job.progress(current="Checking")
        private_folder(self._folder)
        new = self._folder / f".new-{job.id}"
        package = open_package(file, new, job.check)
        try:
            with self._lock:
                self._need_permission()
                self._check_against_offer(package.manifest, source, sha256)
                check_stranger(package.manifest, self.taken)
                self._check_new(package.manifest, source, again=not source)
                if steps := read_steps(package):
                    self._people[0].places.databases.check(PREFIX + package.manifest.id, steps, job.folder)
                item = self._put(package, source, sha256)
        finally:
            shutil.rmtree(new, ignore_errors=True)
        job.progress(job.total, current="")
        return {"addon": item.id, "name": item.package.manifest.name}

    def _check_against_offer(self, manifest: Manifest, source: str, sha256: str) -> None:
        """The owner confirmed what the list says, so the package must say exactly the same."""
        if not source:
            return
        offers = self._index(source).offers
        if not any(offer.sha256 == sha256 and offer.manifest == manifest for offer in offers):
            raise Problem("The package is not what its repository says about it, so Veil did not install it.")

    def _put(self, package: Package, source: str, sha256: str) -> Installed:
        """Replace an old version with a checked new one. If the new one does not start, the old one comes back."""
        from veil.core.community.guest import PREFIX
        from veil.core.community.packages import Package

        addon_id = PREFIX + package.manifest.id
        old = next((item for item in self._installed() if item.id == addon_id), None)
        others = sum(size for item in self._installed() if item.id != addon_id for size, _ in item.package.files.values())  # fmt: skip
        if others + sum(size for size, _ in package.files.values()) > MAX_ALL:
            raise Problem("Addons by other people already use 400 MB. Uninstall one first.")
        folder = self._folder / f"{addon_id}-{secrets.token_hex(6)}"
        package.folder.replace(folder)
        item = Installed(addon_id, source, sha256, "", Package(folder, package.manifest, package.files))
        known = addon_id in self._people[0].kept()
        self._stop_for_all(addon_id)
        self._write(item)
        self._start(item, self._people[0])
        if trouble := self._find(addon_id).trouble:
            if old:
                self._write(old)
                self._start_for_all(old)
            else:
                self._database.write("DELETE FROM community_addons WHERE id = ?", addon_id)
                if not known:
                    self._people[0].forget(addon_id)
            shutil.rmtree(folder, ignore_errors=True)
            raise Problem(
                t("“{name}” does not work here. {trouble}", name=package.manifest.name, trouble=trouble)
            )
        for guests in self._people[1:]:
            self._start(item, guests)
        if old:
            shutil.rmtree(old.package.folder, ignore_errors=True)
        return item

    def _write(self, item: Installed) -> None:
        manifest = item.package.manifest
        self._database.write(
            "INSERT OR REPLACE INTO community_addons VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            item.id, item.source, item.sha256, item.package.folder.name, json.dumps(manifest.data),
            json.dumps(item.package.files), item.trouble, self._clock(),
        )  # fmt: skip


def _digest(path: Path) -> str:
    import hashlib

    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
