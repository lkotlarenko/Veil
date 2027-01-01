# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Podcasts that somebody follows. Veil only asks their servers when somebody opens, hears or loads something."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

from veil.addons.tunes.rss import BadFeed, Episode, Show, read_chapters, read_show, web_address
from veil.addons.tunes.schema import MAX_EPISODES, MAX_SHOWS
from veil.addons.tunes.tags import Tags
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room, save_new
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import N, many, t
from veil.core.job import DISK_RESERVE, Job
from veil.core.media_types import AUDIO, picture_type
from veil.core.routes import Call, FileReply, Reply, StreamReply
from veil.security.files import private_folder
from veil.security.outbound import OutboundError, OutboundResponse

MAX_FEED = 24 * 1024**2
MAX_SIDE = 2 * 1024**2  # A list of chapters.
MAX_PICTURE = 16 * 1024**2
MAX_FILE = 4 * 1024**3
MAX_STREAM = 4 * 1024**3
FEED_TIME = 25.0
CHECK_AFTER = 3600.0  # Seconds between two looks that nobody asked for.
PAGE = 100
NEARLY_OVER = 30.0  # An episode with less than so many seconds left was heard to its end.
SPEEDS = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5)
_FEED_LINK = re.compile(rb"<link\b[^>]{0,2000}>", re.IGNORECASE)
_FEED_TYPE = re.compile(rb"type\s*=\s*[\"']?application/(?:rss|atom)\+xml", re.IGNORECASE)
_HREF = re.compile(rb"href\s*=\s*(?:\"([^\"]{1,2000})\"|'([^']{1,2000})')", re.IGNORECASE)
_CONTENT_RANGE = re.compile(r"bytes \d{1,15}-\d{1,15}/(?:\d{1,15}|\*)")
NO_PODCAST = N(
    "Veil found no podcast at this address. Look for a link named RSS or Feed on the page of the podcast."
)
GONE = N("This episode is no longer available.")
VIDEO = "video/mp4"


def media_type(mime: str, address: str) -> str:
    """How the browser should play an episode. Whatever the server says, it is never a page."""
    ending = PurePosixPath(urllib.parse.urlsplit(address).path).suffix.lower()
    if mime == VIDEO or (not mime.startswith("audio/") and ending in {".mp4", ".m4v"}):
        return VIDEO
    known = {"audio/mp3": "audio/mpeg", "audio/x-m4a": "audio/mp4", "audio/m4a": "audio/mp4", "audio/x-wav": "audio/wav", "audio/opus": "audio/ogg"}  # fmt: skip
    mime = known.get(mime, mime)
    return mime if mime in AUDIO.values() else AUDIO.get(ending, "audio/mpeg")


def ending_of(mime: str) -> str:
    return next((ending for ending, name in AUDIO.items() if name == mime), ".mp4")


def feed_in_page(data: bytes, base: str) -> str:
    """The address of the feed that a web page names."""
    for link in _FEED_LINK.findall(data[: 2 * 1024**2])[:200]:
        found = _HREF.search(link) if _FEED_TYPE.search(link) else None
        if found:
            return web_address((found[1] or found[2]).decode("utf-8", "replace").replace("&amp;", "&"), base)
    return ""


class Podcasts:
    def __init__(self, context: AddonContext, tags: Tags, clock: Callable[[], float] = time.time) -> None:
        self._context = context
        self._database = context.database
        self._tags = tags
        self._clock = clock

    # --- The internet ---

    @contextmanager
    def _open(self, address: str, limit: int, seconds: float, job: Job | None = None, headers: Mapping[str, str] | None = None) -> Iterator[OutboundResponse]:  # fmt: skip
        try:
            response = self._context.outbound.open(
                address, headers=headers or {}, allow=lambda url: url.startswith("https://"), max_bytes=limit, idle_timeout=20.0, total_timeout=seconds,
            )  # fmt: skip
        except OutboundError as exc:
            if job:
                job.check()
            raise Problem(str(exc), status=502) from exc
        withdraw = job.on_stop(response.abort) if job else lambda: None
        try:
            if not 200 <= response.status < 300:
                if response.status in {404, 410}:
                    raise Problem("The server of this podcast does not have this any more.", status=502)
                raise Problem(t("The server of this podcast could not answer (status {status}). Please try again later.", status=response.status), status=502)  # fmt: skip
            yield response
        except OutboundError as exc:
            if job:
                job.check()
            raise Problem(str(exc), status=502) from exc
        finally:
            withdraw()
            response.close()

    def _load(self, address: str, job: Job | None = None) -> tuple[Show, str]:
        """Read a feed. If this is the web page of a podcast, look there for its feed."""
        for again in (True, False):
            with self._open(address, MAX_FEED, FEED_TIME, job) as response:
                data, base = response.read_decoded(MAX_FEED), response.url
            try:
                return read_show(data, base), address
            except BadFeed:
                address = feed_in_page(data, base) if again else ""
                if not address:
                    break
        raise Problem(NO_PODCAST)

    # --- Shows ---

    def _row(self, show: object) -> Any:
        number = show if type(show) is int else int(show) if isinstance(show, str) and show.isascii() and show.isdigit() and len(show) < 16 else 0  # fmt: skip
        rows = self._database.read("SELECT * FROM tunes_shows WHERE id = ?", number)
        if not rows:
            raise Problem("You do not follow this podcast any more.", status=404)
        return rows[0]

    def all(self) -> list[dict[str, Any]]:
        rows = self._database.read(
            "SELECT s.*, COUNT(e.id) AS episodes, COALESCE(SUM(e.done = 0 AND e.position = 0 AND e.added > s.added), 0) AS fresh, MAX(e.published) AS newest"
            " FROM tunes_shows s LEFT JOIN tunes_episodes e ON e.show = s.id GROUP BY s.id ORDER BY newest DESC, s.id"
        )  # fmt: skip
        return [_show(row) for row in rows]

    def follow(self, address: str) -> int:
        address = address.strip()
        if "://" not in address:
            address = f"https://{address}"
        elif address.lower().startswith(
            ("feed://", "podcast://", "itpc://", "pcast://")
        ):  # How some sites write their links.
            address = f"https://{address.partition('://')[2]}"
        address = web_address(address, "")
        if not address:
            raise Problem("Enter the address of a podcast. It begins with https://.")
        if known := self._database.read("SELECT id FROM tunes_shows WHERE address = ?", address):
            return int(known[0]["id"])
        if self._database.read("SELECT COUNT(*) AS n FROM tunes_shows")[0]["n"] >= MAX_SHOWS:
            raise Problem(
                t("You can follow up to {most} podcasts. Remove some of them first.", most=MAX_SHOWS)
            )
        show, address = self._load(address)
        now = self._clock()
        with self._database.transaction():
            self._database.write("INSERT OR IGNORE INTO tunes_shows (address, title, author, about, link, picture, added, checked) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                 address, show.title, show.author, show.about, show.link, show.picture, now, now)  # fmt: skip
            number = int(
                self._database.read("SELECT id FROM tunes_shows WHERE address = ?", address)[0]["id"]
            )
            self._take(number, show.episodes, now)
        self._context.tell_pages()
        return number

    def _take(self, show: int, episodes: Sequence[Episode], now: float) -> int:
        """Write down the episodes of a feed. What somebody heard or loaded stays, also if it left the feed."""
        fresh = 0
        for one in episodes:
            values = (one.title, one.about, one.link, one.address, one.mime, one.size, one.seconds, one.published, one.chapters)  # fmt: skip
            # Many feeds say nothing about the length. What the player found out stays.
            changed = self._database.write(
                "UPDATE tunes_episodes SET title = ?, about = ?, link = ?, address = ?, mime = ?, size = ?, seconds = CASE WHEN ? > 0 THEN ? ELSE seconds END,"
                " published = ?, chapters = ? WHERE show = ? AND guid = ?", *values[:7], one.seconds, *values[7:], show, one.guid,
            )  # fmt: skip
            if not changed:
                self._database.write("INSERT INTO tunes_episodes (title, about, link, address, mime, size, seconds, published, chapters, show, guid, added)"
                                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", *values, show, one.guid, now)  # fmt: skip
                fresh += 1
        self._database.write(
            "DELETE FROM tunes_episodes WHERE show = ? AND file = '' AND position = 0 AND id NOT IN"
            " (SELECT id FROM tunes_episodes WHERE show = ? ORDER BY published DESC, id DESC LIMIT ?)", show, show, MAX_EPISODES,
        )  # fmt: skip
        return fresh

    def refresh(self, show: int, job: Job | None = None) -> int:
        """Look for new episodes of one show, and return how many there are."""
        row = self._row(show)
        try:
            found, _ = self._load(row["address"], job)
        except Problem as exc:
            self._database.write("UPDATE tunes_shows SET checked = ?, problem = ? WHERE id = ?", self._clock(), str(exc)[:300], show)  # fmt: skip
            raise
        now = self._clock()
        with self._database.transaction():
            self._database.write("UPDATE tunes_shows SET title = ?, author = ?, about = ?, link = ?, picture = ?, checked = ?, problem = '' WHERE id = ?",
                                 found.title, found.author, found.about, found.link, found.picture or row["picture"], now, show)  # fmt: skip
            return self._take(show, found.episodes, now)

    def is_old(self) -> bool:
        """Whether it is time to look for new episodes, if the person wants that."""
        rows = self._database.read("SELECT MIN(checked) AS checked FROM tunes_shows")
        return rows[0]["checked"] is not None and self._clock() - rows[0]["checked"] >= CHECK_AFTER

    def run_refresh(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        rows = self._database.read("SELECT id, title FROM tunes_shows ORDER BY checked")
        fresh, failed = 0, []
        for number, row in enumerate(rows, 1):
            job.check()
            job.progress(done=number - 1, total=len(rows), current=row["title"])
            try:
                fresh += self.refresh(row["id"], job)
            except Problem:
                job.check()
                failed.append(row["title"])
        job.progress(done=len(rows))
        self._context.tell_pages()
        if rows and len(failed) == len(rows):
            raise Problem("No podcast could be reached. Check the internet connection.")
        text = (
            many(fresh, "One new episode.", "{n} new episodes.") if fresh else t("There are no new episodes.")
        )
        return {"text": text, "failed": failed[:10]}

    def set_speed(self, show: int, speed: float) -> None:
        if speed not in SPEEDS:
            raise Problem("Choose one of the speeds.")
        self._row(show)
        self._database.write("UPDATE tunes_shows SET speed = ? WHERE id = ?", speed, show)

    def leave(self, show: int) -> None:
        self._row(show)
        for row in self._database.read(
            "SELECT id, file FROM tunes_episodes WHERE show = ? AND file <> ''", show
        ):
            self._place(row["file"]).unlink(missing_ok=True)
        self._database.write("DELETE FROM tunes_shows WHERE id = ?", show)
        self._context.tell_pages()

    # --- Episodes ---

    def episode(self, episode: object) -> Any:
        number = episode if type(episode) is int else int(episode) if isinstance(episode, str) and episode.isascii() and episode.isdigit() and len(episode) < 16 else 0  # fmt: skip
        rows = self._database.read("SELECT e.*, s.title AS show_title, s.speed, s.picture FROM tunes_episodes e JOIN tunes_shows s ON s.id = e.show WHERE e.id = ?", number)  # fmt: skip
        if not rows:
            raise Problem(GONE, status=404)
        return rows[0]

    def page(self, show: int, start: int = 0, only: str = "") -> dict[str, Any]:
        row = self._database.read("SELECT s.*, COUNT(e.id) AS episodes, 0 AS fresh, MAX(e.published) AS newest FROM tunes_shows s LEFT JOIN tunes_episodes e ON e.show = s.id WHERE s.id = ? GROUP BY s.id", self._row(show)["id"])[0]  # fmt: skip
        where = {"new": " AND e.done = 0", "loaded": " AND e.file <> ''"}.get(only, "")
        count = f"SELECT COUNT(*) AS n FROM tunes_episodes e WHERE e.show = ?{where}"  # noqa: S608 - fixed texts
        total = self._database.read(count, show)[0]["n"]
        episodes = self._list(f"e.show = ?{where} ORDER BY e.published DESC, e.id DESC LIMIT ? OFFSET ?", show, PAGE, max(0, start))  # fmt: skip
        return {"show": {**_show(row), "about": row["about"], "link": row["link"]}, "episodes": episodes, "total": total}  # fmt: skip

    def _list(self, rest: str, *values: Any) -> list[dict[str, Any]]:
        rows = self._database.read(f"SELECT e.*, s.title AS show_title, s.speed, s.picture FROM tunes_episodes e JOIN tunes_shows s ON s.id = e.show WHERE {rest}", *values)  # noqa: S608 - fixed texts  # fmt: skip
        return [public(row) for row in rows]

    def show_episode(self, episode: int) -> dict[str, Any]:
        return public(self.episode(episode))

    def episode_at(self, feed: str, sound: str) -> dict[str, Any]:
        """The episode with this sound, if somebody follows its podcast."""
        rows = self._database.read("SELECT id FROM tunes_shows WHERE address = ?", web_address(feed, ""))
        show = int(rows[0]["id"]) if rows else 0
        episodes = self._list("e.show = ? AND e.address = ? LIMIT 1", show, sound) if show else []
        return {"show": show, "episode": episodes[0] if episodes else None}

    def going_on(self) -> list[dict[str, Any]]:
        """Episodes that somebody began."""
        return self._list("e.done = 0 AND e.position > 0 ORDER BY e.heard DESC LIMIT 12")

    def last_begun(self) -> tuple[dict[str, Any] | None, float]:
        """The episode that somebody heard last and did not finish, and when that was."""
        rows = self._database.read("SELECT id, heard FROM tunes_episodes WHERE done = 0 AND position > 0 ORDER BY heard DESC LIMIT 1")  # fmt: skip
        return (self.show_episode(rows[0]["id"]), rows[0]["heard"]) if rows else (None, 0.0)

    def newest(self) -> list[dict[str, Any]]:
        """What nobody heard yet, of all shows together."""
        return self._list("e.done = 0 AND e.position = 0 ORDER BY e.published DESC, e.id DESC LIMIT 30")

    def note(self, episode: int, position: float, seconds: float, length: float, today: date) -> None:
        """Remember where somebody is in an episode, and for how long they listened."""
        row = self.episode(episode)
        length = length if 0 < length < 10**6 else row["seconds"]
        position = min(max(0.0, position), length or 10**6)
        done = bool(length) and length - position < min(NEARLY_OVER, length / 20)
        with self._database.transaction():
            self._database.write("UPDATE tunes_episodes SET position = ?, done = CASE WHEN ? THEN 1 ELSE done END, heard = ?, seconds = ? WHERE id = ?",
                                 0 if done else position, done, self._clock(), length, row["id"])  # fmt: skip
            if seconds > 0:
                self._database.write("INSERT INTO tunes_show_days VALUES (?, ?, ?) ON CONFLICT (day, show) DO UPDATE SET seconds = seconds + excluded.seconds",
                                     today.isoformat(), row["show"], min(seconds, 6 * 3600.0))  # fmt: skip

    def mark(self, episode: int, done: bool) -> None:
        self._database.write("UPDATE tunes_episodes SET done = ?, position = 0 WHERE id = ?", int(done), self.episode(episode)["id"])  # fmt: skip

    def chapters(self, episode: int) -> list[dict[str, Any]]:
        """Where the parts of an episode begin. They are in the feed, next to it, or in the sound file."""
        row = self.episode(episode)
        if row["chapters"].startswith("["):
            return list(json.loads(row["chapters"]))
        if row["chapters"]:
            try:
                with self._open(row["chapters"], MAX_SIDE, FEED_TIME) as response:
                    found = read_chapters(response.read_decoded(MAX_SIDE))
            except Problem:
                found = []  # The episode can be heard without them.
            if found:
                self._database.write("UPDATE tunes_episodes SET chapters = ? WHERE id = ?", json.dumps(found), row["id"])  # fmt: skip
                return found
        path = self.file(row)
        return self._tags.chapters(path) if path else []

    # --- Sound ---

    def _place(self, name: str) -> Path:
        return self._context.storage / "episodes" / name

    def file(self, row: Any) -> Path | None:
        """The downloaded file of an episode."""
        path = self._place(row["file"]) if row["file"] else None
        return path if path is not None and path.is_file() else None

    def sound(self, call: Call) -> Reply:
        """Play an episode. What is not on this computer comes through Veil, so its server never sees the browser."""
        row = self.episode(call.params["id"])
        mime = media_type(row["mime"], row["address"])
        if path := self.file(row):
            return FileReply(path, mime)
        try:
            response = self._context.outbound.open(
                row["address"], headers={"Range": call.byte_range} if call.byte_range else {}, allow=lambda url: url.startswith("https://"),
                max_bytes=MAX_STREAM, idle_timeout=30.0, total_timeout=6 * 3600.0,
            )  # fmt: skip
        except OutboundError as exc:
            raise Problem(str(exc), status=502) from exc
        said = response.media_type.lower()
        if response.status not in {200, 206} or said.startswith(("text/", "image/")):
            response.close()
            raise Problem(GONE if response.status in {404, 410} else N("The server of this podcast did not send the episode. Please try again later."), status=502)  # fmt: skip
        length, content_range = response.headers.get("Content-Length") or "", response.headers.get("Content-Range") or ""  # fmt: skip
        return StreamReply(
            status=response.status, media_type=mime, read=response.read, close=response.close, abort=response.abort,
            length=int(length) if length.isascii() and length.isdigit() and len(length) < 16 else None,
            content_range=content_range if _CONTENT_RANGE.fullmatch(content_range) else "", ranges=response.status == 206,
        )  # fmt: skip

    def run_download(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Keep an episode on this computer, to hear it without the internet."""
        row = self.episode(params["episode"])
        if self.file(row):
            return {}
        folder = private_folder(self._context.storage / "episodes")
        if not has_room(folder, row["size"]):
            raise Problem("The computer with Veil does not have enough free disk space.", status=507)
        name = f"{row['id']}{ending_of(media_type(row['mime'], row['address']))}"
        with self._open(row["address"], MAX_FILE, 3 * 3600.0, job) as response:
            if response.media_type.lower().startswith(("text/", "image/")):
                raise Problem("The server of this podcast did not send the episode. Please try again later.", status=502)  # fmt: skip
            length = response.headers.get("Content-Length") or ""
            total = int(length) if length.isascii() and length.isdigit() and len(length) < 16 else 0
            if total and not has_room(folder, total):
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)

            def fill(file: Any) -> None:
                size = 0
                while chunk := response.read():
                    job.check(len(chunk))
                    file.write(chunk)
                    if size // DISK_LOOK != (size + len(chunk)) // DISK_LOOK and not has_room(folder):
                        raise Problem(
                            "The computer with Veil does not have enough free disk space.", status=507
                        )
                    size += len(chunk)
                    job.progress(part=size / total if total else 0)
                if total and size != total:
                    raise Problem("The connection was lost. Please try again.", status=502)

            self._place(name).unlink(
                missing_ok=True
            )  # One that the database does not know, such as from before a backup.
            save_new(folder, name, fill)
        if not self._database.write("UPDATE tunes_episodes SET file = ? WHERE id = ?", name, row["id"]):
            self._place(name).unlink(missing_ok=True)  # Somebody left the podcast in the meantime.
        self._context.tell_pages()
        return {}

    def unload(self, episode: int) -> None:
        row = self.episode(episode)
        if row["file"]:
            self._place(row["file"]).unlink(missing_ok=True)
            self._database.write("UPDATE tunes_episodes SET file = '' WHERE id = ?", row["id"])

    # --- Pictures ---

    def picture(self, show: object, *, large: bool) -> Path:
        address = self._row(show)["picture"]
        if not address:
            raise Problem("This podcast has no picture.", status=404)
        whole = self._tags.cache.place(f"podcast\0{address}")
        if not whole.is_file():
            with self._open(address, MAX_PICTURE, FEED_TIME) as response:
                data = response.read_decoded(MAX_PICTURE)
            if not picture_type(data[:32]):
                raise Problem("This podcast has no picture.", status=404)
            self._tags.cache.write(whole, data)
        return self._tags.shrink(whole, f"podcast\0{address}", large=large)

    # --- Searching ---

    def find(self, query: Query) -> list[Found]:
        shows = [Found(row["title"], f"podcasts/{row['id']}", t("Podcast"), "podcast") for row in self._database.read("SELECT id, title, author FROM tunes_shows")
                 if query.fits(row["title"], row["author"])]  # fmt: skip
        episodes = []
        if query.words:
            likes = " AND ".join("e.title LIKE ? ESCAPE '!'" for _ in query.words)
            words = [f"%{word}%" for word in (re.sub("([!%_])", r"!\1", word) for word in query.words)]
            episodes = [Found(one["title"], f"podcasts/{one['show']}/{one['id']}", one["show_title"], "podcast")
                        for one in self._list(f"{likes} ORDER BY e.published DESC LIMIT ?", *words, query.limit)]  # fmt: skip
        return [*best_first(shows, query), *episodes]


DISK_LOOK = min(DISK_RESERVE, 64 * 1024**2)  # The disk is asked again after so many bytes.


def _show(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "title": row["title"], "author": row["author"], "picture": bool(row["picture"]), "episodes": row["episodes"], "fresh": row["fresh"],
        "newest": row["newest"] or 0, "checked": row["checked"], "problem": row["problem"], "speed": row["speed"], "address": row["address"],
    }  # fmt: skip


def public(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "show": row["show"], "show_title": row["show_title"], "title": row["title"], "about": row["about"], "link": row["link"],
        "seconds": row["seconds"], "published": row["published"], "position": row["position"], "done": bool(row["done"]), "loaded": bool(row["file"]),
        "size": row["size"], "speed": row["speed"], "picture": bool(row["picture"]), "video": media_type(row["mime"], row["address"]) == VIDEO,
    }  # fmt: skip
