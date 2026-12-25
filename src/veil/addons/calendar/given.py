# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Events that people share with each other. The calendar in which one lies, its reminders and what a server knows about it stay private."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from veil.addons.calendar.about import AboutCalendar
from veil.addons.calendar.book import ALL, Book, new_uid
from veil.addons.calendar.schema import COLOURS, MAX_EVENTS, MAX_NOTE, MAX_PLACE, MAX_TITLE
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import N, day_text, number_text, t
from veil.core.sharing import COPY, MODES, READ, Parcel, SharedField, SharedItem

if TYPE_CHECKING:
    from veil.core.jobs import Job

RHYTHMS = {
    "daily": N("Every day"),
    "weekly": N("Every week"),
    "monthly": N("Every month"),
    "yearly": N("Every year"),
}


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


def _said(at: str) -> str:
    day = day_text(datetime.fromisoformat(at), year=True)
    return f"{day}, {at[11:16]}" if "T" in at else day


class SharedEvents(AboutCalendar, Addon):
    book: Book

    if TYPE_CHECKING:

        def _changed(self) -> None: ...
        def _send_changes(self) -> None: ...

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        try:
            event = self.book.detail(_number(item), "")
            mark = self.book.one(event["id"])
        except Problem:
            return None
        rule = event["rule"]
        facts = [(t("Begins"), _said(event["start"])), (t("Ends"), _said(event["finish"]))]
        facts += [(t("Place"), event["place"])] if event["place"] else []
        if rule:
            often = t(RHYTHMS[rule["freq"]])
            facts.append(
                (t("Repeats"), often if rule["interval"] == 1 else t("{often}, with breaks", often=often))
            )
        fields = (
            SharedField("title", t("Title"), event["title"], most=MAX_TITLE),
            SharedField("place", t("Place"), event["place"], most=MAX_PLACE),
            SharedField("all_day", t("All day"), event["all_day"], "switch"),
            SharedField("first", t("First day"), event["start"][:10], "day", 10),
            SharedField("begins", t("Begins at"), event["start"][11:16], "time", 5),
            SharedField("last", t("Last day"), event["finish"][:10], "day", 10),
            SharedField("ends", t("Ends at"), event["finish"][11:16], "time", 5),
            SharedField("note", t("Note"), event["note"], "long", MAX_NOTE),
        )
        # The version is only a sign for this very state, so nobody learns anything from it.
        version = hashlib.sha256(
            repr([(one.name, one.value) for one in fields] + [rule]).encode()
        ).hexdigest()[:32]
        writable = self.book.calendar(event["calendar"]).writable
        return SharedItem(
            event["title"] or t("Untitled"), mark=f"{mark.uid} {mark.moment}"[:300], text=event["note"], facts=facts, fields=fields,
            version=version, modes=MODES if writable else (READ, COPY),
        )  # fmt: skip

    def change_shared(self, kind: str, item: str, values: Mapping[str, Any], version: str) -> None:
        with self.context.database.transaction():
            shown = self.shared_item(kind, item)
            if shown is None or shown.version != version:
                raise Problem(
                    "Somebody has just changed this event. Look at it again, and then change it.", status=409
                )
            old = self.book.detail(_number(item), "")
            new = {**{one.name: one.value for one in shown.fields}, **values}

            def at(day: str, time: str) -> str:
                return new[day] if new["all_day"] else f"{new[day]}T{new[time] or '09:00'}"

            self.book.save({
                "id": old["id"], "calendar": old["calendar"], "scope": ALL, "rule": old["rule"], "reminders": old["reminders"],
                "title": new["title"], "place": new["place"], "note": new["note"], "all_day": new["all_day"],
                "start": at("first", "begins"), "finish": at("last", "ends"), "moment": old["moment"] if old["single"] else "",
            })  # fmt: skip
        self._changed()
        self._send_changes()

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        event = self.book.one(_number(item))
        family = [replace(one, raw="", reminders=()) for one in self.book.of(event.calendar, event.uid)]
        needed = {one.zone for one in family}
        zones = {name: text for name, text in self.book.described(event.calendar).items() if name in needed}
        return Parcel({"events": family, "zones": zones})

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        uid = new_uid()
        with self.context.database.transaction():
            own = [one for one in self.book.calendars() if one.kind == "local" and one.writable]
            calendar = own[0] if own else self.book.add_calendar(t("My calendar"), COLOURS[0])
            if self.book.count(calendar.id) >= MAX_EVENTS:
                raise Problem(t("One calendar has room for {most} events.", most=number_text(MAX_EVENTS)))
            self.book.keep_zones(calendar.id, parcel.data["zones"])
            self.book.put(calendar.id, [replace(one, uid=uid) for one in parcel.data["events"]])
            kept = self.book.of(calendar.id, uid)[0]
        self._changed()
        return f"event/{kept.id}/{kept.name(kept.start)}".replace(":", "%3A")
