# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addons by other people on this computer: allowing, installing, updating, blocking and removing them.

They are off until the owner allows them, and each one is confirmed with everything it wants. A damaged one is
blocked and explained. It never keeps Veil from starting, because nothing of it runs inside Veil.
"""

from __future__ import annotations

import json
import logging
import secrets
import shutil
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.community.extras import MORE, Places, Shown
from veil.core.community.guest import PREFIX, make, read_steps
from veil.core.community.packages import MAX_UNPACKED, Package, open_package
from veil.core.community.runner import Runner
from veil.core.community.services import DATA, Data
from veil.core.community.shelf import Databases, Library
from veil.core.community.sources import MAX_PACKAGE, Index, Offer, check_stranger, find_index
from veil.core.contract import Addon
from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.fetch import fetch_exactly
from veil.core.jobs import UNFINISHED, Job, JobEngine, JobHandler
from veil.core.manifest import Manifest, check_manifest, describe, version_number
from veil.core.registry import AddonRegistry
from veil.core.settings import Setting, Settings
from veil.security.files import private_folder
from veil.security.outbound import OutboundClient
from veil.security.secrets import SecretStore

log = logging.getLogger("veil")

OWNER = "community"
KIND = "install"
MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE community_repositories (url TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL, added REAL NOT NULL)",
     # ``about`` is the description that the owner confirmed. ``source`` is the list that it came from, or nothing.
     "CREATE TABLE community_addons (id TEXT PRIMARY KEY, source TEXT NOT NULL, sha256 TEXT NOT NULL, folder TEXT NOT NULL,"
     " about TEXT NOT NULL, files TEXT NOT NULL, trouble TEXT NOT NULL, installed REAL NOT NULL)",
     # To whom saved data belongs: the installed addons, and removed ones whose data the owner kept.
     "CREATE TABLE community_kept (id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL)",
     *DATA),
    MORE,
)  # fmt: skip
MAX_REPOSITORIES = 30
MAX_ADDONS = 50
MAX_ALL = 400 * 1024**2
MAX_CRASHES = 5  # In a row.
KEEP_INDEX = 10 * 60.0
NOT_ALLOWED = "Allow addons by other people in the settings first."
DAMAGED = "Its files were changed or are missing. Install it again."
CRASHING = f"It stopped working {MAX_CRASHES} times in a row, so Veil switched it off."


@dataclass(frozen=True)
class Installed:
    id: str  # With the prefix.
    source: str
    sha256: str
    trouble: str
    package: Package


class Community:
    def __init__(
        self, database: Database, secret_store: SecretStore, jobs: JobEngine, outbound: OutboundClient,
        registry: AddonRegistry, folder: Path, storage: Path, own: Sequence[type[Addon]],
        clock: Callable[[], float] = time.time,
    ) -> None:  # fmt: skip
        self._database = database
        self._secrets = secret_store
        self._jobs = jobs
        self._outbound = outbound
        self._registry = registry
        self._folder = folder
        self._taken = [text for addon in own for text in (addon.id, addon.name)]
        self._clock = clock
        self._settings = Settings(database, secret_store, OWNER, (Setting("allowed", "switch", "Addons by other people", default=False),))  # fmt: skip
        # What the addons keep. ``folder`` only has their programs and pages.
        self.places = Places(Data(database), Databases(storage / OWNER), Library(database, storage / OWNER), Shown(database))  # fmt: skip
        self._runner = Runner()
        self._crashes: Counter[str] = Counter()
        self._known: dict[str, tuple[float, Index]] = {}
        self._lock = threading.RLock()
        # Its own lock: work that ends counts here while somebody with the other one waits for its end.
        self._crash_lock = threading.Lock()
        jobs.register(OWNER, {KIND: JobHandler(run=self._install, needs_space=MAX_PACKAGE + MAX_UNPACKED, keep=3600.0, max_bytes=MAX_PACKAGE + MAX_UNPACKED)})  # fmt: skip

    # --- Starting ---

    @property
    def allowed(self) -> bool:
        return bool(self._settings.get("allowed"))

    def _installed(self) -> list[Installed]:
        """Return all addons in the database. A row that cannot be read is no reason to fail."""
        found = []
        for row in self._database.read("SELECT * FROM community_addons ORDER BY installed"):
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
        for item in self._installed():
            self._claim(item)
            if not item.trouble and self.allowed:
                self._start(item)

    def _claim(self, item: Installed) -> None:
        """Remember to whom the saved data belongs. After a restore it could be that of another author."""
        kept = self._database.read("SELECT source FROM community_kept WHERE id = ?", item.id)
        if kept and kept[0]["source"] != item.source:
            self._forget_data(item.id)
            self.places.forget(item.id)
        self._database.write("INSERT OR REPLACE INTO community_kept VALUES (?, ?, ?)", item.id, item.package.manifest.name, item.source)  # fmt: skip

    def _start(self, item: Installed) -> None:
        try:
            if not item.package.is_complete():
                raise Problem(DAMAGED)
            check_stranger(item.package.manifest, self._taken)  # Veil may have an addon of this name now.
            self._registry.add(make(item.package, self._runner, self.places, self._ran))
        except Exception as exc:
            if not isinstance(exc, Problem):
                log.exception("The addon %s could not be started", item.id)
            self._set_trouble(item.id, str(exc) if isinstance(exc, Problem) else "It could not be started.")

    def _set_trouble(self, addon_id: str, text: str) -> None:
        self._database.write("UPDATE community_addons SET trouble = ? WHERE id = ?", text, addon_id)

    def clean_up(self) -> None:
        """Remove folders that no addon uses, such as those of an interrupted installation."""
        self.places.library.clean_up()
        if not self._folder.is_dir():
            return
        used = {row["folder"] for row in self._database.read("SELECT folder FROM community_addons")}
        for folder in self._folder.iterdir():
            if folder.name not in used:
                shutil.rmtree(folder, ignore_errors=True)

    def _ran(self, addon_id: str, crashed: bool) -> None:
        """Count crashes in a row, and block an addon that only crashes."""
        with self._crash_lock:
            self._crashes[addon_id] = self._crashes[addon_id] + 1 if crashed else 0
            blocked = self._crashes[addon_id] >= MAX_CRASHES
        if blocked:
            # Ending the addon waits for its work, and this is called by its work.
            threading.Thread(target=self.block, args=(addon_id, CRASHING), daemon=True).start()

    def block(self, addon_id: str, text: str) -> None:
        with self._lock:
            self._crashes.pop(addon_id, None)
            self._find(addon_id)
            self._set_trouble(addon_id, text)
            self._registry.remove(addon_id)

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
                self._registry.remove(item.id)

    def close(self) -> None:
        self.places.databases.close()

    def _need_permission(self) -> None:
        if not self.allowed:
            raise Problem(NOT_ALLOWED, status=403)

    def _find(self, addon_id: str) -> Installed:
        for item in self._installed():
            if item.id == addon_id:
                return item
        raise Problem("This addon is not installed any more.", status=404)

    def retry(self, addon_id: str) -> None:
        """Give a blocked addon another chance."""
        self._need_permission()
        with self._lock:
            item = self._find(addon_id)
            self._registry.remove(addon_id)
            self._set_trouble(addon_id, "")
            self._start(item)
            if trouble := self._find(addon_id).trouble:
                raise Problem(f"“{item.package.manifest.name}” still does not work. {trouble}")

    def remove(self, addon_id: str, *, keep_data: bool) -> None:
        with self._lock:
            item = self._find(addon_id)
            self._registry.remove(addon_id)
            self._jobs.forget(addon_id)
            with self._database.transaction():
                self._database.write("DELETE FROM community_addons WHERE id = ?", addon_id)
                if not keep_data:
                    self._forget_data(addon_id)
            if not keep_data:
                self.places.forget(addon_id)
            shutil.rmtree(item.package.folder, ignore_errors=True)
            shutil.rmtree(self._jobs.folder.parent / addon_id, ignore_errors=True)

    def _forget_data(self, addon_id: str) -> None:
        self.places.data.forget(addon_id)
        Settings(self._database, self._secrets, addon_id, ()).forget()
        self._secrets.forget(f"tool/{addon_id}/")
        self._database.write("DELETE FROM settings WHERE owner = 'addons' AND name = ?", addon_id)
        self._database.write("DELETE FROM community_kept WHERE id = ?", addon_id)

    def forget_kept(self, addon_id: str) -> None:
        """Delete what a removed addon had saved."""
        with self._lock:
            installed = {item.id for item in self._installed()}
            if addon_id not in installed and self._database.read("SELECT 1 FROM community_kept WHERE id = ?", addon_id):  # fmt: skip
                self._forget_data(addon_id)
                self.places.forget(addon_id)

    # --- Lists ---

    def repositories(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM community_repositories ORDER BY name COLLATE NOCASE")
        return [{"url": row["url"], "name": row["name"], "address": row["address"]} for row in rows]

    def add_repository(self, address: str) -> str:
        self._need_permission()
        if len(self.repositories()) >= MAX_REPOSITORIES:
            raise Problem(f"Veil can remember up to {MAX_REPOSITORIES} repositories. Remove one first.")
        index = find_index(self._outbound, address, self._taken)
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
        with self._lock:
            known = self._known.get(url)
        if known and not fresh and time.monotonic() - known[0] < KEEP_INDEX:
            return known[1]
        index = find_index(self._outbound, url, self._taken)
        self._remember(index)
        return index

    def offers(self, *, fresh: bool = False) -> dict[str, Any]:
        """Return what all repositories offer. Only called when the owner looks at the list."""
        self._need_permission()
        found, problems = [], []
        installed = {item.id: item for item in self._installed()}
        for repository in self.repositories():
            try:
                index = self._index(repository["url"], fresh=fresh)
            except Problem as exc:
                problems.append(f"{repository['name']}: {exc}")
                continue
            problems += [f"{repository['name']}: {text}" for text in index.problems]
            found += [self._describe(offer, repository, installed.get(PREFIX + offer.manifest.id)) for offer in index.offers]  # fmt: skip
        return {"offers": found, "problems": problems[:20]}

    @staticmethod
    def _facts(manifest: Manifest, before: Manifest | None = None) -> dict[str, Any]:
        """Everything about an addon that the owner sees before confirming it."""
        return {
            "id": PREFIX + manifest.id, "name": manifest.name, "version": manifest.version, "author": manifest.author,
            "license": manifest.license, "homepage": manifest.homepage, "description": manifest.description, "icon": manifest.icon,
            "has_program": bool(manifest.entry_backend), "new_program": bool(before and manifest.entry_backend and not before.entry_backend),
            "wants": describe(manifest, before.capabilities if before else None),
        }  # fmt: skip

    def _describe(self, offer: Offer, repository: Mapping[str, Any], old: Installed | None) -> dict[str, Any]:
        state = "new"
        if old and old.source != repository["url"]:
            state = "other"  # Another author uses the same id.
        elif old:
            newer = version_number(offer.manifest.version) > version_number(old.package.manifest.version)
            state = "update" if newer else "installed"
        return {
            **self._facts(offer.manifest, old.package.manifest if old and state == "update" else None),
            "repository": repository["url"], "address": repository["address"], "sha256": offer.sha256, "size": offer.size, "state": state,
            "before": old.package.manifest.version if old else "",
        }  # fmt: skip

    def public(self) -> dict[str, Any]:
        kept = self._database.read("SELECT id, name FROM community_kept ORDER BY name COLLATE NOCASE")
        installed: list[dict[str, Any]] = []
        for item in self._installed():
            address = next((row["address"] for row in self.repositories() if row["url"] == item.source), item.source)  # fmt: skip
            installed.append({**self._facts(item.package.manifest), "trouble": item.trouble, "repository": item.source, "address": address})  # fmt: skip
        running = [
            job.snapshot() for job in self._jobs.all() if job.addon == OWNER and job.state in UNFINISHED
        ]
        return {
            "allowed": self.allowed, "installed": installed, "repositories": self.repositories(),
            "kept": [{"id": row["id"], "name": row["name"]} for row in kept if row["id"] not in {item["id"] for item in installed}], "jobs": running,
        }  # fmt: skip

    # --- Installing ---

    def _check_new(self, manifest: Manifest, source: str, *, again: bool = False) -> None:
        """Refuse what must not replace an installed addon or read the data of a removed one."""
        addon_id = PREFIX + manifest.id
        items = self._installed()
        old = next((item for item in items if item.id == addon_id), None)
        if old and old.source != source:
            raise Problem(f"“{old.package.manifest.name}” with the same id came from another place. Uninstall it first.")  # fmt: skip
        if (
            old
            and not again
            and version_number(manifest.version) <= version_number(old.package.manifest.version)
        ):
            raise Problem(f"“{manifest.name}” {old.package.manifest.version} is installed already.")
        if not old and len(items) >= MAX_ADDONS:
            raise Problem(f"Veil can hold up to {MAX_ADDONS} addons by other people.")
        kept = self._database.read("SELECT name, source FROM community_kept WHERE id = ?", addon_id)
        if kept and kept[0]["source"] != source:
            raise Problem(f"There is still saved data of “{kept[0]['name']}”, which has the same id but came from another place. Delete that data first.")  # fmt: skip

    def install(self, repository: str, addon_id: str, sha256: str) -> Job:
        """Install or update exactly the package that the owner saw and confirmed."""
        self._need_permission()
        if repository not in {row["url"] for row in self.repositories()}:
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
        self._need_permission()
        folder = private_folder(self._jobs.folder.parent / OWNER) / secrets.token_hex(8)
        try:
            package = open_package(path, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        check_stranger(package.manifest, self._taken)
        old = next((item for item in self._installed() if item.id == PREFIX + package.manifest.id), None)
        return {
            **self._facts(package.manifest, old.package.manifest if old else None), "sha256": _digest(path),
            "size": path.stat().st_size, "state": "update" if old else "new", "repository": "", "address": "",
            "before": old.package.manifest.version if old else "",
        }  # fmt: skip

    def install_file(self, path: Path, sha256: str) -> Job:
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
                OWNER, KIND, params, title=f"Installing {manifest.name}", total=params["size"]
            )

    def _install(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        file, source, sha256 = job.folder / "package", params["source"], params["sha256"]
        if params["package"]:
            received = 0
            for size in fetch_exactly(job, self._outbound, params["package"], file, name="The addon", size=params["size"], sha256=sha256, allow=lambda _url: True):  # fmt: skip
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
                check_stranger(package.manifest, self._taken)
                self._check_new(package.manifest, source, again=not source)
                if steps := read_steps(package):
                    self.places.databases.check(PREFIX + package.manifest.id, steps, job.folder)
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
        addon_id = PREFIX + package.manifest.id
        old = next((item for item in self._installed() if item.id == addon_id), None)
        others = sum(size for item in self._installed() if item.id != addon_id for size, _ in item.package.files.values())  # fmt: skip
        if others + sum(size for size, _ in package.files.values()) > MAX_ALL:
            raise Problem("Addons by other people already use 400 MB. Uninstall one first.")
        folder = self._folder / f"{addon_id}-{secrets.token_hex(6)}"
        package.folder.replace(folder)
        item = Installed(addon_id, source, sha256, "", Package(folder, package.manifest, package.files))
        self._registry.remove(addon_id)
        self._write(item)
        self._start(item)
        if trouble := self._find(addon_id).trouble:
            if old:
                self._write(old)
                self._start(old)
            else:
                self._database.write("DELETE FROM community_addons WHERE id = ?", addon_id)
            shutil.rmtree(folder, ignore_errors=True)
            raise Problem(f"“{package.manifest.name}” does not work here. {trouble}")
        self._claim(item)
        self._crashes.pop(addon_id, None)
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
