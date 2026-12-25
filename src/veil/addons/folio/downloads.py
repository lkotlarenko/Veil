# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Jobs that bring chapters to this computer, look for new ones, and hand chapters out as files."""

from __future__ import annotations

import io
import shutil
import zipfile
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import IO, Any
from xml.sax.saxutils import escape

from veil.addons.folio.books import Books
from veil.addons.folio.chapters import chapter_name
from veil.addons.folio.library import Library
from veil.addons.folio.online import Online
from veil.addons.folio.store import BookStore
from veil.core.batch import Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.filing import clean_up, has_room, save_new
from veil.core.i18n import in_this_language, t
from veil.core.jobs import Job
from veil.core.media_types import EXTENSIONS, looks_like_media, picture_type
from veil.core.zipping import safe_name, unique
from veil.security.files import private_folder
from veil.security.paths import folder_inside

PAGES_AT_ONCE = 3
SOURCES_AT_ONCE = 4
ATTEMPTS = 3
ENDINGS = {
    kind: next(ending for ending, name in EXTENSIONS.items() if name == kind) for kind in EXTENSIONS.values()
}
Picture = Callable[[int], bytes]


def comic_info(row: Any, work: Any) -> bytes:
    """Describe a chapter for other readers."""
    import json

    texts = {
        "Title": row["title"], "Series": work["title"], "Number": _short(row["number"]), "Volume": _short(row["volume"]),
        "Summary": work["about"], "Writer": ", ".join(json.loads(work["people"])), "Tags": ", ".join(json.loads(work["tags"])),
        "Web": row["link"] or work["link"], "LanguageISO": row["language"],
        "Manga": "YesAndRightToLeft" if (work["chosen_mode"] or work["mode"]) == "rtl" else "",
    }  # fmt: skip
    clean = {
        name: "".join(sign for sign in text if sign.isprintable() or sign == "\n")
        for name, text in texts.items()
    }
    parts = "".join(f"<{name}>{escape(text)}</{name}>" for name, text in clean.items() if text)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<ComicInfo>{parts}</ComicInfo>\n'.encode()


def _short(number: float | None) -> str:
    return "" if number is None else f"{number:g}"


def bind(path: Path, pages: int, picture: Callable[[int], Path], info: bytes) -> None:
    """Put pictures into a CBZ file, as they are. They are compressed already."""
    with zipfile.ZipFile(path, "x", zipfile.ZIP_STORED) as archive:
        archive.writestr("ComicInfo.xml", info)
        for at in range(pages):
            source = picture(at)
            with source.open("rb") as file:
                ending = ENDINGS[picture_type(file.read(16))]
            archive.write(source, f"{at + 1:04}{ending}")


class Downloader:
    def __init__(
        self, context: AddonContext, library: Library, books: Books, store: BookStore, online: Online
    ) -> None:
        self._context = context
        self._database = context.database
        self._library = library
        self._books = books
        self._store = store
        self._online = online

    # --- Downloads ---

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        batch, ids = Batch(job), params["ids"]
        job.progress(done=0, total=len(ids))
        for chapter in ids:
            rows = self._database.read(
                "SELECT c.*, w.title AS work_title FROM folio_chapters c JOIN folio_works w ON w.id = c.work WHERE c.id = ?",
                chapter,
            )
            name = f"{rows[0]['work_title']}: {chapter_name(rows[0])}" if rows else t("A chapter")
            job.progress(current=name)
            batch.count(name, lambda chapter=chapter: self._download(job, chapter))  # type: ignore[misc]
            self._context.tell_pages()
        if batch.failed == len(ids):
            raise Problem(batch.failures[0]["error"])
        return batch.result()

    def _download(self, job: Job, chapter: int) -> None:
        row = self._library.chapter(chapter)
        if row["kind"] != "online" or row["file"]:
            return  # It is here already.
        self._store.check_room(1)
        folder = private_folder(job.folder / "chapter")
        try:
            path = folder / "book"
            kind = self._online.source(row["origin"]).file(row)
            if kind:
                self._online.source(row["origin"]).save(row, path, job)
                with path.open("rb") as file:
                    kind = "pdf" if file.read(4) == b"%PDF" else "zip"
            else:
                kind = "zip"
                self._collect(job, row, folder, path)
            # Every page is opened once before the chapter counts as downloaded.
            sizes = self._books.look(path, kind, sizes=True, job=job)["sizes"]
            broken = [at + 1 for at, size in enumerate(sizes) if not all(size)]
            if broken:
                raise Problem(t("Page {page} arrived damaged. Please try again later.", page=broken[0]))
            size = path.stat().st_size
            stored = self._store.add(path, kind, job.check)
            try:
                if not self._database.write(
                    "UPDATE folio_chapters SET file = ?, size = ?, modified = ?, pages = ? WHERE id = ? AND file = ''",
                    stored, size, self._store.now(), len(sizes), chapter,
                ):  # fmt: skip
                    raise Problem("This chapter is no longer there.")
            except BaseException:
                self._store.remove([stored])
                raise
        finally:
            job.forget_bytes(sum(file.stat().st_size for file in folder.iterdir() if file.is_file()))
            shutil.rmtree(folder, ignore_errors=True)

    def _collect(self, job: Job, row: Any, folder: Path, path: Path) -> None:
        """Get all pages of a chapter and bind them."""
        # Notes between the pictures are only for reading online.
        pages = [page for page in self._online.pages(row, job) if "text" not in page.data]
        if not pages:
            raise Problem("This chapter only has text, so it can only be read online.")
        source = self._online.source(row["origin"])
        ready = 0

        def fetch(at: int) -> None:
            nonlocal ready
            for attempt in range(1, ATTEMPTS + 1):
                job.check()
                try:
                    source.picture(row, pages[at], folder / f"{at}.part", job)
                    break
                except Problem:
                    if attempt == ATTEMPTS:
                        raise
                    job.pause(1.5 * attempt)
            ready += 1
            job.progress(part=ready / (len(pages) + 1))

        pool = ThreadPoolExecutor(PAGES_AT_ONCE, "folio-page")
        try:
            for done in [pool.submit(in_this_language(fetch), at) for at in range(len(pages))]:
                done.result()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        if not has_room(folder, sum(file.stat().st_size for file in folder.iterdir())):
            job.stop("There is not enough free disk space.")
        job.check()
        bind(
            path,
            len(pages),
            lambda at: folder / f"{at}.part",
            comic_info(row, self._library.row(row["work"])),
        )

    # --- Looking for new chapters ---

    def check(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Ask the sources of works for new chapters. Only a person starts this."""
        works = params.get("works") or [
            row["id"] for row in self._database.read(
                "SELECT id FROM folio_works WHERE kept = 1 AND origin NOT IN ('folder', 'own') AND status <> 'dropped'"
                " ORDER BY opened DESC"
            )
        ]  # fmt: skip
        batch, found = Batch(job), list[dict[str, Any]]()
        by_source: dict[str, list[Any]] = defaultdict(list)
        for work in works:
            row = self._library.row(work)
            by_source[row["origin"]].append(row)
        job.progress(done=0, total=len(works))

        def ask(rows: list[Any]) -> None:
            for row in rows:  # One after another, so that no site gets many questions at once.
                batch.count(row["title"], lambda row=row: note(row, self._online.update(row["id"], job)))  # type: ignore[misc]

        def note(row: Any, fresh: int) -> None:
            if fresh:
                found.append({"id": row["id"], "title": row["title"], "fresh": fresh})

        with ThreadPoolExecutor(SOURCES_AT_ONCE, "folio-check") as pool:
            for done in [pool.submit(in_this_language(ask), rows) for rows in by_source.values()]:
                done.result()
        self._context.tell_pages()
        if works and batch.failed == len(works):
            raise Problem(batch.failures[0]["error"])
        return {
            "works": len(works),
            "found": sorted(found, key=lambda item: str(item["title"])),
            **batch.result(),
        }

    # --- Handing out ---

    def file_name(self, row: Any, kind: str) -> str:
        if row["origin"] == "folder" and kind != "images":
            return str(row["key"]).rpartition("/")[2]
        name = " - ".join(filter(None, (row["work_title"], chapter_name(row, short=True))))
        return safe_name(name, "Chapter") + (".pdf" if kind == "pdf" else ".cbz")

    def export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        """Save chapters as files on the device, in another addon, or as pictures in a shared folder."""
        rows = [self._library.chapter(chapter) for chapter in params["ids"]]
        batch = Batch(job)
        job.progress(done=0, total=len(rows))
        if params["folder"]:
            target = self._context.shared.find(params["folder"])
            saved = 0
            for row in rows:
                name = f"{row['work_title']}: {chapter_name(row)}"

                def save(row: Any = row) -> None:
                    nonlocal saved
                    saved += self._to_folder(job, row, target)

                batch.count(name, save)
            if batch.failed == len(rows):
                raise Problem(batch.failures[0]["error"])
            return {"saved": saved, "folder": target.name, **batch.result()}
        folder, names = private_folder(job.folder / "books"), set[str]()
        files: list[Path] = []
        for row in rows:

            def add(row: Any = row) -> None:
                files.append(self._as_file(job, row, folder, names))

            batch.count(chapter_name(row), add)
        if not files:
            raise Problem(batch.failures[0]["error"])
        if params["to"]:
            for file in files:
                job.check()
                self._context.inputs.keep(params["to"], file.name, file)
            shutil.rmtree(folder, ignore_errors=True)
            return {"count": len(files), "to": params["to"], **batch.result()}
        if len(files) == 1:
            files[0].replace(job.folder / files[0].name)
            job.file = files[0].name
        else:
            name = f"{safe_name(rows[0]['work_title'], 'Folio')}.zip"
            with zipfile.ZipFile(job.folder / name, "x", zipfile.ZIP_STORED) as archive:
                for file in files:
                    job.check(file.stat().st_size)
                    archive.write(file, file.name)
            job.file = name
        shutil.rmtree(folder, ignore_errors=True)
        return {"count": len(files), "to": "", "name": job.file, **batch.result()}

    def _as_file(self, job: Job, row: Any, folder: Path, names: set[str]) -> Path:
        path, kind = self._books.locate(row)
        target = folder / unique("", self.file_name(row, kind), names)
        if kind != "images":
            with path.open("rb") as source, target.open("xb") as output:
                Batch(job).copy(source.read, output)
            return target
        pictures = private_folder(job.folder / "pages")
        try:
            count = self._books.look(path, kind, job=job)["pages"]

            def page(at: int) -> Path:
                file = pictures / str(at)
                data, _media_type = self._books.page(row, at, 0, job)
                job.check(len(data))
                file.write_bytes(data)
                job.progress(part=at / count)
                return file

            bind(target, count, page, comic_info(row, self._library.row(row["work"])))
        finally:
            shutil.rmtree(pictures, ignore_errors=True)
        return target

    def _to_folder(self, job: Job, row: Any, shared: Any) -> int:
        """Save the pages as pictures. Pictures that are there already stay as they are."""
        path, kind = self._books.locate(row)
        name = " - ".join(filter(None, (row["work_title"], chapter_name(row, short=True))))
        try:
            target = folder_inside(shared.path, safe_name(name, "Chapter"))
        except OSError:
            target = None
        if target is None:
            raise Problem(t("Veil cannot write into “{name}”. Choose another folder.", name=shared.name))
        clean_up(target)
        count, saved = int(self._books.look(path, kind, job=job)["pages"]), list[Path]()
        try:
            for at in range(count):
                if not has_room(target):
                    job.stop("There is not enough free space for this folder.")
                data, media_type = self._books.page(row, at, 0, job)
                job.check(len(data))
                file = f"{at + 1:04}{ENDINGS[media_type]}"

                def fill(output: IO[bytes], data: bytes = data) -> None:
                    shutil.copyfileobj(io.BytesIO(data), output)

                if save_new(target, file, fill, looks_like_media):
                    saved.append(target / file)
                job.progress(part=at / count)
        finally:
            self._context.shared.added(shared, saved)
        return len(saved)


def chosen(database: Any, ids: Sequence[int]) -> list[int]:
    """Return the ids of chapters that exist, in the order for reading."""
    found: list[int] = []
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        marks = ",".join("?" * len(part))
        found += [
            row["id"] for row in database.read(
                f"SELECT id FROM folio_chapters WHERE gone = 0 AND id IN ({marks}) ORDER BY work, place", *part  # noqa: S608
            )
        ]  # fmt: skip
    return found
