# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The feeds, their folders and the articles. All methods may be called by any thread."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from veil.addons.feeds.reading import Entry, Feed
from veil.addons.feeds.schema import MAX_ARTICLES, MAX_FEEDS, MAX_FOLDERS, MAX_NAME, MAX_STARRED, MAX_TITLE
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import plain
from veil.core.glances import one_line, shorten
from veil.core.i18n import N, number_text, t
from veil.core.text.blocks import walk
from veil.core.web.articles import Article, read_article

PAGE = 50
MAX_WORDS = 50_000  # Characters of an article that the search looks through.
MAX_CONTENT = 2 * 1024**2
EXCERPT = 240
NO_FEED, NO_ARTICLE = N("You do not follow this feed any more."), N("This article is no longer there.")
_LISTED = (
    "SELECT i.id, i.feed, i.title, i.author, i.link, i.excerpt, i.picture, i.files, i.published, i.read, i.starred, i.whole,"
    " COALESCE(NULLIF(f.own_title, ''), f.title) AS source, f.icon FROM feeds_items i JOIN feeds_feeds f ON f.id = i.feed"
)


@dataclass(frozen=True)
class Which:
    """Some of the articles. ``since`` also keeps what was read after this moment, so that a list stays while somebody
    reads it, and ``until`` leaves out what came later."""

    only: str = ""  # "unread", "starred" or everything.
    feed: int = 0
    folder: int = 0  # -1 are the feeds without a folder.
    words: str = ""
    since: float = 0
    until: int = 0

    def condition(self) -> tuple[str, list[Any]]:
        parts, values = ["1"], list[Any]()
        if self.only == "unread":
            parts.append("(i.read = 0 OR i.read >= ?)" if self.since > 0 else "i.read = 0")
            values += [self.since] if self.since > 0 else []
        elif self.only == "starred":
            parts.append("i.starred > 0")
        if self.feed:
            parts.append("i.feed = ?")
            values.append(self.feed)
        elif self.folder:
            parts.append("f.folder IS NULL" if self.folder < 0 else "f.folder = ?")
            values += [] if self.folder < 0 else [self.folder]
        if self.until:
            parts.append("i.id <= ?")
            values.append(self.until)
        for word in plain(self.words).split()[:8]:
            parts.append(
                "EXISTS (SELECT 1 FROM feeds_texts x WHERE x.item = i.id AND x.words LIKE ? ESCAPE '!')"
            )
            values.append("%" + re.sub("([!%_])", r"!\1", word[:60]) + "%")
        return " AND ".join(parts), values


class Store:
    def __init__(self, database: Database, trackers: Callable[[], bool], keep: Callable[[], int], clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._database = database
        self._trackers = trackers
        self._keep = keep
        self._clock = clock
        self._lock = threading.RLock()

    # --- Feeds and folders ---

    def sources(self) -> dict[str, Any]:
        feeds = self._database.read(
            "SELECT f.*, COUNT(i.id) AS articles, COALESCE(SUM(i.read = 0), 0) AS unread FROM feeds_feeds f LEFT JOIN feeds_items i ON i.feed = f.id"
            " GROUP BY f.id ORDER BY COALESCE(NULLIF(f.own_title, ''), f.title) COLLATE NOCASE, f.id"
        )
        folders = self._database.read("SELECT id, name FROM feeds_folders ORDER BY name COLLATE NOCASE")
        starred = self._database.read("SELECT COUNT(*) AS n FROM feeds_items WHERE starred > 0")[0]["n"]
        return {"feeds": [_feed(row) for row in feeds], "folders": [dict(row) for row in folders], "starred": starred}  # fmt: skip

    def feed(self, number: int) -> Any:
        rows = self._database.read("SELECT * FROM feeds_feeds WHERE id = ?", number)
        if not rows:
            raise Problem(NO_FEED, status=404)
        return rows[0]

    def feed_at(self, address: str) -> int:
        rows = self._database.read("SELECT id FROM feeds_feeds WHERE address = ?", address)
        return int(rows[0]["id"]) if rows else 0

    def room(self) -> int:
        return MAX_FEEDS - int(self._database.read("SELECT COUNT(*) AS n FROM feeds_feeds")[0]["n"])

    def add_feed(self, address: str, title: str, folder: int | None, own_title: str = "") -> int:
        with self._lock:
            if known := self.feed_at(address):
                return known
            if self.room() <= 0:
                raise Problem(
                    t("You can follow up to {most} feeds. Remove some of them first.", most=MAX_FEEDS)
                )
            self._check_folder(folder)
            self._database.write("INSERT INTO feeds_feeds (address, title, own_title, folder, added) VALUES (?, ?, ?, ?, ?)",
                                 address, title[:MAX_TITLE], one_line(own_title)[:MAX_NAME], folder, self._clock())  # fmt: skip
            return self.feed_at(address)

    def change_feed(self, number: int, own_title: str, folder: int | None, whole: bool) -> None:
        row = self.feed(number)
        self._check_folder(folder)
        own_title = one_line(own_title)[:MAX_NAME]
        self._database.write("UPDATE feeds_feeds SET own_title = ?, folder = ?, whole = ? WHERE id = ?",
                             "" if own_title == row["title"] else own_title, folder, whole, number)  # fmt: skip

    def remove_feed(self, number: int) -> None:
        self.feed(number)
        self._database.write("DELETE FROM feeds_feeds WHERE id = ?", number)

    def _check_folder(self, folder: int | None) -> None:
        if folder is not None and not self._database.read("SELECT 1 FROM feeds_folders WHERE id = ?", folder):
            raise Problem("This folder is no longer there.", status=404)

    def folder(self, name: str) -> int:
        """The folder with this name. It is made if it does not exist."""
        name = one_line(name)[:MAX_NAME]
        if not name:
            raise Problem("Enter a name for the folder.")
        with self._lock:
            rows = self._database.read("SELECT id FROM feeds_folders WHERE name = ?", name)
            if not rows:
                if self._database.read("SELECT COUNT(*) AS n FROM feeds_folders")[0]["n"] >= MAX_FOLDERS:
                    raise Problem(t("You can have up to {most} folders.", most=MAX_FOLDERS))
                self._database.write("INSERT INTO feeds_folders (name) VALUES (?)", name)
                rows = self._database.read("SELECT id FROM feeds_folders WHERE name = ?", name)
            return int(rows[0]["id"])

    def rename_folder(self, folder: int, name: str) -> None:
        self._check_folder(folder)
        name = one_line(name)[:MAX_NAME]
        if not name:
            raise Problem("Enter a name for the folder.")
        if self._database.read("SELECT 1 FROM feeds_folders WHERE name = ? AND id <> ?", name, folder):
            raise Problem("There is a folder with this name already.")
        self._database.write("UPDATE feeds_folders SET name = ? WHERE id = ?", name, folder)

    def remove_folder(self, folder: int) -> None:
        """The feeds in it stay."""
        self._database.write("DELETE FROM feeds_folders WHERE id = ?", folder)

    # --- What a server said ---

    def take(self, number: int, feed: Feed, etag: str, modified: str, following: float) -> int:
        """Write down what is in a feed now, and return how many articles are new. What somebody did with them stays."""
        now = self._clock()
        newest = sorted(feed.entries, key=lambda one: one.published or now, reverse=True)[: self._keep()]
        fresh = 0
        with self._lock, self._database.transaction():
            row = self.feed(number)
            first = not row["checked"]
            self._database.write(
                "UPDATE feeds_feeds SET title = ?, site = ?, icon = CASE WHEN ? <> '' THEN ? WHEN icon = '' THEN ? ELSE icon END, etag = ?, modified = ?, checked = ?,"
                " next = ?, failures = 0, problem = '' WHERE id = ?",
                feed.title[:MAX_TITLE] or row["title"], feed.site, feed.icon, feed.icon, "?", etag, modified, now, following, number,
            )  # fmt: skip
            known = {one["key"]: one for one in self._database.read("SELECT id, key, mark FROM feeds_items WHERE feed = ?", number)}  # fmt: skip
            base = feed.site or row["address"]
            # The newest comes last, so that it also has the highest number.
            for entry in reversed(newest):
                fresh += self._take(number, entry, base, known.get(entry.key), now)
            self._drop_old(number, now)
        return 0 if first else fresh

    def _take(self, feed: int, entry: Entry, base: str, known: Any, now: float) -> int:
        mark = hash_of(entry)
        if known is not None and known["mark"] == mark:
            self._database.write("UPDATE feeds_items SET seen = ? WHERE id = ?", now, known["id"])
            return 0
        article = read_article(entry.html, entry.link or base, trackers=not self._trackers())
        title = entry.title or shorten(article.words, 100) or t("Without a title")
        files = json.dumps([[one.address, one.type, one.size] for one in entry.files])
        excerpt = excerpt_of(article, title)
        picture = _first_picture(article)
        values = (title[:MAX_TITLE], entry.author[:200], entry.link, excerpt, picture, files, now, mark)
        if known is not None:
            number = int(known["id"])
            self._database.write("UPDATE feeds_items SET title = ?, author = ?, link = ?, excerpt = ?, picture = ?, files = ?, seen = ?, mark = ?, whole = 0 WHERE id = ?", *values, number)  # fmt: skip
        else:
            published = min(entry.published, now) if entry.published else now
            self._database.write("INSERT INTO feeds_items (title, author, link, excerpt, picture, files, seen, mark, feed, key, published, added) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 *values, feed, entry.key, published, now)  # fmt: skip
            number = int(self._database.read("SELECT id FROM feeds_items WHERE feed = ? AND key = ?", feed, entry.key)[0]["id"])  # fmt: skip
        self._write_text(number, title, entry.author, article)
        return int(known is None)

    def _write_text(self, number: int, title: str, author: str, article: Article) -> None:
        content = json.dumps(article.blocks, ensure_ascii=False, separators=(",", ":"))
        if len(content) > MAX_CONTENT:
            content = json.dumps([{"t": "p", "r": [article.words[:MAX_WORDS]]}], ensure_ascii=False)
        words = plain(f"{title}\n{author}\n{article.words[:MAX_WORDS]}")
        self._database.write("INSERT OR REPLACE INTO feeds_texts (item, words, content, pictures) VALUES (?, ?, ?, ?)",
                             number, words, content, json.dumps(article.pictures))  # fmt: skip

    def _drop_old(self, feed: int, now: float) -> None:
        """Delete articles that left their feed long ago. One that is still in it would come back as a new one."""
        self._database.write("DELETE FROM feeds_items WHERE feed = ? AND starred = 0 AND seen < ? AND id NOT IN (SELECT id FROM feeds_items WHERE feed = ? ORDER BY published DESC, id DESC LIMIT ?)",
                             feed, now, feed, self._keep())  # fmt: skip
        spare = self._database.read("SELECT COUNT(*) AS n FROM feeds_items")[0]["n"] - MAX_ARTICLES
        if spare > 0:
            self._database.write("DELETE FROM feeds_items WHERE id IN (SELECT id FROM feeds_items WHERE starred = 0 ORDER BY read = 0, published LIMIT ?)", spare)  # fmt: skip

    def unchanged(self, number: int, following: float) -> None:
        now = self._clock()
        self._database.write("UPDATE feeds_feeds SET checked = ?, next = ?, failures = 0, problem = '' WHERE id = ?", now, following, number)  # fmt: skip

    def failed(self, number: int, problem: str, following: float) -> None:
        self._database.write("UPDATE feeds_feeds SET checked = MAX(checked, 1), next = ?, failures = failures + 1, problem = ? WHERE id = ?", following, problem[:300], number)  # fmt: skip

    def forget_icon(self, number: int) -> None:
        self._database.write("UPDATE feeds_feeds SET icon = '-' WHERE id = ?", number)

    def set_whole_text(self, number: int, article: Article) -> None:
        """Replace the short text of an article by the one of its web page."""
        row = self.row(number)
        with self._database.transaction():
            self._write_text(number, row["title"], row["author"], article)
            self._database.write("UPDATE feeds_items SET whole = 1, picture = ?, excerpt = ? WHERE id = ?", _first_picture(article), excerpt_of(article, row["title"]) or row["excerpt"], number)  # fmt: skip

    # --- Articles ---

    def page(self, which: Which, start: int, count: int = PAGE) -> dict[str, Any]:
        where, values = which.condition()
        total = self._database.read(
            f"SELECT COUNT(*) AS n FROM feeds_items i JOIN feeds_feeds f ON f.id = i.feed WHERE {where}",  # noqa: S608 - fixed texts
            *values,
        )[0]["n"]
        rows = self._database.read(
            f"{_LISTED} WHERE {where} ORDER BY i.published DESC, i.id DESC LIMIT ? OFFSET ?",
            *values,
            count,
            max(0, start),
        )
        newest = (
            which.until or self._database.read("SELECT COALESCE(MAX(id), 0) AS n FROM feeds_items")[0]["n"]
        )
        return {"items": [_item(row) for row in rows], "total": total, "until": newest, "now": self._clock()}

    def row(self, number: int) -> Any:
        rows = self._database.read(f"{_LISTED} WHERE i.id = ?", number)
        if not rows:
            raise Problem(NO_ARTICLE, status=404)
        return rows[0]

    def text(self, number: int) -> tuple[list[dict[str, Any]], list[str]]:
        rows = self._database.read("SELECT content, pictures FROM feeds_texts WHERE item = ?", number)
        if not rows:
            return [], []
        return json.loads(rows[0]["content"]), json.loads(rows[0]["pictures"])

    def article(self, number: int) -> dict[str, Any]:
        row = self.row(number)
        blocks, _ = self.text(number)
        return {**_item(row), "author": row["author"], "link": row["link"], "content": blocks, "whole": bool(row["whole"]),
                "files": [{"index": index, "address": address, "kind": _kind(kind), "size": size} for index, (address, kind, size) in enumerate(json.loads(row["files"]))]}  # fmt: skip

    def file(self, number: int, index: int) -> tuple[str, str]:
        files = json.loads(self.row(number)["files"])
        if not 0 <= index < len(files):
            raise Problem(NO_ARTICLE, status=404)
        return files[index][0], files[index][1]

    def mark(self, numbers: Sequence[int], read: bool) -> int:
        """Return how many of them changed."""
        now = self._clock() if read else 0
        changed = 0
        with self._database.transaction():
            for number in numbers:
                changed += self._database.write(
                    f"UPDATE feeds_items SET read = ? WHERE id = ? AND read {'=' if read else '>'} 0",  # noqa: S608 - fixed texts
                    now,
                    number,
                )
        return changed

    def mark_all(self, which: Which) -> tuple[int, float]:
        """Mark everything of a list as read. Return how many that were, and the moment that undoes it."""
        where, values = which.condition()
        now = self._clock()
        changed = self._database.write(
            f"UPDATE feeds_items SET read = ? WHERE read = 0 AND id IN (SELECT i.id FROM feeds_items i JOIN feeds_feeds f ON f.id = i.feed WHERE {where})", now, *values,  # noqa: S608
        )  # fmt: skip
        return changed, now

    def undo(self, moment: float) -> int:
        """Make everything unread that was marked at exactly this moment."""
        return self._database.write("UPDATE feeds_items SET read = 0 WHERE read = ? AND read > ?", moment, self._clock() - 600)  # fmt: skip

    def star(self, number: int, on: bool) -> None:
        self.row(number)
        if on and self._database.read("SELECT COUNT(*) AS n FROM feeds_items WHERE starred > 0")[0]["n"] >= MAX_STARRED:  # fmt: skip
            raise Problem(t("Up to {most} articles can have a star.", most=number_text(MAX_STARRED)))
        self._database.write(
            "UPDATE feeds_items SET starred = ? WHERE id = ?", self._clock() if on else 0, number
        )


def hash_of(entry: Entry) -> str:
    told = "\0".join(
        (entry.title, entry.author, entry.link, entry.html, *(one.address for one in entry.files))
    )
    return hashlib.sha256(told.encode("utf-8", "surrogatepass")).hexdigest()[:24]


def excerpt_of(article: Article, title: str) -> str:
    text = one_line(article.words[:2000])
    return shorten(text.removeprefix(title).lstrip(" .:–-"), EXCERPT)


def _first_picture(article: Article) -> int:
    for block in walk(article.blocks):
        if block["t"] == "img":
            return int(block["src"])
    return -1


def _kind(type_: str) -> str:
    return next((kind for kind in ("audio", "video", "image") if type_.startswith(f"{kind}/")), "file")


def _feed(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "title": row["own_title"] or row["title"], "address": row["address"], "site": row["site"], "folder": row["folder"], "whole": bool(row["whole"]),
        "icon": row["icon"] not in {"", "-"}, "articles": row["articles"], "unread": row["unread"], "checked": row["checked"], "problem": row["problem"],
    }  # fmt: skip


def _item(row: Any) -> dict[str, Any]:
    kinds = {_kind(kind) for _, kind, _ in json.loads(row["files"])}
    return {
        "id": row["id"], "feed": row["feed"], "source": row["source"], "icon": row["icon"] not in {"", "-"}, "title": row["title"], "excerpt": row["excerpt"],
        "picture": row["picture"], "published": row["published"], "read": row["read"] > 0, "starred": row["starred"] > 0,
        "sound": "audio" in kinds, "film": "video" in kinds,
    }  # fmt: skip
