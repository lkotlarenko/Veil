# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The way of links onto the list: through the collector, with one choice of settings for a whole batch."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.fetch.accounts import Accounts
from veil.addons.fetch.collector import Collector
from veil.addons.fetch.known import Known
from veil.addons.fetch.links import (
    MAX_LINKS,
    MAX_TEXT,
    checked_link,
    checked_name,
    checked_sum,
    find_links,
    look_at,
)
from veil.addons.fetch.remembered import FOLDER, HERE, KEEPER, Remembered
from veil.addons.fetch.services import Finder
from veil.addons.fetch.store import DONE, FAILED, Goal, Item, NewItem
from veil.addons.fetch.tools import FetchTools
from veil.core.errors import Problem
from veil.core.i18n import many, number_text, t
from veil.core.job import Job
from veil.core.letters import visible
from veil.core.routes import Call, Reply, Route
from veil.core.subtitles import decode

INSIDE = "Downloads"
MAX_REQUEST = 4_000_000
MAX_SPEED = 1_000_000  # KB per second.
MAX_CONNECTIONS = 8  # The same as in the settings.
SKIP = "skip"  # Leave out what is there already. Otherwise it gets a number. Veil never replaces a file.


class Collecting(FetchTools):
    accounts: Accounts
    collector: Collector
    remembered: Remembered

    def _path(self, item: Item) -> Path | None:
        raise NotImplementedError

    @property
    def collecting_routes(self) -> Sequence[Route]:
        return (
            Route("GET", "places", self.places),
            Route("POST", "places/forget", self.forget_place),
            Route("POST", "look", self.look, max_body=MAX_REQUEST),
            Route("POST", "add", self.add, max_body=MAX_REQUEST),
            Route("POST", "collector/change", self.change_batch),
            Route("POST", "collector/stop", self.stop_looking),
            Route("POST", "collector/remove", self.remove_batch),
            Route("POST", "collector/start", self.start_batches),
        )

    def places(self, call: Call) -> Reply:
        """Where new files can go, and what was chosen for each site. A folder that is gone or closed for this person is left out."""
        own = self.context.folders("folders")
        folders = [
            {
                "id": folder.id,
                "name": folder.name if folder.path in own else f"{folder.name} / {INSIDE}",
                "main": self.context.is_main_folder(folder.path),
            }
            for folder in self.context.shared.all()
        ]
        keepers = self.context.inputs.keepers()
        there = {
            (HERE, ""): "",
            **{(FOLDER, str(one["id"])): one["name"] for one in folders},
            **{(KEEPER, str(one["id"])): one["name"] for one in keepers},
        }
        sites = [
            {"site": site, "kind": place[0], "id": place[1], "name": there[place]}
            for site, place in self.remembered.all().items() if place in there
        ]  # fmt: skip
        return {"folders": folders, "keepers": keepers, "sites": sites}

    def forget_place(self, call: Call) -> Reply:
        self.remembered.forget(call.text("site", 300))
        return {}

    # --- The collector ---

    def look(self, call: Call) -> Reply:
        """Collect the links of a text or a text file as a new batch, and ask what is behind them. With ``batch``, look again."""
        if call.data.get("batch") is not None:
            ids = call.data.get("ids")
            if ids is not None and not (isinstance(ids, list) and all(isinstance(one, int) for one in ids)):
                raise Problem("Choose at least one file.")
            return {
                "job": self.collector.look(
                    call.number("batch", 0), t("Looking at the links again"), ids
                ).snapshot()
            }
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
        batch = self.collector.add(links)
        job = self.collector.look(batch, many(len(links), "Looking at one link", "Looking at {n} links"))
        return {"job": job.snapshot(), "batch": batch}

    def _look(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return self.collector.run(job, params["batch"], self._behind)

    def _behind(self, url: str) -> list[dict[str, Any]]:
        """The files behind a link. Another addon may know this website. What it says is looked at like every other link."""
        files: list[dict[str, Any]] = []
        for one in self.context.link_finders.find(url):
            found = look_at(self.context.outbound, one.url)
            if not found["page"] and not found["error"]:
                name = found["name"] if found["named"] or not one.name else checked_name(one.name)
                files.append({**found, "name": name, "from": url})
        return files or Finder(self.context.outbound, self.accounts.headers).look(url)

    def change_batch(self, call: Call) -> Reply:
        self.collector.change(call.number("batch", 0), call.data)
        return {}

    def stop_looking(self, call: Call) -> Reply:
        self.collector.stop(call.number("batch", 0))
        return {}

    def remove_batch(self, call: Call) -> Reply:
        self.collector.remove(call.number("batch", 0))
        return {}

    def start_batches(self, call: Call) -> Reply:
        """Put the chosen files of these batches on the list, each batch as a package of its own, all with the same settings."""
        batches = call.data.get("batches")
        if not isinstance(batches, list) or not 0 < len(batches) <= 100 or not all(isinstance(one, int) for one in batches):  # fmt: skip
            raise Problem("Choose at least one batch.")
        ready = [
            (batch, self.collector.name_of(batch), self.collector.chosen(batch))
            for batch in dict.fromkeys(batches)
        ]
        if not any(links for _, _, links in ready):
            raise Problem("Choose at least one file.")
        goal, added, left_out = self._goal(call), 0, []
        if call.data.get("remember") is True:  # Somebody chose this place, it was not only suggested.
            kind = KEEPER if goal.keeper else FOLDER if goal.root else HERE
            place = goal.keeper or (call.text("folder", 64) if goal.root else "")
            self.remembered.keep((link["host"] for _, _, links in ready for link in links), kind, place)
        for batch, name, links in ready:
            if links:
                reply = self._put(call, links, name, goal)
                added += reply["added"]
                left_out += reply["left_out"]
                self.collector.started(batch)
        return {"added": added, "left_out": left_out}

    # --- Onto the list ---

    def add(self, call: Call) -> Reply:
        links = call.data.get("links")
        if (
            not isinstance(links, list)
            or not 0 < len(links) <= MAX_LINKS
            or not all(isinstance(link, dict) for link in links)
        ):
            raise Problem(t("Choose between 1 and {most} files.", most=MAX_LINKS))
        return self._put(call, links, " ".join(call.text("name", 200).split())[:100], self._goal(call))

    def _put(self, call: Call, links: Sequence[Mapping[str, Any]], name: str, goal: Goal) -> dict[str, Any]:
        there = self._already(goal) if call.text("duplicates", 10) == SKIP else None
        items: list[NewItem] = []
        left_out: list[dict[str, str]] = []
        for link in links:
            size = link.get("size")
            if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size < 2**62:
                size = -1
            try:
                item = NewItem(
                    checked_link(link.get("url")), checked_name(link.get("name")), size,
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
        name = name or (items[0].name if len(items) == 1 else many(len(items), "{n} file", "{n} files"))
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
