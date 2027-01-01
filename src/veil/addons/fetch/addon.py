# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Downloads files from links: many at once, with pauses, and further after a restart."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from veil.addons.fetch.accounts import PATIENCE, Accounts
from veil.addons.fetch.known import Known
from veil.addons.fetch.links import (
    MAX_LINK,
    MAX_LINKS,
    MAX_TEXT,
    checked_link,
    checked_name,
    checked_sum,
    find_links,
    look_at,
)
from veil.addons.fetch.runner import Runner, checksum
from veil.addons.fetch.services import Finder
from veil.addons.fetch.store import (
    DONE,
    FAILED,
    PAUSED,
    RIGHT,
    WAITING,
    WRONG,
    Goal,
    Item,
    NewItem,
    Store,
)  # fmt: skip
from veil.addons.fetch.tools import FetchTools
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import in_this_language, many, number_text, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.letters import visible
from veil.core.media_types import kind_of
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.subtitles import decode
from veil.core.unpacking import archive_ending
from veil.security.files import private_folder
from veil.security.paths import resolve_inside

INSIDE = "Downloads"
LOOKING = 8  # Links that are looked at at the same time.
MAX_REQUEST = 4_000_000
MAX_SPEED = 1_000_000  # KB per second.
MAX_CONNECTIONS = 8  # The same as in the settings.
SKIP = "skip"  # Leave out what is there already. Otherwise it gets a number. Veil never replaces a file.


class FetchAddon(FetchTools):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self._files = private_folder(context.storage / "files")
        self.store = Store(context.database, context.tell_pages, self._count)
        self.accounts = Accounts(context)
        self.runner = Runner(context, self.store, self._files, self.accounts.headers)
        context.settings.on_change.append(self._setting_changed)
        self._tidy()

    def _count(self, size: int) -> None:
        self.context.count("files")
        self.context.count("size", size)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", self.state),
            Route("GET", "places", self.places),
            Route("POST", "look", self.look, max_body=MAX_REQUEST),
            Route("POST", "add", self.add, max_body=MAX_REQUEST),
            Route("POST", "pause", self.pause),
            Route("POST", "resume", self.resume),
            Route("POST", "again", self.again),
            Route("POST", "keep-anyway", self.keep_anyway),
            Route("POST", "checksum", self.checksum),
            Route("POST", "rename", self.rename),
            Route("POST", "move", self.move),
            Route("POST", "limit", self.limit),
            Route("POST", "remove", self.remove),
            Route("GET", "file/{id}", self.file),
            Route("GET", "sites", lambda call: self.accounts.public(here=call.here)),
            Route("POST", "sites/window", self.sign_in),
            Route("POST", "sites/done", self.signed_in),
            Route("POST", "sites/cookies", self.enter),
            Route("POST", "sites/forget", self.forget),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            # Pausing and closing Veil end it. The list knows how far every file is.
            "run": JobHandler(run=self.runner.run, timeout=30 * 86400.0, keep=600.0, resume=True),
            "look": JobHandler(run=self._look, parallel=2, timeout=900.0, keep=1800.0),
            "sign-in": JobHandler(run=self.accounts.run, parallel=1, timeout=PATIENCE + 60.0, keep=600.0),
            "check": JobHandler(run=self._check, parallel=1, timeout=6 * 3600.0, keep=600.0),
        }

    def _setting_changed(self, name: str) -> None:
        self.runner.limit_all()
        self.store.version += 1
        self.context.tell_pages()

    def _tidy(self) -> None:
        """Delete private files that the list does not know, such as those of an interrupted change."""
        known = {item.token for item in self.store.items()}
        for path in self._files.iterdir():
            token = path.name.removeprefix(".veil-fetch-").partition(".")[0]
            if token not in known and path.is_file() and not path.is_symlink():
                path.unlink(missing_ok=True)

    # --- The list ---

    def state(self, call: Call) -> Reply:
        """What happens now. The whole list only comes with it if it changed since ``version``."""
        version, now = self.store.version, self.runner.now()
        reply: dict[str, Any] = {
            "version": version, "running": bool(now), "now": {str(key): value for key, value in now.items()},
            "speed": self.context.settings.get("speed"),
        }  # fmt: skip
        if call.text("version", 20) != str(version):
            reply["packages"] = self._packages()
        return reply

    def _packages(self) -> list[dict[str, Any]]:
        by_package: dict[int, list[dict[str, Any]]] = {}
        for item in self.store.items():
            by_package.setdefault(item.package, []).append(self._public(item))
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "place": self._place(row),
                "items": by_package.get(row["id"], []),
            }
            for row in self.store.packages()
        ]

    def _place(self, row: Mapping[str, str]) -> str:
        """Where the files go, in words. Never the whole path."""
        if row["keeper"]:
            return next(
                (one["name"] for one in self.context.inputs.keepers() if one["id"] == row["keeper"]),
                t("Another addon"),
            )
        if not row["root"]:
            return ""
        return " / ".join(
            [self.context.folder_name(Path(row["root"])), *([row["inside"]] if row["inside"] else [])]
        )

    @staticmethod
    def _public(item: Item) -> dict[str, Any]:
        return {
            "id": item.id, "name": item.name, "host": urlsplit(item.url).netloc, "size": item.size, "loaded": item.loaded,
            "state": item.state, "note": item.note, "checksum": item.checksum, "checked": item.checked,
            "limit": item.speed, "kind": kind_of(item.name) or "", "plain": item.url.lower().startswith("http:"),
            "here": item.state == DONE and not item.goal.root and bool(item.file),
            "ready": item.state == DONE and bool(item.file), "saved": item.file if item.goal.root else item.name,
            "unpacked": item.unpacked, "archive": bool(archive_ending(item.name)),
        }  # fmt: skip

    def places(self, call: Call) -> Reply:
        """Where new files can go."""
        own = self.context.folders("folders")
        return {
            "folders": [
                {
                    "id": folder.id,
                    "name": folder.name if folder.path in own else f"{folder.name} / {INSIDE}",
                    "main": self.context.is_main_folder(folder.path),
                }
                for folder in self.context.shared.all()
            ],
            "keepers": self.context.inputs.keepers(),
        }

    # --- Collecting links ---

    def look(self, call: Call) -> Reply:
        """Find the links of a text or a text file, and ask what is behind them."""
        text = call.data.get("text")
        if call.data.get("file"):
            (file,) = self.context.inputs.open_all([call.text("file", 200)], ("text",))
            if file.size > MAX_TEXT:
                raise Problem("This file is too large. Use one with fewer links.", status=413)
            text = decode(file.path.read_bytes())
        if not isinstance(text, str):
            raise Problem("Paste some links first.")
        links = find_links(text)
        if not links:
            raise Problem("There are no links in this text. They begin with https:// or http://.")
        params = {"links": [[link.url, link.checksum] for link in links]}
        title = many(len(links), "Looking at one link", "Looking at {n} links")
        return {"job": self.context.submit("look", params, title=title, total=len(links)).snapshot()}

    def _look(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        links = params["links"]
        found: list[list[dict[str, Any]]] = [[] for _ in links]
        pool = ThreadPoolExecutor(min(LOOKING, len(links)), "fetch-look")
        try:
            waiting = {
                pool.submit(in_this_language(self._behind), url): number
                for number, (url, _sum) in enumerate(links)
            }
            for done, future in enumerate(as_completed(waiting), 1):
                job.check()
                number = waiting[future]
                checksum = links[number][1]
                files = future.result()
                # A checksum belongs to one file.
                found[number] = [{**file, "checksum": checksum if len(files) == 1 else ""} for file in files]
                job.progress(done, current=str(files[0]["name"]))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        every: dict[str, dict[str, Any]] = {}
        for item in (item for files in found for item in files):
            every.setdefault(item["url"], item)  # Several pages can have the same file.
        return {"links": list(every.values())[:MAX_LINKS], "more": max(0, len(every) - MAX_LINKS)}

    def _behind(self, url: str) -> list[dict[str, Any]]:
        """The files behind a link. Another addon may know this website. What it says is looked at like every other link."""
        files: list[dict[str, Any]] = []
        for one in self.context.link_finders.find(url):
            found = look_at(self.context.outbound, one.url)
            if not found["page"] and not found["error"]:
                name = found["name"] if found["named"] or not one.name else checked_name(one.name)
                files.append({**found, "name": name, "from": url})
        return files or Finder(self.context.outbound, self.accounts.headers).look(url)

    def add(self, call: Call) -> Reply:
        links = call.data.get("links")
        if (
            not isinstance(links, list)
            or not 0 < len(links) <= MAX_LINKS
            or not all(isinstance(link, dict) for link in links)
        ):
            raise Problem(t("Choose between 1 and {most} files.", most=MAX_LINKS))
        goal = self._goal(call)
        there = self._already(goal) if call.text("duplicates", 10) == SKIP else None
        items: list[NewItem] = []
        left_out: list[dict[str, str]] = []
        for link in links:
            size = link.get("size")
            known = isinstance(size, int) and not isinstance(size, bool) and 0 <= size < 2**62
            try:
                item = NewItem(
                    checked_link(link.get("url")), checked_name(link.get("name")), size if known else -1,
                    checked_sum(link.get("checksum") or ""), checked_link(link["from"]) if link.get("from") else "",
                )  # fmt: skip
            except Problem as exc:  # One wrong link says nothing about the others.
                if len(links) == 1:
                    raise
                left_out.append({"name": visible(str(link.get("name") or link.get("url") or ""), 200), "why": str(exc)})  # fmt: skip
                continue
            if there is not None and not there.take(item):
                left_out.append({"name": item.name, "why": t("This file is there already.")})
                continue
            items.append(item)
        if not items:
            return {"package": None, "added": 0, "left_out": left_out}
        name = " ".join(call.text("name", 200).split())[:100] or (
            items[0].name if len(items) == 1 else many(len(items), "{n} file", "{n} files")
        )
        start = call.data.get("start") is not False
        package = self.store.add(
            name, goal, items, start=start, unpack=call.data.get("unpack") is True and bool(goal.root),
            speed=self._amount(call, "speed", MAX_SPEED), connections=self._amount(call, "connections", MAX_CONNECTIONS),
        )  # fmt: skip
        if start:
            self.runner.wake()
        return {"package": package, "added": len(items), "left_out": left_out}

    @staticmethod
    def _amount(call: Call, name: str, most: int) -> int:
        """A number for all files of a group. 0 means as the settings say."""
        value = call.data.get(name, 0)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= most:
            raise Problem(t("Choose a number between 0 and {most}.", most=number_text(most)))
        return value

    def _already(self, goal: Goal) -> Known:
        """What is on the list for the same place, or was put there before."""
        same = [item for item in self.store.items() if item.goal == goal and item.state != FAILED]
        return Known({item.url for item in same if self._waits_or_is_there(item)}, self.runner.target(goal) if goal.root else None,
                     {(item.name.casefold(), item.size) for item in same if item.state != DONE})  # fmt: skip

    def _waits_or_is_there(self, item: Item) -> bool:
        if item.state != DONE or item.goal.keeper:
            return True
        path = self._path(item)
        return path is not None and path.is_file()

    def _goal(self, call: Call) -> Goal:
        folder_id, keeper = call.text("folder", 64), call.text("keeper", 40)
        if keeper:
            if keeper not in {one["id"] for one in self.context.inputs.keepers()}:
                raise Problem("Choose where the files should go.")
            return Goal(keeper=keeper)
        if not folder_id:
            return Goal()
        folder = self.context.shared.find(folder_id)
        # In a folder for downloads, another one would only be in the way.
        goal = Goal(str(folder.path), "" if folder.path in self.context.folders("folders") else INSIDE)
        self.runner.target(goal)
        return goal

    # --- Sites with a login ---

    def _site(self, call: Call) -> str:
        """The address of the site: typed in, or that of a download."""
        if call.data.get("id") is None:
            return call.text("url", MAX_LINK)
        item = self.store.get(call.data["id"])
        return item.page or f"https://{urlsplit(item.url).netloc}/"

    def sign_in(self, call: Call) -> Reply:
        return {"job": self.accounts.start(self._site(call), here=call.here).snapshot()}

    def signed_in(self, call: Call) -> Reply:
        self.accounts.done(call.text("job", 64))
        return {}

    def enter(self, call: Call) -> Reply:
        site = self.accounts.enter(self._site(call), call.text("agent", 1000), call.text("cookies", 20_000))
        return {"site": site}

    def forget(self, call: Call) -> Reply:
        self.accounts.forget(call.text("site", 300))
        return {}

    # --- Changing the list ---

    def _ids(self, call: Call, states: Sequence[str]) -> list[int]:
        """The chosen downloads, or all in these states."""
        ids = call.data.get("ids")
        if ids is None:
            return [item.id for item in self.store.items() if item.state in states]
        if not isinstance(ids, list) or not all(isinstance(item, int) and 0 <= item < 2**62 for item in ids):
            raise Problem("Choose at least one download.")
        return ids[:5000]

    def pause(self, call: Call) -> Reply:
        ids = self._ids(call, (WAITING,))
        self.store.set_state(ids, PAUSED, (WAITING,))
        self.runner.stop(set(ids))
        return self.state(call)

    def resume(self, call: Call) -> Reply:
        """Go on with paused and failed downloads. Without a choice, this goes on with everything that waits."""
        self.store.set_state(self._ids(call, (PAUSED,)), WAITING, (PAUSED, FAILED))
        self.runner.wake()
        return self.state(call)

    def _failed(self, call: Call) -> Item:
        item = self.store.get(call.data.get("id"))
        if item.state != FAILED:
            raise Problem("This download is not on hold any more.", status=409)
        return item

    def again(self, call: Call) -> Reply:
        item = self._failed(call)
        self.runner.stop({item.id}, wait=True)
        self.runner.leftovers(item)
        self.store.again(item.id)
        self.runner.wake()
        return self.state(call)

    def keep_anyway(self, call: Call) -> Reply:
        """Save a file although its checksum was wrong."""
        item = self._failed(call)
        if item.checked != WRONG:
            raise Problem("This file is not complete yet.", status=409)
        self.store.set(item.id, checksum="", checked="", state=WAITING, note="")
        self.runner.wake()
        return self.state(call)

    def checksum(self, call: Call) -> Reply:
        """Remember what a file must be. A finished one is compared at once."""
        item, wanted = self.store.get(call.data.get("id")), checked_sum(call.data.get("checksum"))
        if not wanted:
            raise Problem("Paste the checksum from the website first.")
        self.store.set(item.id, checksum=wanted, checked="")
        if item.state == DONE:
            title = t("Checking “{name}”", name=item.name)
            return {"job": self.context.submit("check", {"id": item.id}, title=title, total=100).snapshot()}
        if item.state == FAILED and item.checked == WRONG:
            self.store.set(item.id, state=WAITING, note="")
            self.runner.wake()
        return {"job": None}

    def _check(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        item = self.store.get(params["id"])
        path = self._path(item)
        if path is None or not item.checksum:
            raise Problem("This file is no longer available.")
        size = max(1, path.stat().st_size)
        found = checksum(
            path, item.checksum, job.check, lambda done: job.progress(done * 100 // size, current=item.name)
        )
        right = found == item.checksum
        self.store.set(item.id, checked=RIGHT if right else WRONG)
        return {"right": right}

    def rename(self, call: Call) -> Reply:
        if call.data.get("package"):
            name = " ".join(call.text("name", 200).split())[:100]
            if not name:
                raise Problem("Give it a name.")
            self.store.rename_package(call.number("package", 0), name)
            return self.state(call)
        item, name = self.store.get(call.data.get("id")), checked_name(call.data.get("name"))
        if item.state == DONE:
            raise Problem("This file is saved already, so it keeps its name here.", status=409)
        self.store.set(item.id, name=name)
        return self.state(call)

    def move(self, call: Call) -> Reply:
        table = "package" if call.data.get("package") else "item"
        self.store.move(
            table, call.number("package" if table == "package" else "id", 0), call.text("where", 10)
        )
        self.runner.wake()
        return self.state(call)

    def limit(self, call: Call) -> Reply:
        """Change the highest speed of one download, or of all together."""
        speed = call.data.get("speed")
        if not isinstance(speed, int) or isinstance(speed, bool) or not 0 <= speed <= MAX_SPEED:
            raise Problem(
                t("Choose a speed between 0 and {most} KB per second.", most=number_text(MAX_SPEED))
            )
        if call.data.get("id") is None:
            self.context.settings.set("speed", speed)
        else:
            item = self.store.get(call.data.get("id"))
            self.store.set(item.id, speed=speed)
            self.runner.limit(item.id, speed)
        return self.state(call)

    def remove(self, call: Call) -> Reply:
        """Take downloads off the list. Files that were saved into a folder stay there."""
        ids = self._ids(call, (DONE,))
        items = [item for item_id in ids if (item := self.store.find(item_id))]
        self.store.remove([item.id for item in items])
        self.runner.stop({item.id for item in items})
        active = set(self.runner.now())
        for item in items:
            if item.state == DONE and not item.goal.root and item.file:
                (self._files / item.token).unlink(missing_ok=True)
            elif item.id not in active:
                self.runner.leftovers(item)
        return self.state(call)

    # --- Finished files ---

    def _path(self, item: Item) -> Path | None:
        """A finished file, if it is still where it was put."""
        if item.state != DONE or not item.file:
            return None
        if not item.goal.root:
            return resolve_inside(self._files, item.token)
        try:
            return resolve_inside(self.runner.target(item.goal), item.file)
        except Problem:
            return None

    def file(self, call: Call) -> Reply:
        """Send a file only as a download of unknown type, so that no browser ever opens it as a page of Veil."""
        text = call.params["id"]
        item = self.store.get(int(text) if text.isascii() and text.isdigit() and len(text) < 16 else None)
        path = self._path(item)
        if path is None:
            raise Problem("This file is no longer available.", status=404)
        return FileReply(path, "application/octet-stream", self._public(item)["saved"])

    def find_items(self, query: Query) -> Sequence[Found]:
        found = (
            Found(item.name, f"item/{item.id}", urlsplit(item.url).netloc) for item in self.store.items()
        )
        return best_first((item for item in found if query.fits(item.title, item.text)), query)

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        words = search.casefold().split()
        found = [
            {"id": str(item.id), "name": item.name, "kind": kind_of(item.name), "size": max(0, item.size), "thumb": ""}
            for item in reversed(self.store.items())
            if item.state == DONE and item.file and kind_of(item.name) in kinds
            and all(word in item.name.casefold() for word in words)
        ]  # fmt: skip
        return FilePage(found[start : start + limit], len(found))

    def locate_file(self, item_id: str) -> OfferedFile | None:
        known = item_id.isascii() and item_id.isdigit() and len(item_id) < 16
        item = self.store.find(int(item_id)) if known else None
        path = self._path(item) if item else None
        return OfferedFile(path, self._public(item)["saved"]) if item and path else None
