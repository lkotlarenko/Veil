# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calendars that live elsewhere: addresses of calendar files, which Veil only reads, and accounts at calendar servers.

Changes made in Veil go to the server first, then Veil fetches what is new there. A change never overwrites one that Veil has not
seen: if both sides changed the same event, the one of the server stays, and the one from here is added next to it.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from veil.addons.calendar import events, ics
from veil.addons.calendar.book import CHANGED, DELETED, NEW, Book, Calendar, new_uid
from veil.addons.calendar.dav import BATCH, Dav, NotAccepted
from veil.addons.calendar.remote import Remote, RemoteProblem, clean_address, host_of, refused
from veil.addons.calendar.schema import COLOURS, EVERY, MAX_EVENTS, MAX_SOURCES
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, many, number_text, t
from veil.core.jobs import Job

ICS, DAV = "ics", "dav"
SENDING = "sending"  # It is on its way to the server right now.
ROUNDS = 3
MAX_USER, MAX_PASSWORD = 200, 500
_NO_CALENDAR = N("There is no calendar file at this address. Check the address.")
# The colours of a server become the nearest one of Veil, so that they fit every theme.
_NEAR = {
    "red": (214, 60, 50), "orange": (230, 130, 40), "yellow": (225, 190, 60), "green": (80, 170, 90), "teal": (50, 160, 150),
    "blue": (60, 120, 210), "purple": (130, 90, 200), "pink": (215, 90, 160), "gray": (130, 130, 130),
}  # fmt: skip


@dataclass(frozen=True)
class Source:
    id: int
    kind: str
    name: str
    host: str
    user: str
    home: bool
    every: int
    tried: float
    synced: float
    problem: str
    stopped: bool
    mark: str

    def public(self, waiting: int, busy: str) -> dict[str, Any]:
        shown = {
            name: getattr(self, name)
            for name in ("id", "kind", "name", "host", "user", "home", "every", "problem", "stopped")
        }
        return {**shown, "synced": int(self.synced), "waiting": waiting, "job": busy}

    @property
    def next_time(self) -> float | None:
        if not self.every or self.stopped:
            return None
        return (
            self.tried + self.every * 60.0
        )  # Also after a failure. The shortest interval is long enough for that.


def near(colour: str) -> str:
    if not colour:
        return "blue"
    parts = [int(colour[at : at + 2], 16) for at in (1, 3, 5)]
    if max(parts) - min(parts) < 24:
        return "gray"
    return min(_NEAR, key=lambda name: sum((a - b) ** 2 for a, b in zip(parts, _NEAR[name], strict=True)))


class Sync:
    """``changed`` is called after every update. All methods may be called by any thread, but one source is only updated once at a time."""

    def __init__(self, context: AddonContext, book: Book, changed: Callable[[], None], clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._context = context
        self._database = context.database
        self._book = book
        self._changed = changed
        self._clock = clock

    # --- Sources ---

    def all(self) -> list[Source]:
        return [_source(row) for row in self._database.read("SELECT * FROM calendar_sources ORDER BY id")]

    def get(self, source_id: int) -> Source:
        rows = self._database.read("SELECT * FROM calendar_sources WHERE id = ?", source_id)
        if not rows:
            raise Problem("This connection no longer exists.", status=404)
        return _source(rows[0])

    def waiting(self, source_id: int) -> int:
        """How many changes the server does not know yet."""
        return int(self._database.read(
            "SELECT COUNT(*) AS n FROM calendar_objects o JOIN calendar_calendars c ON c.id = o.calendar WHERE c.source = ? AND o.waiting != ''", source_id
        )[0]["n"])  # fmt: skip

    def add(self, data: dict[str, Any]) -> Source:
        """Remember an address. Nothing is asked yet, see ``run``."""
        kind = data.get("kind")
        if kind not in {ICS, DAV}:
            raise Problem("Choose what you want to connect.")
        url = clean_address(_text(data, "url", 4000))
        user, password = (
            (_text(data, "user", MAX_USER), _text(data, "password", MAX_PASSWORD, strip=False))
            if kind == DAV
            else ("", "")
        )
        if kind == DAV and not (user and password):
            raise Problem("Enter your name and your password.")
        every = _every(data.get("every", 0))
        with self._database.transaction():
            if len(self.all()) >= MAX_SOURCES:
                raise Problem(t("Veil keeps up to {most} connections.", most=MAX_SOURCES))
            self._database.write(
                "INSERT INTO calendar_sources (kind, name, host, user, home, every, tried, synced, problem, stopped, mark) VALUES (?, ?, ?, ?, ?, ?, 0, 0, '', 0, '')",
                kind, " ".join(_text(data, "name", 100).split()), host_of(url), user, data.get("home") is True, every,
            )  # fmt: skip
            source = self.get(self._database.read("SELECT last_insert_rowid() AS id")[0]["id"])
        self._keep(source.id, url, password)
        return source

    def change(self, source_id: int, data: dict[str, Any]) -> Source:
        """Change the interval or the password. For another address, people add another connection."""
        source = self.get(source_id)
        every = _every(data.get("every", source.every))
        if password := _text(data, "password", MAX_PASSWORD, strip=False):
            if source.kind != DAV:
                raise Problem("This connection has no password.")
            url, _ = self._secret(source.id)
            if not url:
                raise Problem(
                    "The address of this connection is missing. Remove the connection and add it again."
                )
            self._keep(source.id, url, password)
        self._database.write(
            "UPDATE calendar_sources SET every = ?, stopped = CASE WHEN ? THEN 0 ELSE stopped END WHERE id = ?", every, bool(password), source.id
        )  # fmt: skip
        return self.get(source.id)

    def remove(self, source_id: int) -> None:
        """Forget a connection with everything that came from there. The server keeps its calendars."""
        self._database.write("DELETE FROM calendar_sources WHERE id = ?", self.get(source_id).id)
        self._context.set_secret(f"source/{source_id}", "")

    def _keep(self, source_id: int, url: str, password: str) -> None:
        self._context.set_secret(f"source/{source_id}", json.dumps({"url": url, "password": password}))

    def _secret(self, source_id: int) -> tuple[str, str]:
        try:
            kept = json.loads(self._context.get_secret(f"source/{source_id}") or "{}")
        except ValueError:
            kept = {}
        return str(kept.get("url", "")), str(kept.get("password", ""))

    def next_time(self) -> float | None:
        return min((at for source in self.all() if (at := source.next_time) is not None), default=None)

    def due(self) -> list[Source]:
        now = self._clock()
        return [source for source in self.all() if (at := source.next_time) is not None and at <= now]

    # --- Updating ---

    def run(self, job: Job, source_id: int, *, first: bool) -> dict[str, Any]:
        """Bring both sides together. A connection that never worked is forgotten again, because its form is still open."""
        source = self.get(source_id)
        self._database.write("UPDATE calendar_sources SET tried = ? WHERE id = ?", self._clock(), source.id)
        try:
            url, password = self._secret(source.id)
            if not url:
                raise RemoteProblem(
                    "The address of this connection is missing, for example because Veil was restored from a backup. Remove it and add it again."
                )
            remote = Remote(
                self._context.own_servers, url, home=source.home, user=source.user, password=password
            )
            result = (
                self._subscription(job, source, remote)
                if source.kind == ICS
                else self._account(job, source, Dav(remote))
            )
        except RemoteProblem as exc:
            if first:
                self.remove(source.id)
            else:
                self._database.write(
                    "UPDATE calendar_sources SET problem = ?, stopped = ? WHERE id = ?",
                    str(exc),
                    not exc.later,
                    source.id,
                )
            raise
        except BaseException:
            if first:
                self.remove(source.id)
            raise
        finally:
            self._changed()
        self._database.write(
            "UPDATE calendar_sources SET problem = ?, stopped = 0, synced = ? WHERE id = ?", result.get("problem", ""), self._clock(), source.id
        )  # fmt: skip
        self._changed()
        return result

    def _subscription(self, job: Job, source: Source, remote: Remote) -> dict[str, Any]:
        try:
            mark = json.loads(source.mark or "{}")
        except ValueError:
            mark = {}
        job.progress(current=source.host)
        answer = remote.ask("GET", remote.url, headers={"Accept": "text/calendar, */*;q=0.1", **mark})
        if answer.status == 304:
            return {"events": 0}
        if answer.status != 200:
            raise refused(answer.status)
        try:
            loaded = events.load(answer.data)
        except ics.BadCalendar:
            raise RemoteProblem(_NO_CALENDAR) from None
        job.check()
        own = [calendar for calendar in self._book.calendars() if calendar.source == source.id]
        with self._database.transaction():
            self.get(source.id)  # Somebody may have removed it in the meantime.
            calendar = own[0] if own else self._book.add_calendar(
                source.name or loaded.name or source.host, self._free_colour(), source=source.id, writable=False, remind=False
            )  # fmt: skip
            self._book.keep_zones(calendar.id, loaded.zones)
            kept = {(event.uid, event.moment) for event in loaded.events}
            for old in self._database.read(
                "SELECT id, uid, moment FROM calendar_events WHERE calendar = ?", calendar.id
            ):
                if (old["uid"], old["moment"]) not in kept:
                    self._database.write("DELETE FROM calendar_events WHERE id = ?", old["id"])
            self._book.put(calendar.id, loaded.events)
            found = {
                "If-None-Match": answer.headers.get("ETag", ""),
                "If-Modified-Since": answer.headers.get("Last-Modified", ""),
            }
            mark = {
                name: value
                for name, value in found.items()
                if value and len(value) < 500 and value.isprintable() and value.isascii()
            }
            self._database.write(
                "UPDATE calendar_sources SET mark = ?, name = ? WHERE id = ?",
                json.dumps(mark),
                source.name or calendar.name,
                source.id,
            )
        return {"events": len(loaded.events), "left": loaded.left}  # fmt: skip

    def _free_colour(self) -> str:
        used = {calendar.colour for calendar in self._book.calendars()}
        return next((colour for colour in ("blue", "purple", "green", "orange", "pink", "red", "yellow", "teal") if colour not in used), COLOURS[0])  # fmt: skip

    # --- Accounts ---

    def _account(self, job: Job, source: Source, server: Dav) -> dict[str, Any]:
        job.progress(current=source.host)
        found = {item.url: item for item in server.calendars()}
        with self._database.transaction():
            self.get(source.id)
            known = {
                calendar.place: calendar
                for calendar in self._book.calendars()
                if calendar.source == source.id
            }
            for url, item in found.items():
                if url not in known:
                    self._book.add_calendar(item.name, near(item.colour), source=source.id, place=url, writable=item.writable)  # fmt: skip
                elif known[url].writable != item.writable:
                    self._database.write(
                        "UPDATE calendar_calendars SET writable = ? WHERE id = ?",
                        item.writable,
                        known[url].id,
                    )
            for url, calendar in known.items():
                if url not in found:
                    self._database.write("DELETE FROM calendar_calendars WHERE id = ?", calendar.id)
            self._database.write(
                "UPDATE calendar_sources SET name = ? WHERE id = ?", source.name or source.host, source.id
            )
        own = [calendar for calendar in self._book.calendars() if calendar.source == source.id]
        counted = {"events": 0, "left": 0, "refused": 0, "both": 0}
        for number, calendar in enumerate(own):
            job.progress(number, len(own), calendar.name)
            given_up: set[str] = set()
            for _round in range(ROUNDS):
                sent = self._send(job, server, calendar, counted, given_up)
                self._fetch(job, server, self._book.calendar(calendar.id), counted, forced=sent)
                if not self._waiting(calendar, given_up):
                    break
            counted["refused"] += len(given_up)
        problem = ""
        if counted["refused"]:
            count = counted["refused"]
            problem = many(count, "The server did not accept one of your changes. It is still here.", "The server did not accept {n} of your changes. They are still here.")  # fmt: skip
        return {**counted, "problem": problem}

    def _waiting(self, calendar: Calendar, given_up: Collection[str]) -> list[sqlite3.Row]:
        """Changes that the server does not know, without those that it refused a moment ago."""
        rows = self._database.read(
            "SELECT * FROM calendar_objects WHERE calendar = ? AND waiting != '' ORDER BY uid", calendar.id
        )
        return [row for row in rows if row["uid"] not in given_up]

    def _send(
        self, job: Job, server: Dav, calendar: Calendar, counted: dict[str, int], given_up: set[str]
    ) -> bool:
        sent = False
        for row in self._waiting(calendar, given_up):
            job.check()
            uid, href, etag = row["uid"], row["href"], row["etag"]
            where = (calendar.id, uid)
            if row["waiting"] == DELETED:
                if href and not server.delete(href, etag):
                    counted["both"] += 1  # Somebody changed it there, so it comes back.
                self._database.write(
                    "DELETE FROM calendar_objects WHERE calendar = ? AND uid = ? AND waiting = ?",
                    *where,
                    DELETED,
                )
                sent = True
                continue
            with self._sending(where, row["waiting"]) as settle:
                own = self._book.of(*where)
                if not own:
                    self._database.write(
                        "DELETE FROM calendar_objects WHERE calendar = ? AND uid = ?", *where
                    )
                    continue
                href = (
                    href
                    or f"{calendar.place.rstrip('/')}/{hashlib.sha256(uid.encode()).hexdigest()[:40]}.ics"
                )
                data = events.write(own, self._book.described(calendar.id), datetime.now(UTC))
                try:
                    worked, etag = server.put(href, data, etag)
                except NotAccepted:
                    given_up.add(uid)
                    continue
                if not worked:
                    counted["both"] += 1
                    self._both_changed(server, calendar, uid, href, own)
                self._database.write(
                    "UPDATE calendar_objects SET href = ?, etag = ? WHERE calendar = ? AND uid = ?",
                    href,
                    etag,
                    *where,
                )
                settle()
                sent = True
        return sent

    @contextmanager
    def _sending(self, where: tuple[int, str], before: str) -> Iterator[Callable[[], None]]:
        """While an event is on its way, somebody may change it again. Then it stays marked."""
        self._database.write(
            "UPDATE calendar_objects SET waiting = ? WHERE calendar = ? AND uid = ?", SENDING, *where
        )

        def settle() -> None:
            self._database.write(
                "UPDATE calendar_objects SET waiting = '' WHERE calendar = ? AND uid = ? AND waiting = ?",
                *where,
                SENDING,
            )

        try:
            yield settle
        finally:
            back = before if before != SENDING else CHANGED
            self._database.write(
                "UPDATE calendar_objects SET waiting = ? WHERE calendar = ? AND uid = ? AND waiting = ?",
                back,
                *where,
                SENDING,
            )

    def _both_changed(
        self, server: Dav, calendar: Calendar, uid: str, href: str, own: list[events.Event]
    ) -> None:
        """The server has another version. Keep both, unless they say the same."""
        theirs = next((data for _, _, data in server.fetch(calendar.place, [href])), None)
        if theirs is not None:
            try:
                if _content(events.load(theirs).events) == _content(own):
                    return
            except ics.BadCalendar:
                pass
        with self._database.transaction():
            copy = new_uid()
            self._book.put(calendar.id, [replace(event, uid=copy) for event in own])
            self._database.write(
                "INSERT INTO calendar_objects VALUES (?, ?, '', '', ?)", calendar.id, copy, NEW
            )
            if theirs is None:
                self._book.drop(calendar.id, uid)

    def _fetch(
        self, job: Job, server: Dav, calendar: Calendar, counted: dict[str, int], *, forced: bool
    ) -> None:
        mark = server.mark(calendar.place)
        if mark and mark == calendar.mark and not forced:
            return
        there = server.listing(calendar.place)
        known = {
            row["href"]: row
            for row in self._database.read(
                "SELECT * FROM calendar_objects WHERE calendar = ? AND href != ''", calendar.id
            )
        }
        with self._database.transaction():
            for href, row in known.items():
                if href not in there and not row["waiting"]:
                    self._book.drop(calendar.id, row["uid"])
                    self._database.write(
                        "DELETE FROM calendar_objects WHERE calendar = ? AND uid = ?", calendar.id, row["uid"]
                    )
        wanted = [
            href
            for href, etag in there.items()
            if href not in known or (not known[href]["waiting"] and known[href]["etag"] != etag)
        ]
        for at in range(0, len(wanted), BATCH):
            job.check()
            files = list(
                server.fetch(calendar.place, wanted[at : at + BATCH])
            )  # Nobody waits for the network in a transaction.
            with self._database.transaction():
                for href, etag, data in files:
                    self._take(calendar, href, etag, data, counted)
            job.progress(part=(at + BATCH) / max(1, len(wanted)))
        self._database.write("UPDATE calendar_calendars SET mark = ? WHERE id = ?", mark, calendar.id)

    def _take(self, calendar: Calendar, href: str, etag: str, data: bytes, counted: dict[str, int]) -> None:
        """Save one file of the server. It always contains one event with its repeats."""
        try:
            loaded = events.load(data)
        except ics.BadCalendar:
            loaded = events.Loaded(left=1)
        # What Veil cannot read is remembered too, so that it is not fetched each time.
        uid = (
            loaded.events[0].uid if loaded.events else f"unknown:{hashlib.sha256(href.encode()).hexdigest()}"
        )
        for row in self._database.read(
            "SELECT * FROM calendar_objects WHERE calendar = ? AND (uid = ? OR href = ?)",
            calendar.id,
            uid,
            href,
        ):
            if row["waiting"] and row["waiting"] != SENDING:
                return  # Changed here in the meantime. The next round looks at both.
            if row["uid"] != uid:
                self._book.drop(calendar.id, row["uid"])
                self._database.write(
                    "DELETE FROM calendar_objects WHERE calendar = ? AND uid = ?", calendar.id, row["uid"]
                )
        if self._book.count(calendar.id) >= MAX_EVENTS:
            raise RemoteProblem(
                t(
                    "This calendar has more than {most} events, which is too much for Veil.",
                    most=number_text(MAX_EVENTS),
                )
            )
        self._book.keep_zones(calendar.id, loaded.zones)
        self._book.replace_uid(calendar.id, uid, [event for event in loaded.events if event.uid == uid])
        self._database.write(
            "INSERT INTO calendar_objects VALUES (?, ?, ?, ?, '') ON CONFLICT DO UPDATE SET href = excluded.href, etag = excluded.etag, waiting = ''",
            calendar.id, uid, href, etag,
        )  # fmt: skip
        counted["events"] += 1
        counted["left"] += loaded.left


def _content(found: list[events.Event]) -> set[events.Event]:
    return {
        replace(
            event, id=0, calendar=0, uid="", raw="", rule=None, note=f"{event.note}\n{json.dumps(event.rule)}"
        )
        for event in found
    }


def _text(data: dict[str, Any], name: str, limit: int, *, strip: bool = True) -> str:
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit or not value.isprintable():
        raise Problem("This text cannot be used. Check what you entered.")
    return value.strip() if strip else value


def _every(value: object) -> int:
    if value not in EVERY or type(value) is not int:
        raise Problem("Choose how often Veil looks for changes.")
    return value


def _source(row: sqlite3.Row) -> Source:
    return Source(
        row["id"], row["kind"], row["name"], row["host"], row["user"], bool(row["home"]), row["every"], row["tried"], row["synced"], row["problem"],
        bool(row["stopped"]), row["mark"],
    )  # fmt: skip
