# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Folio: a library and reader for comics, manga and books in pages."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veil.addons.folio.about import AboutFolio
from veil.addons.folio.asked import id_of, ids_of, picture
from veil.addons.folio.schema import MAX_NAME, MAX_NOTE, MAX_NOTES, MAX_SHELVES
from veil.core.contract import Addon, AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Figures, Media
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import N, many, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.routes import Call, FileReply, Reply, Route

if TYPE_CHECKING:
    from veil.addons.folio.desk import Desk

MAX_LIST = 256 * 1024
MAX_PAGE = 200


NOT_BROUGHT = N("The backup did not include this file. Add it to Folio again.")


class FolioAddon(AboutFolio, Addon):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id FROM folio_files"):
            if not (storage / row["id"]).is_file():
                database.write("DELETE FROM folio_files WHERE id = ?", row["id"])
        gone = "file <> '' AND file NOT IN (SELECT id FROM folio_files)"
        # What came from the internet can be read there again. Of other files, only the place in them is left.
        database.write(f"UPDATE folio_chapters SET file = '' WHERE kind = 'online' AND {gone}")  # noqa: S608 - fixed text
        database.write(f"UPDATE folio_chapters SET problem = ? WHERE {gone}", NOT_BROUGHT)  # noqa: S608 - fixed text

    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        self._lock = threading.Lock()
        self._desk: Desk | None = None
        context.settings.on_change.append(self._setting_changed)

    @property
    def desk(self) -> Desk:
        """Everything is loaded at the first use. There is only one of each part."""
        with self._lock:
            if self._desk is None:
                from veil.addons.folio.desk import Desk

                self._desk = Desk(self.context, self._clock)
            return self._desk

    def close(self) -> None:
        with self._lock:
            if self._desk is not None:
                self._desk.close()

    def carry_over(self) -> Any:
        return self._desk and (self.context.settings.get("folders"), self._desk.scanned)

    def carry_on(self, kept: Any) -> None:
        folders, scanned = kept
        if folders == self.context.settings.get("folders"):
            self.desk.scanned = scanned

    def _setting_changed(self, name: str) -> None:
        if name == "folders":
            self.desk.folders_changed()

    def glance(self, name: str) -> Glance | None:
        """The place to go on reading."""
        for work in self.desk.library.unfinished(1):
            chapter = work["chapter"]
            pages, page = chapter["pages"], chapter["page"]
            return Glance(
                work["title"],
                chapter["title"] if chapter["title"] not in {"", work["title"]}
                else t("Chapter {number}", number=format(chapter['number'], 'g')) if chapter["number"] is not None else "",
                f"read/{chapter['id']}", page / pages if pages and page else None,
            )  # fmt: skip
        return None

    def find_items(self, query: Query) -> Sequence[Found]:
        works = self.desk.library.find(search=" ".join(query.words), limit=4 * query.limit)["items"]
        return best_first(
            (Found(work["title"], f"work/{work['id']}", ", ".join(work["people"])) for work in works), query
        )

    def figures(self) -> Figures | None:
        """Only how much there is in the folders of the user."""
        rows = self.context.database.read(
            "SELECT COUNT(*) AS files, COALESCE(SUM(size), 0) AS size FROM folio_chapters"
            " WHERE gone = 0 AND file = '' AND work IN (SELECT id FROM folio_works WHERE origin = 'folder')"
        )
        return Figures(media=Media(rows[0]["files"], rows[0]["size"]))

    @property
    def routes(self) -> Sequence[Route]:
        changing = self._changing
        return (
            Route("GET", "overview", self._overview),
            Route("GET", "works", self._works),
            Route("GET", "work/{id}", self._work),
            Route("POST", "work", changing(self._change)),
            Route("POST", "read", changing(self._read), MAX_LIST),
            Route("GET", "open/{id}", self._open),
            Route("GET", "page/{id}", self._page),
            Route("GET", "cover/{id}", self._cover),
            Route("POST", "progress", changing(self._progress)),
            Route("POST", "shelf", changing(self._shelf)),
            Route("POST", "shelf-remove", changing(self._remove_shelf)),
            Route("POST", "shelf-order", changing(self._order_shelves)),
            Route("POST", "mark", changing(self._mark)),
            Route(
                "GET", "marks", lambda call: {"items": self.desk.library.all_marks(call.number("start", 0))}
            ),
            Route(
                "GET", "history", lambda call: {"items": self.desk.library.history(call.number("start", 0))}
            ),
            Route("POST", "forget", changing(self._forget), MAX_LIST),
            Route("POST", "scan", lambda call: {"job": self.desk.start_scan()}),
            Route("POST", "take", self._take),
            Route("POST", "delete", changing(self._delete), MAX_LIST),
            Route("GET", "feeds", lambda call: {"items": self.desk.feeds.all()}),
            Route("GET", "feed/{id}", self._browse),
            Route("POST", "feed", changing(self._save_feed)),
            Route("POST", "feed-remove", changing(self._remove_feed)),
            Route("GET", "extensions", self._extensions),
            Route(
                "GET", "offers", lambda call: self.desk.extensions.offers(fresh=call.text("fresh", 1) == "1")
            ),
            Route("GET", "icon", self._icon),
            Route(
                "POST", "repository", lambda call: self.desk.repositories.add_all(call.text("url", 20_000))
            ),
            Route("POST", "repository-remove", self._remove_repository),
            Route("POST", "install", self._install, MAX_LIST),
            Route("POST", "uninstall", changing(self._uninstall)),
            Route("GET", "site", lambda call: self.desk.sites.about(call.text("id"))),
            Route("GET", "home", lambda call: {"sections": self.desk.sites.home(call.text("id"))}),
            Route("POST", "browse", lambda call: self.desk.sites.browse(call.text("id"), call.data)),
            Route("POST", "everywhere", self._everywhere),
            Route(
                "GET",
                "everywhere/{job}",
                lambda call: self.desk.everywhere.answers(call.params["job"], call.number("from", 0)),
            ),
            Route("GET", "options", self._options),
            Route("POST", "session", self._session),
            Route("POST", "window", lambda call: self.desk.checks.start(call.text("id"), here=call.here)),
            Route("POST", "option", self._option),
            Route("POST", "login", self._login),
            Route("POST", "keep", changing(self._keep)),
            Route("POST", "keep-list", changing(self._keep_list)),
            Route("POST", "refresh", self._refresh),
            Route("POST", "check", self._check),
            Route("POST", "download", self._download, MAX_LIST),
            Route("POST", "export", self._export, MAX_LIST),
            Route("POST", "backup", lambda call: {"job": self._submit("backup", {}, t("Backup of Folio"))}),
            Route("POST", "restore", self._restore),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "scan": JobHandler(
                lambda job, params: self.desk.run_scan(job, params), timeout=6 * 3600.0, keep=1.0
            ),
            "take": JobHandler(self._run_take, timeout=3600.0, max_bytes=64 * 1024**3),
            "download": JobHandler(
                lambda job, params: self.desk.downloader.run(job, params),
                parallel=2,
                timeout=24 * 3600.0,
                keep=600.0,
                max_bytes=64 * 1024**3,
                resume=True,
            ),
            "everywhere": JobHandler(
                lambda job, params: self.desk.everywhere.run(job, params),
                parallel=2,
                timeout=1800.0,
                keep=600.0,
            ),
            "install": JobHandler(
                lambda job, params: self.desk.extensions.install(job, params),
                timeout=1800.0,
                keep=600.0,
                max_bytes=8 * 1024**3,
            ),
            "window": JobHandler(lambda job, params: self.desk.checks.run(job, params), timeout=360.0),
            "check": JobHandler(
                lambda job, params: self.desk.downloader.check(job, params), timeout=2 * 3600.0, keep=600.0
            ),
            "export": JobHandler(
                lambda job, params: self.desk.downloader.export(job, params),
                timeout=2 * 3600.0,
                max_bytes=16 * 1024**3,
            ),
            "backup": JobHandler(lambda job, params: self.desk.backup.save(job, params), timeout=600.0),
            "restore": JobHandler(
                lambda job, params: self.desk.backup.restore(job, params), timeout=1800.0, keep=600.0
            ),
        }

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        """After a change, the pages on other devices show the new state."""

        def handle(call: Call) -> Reply:
            reply = handler(call)
            self.context.tell_pages()
            return reply

        return handle

    # --- The library ---

    def _overview(self, call: Call) -> Reply:
        """What the library page shows besides the works themselves."""
        desk = self.desk
        return {
            **desk.library.counts(), "unfinished": desk.library.unfinished(), "scan": desk.scan_if_old(),
            "chosen": bool(self.context.settings.get("folders")), "available": bool(desk.folders.folders()),
        }  # fmt: skip

    def _works(self, call: Call) -> Reply:
        return self.desk.library.find(
            search=call.text("search"), status=call.text("status", 20), shelf=max(0, call.number("shelf", 0)),
            unread=call.text("unread", 1) == "1", sort=call.text("sort", 20), start=call.number("start", 0),
            limit=call.number("limit", MAX_PAGE),
        )  # fmt: skip

    def _work(self, call: Call) -> Reply:
        found = self.desk.library.show(id_of(call.params))
        return {**found, "source": self.desk.online.name(found["origin"])}

    def _change(self, call: Call) -> Reply:
        names = ("status", "mode", "notes", "shelves")
        if len(call.text("notes", MAX_NOTES + 1)) > MAX_NOTES:
            raise Problem("These notes are too long.")
        self.desk.library.change(
            id_of(call.data), {name: call.data[name] for name in names if name in call.data}
        )
        return {}

    def _read(self, call: Call) -> Reply:
        read = call.data.get("read") is True
        if "work" in call.data:
            self.desk.library.mark_all(id_of(call.data, "work"), read)
        else:
            self.desk.library.mark_read(ids_of(call), read)
        return {}

    def _delete(self, call: Call) -> Reply:
        """Delete files that Folio keeps itself. Files in the folders of the user are never touched."""
        return {"count": self.desk.delete(ids_of(call))}

    # --- Reading ---

    def _open(self, call: Call) -> Reply:
        """Everything the reader needs to know about one chapter."""
        desk = self.desk
        row = desk.library.chapter(id_of(call.params))
        sizes = desk.books.sizes(row)
        if row["pages"] != len(sizes):  # It was not looked at yet.
            desk.library.count_pages(row["id"], len(sizes))
        return {
            "id": row["id"], "work": row["work"], "work_title": row["work_title"], "title": row["title"],
            "number": row["number"], "volume": row["volume"], "page": row["page"], "read": bool(row["read"]),
            "mode": row["chosen_mode"] or row["mode"], "chosen_mode": row["chosen_mode"],
            "version": desk.books.version(row), "drawn": (row["file_kind"] or row["kind"]) == "pdf",
            "live": desk.books.is_remote(row),
            "texts": desk.books.texts(row), "sizes": sizes, "marks": desk.library.marks_of(row["id"]),
            **desk.library.neighbours(row),
        }  # fmt: skip

    def _page(self, call: Call) -> Reply:
        desk = self.desk
        row = desk.library.chapter(id_of(call.params))
        data, media_type = desk.books.page(row, call.number("at", 0), max(0, call.number("edge", 0)))
        return picture(data, media_type)

    def _cover(self, call: Call) -> Reply:
        path = self.desk.books.cover(id_of(call.params))
        if path is None:
            raise Problem("There is no cover.", status=404)
        return FileReply(path, "image/webp", immutable=True)

    def _progress(self, call: Call) -> Reply:
        return self.desk.library.progress(id_of(call.data), max(0, call.number("page", 0)))

    # --- Shelves, bookmarks, history ---

    def _shelf(self, call: Call) -> Reply:
        return {"id": self.desk.library.save_shelf(call.text("name", MAX_NAME * 2), id_of(call.data))}

    def _remove_shelf(self, call: Call) -> Reply:
        self.desk.library.remove_shelf(id_of(call.data))
        return {}

    def _order_shelves(self, call: Call) -> Reply:
        shelves = call.data.get("shelves")
        self.desk.library.order_shelves(shelves[:MAX_SHELVES] if isinstance(shelves, list) else ())
        return {}

    def _mark(self, call: Call) -> Reply:
        note = call.data.get("note")
        chapter = id_of(call.data)
        self.desk.library.mark(
            chapter, call.number("page", -1), note[:MAX_NOTE] if isinstance(note, str) else None
        )
        return {"marks": self.desk.library.marks_of(chapter)}

    def _forget(self, call: Call) -> Reply:
        self.desk.library.forget(None if call.data.get("all") is True else ids_of(call))
        return {}

    # --- Catalogs on the internet ---

    def _browse(self, call: Call) -> Reply:
        return self.desk.feeds.browse(call.params["id"], call.text("to", 24), call.text("words", 200).strip())

    def _save_feed(self, call: Call) -> Reply:
        password = call.data.get("password")
        feed = self.desk.feeds.save(
            call.text("url", 2000), call.text("name", MAX_NAME), call.text("user", 200),
            password[:500] if isinstance(password, str) else None,
        )  # fmt: skip
        return {"id": feed}

    def _remove_feed(self, call: Call) -> Reply:
        self.desk.feeds.remove(call.text("id", 16))
        return {}

    # --- Extensions for sites ---

    def _extensions(self, call: Call) -> Reply:
        """What is installed. This never asks anybody on the internet."""
        extensions = self.desk.extensions
        return {
            "allowed": extensions.allowed, "ready": extensions.engine.ready, "items": extensions.all(),
            "repositories": self.desk.repositories.all(),
        }  # fmt: skip

    def _icon(self, call: Call) -> Reply:
        path = self.desk.extensions.offered_icon(call.text("id"), call.text("repository", 16))
        if path is None:
            raise Problem("There is no picture.", status=404)
        return FileReply(path, "image/webp")

    def _remove_repository(self, call: Call) -> Reply:
        self.desk.repositories.remove(call.text("id", 16))
        return {}

    def _install(self, call: Call) -> Reply:
        files, offers = call.data.get("files"), call.data.get("offers")
        params: dict[str, Any] = {"refs": [], "offers": []}
        if files:
            params["refs"] = [file.ref for file in self.context.inputs.open_all(files, ("extension",))]
        elif isinstance(offers, list):
            pairs = [
                (item.get("repository"), item.get("id")) for item in offers[:300] if isinstance(item, dict)
            ]
            params["offers"] = [
                [first, name] for first, name in pairs if isinstance(first, str) and isinstance(name, str)
            ]
        total = len(params["refs"]) + len(params["offers"])
        if not total:
            raise Problem("Choose at least one extension.")
        title = many(total, "Install an extension", "Install {n} extensions")
        return {"job": self._submit("install", params, title, total)}

    def _uninstall(self, call: Call) -> Reply:
        self.desk.extensions.remove(call.text("id"))
        return {}

    def _everywhere(self, call: Call) -> Reply:
        language, level = call.text("language", 40), call.number("level", -1)
        return self.desk.everywhere.start(call.text("words", 1000), language, None if level < 0 else level)

    def _options(self, call: Call) -> Reply:
        extensions, name = self.desk.extensions, call.text("id")
        # The dialog about a check comes when the site refuses everything, so it must not ask the extension.
        items = [] if call.text("only") == "session" else extensions.settings(name)
        return {"items": items, "session": self.desk.checks.session(name, here=call.here)}

    def _session(self, call: Call) -> Reply:
        if call.data.get("clear") is True:
            self.desk.checks.clear(call.text("id"))
            return {}
        cookies = call.data.get("cookies")
        cookies = cookies[:50_000] if isinstance(cookies, str) else None
        self.desk.checks.enter(call.text("id"), call.text("agent", 1000), cookies)
        return {}

    def _option(self, call: Call) -> Reply:
        self.desk.extensions.change(call.text("id"), call.text("key", 300), call.data.get("value"))
        return {}

    def _login(self, call: Call) -> Reply:
        extensions, name, key = self.desk.extensions, call.text("id"), call.text("key", 300)
        if call.data.get("out") is True:
            extensions.logout(name, key)
        else:
            extensions.login(name, key, call.text("user", 500), str(call.data.get("password") or "")[:500])
        return {}

    def _keep(self, call: Call) -> Reply:
        self.desk.library.keep(id_of(call.data), call.data.get("kept") is True)
        return {}

    def _keep_list(self, call: Call) -> Reply:
        return {"work": self.desk.feeds.keep_list(call.text("feed", 16), call.text("to", 24))}

    def _refresh(self, call: Call) -> Reply:
        """Ask the source of one work for news while somebody waits."""
        fresh = self.desk.online.update(id_of(call.data))
        if fresh:
            self.context.tell_pages()
        return {"fresh": fresh}

    # --- Longer work ---

    def _submit(self, kind: str, params: dict[str, Any], title: str, total: int = 0) -> dict[str, Any]:
        return self.context.submit(kind, params, title=title, total=total).snapshot()

    def _check(self, call: Call) -> Reply:
        return {"job": self._submit("check", {}, t("Checking for new chapters"))}

    def _download(self, call: Call) -> Reply:
        ids = self._chosen(call)
        return {
            "job": self._submit(
                "download",
                {"ids": ids},
                many(len(ids), "Download {n} chapter", "Download {n} chapters"),
                len(ids),
            )
        }

    def _export(self, call: Call) -> Reply:
        ids, folder, to = self._chosen(call), call.text("folder", 64), call.text("to", 50)
        if folder:
            self.context.shared.find(folder)
        return {
            "job": self._submit(
                "export",
                {"ids": ids, "folder": folder, "to": to},
                many(len(ids), "Save {n} chapter", "Save {n} chapters"),
                len(ids),
            )
        }

    def _chosen(self, call: Call) -> list[int]:
        from veil.addons.folio.downloads import chosen

        ids = chosen(self.context.database, ids_of(call))
        if not ids:
            raise Problem("These chapters are no longer there.", status=404)
        return ids

    def _restore(self, call: Call) -> Reply:
        (file,) = self.context.inputs.open_all([call.text("file", 200)], ("backup", "text"))
        return {
            "job": self._submit("restore", {"ref": file.ref}, t("Restore “{name}”", name=file.name[:100]))
        }

    # --- Files for other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        return self.desk.find_files(search, start, limit) if "book" in kinds else FilePage([], 0)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        return self.desk.locate_file(id_of({"id": item_id}))

    # --- Files that are handed over ---

    def _take(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), ("book",))
        title = (
            t("Add “{name}”", name=files[0].name[:100])
            if len(files) == 1
            else t("Add {count} files to Folio", count=len(files))
        )
        params = {"refs": [[file.ref, file.name] for file in files]}
        return {"job": self.context.submit("take", params, title=title, total=len(files)).snapshot()}

    def _run_take(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return self.desk.taker.take(job, params)
