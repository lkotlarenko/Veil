# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Feeds: the news of websites that somebody chose, read in peace and without their trackers."""

from __future__ import annotations

import hashlib
import re
import struct
import time
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from veil.addons.feeds.asking import Asker, typed_address
from veil.addons.feeds.cleaning import clean_blocks, clean_link
from veil.addons.feeds.opml import MAX_FILE, read_opml, write_opml
from veil.addons.feeds.refreshing import Refresher
from veil.addons.feeds.store import Store, Which
from veil.addons.feeds.tools import FeedTools
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance, one_line
from veil.core.i18n import N, many, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import JobHandler
from veil.core.learning import MAX_TEXT, StudyCard
from veil.core.media.cache import PictureCache
from veil.core.media_types import picture_type
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.text.markdown_writer import MarkdownWriter
from veil.security.files import private_folder, write_private

KEEP = {N("50 articles"): 50, N("200 articles"): 200, N("500 articles"): 500}
MAX_PICTURES = 300 * 1024**2
MAX_MARKED = 500
NO_PICTURE = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class FeedsAddon(FeedTools):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """Texts of articles are not in a backup. The servers have to send everything once more."""
        database.write("UPDATE feeds_feeds SET etag = '', modified = '', next = 0")
        database.write("UPDATE feeds_items SET mark = '' WHERE id NOT IN (SELECT item FROM feeds_texts)")

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        settings = context.settings
        self.store = Store(context.database, lambda: bool(settings.get("trackers")), lambda: KEEP.get(settings.get("keep"), 200))  # fmt: skip
        self.asker = Asker(context, time.time)
        self.refresher = Refresher(context, self.store, self.asker)
        self.pictures = PictureCache(context.cache / "pictures", MAX_PICTURES, "")
        settings.on_change.append(self._setting_changed)
        self.refresher.plan()

    def _setting_changed(self, name: str) -> None:
        if name == "every":
            self.refresher.times_changed()

    def time_has_come(self) -> None:
        self.refresher.time_has_come()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"refresh": JobHandler(self.refresher.run, timeout=1800.0, keep=300.0)}

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "sources", self.sources),
            Route("GET", "list", self.listing),
            Route("GET", "article/{id}", lambda call: self._article(_number(call.params["id"]))),
            Route("GET", "picture/{id}", self.picture),
            Route("GET", "icon/{id}", self.feed_icon),
            Route("GET", "export", self.export),
            Route("POST", "look", self.look),
            Route("POST", "follow", self.follow),
            Route("POST", "import", self.bring_in, max_body=MAX_FILE * 2),
            Route("POST", "refresh", self.refresh),
            Route("POST", "feed/change", self.change_feed),
            Route("POST", "feed/remove", self.remove_feed),
            Route("POST", "folder/change", self.change_folder),
            Route("POST", "folder/remove", self.remove_folder),
            Route("POST", "mark", self.mark),
            Route("POST", "mark/all", self.mark_all),
            Route("POST", "mark/undo", self.undo),
            Route("POST", "star", self.star),
            Route("POST", "whole", self.whole),
            Route("POST", "card", self.card),
        )

    # --- Feeds ---

    def sources(self, call: Call) -> Reply:
        job = self.refresher.running()
        return {**self.store.sources(), "job": job.snapshot() if job else None, "keepers": self.context.card_keepers()}  # fmt: skip

    def look(self, call: Call) -> Reply:
        """Find the feeds of a website. A single one is followed at once."""
        address = call.text("address", 2000)
        if known := self.store.feed_at(typed_address(address)):
            return {"feed": known, "known": True}
        found, asked = self.asker.discover(address)
        if asked is None:
            return {"found": [{"address": one, "title": title} for one, title in found]}
        if known := self.store.feed_at(asked.address):
            return {"feed": known, "known": True}
        return {"feed": self._follow(asked, _folder(call))}

    def follow(self, call: Call) -> Reply:
        """Follow one of several feeds of a website."""
        return {"feed": self._follow(self.asker.feed(typed_address(call.text("address", 2000))), _folder(call))}  # fmt: skip

    def _follow(self, asked: Any, folder: int | None) -> int:
        number = self.store.add_feed(asked.address, asked.feed.title or urljoin(asked.address, "/"), folder)
        self.refresher.take(number, asked)
        self.refresher.plan()
        self.context.tell_pages()
        return number

    def bring_in(self, call: Call) -> Reply:
        """Follow all feeds of a list from another reader. Their articles come with the next look."""
        if given := call.text("file", 200):
            (file,) = self.context.inputs.open_all([given], ("text",))
            if file.path.stat().st_size > MAX_FILE:
                raise Problem("This file is too large.", status=413)
            data = file.path.read_bytes()
        else:
            content = call.data.get("content")
            if not isinstance(content, str) or len(content) > MAX_FILE:
                raise Problem("There are no feeds in this file.")
            data = re.sub(r"^\s*<\?xml[^>]*\?>", "", content).encode("utf-8", "replace")
        listed = [one for one in read_opml(data) if not self.store.feed_at(one.address)]
        room = self.store.room()
        added = []
        with self.context.database.transaction():
            for one in listed[:room]:
                folder = self.store.folder(one.folder) if one.folder else None
                added.append(self.store.add_feed(one.address, one.title or one.address, folder))
        self.context.tell_pages()
        job = self.refresher.start(added).snapshot() if added else None
        return {"added": len(added), "left": len(listed) - len(added), "job": job}

    def export(self, call: Call) -> Reply:
        sources = self.store.sources()
        path = private_folder(self.context.cache / "offered") / "feeds.opml"
        write_private(path, write_opml(sources["feeds"], sources["folders"]))
        return FileReply(path, "text/x-opml", download_name="feeds.opml")

    def refresh(self, call: Call) -> Reply:
        feed = call.number("feed", 0)
        folder = call.number("folder", 0)
        feeds = [feed] if feed else [one["id"] for one in self.store.sources()["feeds"] if folder and one["folder"] == (folder if folder > 0 else None)]  # fmt: skip
        return {"job": self.refresher.start(feeds).snapshot()}

    def change_feed(self, call: Call) -> Reply:
        name = call.text("folder_name", 60)
        folder = self.store.folder(name) if name else _folder(call)
        self.store.change_feed(call.number("id", 0), call.text("title", 200), folder, call.data.get("whole") is True)  # fmt: skip
        self.context.tell_pages()
        return {}

    def remove_feed(self, call: Call) -> Reply:
        self.store.remove_feed(call.number("id", 0))
        self.refresher.plan()
        self.context.tell_pages()
        return {}

    def change_folder(self, call: Call) -> Reply:
        self.store.rename_folder(call.number("id", 0), call.text("name", 200))
        self.context.tell_pages()
        return {}

    def remove_folder(self, call: Call) -> Reply:
        self.store.remove_folder(call.number("id", 0))
        self.context.tell_pages()
        return {}

    # --- Articles ---

    def _which(self, call: Call) -> Which:
        since = call.text("since", 30)
        return Which(call.text("only", 10), _number(call.text("feed", 16)), _number(call.text("folder", 16), signed=True), call.text("words", 200),
                     float(since) if re.fullmatch(r"\d{1,12}(\.\d{1,9})?", since) else 0, _number(call.text("until", 16)))  # fmt: skip

    def listing(self, call: Call) -> Reply:
        return self.store.page(self._which(call), _number(call.text("from", 9)))

    def _article(self, number: int) -> dict[str, Any]:
        article = self.store.article(number)
        if self.context.settings.get("trackers"):
            clean_blocks(article["content"])
            article["link"] = clean_link(article["link"])
        article["pictures"] = bool(self.context.settings.get("pictures"))
        article["want_whole"] = (
            bool(article["link"]) and not article["whole"] and bool(self.store.feed(article["feed"])["whole"])
        )
        return article

    def whole(self, call: Call) -> Reply:
        """Read the whole text on the web page, because many feeds only have its beginning."""
        number = call.number("id", 0)
        link = self.store.row(number)["link"]
        if not link:
            raise Problem("This article has no web page.")
        found = self.asker.whole_text(link, trackers=not self.context.settings.get("trackers"))
        if len(found.words) < 200:
            raise Problem("Veil found no longer text on the web page. Open it in the browser instead.")
        self.store.set_whole_text(number, found)
        return self._article(number)

    def mark(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= MAX_MARKED or not all(type(one) is int for one in ids):  # fmt: skip
            raise Problem("Choose at least one article.")
        read = call.data.get("read") is not False
        changed = self.store.mark(ids, read)
        if read and changed:
            self.context.count("read", changed)
        return {}

    def mark_all(self, call: Call) -> Reply:
        changed, moment = self.store.mark_all(Which("unread", call.number("feed", 0), call.number("folder", 0), until=call.number("until", 0)))  # fmt: skip
        return {"text": many(changed, "One article is marked as read.", "{n} articles are marked as read."), "changed": changed, "undo": repr(moment)}  # fmt: skip

    def undo(self, call: Call) -> Reply:
        try:
            self.store.undo(float(call.text("undo", 30)))
        except ValueError:
            raise Problem("This cannot be undone any more.") from None
        return {}

    def star(self, call: Call) -> Reply:
        self.store.star(call.number("id", 0), call.data.get("on") is True)
        return {}

    def card(self, call: Call) -> Reply:
        """Make a card for learning. People write or change both sides before."""
        row = self.store.row(call.number("id", 0))
        front, back = (str(call.data.get(name) or "").strip()[:MAX_TEXT] for name in ("front", "back"))
        if not front or not back:
            raise Problem("Fill in both sides of the card.")
        key = f"{row['id']}-{hashlib.sha256(front.encode('utf-8', 'replace')).hexdigest()[:12]}"
        kept = self.context.keep_cards(
            call.text("keeper", 40), t("From articles"), [StudyCard(key, front, back)]
        )
        return {"text": t("The card is there.") if kept.added else t("The card is changed.")}

    # --- Pictures ---

    def _picture(self, address: str) -> Path:
        place = self.pictures.place(address)
        if not place.is_file():
            if not has_room(self.context.cache.parent):
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)
            self.pictures.write(place, self.asker.picture(address))
        return place

    def _shown(self, path: Path) -> Reply:
        with path.open("rb") as file:
            head = file.read(32)
        return FileReply(path, picture_type(head) or "application/octet-stream", immutable=True)

    def picture(self, call: Call) -> Reply:
        if not self.context.settings.get("pictures"):
            raise Problem("Pictures are switched off in the settings.", status=404)
        _, addresses = self.store.text(_number(call.params["id"]))
        index = call.number("at", 0)
        if index >= len(addresses):
            raise Problem("This picture is no longer there.", status=404)
        path = self._picture(addresses[index])
        if self.context.settings.get("trackers") and _is_tiny(path):
            raise Problem("This picture only counts visitors.", status=404)
        return self._shown(path)

    def feed_icon(self, call: Call) -> Reply:
        row = self.store.feed(_number(call.params["id"]))
        if row["icon"] in {"", "-"} or not self.context.settings.get("pictures"):
            raise Problem("This feed has no picture.", status=404)
        address = row["icon"] if row["icon"] != "?" else urljoin(row["site"] or row["address"], "/apple-touch-icon.png")  # fmt: skip
        try:
            return self._shown(self._picture(address))
        except Problem:  # Many websites have none. The page shows a sign of its own instead of this dot.
            self.store.forget_icon(row["id"])
            path = private_folder(self.context.cache / "offered") / "none.gif"
            write_private(path, NO_PICTURE)
            return FileReply(path, "image/gif")

    # --- The rest of Veil ---

    def glance(self, name: str) -> Glance | None:
        rows = self.context.database.read("SELECT COUNT(*) AS n FROM feeds_items WHERE read = 0")
        if not self.context.database.read("SELECT 1 FROM feeds_feeds LIMIT 1"):
            return None
        if not rows[0]["n"]:
            return Glance(t("Everything read"), "", "unread")
        newest = self.store.page(Which("unread"), 0, 1)["items"][0]
        return Glance(many(rows[0]["n"], "One new article", "{n} new articles"), f"{newest['source']}: {newest['title']}", "unread")  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        feeds = [Found(one["title"], f"feed/{one['id']}", t("Feed"), "rss") for one in self.store.sources()["feeds"] if query.fits(one["title"], one["site"])]  # fmt: skip
        rows = self.store.page(Which(words=" ".join(query.words)), 0, query.limit)["items"]
        articles = [Found(row["title"], f"article/{row['id']}", row["source"], "newspaper") for row in rows]
        return [*best_first(feeds, query)[:2], *best_first(articles, query)]

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        """Articles as texts, those with a star only if nobody looks for a word."""
        if "text" not in kinds:
            return FilePage([], 0)
        found = self.store.page(Which("" if search.strip() else "starred", words=search), start, limit)
        return FilePage([{"id": str(row["id"]), "name": _file_name(row["title"]), "kind": "text", "size": 0, "thumb": ""} for row in found["items"]], found["total"])  # fmt: skip

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Write the article as a text with its source, for a note, a book or a document."""
        try:
            row = self.store.row(_number(item_id))
        except Problem:
            return None
        article = self._article(row["id"])
        body = MarkdownWriter().write(article["content"])
        day = datetime.fromtimestamp(row["published"]).strftime("%Y-%m-%d")
        head = (
            f"# {one_line(row['title'])}\n\n{' · '.join(filter(None, (row['source'], row['author'], day)))}\n"
        )
        link = f"\n<{article['link']}>\n" if article["link"] else ""
        text = f"{head}{link}\n{body}"
        folder = private_folder(self.context.cache / "offered")
        for old in folder.glob(f"{row['id']}-*.md"):
            old.unlink(missing_ok=True)
        path = folder / f"{row['id']}-{hashlib.sha256(text.encode()).hexdigest()[:12]}.md"
        write_private(path, text.encode("utf-8", "replace"))
        return OfferedFile(path, _file_name(row["title"]))


def _file_name(title: str) -> str:
    return f"{one_line(_UNSAFE.sub(' ', title))[:80].strip(' .') or t('Article')}.md"


def _number(value: str, *, signed: bool = False) -> int:
    digits = value.removeprefix("-") if signed else value
    return int(value) if digits.isascii() and digits.isdigit() and len(digits) < 16 else 0


def _folder(call: Call) -> int | None:
    return call.number("folder", 0) or None


def _is_tiny(path: Path) -> bool:
    """Whether a PNG or GIF is a single dot."""
    with path.open("rb") as file:
        head = file.read(32)
    if head.startswith(b"GIF8"):
        size = struct.unpack("<HH", head[6:10])
    elif head.startswith(b"\x89PNG") and len(head) >= 24:
        size = struct.unpack(">II", head[16:24])
    else:
        return False
    return bool(max(size) <= 3)
