# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What people show each other on purpose: one note, one album, one deck.

Everything still belongs to whoever gives it, and stays in the giver's own database. Nobody else ever opens that one. Somebody who got
something asks for it by the id of the share, and Veil looks up in ``shares`` what it is about. So an id of a note or of
a file never comes from the other person, and without a row there is no way in. Every request asks the table again,
which is why taking something back works at once.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import N, number_text, t
from veil.core.notifications.notes import Topic

if TYPE_CHECKING:
    from veil.core.contract import Addon
    from veil.core.household.people import People, Profile
    from veil.core.inputs import OfferedFile
    from veil.core.jobs import Job
    from veil.core.stands import Stand

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE shares (id TEXT PRIMARY KEY, giver TEXT NOT NULL REFERENCES profiles (id) ON DELETE CASCADE,"
     " receiver TEXT NOT NULL REFERENCES profiles (id) ON DELETE CASCADE, addon TEXT NOT NULL, kind TEXT NOT NULL,"
     " item TEXT NOT NULL, mark TEXT NOT NULL, title TEXT NOT NULL, mode TEXT NOT NULL CHECK (mode IN ('read', 'copy', 'change')),"
     " accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)), created REAL NOT NULL, CHECK (giver <> receiver),"
     " UNIQUE (giver, receiver, addon, kind, item)) WITHOUT ROWID",
     "CREATE INDEX shares_by_receiver ON shares (receiver)"),
)  # fmt: skip
OWNER = "sharing"  # Whose jobs the copies are.
KEEP = "keep"
READ, COPY, CHANGE = MODES = ("read", "copy", "change")  # Each one also allows what the ones before it do.
MAX_GIVEN = 500  # By one person.
MAX_WAITING = 50  # For one person, from one other person.
MAX_ITEM, MAX_TITLE = 200, 200
MAX_LISTED = 500  # Files or pairs of one shared thing. The page says that there are more.
TOPIC = Topic("shares", N("Shared with you"), N("When somebody who uses this Veil wants to show you something."))  # fmt: skip
_GONE = N("This is not shared with you any more.")
_AWAY = N("This cannot be opened at the moment. Ask the person who shared it.")
_NO_ITEM = N("This is not there any more.")


@dataclass(frozen=True)
class Shareable:
    """A kind of thing that an addon lets people share, and how far that can go.

    With ``whole``, a copy goes into the same addon of the other person, see ``Addon.pack_shared``. Otherwise only its files can be used.
    """

    kind: str
    modes: tuple[str, ...] = (READ, COPY)
    whole: bool = False


@dataclass(frozen=True)
class SharedFile:
    """``id`` is only known inside of the shared thing. ``kind`` is one of ``media_types.py``."""

    id: str
    name: str
    kind: str
    size: int
    small: bool = False  # Whether there is a small picture of it.
    inside: bool = False  # It appears in the text, and in no list.


@dataclass(frozen=True)
class SharedField:
    """Something that people can change together. ``kind`` is "text", "long", "day", "time" or "switch"."""

    name: str
    label: str
    value: str | bool
    kind: str = "text"
    most: int = 200


@dataclass(frozen=True)
class SharedItem:
    """How a shared thing looks. Every addon says it in the same words, so one page can show all of them.

    ``mark`` stays the same as long as it is the same thing. If it differs, the id belongs to something new, and nothing is shown.
    ``version`` is given back with a change, so that nobody overwrites what somebody else has just written. ``modes`` says what is
    possible with this one, if that is less than usual.
    """

    title: str
    mark: str
    detail: str = ""
    text: str = ""  # Markdown.
    files: Sequence[SharedFile] = ()
    facts: Sequence[tuple[str, str]] = ()
    pairs: Sequence[tuple[str, str]] = ()  # Such as both sides of a card.
    more: int = 0  # How much of it is not in these lists.
    fields: Sequence[SharedField] = ()
    version: str = ""
    modes: tuple[str, ...] = MODES


@dataclass(frozen=True)
class Parcel:
    """A copy on its way to somebody else. The same addon unpacks it there. ``files`` lie in the folder of the job."""

    data: Mapping[str, Any] = field(default_factory=dict)
    files: Mapping[str, Path] = field(default_factory=dict)


@dataclass(frozen=True)
class Share:
    id: str
    giver: str
    receiver: str
    addon: str
    kind: str
    item: str
    mark: str
    title: str
    mode: str
    accepted: bool
    created: float

    def allows(self, mode: str) -> bool:
        return MODES.index(self.mode) >= MODES.index(mode)


# Opens the data of somebody and keeps it open. It gives an addon of this person, or nothing if it is switched off.
Visit = Callable[[str, str], "AbstractContextManager[Stand | None]"]


class Sharing:
    """All methods may be called by any thread. Whoever calls them says who is asking, and that has to come from the session."""

    def __init__(
        self,
        database: Database,
        people: People,
        visit: Visit,
        tell: Callable[[str, dict[str, Any]], None],
        invited: Callable[[Share, str], None],
        settled: Callable[[Share], None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``tell`` reaches the open pages of a person. ``invited`` hears of a new offer and who makes it, and ``settled`` when nobody
        has to answer it any more."""
        self._database = database
        self._people = people
        self._visit = visit
        self._tell = tell
        self._invited = invited
        self._settled = settled
        self._clock = clock
        self._seen: frozenset[tuple[str, str]] = frozenset()
        self._look()

    # --- Rows ---

    def _rows(self, condition: str, *values: Any) -> list[Share]:
        query = f"SELECT * FROM shares WHERE {condition} ORDER BY created DESC, id"  # noqa: S608 - fixed texts
        rows = self._database.read(query, *values)
        return [Share(**{**dict(row), "accepted": bool(row["accepted"])}) for row in rows]

    def _count(self, condition: str, *values: Any) -> int:
        rows = self._database.read(f"SELECT COUNT(*) AS n FROM shares WHERE {condition}", *values)  # noqa: S608 - fixed texts
        return int(rows[0]["n"])

    def _look(self) -> None:
        """Remember whose addons somebody else can see, so that all other changes there cost nothing."""
        rows = self._database.read("SELECT DISTINCT giver, addon FROM shares WHERE accepted = 1")
        self._seen = frozenset((row["giver"], row["addon"]) for row in rows)

    def _given(self, share_id: str, receiver: str) -> Share:
        found = self._rows("id = ? AND receiver = ?", share_id, receiver)
        if not found:
            raise Problem(_GONE, status=404)
        return found[0]

    def _forget(self, shares: Collection[Share]) -> None:
        with self._database.transaction():
            for share in shares:
                self._database.write("DELETE FROM shares WHERE id = ?", share.id)
        self._look()
        for person in {name for share in shares for name in (share.giver, share.receiver)}:
            self._tell(person, {})
        for share in shares:
            if not share.accepted:
                self._settled(share)

    # --- Giving ---

    def _offered(self, giver: str, addon_id: str, kind: str, item: str) -> tuple[SharedItem, tuple[str, ...]]:  # fmt: skip
        """Look at something of the giver, and at what others may do with it at most."""
        if not 0 < len(item) <= MAX_ITEM:
            raise Problem(_NO_ITEM, status=404)
        with self._visit(giver, addon_id) as stand:
            kinds = {one.kind: one for one in stand.about.shares} if stand else {}
            if stand is None or kind not in kinds:
                raise Problem("This cannot be shared.")
            with stand.using() as addon:
                shown = addon.shared_item(kind, item)
        if shown is None:
            raise Problem(_NO_ITEM, status=404)
        return shown, tuple(mode for mode in kinds[kind].modes if mode in shown.modes)

    def choices(self, giver: str, addon_id: str, kind: str, item: str) -> dict[str, Any]:
        """What the dialog needs in which somebody chooses who gets something."""
        _, modes = self._offered(giver, addon_id, kind, item)
        who = self._who()
        rows = self._rows("giver = ? AND addon = ? AND kind = ? AND item = ?", giver, addon_id, kind, item)
        return {
            "modes": modes, "given": [self._public(share, who[share.receiver]) for share in rows],
            "people": [profile.public() for profile in who.values() if profile.active and profile.id != giver],
        }  # fmt: skip

    def arrange(self, giver: str, addon_id: str, kind: str, item: str, wanted: object) -> None:
        """Say what each person may do with something. An empty mode takes it back. Nobody sees it before they have accepted it."""
        others = {profile.id for profile in self._people.all() if profile.id != giver}
        if not isinstance(wanted, dict) or not wanted or not set(wanted) <= others:
            raise Problem("Choose who should get this.")
        shown, modes = self._offered(giver, addon_id, kind, item)
        if any(mode not in ("", *modes) for mode in wanted.values()):
            raise Problem("Choose what the other person may do.")
        title, fresh, ended = shown.title[:MAX_TITLE], [], []
        with self._database.transaction():
            rows = self._rows("giver = ? AND addon = ? AND kind = ? AND item = ?", giver, addon_id, kind, item)  # fmt: skip
            known = {share.receiver: share for share in rows}
            for receiver, mode in wanted.items():
                share = known.get(receiver)
                if not mode:
                    ended += [share] if share else []
                elif share and share.mark == shown.mark:
                    self._database.write("UPDATE shares SET mode = ?, title = ? WHERE id = ?", mode, title, share.id)  # fmt: skip
                else:
                    if self._count("giver = ? AND receiver = ? AND accepted = 0", giver, receiver) >= MAX_WAITING:  # fmt: skip
                        raise Problem("Too much is waiting for an answer there already. Try again later.", status=429)  # fmt: skip
                    new = Share(secrets.token_hex(16), giver, receiver, addon_id, kind, item, shown.mark, title, mode, False, self._clock())  # fmt: skip
                    marks = ", ".join("?" * len(vars(new)))
                    self._database.write(f"INSERT OR REPLACE INTO shares ({', '.join(vars(new))}) VALUES ({marks})", *vars(new).values())  # noqa: S608 - fixed names  # fmt: skip
                    fresh.append(new)
            if self._count("giver = ?", giver) - len(ended) > MAX_GIVEN:
                raise Problem(t("You can share up to {most} things. Stop sharing some of them first.", most=number_text(MAX_GIVEN)))  # fmt: skip
        self._forget(ended)
        self._look()
        for person in {giver, *wanted}:
            self._tell(person, {})
        for share in fresh:
            self._invited(share, self._people.get(giver).name)

    def end(self, giver: str, share_id: str) -> None:
        """Take something back. The next request of the other person already gets nothing."""
        found = self._rows("id = ? AND giver = ?", share_id, giver)
        if not found:
            raise Problem("This is not shared any more.", status=404)
        self._forget(found)

    # --- Getting ---

    def answer(self, receiver: str, share_id: str, accept: bool) -> None:
        """Take what somebody offers, or say no. Saying no later means to put it away again."""
        share = self._given(share_id, receiver)
        if not accept:
            self._forget([share])
            return
        self._database.write("UPDATE shares SET accepted = 1 WHERE id = ?", share.id)
        self._look()
        for person in (share.giver, receiver):
            self._tell(person, {})
        self._settled(share)

    @contextmanager
    def opened(self, receiver: str, share_id: str, mode: str = READ) -> Iterator[tuple[Share, Addon, SharedItem]]:  # fmt: skip
        """Go to a shared thing in the name of its giver. This is the only way to it."""
        share = self._given(share_id, receiver)
        if not share.accepted:
            raise Problem("Accept it first. Then you can open it.", status=403)
        if not share.allows(mode):
            raise Problem("The person who shared this only lets you look at it.", status=403)
        if not self._people.get(share.giver).active:
            raise Problem(_AWAY, status=409)
        with self._visit(share.giver, share.addon) as stand:
            if stand is None or all(one.kind != share.kind for one in stand.about.shares):
                raise Problem(_AWAY, status=409)
            with stand.using() as addon:
                shown = addon.shared_item(share.kind, share.item)
                if shown is None or shown.mark != share.mark:
                    self._forget([share])
                    raise Problem(_GONE, status=404)
                if MODES.index(mode) > max(map(MODES.index, shown.modes)):
                    raise Problem("The person who shared this only lets you look at it.", status=403)
                yield share, addon, shown

    def show(self, receiver: str, share_id: str) -> dict[str, Any]:
        """What the page of a shared thing shows."""
        with self.opened(receiver, share_id) as (share, addon, shown):
            whole = any(one.kind == share.kind and one.whole for one in addon.shares)
        change = share.allows(CHANGE) and CHANGE in shown.modes
        return {
            "share": {**self._public(share, self._who()[share.giver]), "item": "", "title": shown.title[:MAX_TITLE]},
            "title": shown.title, "detail": shown.detail, "text": shown.text, "facts": shown.facts, "pairs": shown.pairs, "more": shown.more,
            "files": [vars(file) for file in shown.files], "whole": whole and share.allows(COPY),
            "version": shown.version if change else "", "fields": [vars(one) for one in shown.fields] if change else [],
        }  # fmt: skip

    def file(self, receiver: str, share_id: str, file_id: str, mode: str = READ, *, small: bool = False) -> OfferedFile:  # fmt: skip
        """A file of a shared thing. Only those that the thing itself names can be asked for."""
        with self.opened(receiver, share_id, mode) as (share, addon, shown):
            known = next((file for file in shown.files if file.id == file_id), None)
            found = addon.shared_file(share.kind, share.item, file_id, small=small) if known and (known.small or not small) else None  # fmt: skip
        if found is None:
            raise Problem("The file no longer exists.", status=404)
        return found

    def locate(self, receiver: str, name: str) -> OfferedFile | None:
        """A shared file for another addon of the receiver, see ``InputFiles``."""
        share_id, _, file_id = name.partition("/")
        return self.file(receiver, share_id, file_id, COPY)

    def change(self, receiver: str, share_id: str, values: object, version: str) -> None:
        with self.opened(receiver, share_id, CHANGE) as (share, addon, shown):
            fields = {one.name: one for one in shown.fields}
            if not isinstance(values, dict) or not values or not set(values) <= set(fields):
                raise Problem("Veil could not read this request.")
            for name, value in values.items():
                if not isinstance(value, bool if fields[name].kind == "switch" else str):
                    raise Problem("Veil could not read this request.")
                if isinstance(value, str) and len(value) > fields[name].most:
                    raise Problem(t("“{name}” can have up to {most} characters.", name=fields[name].label, most=number_text(fields[name].most)))  # fmt: skip
            addon.change_shared(share.kind, share.item, values, version)

    def check_copy(self, receiver: str, share_id: str) -> str:
        """Say what is going to be copied, before a job for it begins."""
        with self.opened(receiver, share_id, COPY) as (_, _, shown):
            return shown.title[:MAX_TITLE]

    def copy(self, receiver: str, share_id: str, job: Job) -> dict[str, Any]:
        """Make an own copy. The space of the giver is left again before that of the receiver is changed."""
        with self.opened(receiver, share_id, COPY) as (share, addon, _):
            if not any(one.kind == share.kind and one.whole for one in addon.shares):
                raise Problem("This cannot be copied as a whole.")
            name = addon.name
            parcel = addon.pack_shared(job, share.kind, share.item)
        job.check()
        with self._visit(receiver, share.addon) as stand:
            if stand is None:
                raise Problem(t("Switch on {name} in the settings first. The copy goes there.", name=name))
            with stand.using() as own:
                return {"addon": share.addon, "path": own.unpack_shared(job, parcel)}

    # --- For the pages ---

    def _who(self) -> dict[str, Profile]:
        return {profile.id: profile for profile in self._people.all()}

    def _public(self, share: Share, other: Profile) -> dict[str, Any]:
        return {"id": share.id, "addon": share.addon, "kind": share.kind, "item": share.item, "title": share.title, "mode": share.mode,
                "accepted": share.accepted, "created": share.created, "who": other.public()}  # fmt: skip

    def of(self, person: str) -> dict[str, Any]:
        """Everything that somebody got or gave. Whoever got something does not learn which id it has at home."""
        who = self._who()
        return {
            "got": [{**self._public(share, who[share.giver]), "item": ""} for share in self._rows("receiver = ?", person)],
            "given": [self._public(share, who[share.receiver]) for share in self._rows("giver = ?", person)],
        }  # fmt: skip

    # --- What happens elsewhere ---

    def changed(self, giver: str, addon_id: str) -> None:
        """Something in an addon has changed. Pages that show a shared thing of it ask again."""
        if (giver, addon_id) in self._seen:
            for share in self._rows("giver = ? AND addon = ? AND accepted = 1", giver, addon_id):
                self._tell(share.receiver, {"id": share.id})

    def forget_giver(self, giver: str) -> None:
        """The data of somebody came from a backup. The same ids may mean something else there."""
        if found := self._rows("giver = ?", giver):
            self._forget(found)
