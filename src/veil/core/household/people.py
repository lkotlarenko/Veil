# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The profiles of a household: who there is, how they log in, and which folders the owner opened for them.

There is exactly one owner. Members get a code from the owner, with which they choose an own password. The owner never
learns it. Everything else that a person has is in the person's own database, see ``veil/space.py``.
"""

from __future__ import annotations

import json
import secrets
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.database import Database, Migration
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.security.auth import fits_password, is_password_record, password_record
from veil.security.paths import Grant

MIGRATIONS: tuple[Migration, ...] = (
    ("CREATE TABLE profiles (id TEXT PRIMARY KEY, name TEXT NOT NULL, colour TEXT NOT NULL,"
     " role TEXT NOT NULL CHECK (role IN ('owner', 'member')), active INTEGER NOT NULL CHECK (active IN (0, 1)),"
     " password TEXT NOT NULL, created REAL NOT NULL) WITHOUT ROWID",
     "CREATE UNIQUE INDEX one_owner ON profiles (role) WHERE role = 'owner'",
     "CREATE TABLE invitations (profile TEXT PRIMARY KEY REFERENCES profiles (id) ON DELETE CASCADE, code TEXT NOT NULL,"
     " until REAL NOT NULL, wrong INTEGER NOT NULL) WITHOUT ROWID",
     "CREATE TABLE grants (profile TEXT NOT NULL REFERENCES profiles (id) ON DELETE CASCADE, addon TEXT NOT NULL,"
     " path TEXT NOT NULL, may_change INTEGER NOT NULL CHECK (may_change IN (0, 1)),"
     " PRIMARY KEY (profile, addon, path)) WITHOUT ROWID"),
    # Who rests, and when they have something to do again. Everybody else is opened when Veil starts.
    ("CREATE TABLE resting (profile TEXT PRIMARY KEY REFERENCES profiles (id) ON DELETE CASCADE, at REAL) WITHOUT ROWID",
     # When somebody has to look after what an addon keeps for everybody.
     "CREATE TABLE common_times (addon TEXT PRIMARY KEY, at REAL NOT NULL) WITHOUT ROWID"),
    ("CREATE TABLE pictures (profile TEXT PRIMARY KEY REFERENCES profiles (id) ON DELETE CASCADE, version TEXT NOT NULL,"
     " data BLOB NOT NULL) WITHOUT ROWID",),
)  # fmt: skip
OWNER, MEMBER = "owner", "member"
# The names of colours in tokens.css, where each one is readable in every theme.
COLOURS = ("teal", "blue", "purple", "pink", "red", "orange", "yellow", "green", "gray")
MAX_PEOPLE = 12
MAX_NAME = 40
MAX_GRANTS = 64
INVITED = 24 * 3600.0  # Seconds in which somebody can use the code of an invitation.
MAX_WRONG = 10
_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # No characters that look alike.
_PEOPLE = (
    "SELECT profiles.*, pictures.version FROM profiles LEFT JOIN pictures ON pictures.profile = profiles.id"
)
NO_PROFILE = N("This profile does not exist any more.")


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    colour: str
    role: str
    active: bool
    has_password: bool
    picture: str = ""  # Changes with the picture. Empty without one.

    @property
    def is_owner(self) -> bool:
        return self.role == OWNER

    def public(self) -> dict[str, Any]:
        """What people see of each other. Before somebody logs in, there are no pictures, see ``get_session``."""
        return {
            "id": self.id,
            "name": self.name,
            "colour": self.colour,
            "owner": self.is_owner,
            "picture": self.picture,
        }


def clean_name(value: object) -> str:
    if not isinstance(value, str):
        raise Problem("Type a name.")
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise Problem(t("Type a name with up to {most} characters.", most=MAX_NAME))
    return name


def _folded(name: str) -> str:
    """Two names that look the same are the same."""
    return unicodedata.normalize("NFKC", name).casefold()


class People:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._clock = clock
        if not database.read("SELECT 1 FROM profiles WHERE role = 'owner'"):
            self._add(t("Owner"), "teal", OWNER)

    def _add(self, name: str, colour: str, role: str) -> str:
        profile_id = secrets.token_hex(16)
        self._database.write(
            "INSERT INTO profiles VALUES (?, ?, ?, ?, 1, '', ?)",
            profile_id,
            name,
            colour,
            role,
            self._clock(),
        )
        return profile_id

    # --- Who there is ---

    @staticmethod
    def _profile(row: Any) -> Profile:
        return Profile(
            row["id"],
            row["name"],
            row["colour"],
            row["role"],
            bool(row["active"]),
            bool(row["password"]),
            row["version"] or "",
        )

    def all(self) -> list[Profile]:
        """Everybody, the owner first."""
        rows = self._database.read(f"{_PEOPLE} ORDER BY role = 'owner' DESC, created, id")
        return [self._profile(row) for row in rows]

    @property
    def owner(self) -> Profile:
        return self.all()[0]

    def get(self, profile_id: str) -> Profile:
        rows = self._database.read(f"{_PEOPLE} WHERE id = ?", profile_id)
        if not rows:
            raise Problem(NO_PROFILE, status=404)
        return self._profile(rows[0])

    def _member(self, profile_id: str) -> Profile:
        profile = self.get(profile_id)
        if profile.is_owner:
            raise Problem("This is not possible for the owner of this Veil.", status=409)
        return profile

    def is_taken(self, name: str, but: str = "") -> bool:
        """Whether somebody else has this name, or one that looks the same."""
        return any(_folded(other.name) == _folded(name) for other in self.all() if other.id != but)

    # --- What the owner decides ---

    def _check(self, name: object, colour: object, but: str = "") -> tuple[str, str]:
        clean = clean_name(name)
        if self.is_taken(clean, but):
            raise Problem("Somebody has this name already. Choose another one, so that nobody mixes them up.")
        if colour not in COLOURS:
            raise Problem("Choose one of the colours.")
        return clean, str(colour)

    def create(self, name: object, colour: object) -> Profile:
        """Add a member, who cannot log in before an invitation."""
        with self._database.transaction():
            clean = self._check(name, colour)
            if len(self.all()) >= MAX_PEOPLE:
                raise Problem(t("Veil can hold up to {most} profiles. Delete one first.", most=MAX_PEOPLE))
            return self.get(self._add(*clean, MEMBER))

    def admit(self, profile_id: str, name: str, colour: str, active: bool) -> None:
        """Add a member from a backup. Nobody can log in there before the owner makes a code."""
        self._database.write(
            "INSERT INTO profiles VALUES (?, ?, ?, ?, ?, '', ?)",
            profile_id, name, colour, MEMBER, active, self._clock(),
        )  # fmt: skip

    def change(self, profile_id: str, name: object, colour: object) -> None:
        with self._database.transaction():
            clean = self._check(name, colour, self.get(profile_id).id)
            self._database.write("UPDATE profiles SET name = ?, colour = ? WHERE id = ?", *clean, profile_id)

    def picture(self, profile_id: str, version: str) -> bytes | None:
        rows = self._database.read(
            "SELECT data FROM pictures WHERE profile = ? AND version = ?", profile_id, version
        )
        return bytes(rows[0]["data"]) if rows else None

    def set_picture(self, profile_id: str, data: bytes) -> None:
        """``data`` comes from ``portraits.py``. Without any, there is no picture."""
        with self._database.transaction():
            self._database.write("DELETE FROM pictures WHERE profile = ?", self.get(profile_id).id)
            if data:
                self._database.write(
                    "INSERT INTO pictures VALUES (?, ?, ?)", profile_id, secrets.token_hex(8), data
                )

    def switch(self, profile_id: str, active: bool) -> None:
        """Let a member in, or keep them out. Their data stays."""
        self._database.write(
            "UPDATE profiles SET active = ? WHERE id = ?", active, self._member(profile_id).id
        )

    def delete(self, profile_id: str) -> None:
        self._database.write("DELETE FROM profiles WHERE id = ?", self._member(profile_id).id)
        self._database.scrub()

    # --- Logging in ---

    def invite(self, profile_id: str) -> str:
        """Return a new code with which a member chooses a password. An earlier password and code stop working."""
        profile = self._member(profile_id)
        code = "".join(secrets.choice(_LETTERS) for _ in range(10))
        with self._database.transaction():
            self._database.write("UPDATE profiles SET password = '' WHERE id = ?", profile.id)
            self._database.write(
                "INSERT OR REPLACE INTO invitations VALUES (?, ?, ?, 0)",
                profile.id, json.dumps(password_record(code)), self._clock() + INVITED,
            )  # fmt: skip
        return f"{code[:5]}-{code[5:]}"

    def invited(self, profile_id: str) -> bool:
        """Whether a code waits to be used."""
        return bool(
            self._database.read(
                "SELECT 1 FROM invitations WHERE profile = ? AND until > ? AND wrong < ?",
                profile_id, self._clock(), MAX_WRONG,
            )
        )  # fmt: skip

    def accept(self, profile_id: str, code: str, password: str) -> bool:
        """Use an invitation once, and set the password that the member chose."""
        rows = self._database.read("SELECT * FROM invitations WHERE profile = ?", profile_id)
        record = json.loads(rows[0]["code"]) if rows and self.invited(profile_id) else None
        given = "".join(letter for letter in code.upper()[:100] if letter.isalnum())
        if not fits_password(record, given):
            self._database.write("UPDATE invitations SET wrong = wrong + 1 WHERE profile = ?", profile_id)
            return False
        with self._database.transaction():
            # Two devices may arrive with the same code at the same moment.
            if not self._database.write("DELETE FROM invitations WHERE profile = ? AND code = ?", profile_id, rows[0]["code"]):  # fmt: skip
                return False
            self._write_password(profile_id, password)
        return True

    def _write_password(self, profile_id: str, password: str) -> None:
        self._database.write(
            "UPDATE profiles SET password = ? WHERE id = ? AND role = 'member'",
            json.dumps(password_record(password)), profile_id,
        )  # fmt: skip

    def set_password(self, profile_id: str, password: str) -> None:
        self._write_password(self._member(profile_id).id, password)

    def fits(self, profile_id: str, password: str) -> bool:
        """Check the password of a member. It takes just as long for somebody who does not exist."""
        rows = self._database.read(
            "SELECT password FROM profiles WHERE id = ? AND role = 'member'", profile_id
        )
        try:
            record = json.loads(rows[0]["password"]) if rows else None
        except ValueError:
            record = None
        return fits_password(record if is_password_record(record) else None, password)

    # --- Folders ---

    def grants(self, profile_id: str) -> list[Grant]:
        rows = self._database.read("SELECT * FROM grants WHERE profile = ? ORDER BY addon, path", profile_id)
        return [Grant(row["addon"], Path(row["path"]), bool(row["may_change"])) for row in rows]

    def set_grants(self, profile_id: str, grants: Sequence[Grant]) -> None:
        """Open exactly these folders for a member, and take away all others."""
        self._member(profile_id)
        if len(grants) > MAX_GRANTS:
            raise Problem("These are too many folders for one profile.")
        self.bring_grants(profile_id, [(grant.addon, str(grant.folder), grant.change) for grant in grants])

    def bring_grants(self, profile_id: str, grants: Sequence[Sequence[Any]]) -> None:
        """The same with grants from a backup, whose folders may be missing on this computer."""
        with self._database.transaction():
            self._database.write("DELETE FROM grants WHERE profile = ?", profile_id)
            for grant in grants:
                self._database.write("INSERT OR REPLACE INTO grants VALUES (?, ?, ?, ?)", profile_id, *grant)
