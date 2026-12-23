# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Extensions that the user adds: installing them, their settings, and what they keep.

Each extension only ever sees its own values and cookies. Both may hold logins, so they are kept together as
one encrypted secret of Veil. The programs themselves run in engine.py.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import shutil
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veil.addons.folio import packages
from veil.addons.folio.engine import NO_DENO, Ask, Engine, Outcome, Refusal
from veil.addons.folio.repositories import Repositories
from veil.addons.folio.schema import MAX_EXTENSIONS
from veil.addons.folio.visits import Visitor
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.jobs import Job
from veil.core.media.cache import PictureCache
from veil.security.files import private_folder

log = logging.getLogger("veil")
MAX_KEYS = 1000
MAX_ICONS = 32 * 1024**2
MAX_KEPT = 512 * 1024
MAX_VALUE = 20_000
FRESH = 10 * 60.0  # How long settings and filters count that an extension makes itself.
OFF = "Extensions are switched off. Switch them on under Discover."
GONE = "This extension is not installed any more."
WEB_LOGIN = "This site only has a login through its own web page. Folio cannot do that."


@dataclass
class _State:
    """What an extension keeps, and what Folio remembers about it for a while."""

    saved: dict[str, Any]
    visitor: Visitor
    lock: threading.Lock = field(default_factory=threading.Lock)
    made: dict[str, tuple[float, Any]] = field(default_factory=dict)


class Extensions:
    def __init__(
        self,
        context: AddonContext,
        picture: Ask,
        repositories: Repositories,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._context = context
        self._database = context.database
        self._picture = picture
        self._clock = clock
        self.repositories = repositories
        self.engine = Engine(context, picture)
        self._folder = context.storage / "extensions"
        self._icons = PictureCache(context.cache / "icons", MAX_ICONS)
        self._lock = threading.Lock()
        self._states: dict[str, _State] = {}

    @property
    def allowed(self) -> bool:
        return self._context.settings.get("extensions") is True

    # --- What is installed ---

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read("SELECT * FROM folio_extensions ORDER BY name COLLATE NOCASE")
        found = []
        for row in rows:
            about = json.loads(row["about"])
            found.append({
                "id": row["id"], "name": row["name"], "version": row["version"], "repository": row["repository"],
                "languages": about["languages"], "rating": about["rating"], "updated": row["updated"],
                "pictured": (self._folder / row["folder"] / "icon.webp").is_file(),
            })  # fmt: skip
        return found

    def find(self, extension: str) -> Any:
        rows = self._database.read("SELECT * FROM folio_extensions WHERE id = ?", extension)
        return rows[0] if rows else None

    def row(self, extension: str) -> Any:
        row = self.find(extension)
        if row is None:
            raise Problem(GONE, status=404)
        return row

    def icon(self, extension: str) -> Path | None:
        row = self.find(extension)
        path = self._folder / row["folder"] / "icon.webp" if row else None
        return path if path and path.is_file() else None

    def offered_icon(self, extension: str, repository: str) -> Path | None:
        """Return the picture of an extension. Those in a repository come through Veil."""
        if (here := self.icon(extension)) or not repository or not self.allowed:
            return here
        offer = self.repositories.offer(repository, extension)
        target = self._icons.place(offer["icon"])
        if offer["icon"] and not target.is_file():
            path = private_folder(self._context.cache / "arriving") / f"{secrets.token_hex(12)}.part"
            try:
                self.repositories.picture(offer["icon"], path)
                self._icons.write(target, self._picture({"do": "shrink", "path": str(path)}, None))
            finally:
                path.unlink(missing_ok=True)
        return target if target.is_file() else None

    def offers(self, *, fresh: bool = False) -> dict[str, Any]:
        """Everything that can be installed or updated, for the page."""
        self._allow()
        found, problems = self.repositories.offers(fresh=fresh)
        here = {item["id"]: item for item in self.all()}
        best: dict[str, dict[str, Any]] = {}
        for offer in found:  # Several repositories may have the same one.
            known = best.get(offer["id"])
            mine = here.get(offer["id"])
            prefer = mine is not None and mine["repository"] == offer["repository"]
            if known is None or prefer or (offer["version"] > known["version"] and not known["mine"]):
                best[offer["id"]] = {**offer, "mine": prefer}
        items = []
        for offer in best.values():
            mine = here.get(offer["id"])
            state = (
                "new"
                if mine is None
                else "update"
                if offer["mine"] and offer["version"] > mine["version"]
                else "here"
            )
            items.append({
                **{name: offer[name] for name in ("id", "name", "version", "languages", "rating", "other_names", "problem", "repository")},
                "state": state, "pictured": bool(offer["icon"]) or (mine is not None and mine["pictured"]),
            })  # fmt: skip
        return {"items": sorted(items, key=lambda item: str(item["name"]).casefold()), "problems": problems}

    def _allow(self) -> None:
        if not self.allowed:
            raise Problem(OFF, status=409, code="off")

    # --- Installing ---

    def install(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Install or update extensions from a repository or a file."""
        self._allow()
        if not self.engine.ready:
            raise Problem(NO_DENO, status=409, code="setup")
        wanted = [(part, "") for part in params["refs"]] or [tuple(part) for part in params["offers"]]
        names, problems = list[str](), list[dict[str, str]]()
        job.progress(done=0, total=len(wanted))
        for done, (first, extension) in enumerate(wanted, start=1):
            job.check()
            path = job.folder / f"{done}.aix"
            name = extension or "The file"
            try:
                if extension:
                    offer = self.repositories.offer(first, extension)
                    name = offer["name"]
                    job.progress(current=name)
                    if offer["problem"]:
                        raise Problem(offer["problem"])
                    self.repositories.save(offer["file"], path, job=job)
                    names.append(self._put(job, path, first, extension))
                else:
                    file = self._context.inputs.open(first)
                    name = file.name
                    names.append(self._put(job, file.path, "", ""))
                    if file.ref.startswith("upload:"):
                        self._context.inputs.remove(file.ref)
            except Problem as exc:
                problems.append({"name": name, "error": str(exc)})
            finally:
                path.unlink(missing_ok=True)
            job.progress(done=done)
        self._context.tell_pages()
        if not names:
            raise Problem(problems[0]["error"])
        return {"names": names, "failures": problems}

    def _put(self, job: Job, file: Path, repository: str, expected: str) -> str:
        """Check a package, look whether it runs, and only then put it in the place of the old one."""
        unpacked = job.folder / f"unpacked-{secrets.token_hex(4)}"
        package = packages.read_package(file, unpacked, job.check)
        if expected and package.id != expected:
            raise Problem(packages.DAMAGED)  # A repository must not change another extension.
        old = self.find(package.id)
        if old and old["version"] > package.version:
            raise Problem(f"A newer version of {package.name} is already installed.")
        if old is None and len(self.all()) >= MAX_EXTENSIONS:
            raise Problem(f"Folio can hold up to {MAX_EXTENSIONS} extensions.")
        if not has_room(self._context.storage, len(package.wasm)):
            raise Problem("There is not enough free disk space.")
        state = self._state(package.id)
        about = dict(package.about)
        # An extension that does not start is never installed.
        looked = self.engine.run(package.wasm, state.visitor, {"do": "look", "saved": self._values(about, state.saved)}, job=job)  # fmt: skip
        offered = looked.result.get("can") if isinstance(looked.result, dict) else None
        about["can"] = [name for name in offered or [] if isinstance(name, str)][:100]
        folder = private_folder(private_folder(self._folder) / secrets.token_hex(12))
        try:
            (folder / "main.wasm").write_bytes(package.wasm)
            if package.icon:
                try:
                    (folder / "icon.webp").write_bytes(
                        self._picture({"do": "shrink", "path": str(package.icon)}, job)
                    )
                except Problem:
                    log.debug("An icon could not be read.")
            job.check()
            now = self._clock()
            self._database.write(
                "INSERT INTO folio_extensions VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET"
                " name = excluded.name, version = excluded.version, about = excluded.about, repository = excluded.repository,"
                " folder = excluded.folder, updated = excluded.updated",
                package.id, package.name, package.version, json.dumps(about),
                repository or (old["repository"] if old else ""), folder.name, now, now,
            )  # fmt: skip
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        if old:
            shutil.rmtree(self._folder / old["folder"], ignore_errors=True)
            if (
                old["version"] < about["breaking"] <= package.version
                and "handle_key_migration" in about["can"]
            ):
                self._migrate(package.id, job)
        with state.lock:
            state.made.clear()
        shutil.rmtree(unpacked, ignore_errors=True)
        return package.name

    def _migrate(self, extension: str, job: Job) -> None:
        """Some updates name works and chapters differently. The extension itself knows how."""
        origin = f"ext:{extension}"
        works = self._database.read("SELECT id, key FROM folio_works WHERE origin = ?", origin)
        rows = [
            (work, chapter) for work in works
            for chapter in (None, *self._database.read("SELECT id, key FROM folio_chapters WHERE work = ?", work["id"]))
        ]  # fmt: skip
        for start in range(0, len(rows), 2000):
            part = rows[start : start + 2000]
            keys = [[work["key"], chapter["key"] if chapter else None] for work, chapter in part]
            try:
                found = self.run(extension, {"do": "migrate", "keys": keys}, job=job).result
            except Refusal:
                log.warning("An extension could not take over its old works.")
                return
            with self._database.transaction():
                for (work, chapter), key in zip(part, found if isinstance(found, list) else [], strict=False):
                    if not isinstance(key, str) or not 0 < len(key) <= 4000:
                        continue
                    if chapter:
                        self._database.write(
                            "UPDATE OR IGNORE folio_chapters SET key = ? WHERE id = ?", key, chapter["id"]
                        )
                    else:
                        self._database.write(
                            "UPDATE OR IGNORE folio_works SET key = ? WHERE id = ?", key, work["id"]
                        )

    def remove(self, extension: str) -> None:
        """Remove an extension with everything it kept. The library and downloaded chapters stay."""
        row = self.row(extension)
        self._database.write("DELETE FROM folio_extensions WHERE id = ?", extension)
        self._context.set_secret(_secret(extension), "")
        with self._lock:
            self._states.pop(extension, None)
        shutil.rmtree(self._folder / row["folder"], ignore_errors=True)
        self._database.write(
            "DELETE FROM folio_works WHERE origin = ? AND kept = 0 AND NOT EXISTS"
            " (SELECT 1 FROM folio_chapters c WHERE c.work = folio_works.id AND c.file <> '')", f"ext:{extension}",
        )  # fmt: skip

    def tidy(self) -> None:
        """Delete programs that an interrupted installation left behind."""
        if not self._folder.is_dir():
            return
        known = {row["folder"] for row in self._database.read("SELECT folder FROM folio_extensions")}
        for path in self._folder.iterdir():
            if path.name not in known:
                shutil.rmtree(path, ignore_errors=True)

    # --- What an extension keeps ---

    def _state(self, extension: str) -> _State:
        with self._lock:
            state = self._states.get(extension)
            if state is None:
                try:
                    kept = json.loads(self._context.get_secret(_secret(extension)) or "{}")
                    state = _State(
                        dict(kept.get("saved") or {}), Visitor(self._context, kept.get("cookies") or ())
                    )
                except (ValueError, KeyError, TypeError, AttributeError):
                    state = _State({}, Visitor(self._context))
                self._states[extension] = state
            return state

    @staticmethod
    def _values(about: Mapping[str, Any], saved: Mapping[str, Any]) -> dict[str, Any]:
        """Return all values that an extension can read: the standard ones, and over them what was saved."""
        found = {
            item["key"]: value for item in packages.flat(about["settings"]) if (value := _standard(item))
        }
        languages = about["languages"]
        if languages:
            chosen = languages[:1] if about["choose"] == "single" else languages
            found |= {"languages": ["texts", chosen], "language": ["text", chosen[0]]}
        if about["urls"]:
            found["url"] = ["text", about["urls"][0]]
        return {**found, **saved}

    def _change(self, extension: str, state: _State, changes: Mapping[str, Any]) -> None:
        """Take over what an extension or a person changed. Without the lock of the state."""
        with state.lock:
            saved = dict(state.saved)
            for key, value in changes.items():
                if value is None:
                    saved.pop(key, None)
                elif _is_value(value) and len(key) <= packages.MAX_TEXT:
                    saved[key] = value
            text = json.dumps({"saved": saved, "cookies": state.visitor.cookies()})
            if len(saved) > MAX_KEYS or len(text) > MAX_KEPT:
                log.warning("An extension wants to keep too much, so its changes are lost.")
                return
            state.saved = saved
            if self.find(extension) is not None:
                self._context.set_secret(_secret(extension), text)

    # --- Running ---

    def run(
        self, extension: str, task: Mapping[str, Any], more: Sequence[bytes] = (), job: Job | None = None
    ) -> Outcome:
        """Ask an extension one thing."""
        self._allow()
        row = self.row(extension)
        state, about = self._state(extension), json.loads(row["about"])
        try:
            wasm = (self._folder / row["folder"] / "main.wasm").read_bytes()
        except OSError as exc:
            raise Problem("The files of this extension are missing. Install it again.", status=404) from exc
        changes: Mapping[str, Any] = {}
        try:
            outcome = self.engine.run(
                wasm, state.visitor, {**task, "saved": self._values(about, state.saved)}, more, job
            )
            changes = outcome.changes
        except Refusal as exc:
            changes = exc.changes
            raise
        finally:
            if changes or state.visitor.changed:
                self._change(extension, state, changes)
        return outcome

    def visitor(self, extension: str) -> Visitor:
        self._allow()
        return self._state(extension).visitor

    def keep_cookies(self, extension: str) -> None:
        state = self._state(extension)
        if state.visitor.changed:
            self._change(extension, state, {})

    def _made(self, extension: str, what: str, clean: Callable[[object], Any]) -> Any:
        """Return something that an extension makes while it runs, such as more filters."""
        state = self._state(extension)
        with state.lock:
            known = state.made.get(what)
        if known and time.monotonic() - known[0] < FRESH:
            return known[1]
        found = clean(self.run(extension, {"do": what}).result)
        with state.lock:
            state.made[what] = time.monotonic(), found
        return found

    def listings(self, extension: str, about: Mapping[str, Any]) -> list[dict[str, Any]]:
        more = (
            self._made(extension, "listings", packages.clean_listings)
            if "get_listings" in about["can"]
            else []
        )
        return list({item["id"]: item for item in [*about["listings"], *more]}.values())

    def filters(self, extension: str, about: Mapping[str, Any]) -> list[dict[str, Any]]:
        more = (
            self._made(extension, "filters", packages.clean_filters) if "get_filters" in about["can"] else []
        )
        return list({item["id"]: item for item in [*about["filters"], *more]}.values())

    # --- Settings ---

    def _all_settings(self, extension: str) -> list[dict[str, Any]]:
        """Folio itself adds the choice of a language and an address if the extension wants that."""
        about = json.loads(self.row(extension)["about"])
        first: list[dict[str, Any]] = []
        plain = {"notification": "", "requires": "", "requires_not": ""}
        languages = [{"id": name, "name": name} for name in about["languages"]]
        if about["choose"] == "single" or (len(languages) > 1 and about["choose"]):
            kind = "select" if about["choose"] == "single" else "multi-select"
            key = "language" if kind == "select" else "languages"
            first.append({**plain, "type": kind, "key": key, "title": "Language", "options": languages, "language": True,
                          "default": about["languages"][0] if kind == "select" else about["languages"]})  # fmt: skip
        if len(about["urls"]) > 1:
            options = [{"id": url, "name": url.partition("://")[2].strip("/")} for url in about["urls"]]
            first.append({**plain, "type": "select", "key": "url", "title": "Address of the site", "options": options, "default": about["urls"][0]})  # fmt: skip
        more = (
            self._made(extension, "settings", packages.clean_settings)
            if "get_settings" in about["can"]
            else []
        )
        return [*first, *about["settings"], *more]

    def settings(self, extension: str) -> list[dict[str, Any]]:
        """Return all settings with their present values. Passwords never leave the computer."""
        saved = self._state(extension).saved

        def show(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
            found = []
            for item in items:
                if "items" in item:
                    found.append({**item, "items": show(item["items"])})
                    continue
                shown = dict(item)
                if item["type"] == "login":
                    shown["value"] = item["key"] in saved
                elif item.get("secret"):
                    shown["value"], shown["set"] = "", bool(saved.get(item["key"], ["", ""])[1])
                elif item["type"] not in {"button", "link"}:
                    value = saved.get(item["key"])
                    shown["value"] = value[1] if value else item.get("default")
                found.append(shown)
            return found

        return show(self._all_settings(extension))

    def _setting(self, extension: str, key: str) -> dict[str, Any]:
        for item in packages.flat(self._all_settings(extension)):
            if item.get("key") == key and item["type"] != "link":
                return item
        raise Problem("This setting does not exist any more.", status=404)

    def change(self, extension: str, key: str, value: Any) -> None:
        """Change a setting, or press one that is a button."""
        item = self._setting(extension, key)
        if item["type"] == "login":
            raise Problem("Use the login for this.")
        state = self._state(extension)
        if item["type"] != "button":
            clean = _checked(item, value)
            changes: dict[str, Any] = {key: clean}
            if item.get("language") and clean and clean[0] == "text":
                changes["languages"] = ["texts", [clean[1]]]
            self._change(extension, state, changes)
        with state.lock:
            state.made.clear()
        about = json.loads(self.row(extension)["about"])
        if item["notification"] and "handle_notification" in about["can"]:
            self.run(extension, {"do": "notify", "name": item["notification"]})

    def login(self, extension: str, key: str, user: str, password: str) -> None:
        item = self._setting(extension, key)
        if item["type"] != "login" or item["method"] != "basic":
            raise Problem(WEB_LOGIN)
        about = json.loads(self.row(extension)["about"])
        if "handle_basic_login" in about["can"]:
            found = self.run(
                extension, {"do": "login", "key": key, "user": user, "password": password}
            ).result
            if not isinstance(found, dict) or found.get("good") is not True:
                raise Problem("The site did not accept this name and password.")
        # Extensions read these names.
        self._change(extension, self._state(extension), {
            key: ["text", "logged_in"], f"{key}.username": ["text", user], f"{key}.password": ["text", password],
        })  # fmt: skip
        self._heard(extension, item)

    def logout(self, extension: str, key: str) -> None:
        item = self._setting(extension, key)
        state = self._state(extension)
        state.visitor.forget()
        self._change(extension, state, {key: None, f"{key}.username": None, f"{key}.password": None})
        self._heard(extension, item)

    def _heard(self, extension: str, item: Mapping[str, Any]) -> None:
        about = json.loads(self.row(extension)["about"])
        if item["notification"] and "handle_notification" in about["can"]:
            self.run(extension, {"do": "notify", "name": item["notification"]})


def _secret(extension: str) -> str:
    return f"ext-{hashlib.sha256(extension.encode()).hexdigest()[:24]}"


def _is_value(value: object) -> bool:
    kinds = {"data": str, "bool": bool, "int": int, "float": int | float, "text": str, "texts": list}
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and value[0] in kinds and (
        isinstance(value[1], kinds[value[0]])
    )  # fmt: skip


def _standard(item: Mapping[str, Any]) -> list[Any] | None:
    """Return the first value of a setting in the way that extensions read it."""
    default = item.get("default")
    if default is None:
        return None
    match item["type"]:
        case "switch":
            return ["bool", default]
        case "segment":
            return ["int", default]
        case "stepper":
            return ["int", int(default)] if float(default).is_integer() else ["float", default]
        case "multi-select" | "editable-list":
            return ["texts", default]
        case "select" | "text":
            return ["text", default]
    return None


def _checked(item: Mapping[str, Any], value: Any) -> list[Any] | None:
    """Return a value as extensions read it. Nothing means the standard one."""
    kind = item["type"]
    known = [option["id"] for option in item.get("options") or ()]
    wrong = Problem(f"{item['title'] or 'This setting'}: choose one of the options.")
    if value is None:
        return None
    if kind == "switch":
        if not isinstance(value, bool):
            raise wrong
        return ["bool", value]
    if kind == "segment":
        if type(value) is not int or not 0 <= value < len(known):
            raise wrong
        return ["int", value]
    if kind == "stepper":
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not item["min"] <= value <= item["max"]
        ):
            raise Problem(f"{item['title']}: enter a number from {item['min']:g} to {item['max']:g}.")
        return ["int", int(value)] if float(value).is_integer() else ["float", value]
    if kind in {"multi-select", "editable-list"}:
        if not isinstance(value, list) or len(value) > 500 or not all(isinstance(part, str) and len(part) <= packages.MAX_TEXT for part in value):  # fmt: skip
            raise wrong
        if kind == "multi-select" and not set(value) <= set(known):
            raise wrong
        return ["texts", list(dict.fromkeys(value))]
    if not isinstance(value, str) or len(value) > MAX_VALUE or (kind == "select" and value not in known):
        raise wrong
    return ["text", value]
