# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What somebody listened to: the mixes and the statistics that come from it. All of it stays in the own database."""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

from veil.addons.tunes.library import Library
from veil.addons.tunes.schema import MAX_DAYS
from veil.core.database import Database
from veil.core.i18n import N, number_text, t
from veil.core.measures import by_day

LONG = 240.0  # So many seconds, or half of a song, count as heard.
MAX_AT_ONCE = 6 * 3600.0
MIX = 60  # Songs of a mix.
ENOUGH = 5  # A smaller mix is not worth showing.
RECENT, FORGOTTEN = 14, 60  # Days.
TOP = 10
SPANS = {"week": 7, "month": 30, "year": 365, "all": 0}
MIXES = {
    "repeat": (N("On repeat"), N("What you hear most these days"), "repeat"),
    "often": (N("Most played"), N("Your favorites of all time"), "flame"),
    "new": (N("Recently added"), N("The newest songs in your folders"), "sparkles"),
    "again": (N("Forgotten gems"), N("You liked these, but did not hear them for a while"), "gem"),
    "surprise": (N("Surprise"), N("Another selection every day"), "shuffle"),
}


def length_text(seconds: float) -> str:
    """How long somebody listened, such as "3 h 20 min"."""
    minutes = round(seconds / 60)
    if minutes < 60:
        return t("{minutes} min", minutes=number_text(minutes))
    return t("{hours} h {minutes} min", hours=number_text(minutes // 60), minutes=minutes % 60)


class Listening:
    def __init__(self, database: Database, library: Library, clock: Callable[[], float] = time.time) -> None:
        self._database = database
        self._library = library
        self._clock = clock

    def today(self) -> date:
        return date.fromtimestamp(self._clock())

    # --- Writing down ---

    def heard(self, song: object, seconds: float) -> None:
        """Somebody listened to a song for so long."""
        row = self._library.row(song)
        seconds = min(max(0.0, seconds), MAX_AT_ONCE)
        if not seconds:
            return
        whole = seconds >= min(LONG, (row["seconds"] or LONG * 2) / 2)
        with self._database.transaction():
            self._database.write(
                "INSERT INTO tunes_days VALUES (?, ?, ?, ?) ON CONFLICT (day, song) DO UPDATE SET seconds = seconds + excluded.seconds, plays = plays + excluded.plays",
                self.today().isoformat(), row["id"], seconds, int(whole),
            )  # fmt: skip
            if whole:
                self._database.write("UPDATE tunes_songs SET plays = plays + 1, played = ? WHERE id = ?", self._clock(), row["id"])  # fmt: skip
            if self._database.read("SELECT COUNT(*) AS n FROM tunes_days")[0]["n"] > MAX_DAYS:
                self._database.write("DELETE FROM tunes_days WHERE day = (SELECT MIN(day) FROM tunes_days)")

    def forget(self) -> None:
        """Forget everything about what somebody listened to. Hearts and playlists stay."""
        with self._database.transaction():
            self._database.write("DELETE FROM tunes_days")
            self._database.write("DELETE FROM tunes_show_days")
            self._database.write("UPDATE tunes_songs SET plays = 0, played = 0 WHERE plays > 0")

    # --- Mixes ---

    def _find(self, where: str, order: str, *values: Any, limit: int = MIX) -> list[int]:
        here, folders = self._library.here()
        rows = self._database.read(f"SELECT s.id FROM tunes_songs s WHERE {here} AND {where} ORDER BY {order} LIMIT ?", *folders, *values, limit)  # noqa: S608 - fixed texts  # fmt: skip
        return [row["id"] for row in rows]

    def _shuffled(self, ids: Sequence[int], name: str) -> list[int]:
        """Mix them, but the same way for the whole day, so that nothing jumps around."""
        mixed = sorted(ids)
        random.Random(f"{self.today()}{name}").shuffle(mixed)  # noqa: S311 - nobody has to guess it
        return mixed

    def mix(self, name: str) -> list[int]:
        """Return the songs of a mix. The name comes from ``mixes``."""
        kind, _, of = name.partition(":")
        now = self._clock()
        if kind == "often":
            return self._find("s.plays > 0", "s.plays DESC, s.played DESC")
        if kind == "new":
            return self._find("1", "s.added DESC, s.id DESC")
        if kind == "again":
            ids = self._find("(s.loved > 0 OR s.plays >= 3) AND s.played < ? AND s.loved < ?", "s.plays DESC, s.id",
                             now - FORGOTTEN * 86400, now - FORGOTTEN * 86400, limit=MIX * 4)  # fmt: skip
            return self._shuffled(ids, name)[:MIX]
        if kind == "repeat":
            since = (self.today() - timedelta(days=RECENT)).isoformat()
            return self._find(
                "s.id IN (SELECT song FROM tunes_days WHERE day >= ? AND plays > 0)",
                "(SELECT SUM(d.plays) FROM tunes_days d WHERE d.song = s.id AND d.day >= ?) DESC, s.played DESC", since, since,
            )  # fmt: skip
        if kind == "surprise":
            return self._shuffled(self._find("1", "s.id", limit=200_000), name)[:MIX]
        if kind == "genre":
            return self._shuffled(self._find("s.genre = ?", "s.plays DESC, s.id", of, limit=MIX * 4), name)[
                :MIX
            ]
        if kind == "artist":  # Songs of the artist, and others of the same genres.
            own = self._find("s.artist_id = ?", "s.plays DESC, s.id", of, limit=MIX)
            near = self._find("s.artist_id <> ? AND s.genre IN (SELECT genre FROM tunes_songs WHERE artist_id = ? AND genre <> '')",
                              "s.plays DESC, s.id", of, of, limit=MIX * 4)  # fmt: skip
            return self._shuffled([*own[: MIX // 2], *self._shuffled(near, name)[: MIX - min(len(own), MIX // 2)]], name)  # fmt: skip
        return []

    def daily(self, measure: str, first: str, last: str) -> dict[date, float]:
        """Minutes of everything or of podcasts alone, or how many songs."""
        songs = "SELECT day, seconds / 60 AS n FROM tunes_days"
        shows = "SELECT day, seconds / 60 AS n FROM tunes_show_days"
        source = {
            "listened": f"{songs} UNION ALL {shows}",
            "shows": shows,
            "songs": "SELECT day, plays AS n FROM tunes_days",
        }[measure]
        rows = self._database.read(
            f"SELECT day, SUM(n) AS n FROM ({source}) WHERE day BETWEEN ? AND ? GROUP BY day",  # noqa: S608 - fixed texts
            first, last,
        )  # fmt: skip
        return by_day(rows)

    def different(self, first: str, last: str) -> int:
        return int(self._database.read("SELECT COUNT(DISTINCT song) AS n FROM tunes_days WHERE day BETWEEN ? AND ?", first, last)[0]["n"])  # fmt: skip

    def top(self, key: str, label: str, first: str, last: str, limit: int) -> list[dict[str, Any]]:
        """What was heard longest between two days. ``key`` and ``label`` are columns, and never come from a page."""
        rows = self._database.read(
            f"SELECT MAX({label}) AS name, SUM(d.seconds) AS seconds FROM tunes_days d JOIN tunes_songs s ON s.id = d.song"  # noqa: S608
            f" WHERE d.day BETWEEN ? AND ? AND {key} <> '' GROUP BY {key} ORDER BY seconds DESC, name LIMIT ?", first, last, limit,
        )  # fmt: skip
        return [dict(row) for row in rows]

    def _top(self, key: str, label: str, since: str, limit: int) -> list[dict[str, Any]]:
        rows = self._database.read(
            f"SELECT {key} AS id, MAX({label}) AS name, SUM(d.plays) AS plays, SUM(d.seconds) AS seconds,"  # noqa: S608 - fixed texts
            " MAX(CASE WHEN s.cover > 0 AND s.gone = 0 THEN s.id ELSE 0 END) AS cover, MAX(s.modified) AS modified, MAX(s.artist) AS artist"
            f" FROM tunes_days d JOIN tunes_songs s ON s.id = d.song WHERE d.day >= ? AND {key} <> '' GROUP BY {key} ORDER BY plays DESC, seconds DESC LIMIT ?",
            since, limit,
        )  # fmt: skip
        return [{"id": row["id"], "name": row["name"], "plays": row["plays"], "seconds": row["seconds"], "cover": row["cover"], "version": int(row["modified"]),
                 "artist": row["artist"]} for row in rows]  # fmt: skip

    def mixes(self) -> list[dict[str, Any]]:
        """Return the mixes that have enough songs, with what is needed to draw them."""
        since = (self.today() - timedelta(days=90)).isoformat()
        wanted = [(name, t(title), t(about), icon) for name, (title, about, icon) in MIXES.items()]
        for one in self._top("s.artist_id", "s.lead", since, 3):
            wanted.append((f"artist:{one['id']}", t("{name} and more", name=one["name"]), t("Because you hear a lot of it"), "mic-vocal"))  # fmt: skip
        for one in self._top("s.genre", "s.genre", since, 3):
            wanted.append((f"genre:{one['id']}", one["name"], t("A mix of this genre"), "tag"))
        found = []
        for name, title, about, icon in wanted:
            songs = self.mix(name)
            if len(songs) >= ENOUGH:
                covers = [{"id": song["id"], "version": song["version"]} for song in self._library.describe(songs[:20]) if song["cover"]]  # fmt: skip
                found.append({"id": name, "name": title, "about": about, "icon": icon, "songs": len(songs), "covers": covers[:4]})  # fmt: skip
        return found

    def lately(self, limit: int = 12) -> list[dict[str, Any]]:
        """The albums that somebody heard last."""
        here, folders = self._library.here()
        rows = self._database.read(
            f"SELECT s.album_id AS id, MAX(s.album) AS name, MAX(s.lead) AS artist, MAX(CASE WHEN s.cover > 0 THEN s.id ELSE 0 END) AS cover,"  # noqa: S608 - fixed texts
            f" MAX(s.modified) AS modified FROM tunes_songs s WHERE {here} AND s.album_id <> '' AND s.played > 0 GROUP BY s.album_id ORDER BY MAX(s.played) DESC LIMIT ?",
            *folders, limit,
        )  # fmt: skip
        return [{"id": row["id"], "name": row["name"], "artist": row["artist"], "cover": row["cover"], "version": int(row["modified"])} for row in rows]  # fmt: skip

    def last_song(self) -> tuple[dict[str, Any] | None, float]:
        """The song that somebody heard last, and when that was."""
        here, folders = self._library.here()
        rows = self._database.read(f"SELECT s.id, s.played FROM tunes_songs s WHERE {here} AND s.played > 0 ORDER BY s.played DESC LIMIT 1", *folders)  # noqa: S608 - fixed texts  # fmt: skip
        return (self._library.describe([rows[0]["id"]])[0], rows[0]["played"]) if rows else (None, 0.0)

    # --- Statistics ---

    def streak(self) -> int:
        """On how many days in a row somebody listened. Today only counts once there is something."""
        days = {row["day"] for row in self._database.read("SELECT day FROM tunes_days UNION SELECT day FROM tunes_show_days")}  # fmt: skip
        day, count = self.today(), 0
        if day.isoformat() not in days:
            day -= timedelta(days=1)
        while day.isoformat() in days:
            count, day = count + 1, day - timedelta(days=1)
        return count

    def _sums(self, since: str) -> dict[str, float]:
        rows = self._database.read("SELECT day, SUM(seconds) AS seconds FROM (SELECT day, seconds FROM tunes_days UNION ALL SELECT day, seconds FROM tunes_show_days)"
                                   " WHERE day >= ? GROUP BY day", since)  # fmt: skip
        return {row["day"]: row["seconds"] for row in rows}

    def statistics(self, span: str) -> dict[str, Any]:
        days = SPANS.get(span, SPANS["month"])
        today = self.today()
        since = (today - timedelta(days=days - 1)).isoformat() if days else ""
        sums = self._sums(since)
        if 0 < days <= 31:
            points = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
            columns = [{"name": day, "seconds": sums.get(day, 0)} for day in points]
        else:  # Months: the last 12, or all that there are, up to 36.
            first = min(sums, default=today.isoformat())[:7]
            months: list[str] = []
            year, month = today.year, today.month
            while len(months) < (12 if days else 36) and (days or f"{year:04}-{month:02}" >= first):
                months.append(f"{year:04}-{month:02}")
                year, month = (year, month - 1) if month > 1 else (year - 1, 12)
            by_month: dict[str, float] = {}
            for day, seconds in sums.items():
                by_month[day[:7]] = by_month.get(day[:7], 0) + seconds
            columns = [{"name": name, "seconds": by_month.get(name, 0)} for name in reversed(months)]
        plays = self._database.read("SELECT COALESCE(SUM(plays), 0) AS plays, COUNT(DISTINCT song) AS songs FROM tunes_days WHERE day >= ?", since)[0]  # fmt: skip
        shows = self._database.read("SELECT w.id, w.title AS name, SUM(d.seconds) AS seconds FROM tunes_show_days d JOIN tunes_shows w ON w.id = d.show"
                                    " WHERE d.day >= ? GROUP BY w.id ORDER BY seconds DESC LIMIT ?", since, TOP)  # fmt: skip
        count, size, length = self._library.size()
        return {
            "seconds": sum(sums.values()), "plays": plays["plays"], "different": plays["songs"], "streak": self.streak(), "days": len(sums),
            "columns": columns, "library": {"songs": count, "size": size, "seconds": length},
            "songs": self._top("s.id", "s.title", since, TOP), "artists": self._top("s.artist_id", "s.lead", since, TOP),
            "albums": self._top("s.album_id", "s.album", since, TOP), "genres": self._top("s.genre", "s.genre", since, TOP),
            "shows": [dict(row) for row in shows],
        }  # fmt: skip
