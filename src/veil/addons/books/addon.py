# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Books: the e-books of a person, and a reader that remembers their place, marks and time."""

from __future__ import annotations

import io
import json
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

from veil.addons.books.given import SharedBooks
from veil.addons.books.kinds import book_kind
from veil.addons.books.library import SORTS, Choice, Library
from veil.addons.books.marks import Marks
from veil.addons.books.prepared import Reader, Ready, is_text
from veil.addons.books.reading import SPANS, Reading
from veil.addons.books.shelves import Shelves, book_ids
from veil.addons.books.tools import BookTools
from veil.core.batch import Batch
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Media, Number, Part, Point, Ranking, shares
from veil.core.finding import Found, Query
from veil.core.folder_index import number_in
from veil.core.glances import Glance
from veil.core.i18n import many, number_text, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.media_types import picture_type
from veil.core.routes import MAX_LIST_BODY, Call, FileReply, Reply, Route, StreamReply
from veil.core.text.blocks import Hit, find, find_in

RESCAN_AFTER = 60.0
SHORT_WAIT = 1.5  # Seconds that a list for other addons waits for new files.
MAX_HITS = 200
OFFERED = ("ebook", "book", "text")
EDGES = (900, 1400, 2000, 2800, 4000)


def length_text(seconds: float) -> str:
    """How long somebody read, such as "3 h 20 min"."""
    minutes = round(seconds / 60)
    if minutes < 60:
        return t("{minutes} min", minutes=number_text(minutes))
    return t("{hours} h {minutes} min", hours=number_text(minutes // 60), minutes=minutes % 60)


class BooksAddon(SharedBooks, BookTools):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.reader = Reader(context)
        self.library = Library(context.database, lambda: context.folders("folders"), self.own_store, self.reader)  # fmt: skip
        self.shelves = Shelves(context.database, self.library)
        self.marks = Marks(context.database, self.library)
        self.reading = Reading(context.database, self.library)
        self._scan_lock = threading.Lock()
        self._scan = ""  # The id of the last search for books.
        self._scanned = -RESCAN_AFTER
        self._awaited = False  # Somebody has just chosen folders, and wants to see what is in them.
        self._opening: dict[
            int, str
        ] = {}  # Jobs that prepare a book, so that two pages wait for the same one.
        context.settings.on_change.append(self._folders_changed)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "library", self.show_library),
            Route("POST", "scan", lambda call: {"job": self.start_scan()}),
            Route("POST", "take", self.take),
            Route("GET", "books", self.books),
            Route("GET", "authors", lambda call: self._groups("author", call)),
            Route("GET", "series", lambda call: self._groups("series", call)),
            Route("GET", "places", self.places),
            Route("GET", "book/{id}", lambda call: {"book": self.library.show(call.params["id"])}),
            Route("POST", "book/change", self.change),
            Route("POST", "book/judge", self.judge),
            Route("POST", "book/remove", self.remove, MAX_LIST_BODY),
            Route("POST", "book/forget", self.forget_book),
            Route("GET", "cover/{id}", lambda call: FileReply(self.library.cover(call.params["id"], large=call.text("size", 10) == "large"), "image/webp", immutable=True)),
            Route("GET", "download/{id}", self.download),
            Route("GET", "shelves", lambda call: {"shelves": self.shelves.all()}),
            Route("POST", "shelf/save", self.save_shelf),
            Route("POST", "shelf/put", self.put_on_shelf, MAX_LIST_BODY),
            Route("POST", "shelf/take", self.take_from_shelf, MAX_LIST_BODY),
            Route("POST", "shelf/delete", self.delete_shelf),
            Route("POST", "open", self.open),
            Route("GET", "section/{id}", self.section),
            Route("GET", "picture/{id}", self.picture),
            Route("GET", "page/{id}", self.page),
            Route("GET", "find/{id}", self.find),
            Route("POST", "place", self.note_place),
            Route("GET", "marks/{id}", lambda call: {"marks": self.marks.of(call.params["id"])}),
            Route("GET", "marks", self.all_marks),
            Route("POST", "mark/save", self.save_mark),
            Route("POST", "mark/delete", self.delete_mark),
            Route("GET", "note/{id}", self.as_note),
            Route("POST", "card", self.make_card),
            Route("GET", "statistics", lambda call: self.reading.statistics(call.text("span", 10) if call.text("span", 10) in SPANS else "month")),
            Route("POST", "goal", self.set_goal),
            Route("POST", "forget", self.forget),
        )  # fmt: skip

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "scan": JobHandler(run=self._run_scan, timeout=6 * 3600.0, keep=1.0),
            "take": JobHandler(run=self._run_take, timeout=3600.0, keep=600.0, needs_space=1),
            "open": JobHandler(run=self._run_open, parallel=2, timeout=1200.0, keep=5.0, needs_space=1),
        }

    def close(self) -> None:
        self.reader.close()

    def carry_over(self) -> Any:
        return self.context.settings.get("folders"), self._scanned

    def carry_on(self, kept: Any) -> None:
        if kept[0] == self.context.settings.get("folders"):
            self._scanned = kept[1]

    # --- Looking for books ---

    def _folders_changed(self, name: str) -> None:
        if name != "folders":
            return
        self._scanned = -RESCAN_AFTER
        self._awaited = True
        self.library.leave_folders(self.context.settings.get("folders"))
        self.context.tell_pages()

    def start_scan(self, *, background: bool = False) -> dict[str, Any]:
        """Look for new books. There is only one search at a time."""
        with self._scan_lock:
            running = self.context.job(self._scan)
            if running is not None and running.state in UNFINISHED:
                return running.snapshot() if background else self.context.hurry(running).snapshot()
            job = self.context.submit("scan", {}, title="Looking for new books", background=background)
            self._scan = job.id
            return job.snapshot()

    def _scan_if_old(self) -> dict[str, Any] | None:
        if not self.context.settings.get("folders") or time.monotonic() - self._scanned <= RESCAN_AFTER:
            return None
        try:
            return self.start_scan(background=not self._awaited)
        except Problem:
            return None  # The books that are already known can still be shown.

    def _run_scan(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        before = self.context.settings.get("folders")
        found = self.library.scan(job)
        if self.context.settings.get("folders") == before:
            self._scanned = time.monotonic()
            self._awaited = False
        else:  # The user chose other folders in the meantime.
            self.library.leave_folders(self.context.settings.get("folders"))
        if found["changed"] or found["read"]:
            self.context.tell_pages()
        return found

    def files_added(self, folder: Path, files: Sequence[Path]) -> None:
        if files and self.library.add(folder, files):
            self.context.tell_pages()

    # --- Files for and from other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if not set(kinds) & {"ebook", "book"}:
            return FilePage([], 0)
        if start == 0 and (scan := self._scan_if_old()):
            deadline = time.monotonic() + SHORT_WAIT
            while time.monotonic() < deadline and (job := self.context.job(scan["id"])) and job.state in UNFINISHED:  # fmt: skip
                time.sleep(0.02)
        books, total = self.library.books(Choice(search=search), start, limit)
        items = [
            {"id": str(file.id), "name": file.name, "kind": file.kind, "size": file.size, "thumb": f"cover/{file.id}" if file.small else ""}
            for file in (self._file(book["id"]) for book in books) if file.kind in kinds
        ]  # fmt: skip
        return FilePage(items, total)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        try:
            path, _ = self.library.locate(item_id)
        except Problem:
            return None
        return OfferedFile(path, path.name)

    def keep_file(self, name: str, path: Path) -> str:
        """Save a book that another addon made."""
        number = self.keep_copy(name, path)
        self.context.tell_pages()
        return Path(str(self.library.row(number)["relative"])).name

    def take(self, call: Call) -> Reply:
        """Copy books of other addons or devices. The originals stay where they are."""
        files = self.context.inputs.open_all(call.data.get("files"), OFFERED)
        title = t("Add “{name}”", name=files[0].name[:100]) if len(files) == 1 else many(len(files), "Add one book", "Add {n} books")  # fmt: skip
        params = {"refs": [[file.ref, file.name] for file in files]}
        return {"job": self.context.submit("take", params, title=title, total=len(files)).snapshot()}

    def _run_take(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        batch, books = Batch(job), list[int]()

        def add(ref: str, name: str) -> None:
            file = self.context.inputs.open(ref)
            job.check(file.size)
            books.append(self.keep_copy(name, file.path))
            if ref.startswith("upload:"):
                self.context.inputs.remove(ref)

        job.progress(done=0, total=len(params["refs"]))
        for ref, name in params["refs"]:
            batch.count(name, lambda ref=ref, name=name: add(ref, name))  # type: ignore[misc]
        if batch.failed == len(params["refs"]):
            raise Problem(batch.failures[0]["error"])
        return {**batch.result(), "text": many(len(books), "One book was added.", "{n} books were added."), "books": books}  # fmt: skip

    # --- The library ---

    def show_library(self, call: Call) -> Reply:
        """What the page of Books needs first."""
        count, size = self.library.size()
        week = self.reading.seconds_since(self.library.today().replace(day=1))
        return {
            "chosen": bool(self.context.settings.get("folders")), "scan": self._scan_if_old(), "books": count, "size": size, "going": self.library.going_on(),
            "newest": self.library.books(Choice(sort="newest"), 0, 12)[0], "statuses": self.library.statuses(), "goal": self.reading.goal(),
            "streak": self.reading.streak(), "month": week,
        }  # fmt: skip

    def books(self, call: Call) -> Reply:
        sort = call.text("sort", 20)
        choice = Choice(call.text("view", 10) or "all", call.text("of", 2000), call.text("search", 200), sort if sort in {*SORTS, "own"} else "title")  # fmt: skip
        books, total = self.library.books(choice, call.number("from", 0), call.number("limit", 100))
        reply: dict[str, Any] = {"books": books, "total": total}
        if choice.view == "place":
            reply["name"] = self.library.place_name(choice.of)
        elif choice.view == "shelf":
            row = self.shelves.row(number_in(choice.of))
            reply["name"] = row["name"]
        return reply

    def _groups(self, column: str, call: Call) -> Reply:
        items, total = self.library.groups(column, call.text("search", 200), call.number("from", 0))
        return {"items": items, "total": total}

    def places(self, call: Call) -> Reply:
        inside = call.text("inside", 2000)
        found = self.library.places(inside)
        if found is None:
            raise Problem("This folder is no longer available.", status=404)
        own = str(self.library.own_folder())
        items = [{"id": place, "name": t("Added to Veil") if place == own else name, "books": books} for place, name, books in found if books or place != own]  # fmt: skip
        return {"items": items, "name": self.library.place_name(inside) if inside else ""}

    def change(self, call: Call) -> Reply:
        self.library.change(call.data.get("id"), call.data)
        self.context.tell_pages()
        return {"book": self.library.show(call.data.get("id"))}

    def judge(self, call: Call) -> Reply:
        self.library.judge(call.data.get("id"), call.data)
        self.context.tell_pages()
        return {"book": self.library.show(call.data.get("id"))}

    def remove(self, call: Call) -> Reply:
        removed = self.library.remove(book_ids(call.data.get("books")))
        self.context.tell_pages()
        return {"removed": removed}

    def forget_book(self, call: Call) -> Reply:
        self.library.forget(call.data.get("id"))
        self.context.tell_pages()
        return {}

    def download(self, call: Call) -> Reply:
        path, _ = self.library.locate(call.params["id"])
        return FileReply(path, "application/octet-stream", path.name)

    # --- Shelves ---

    def save_shelf(self, call: Call) -> Reply:
        shelf = self.shelves.save(number_in(call.data.get("id")), call.text("name"))
        if call.data.get("books"):
            self.shelves.put(shelf, book_ids(call.data["books"]))
        self.context.tell_pages()
        return {"id": shelf}

    def put_on_shelf(self, call: Call) -> Reply:
        added = self.shelves.put(number_in(call.data.get("id")), book_ids(call.data.get("books")))
        self.context.tell_pages()
        return {"added": added}

    def take_from_shelf(self, call: Call) -> Reply:
        self.shelves.take(number_in(call.data.get("id")), book_ids(call.data.get("books")))
        self.context.tell_pages()
        return {}

    def delete_shelf(self, call: Call) -> Reply:
        self.shelves.delete(number_in(call.data.get("id")))
        self.context.tell_pages()
        return {}

    # --- Reading a book ---

    def _ready(self, book: object) -> tuple[Ready, Path, Any]:
        path, row = self.library.locate(book)
        found = self.reader.ready(self.library.key(path, row))
        if found is None:
            raise Problem("Veil has to prepare this book first. Open it again.", status=409, code="not_ready")
        return found, path, row

    def open(self, call: Call) -> Reply:
        """Return all that a page needs to show a book, or the job that prepares it."""
        path, row = self.library.locate(call.data.get("id"))
        found = self.reader.ready(self.library.key(path, row))
        if found is None:
            with self._scan_lock:
                running = self.context.job(self._opening.get(row["id"], ""))
                if running is None or running.state not in UNFINISHED:
                    running = self.context.submit("open", {"book": row["id"]}, title=row["title"])
                    self._opening = {**{book: job for book, job in self._opening.items() if (known := self.context.job(job)) and known.state in UNFINISHED}, row["id"]: running.id}  # fmt: skip
            return {"job": running.snapshot()}
        (book,) = self.library.describe([row["id"]])
        return {
            "book": book, "text": found.listing["text"], "contents": found.listing["contents"], "letters": found.letters(), "sizes": found.listing.get("sizes", []),
            "at": {"section": row["section"], "letter": row["letter"]}, "marks": self.marks.of(row["id"]), "language": row["language"],
            "keepers": self.context.card_keepers(),
        }  # fmt: skip

    def _run_open(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        path, row = self.library.locate(params["book"])
        self.reader.prepare(job, path, book_kind(path.name), self.library.key(path, row))
        return {"book": row["id"]}

    def section(self, call: Call) -> Reply:
        ready, _, _ = self._ready(call.params["id"])
        # The part is kept as JSON already, so it goes out as it is.
        return _bytes(
            b'{"ok":true,"content":' + ready.section(call.number("at", -1)) + b"}", "application/json"
        )

    def picture(self, call: Call) -> Reply:
        ready, _, _ = self._ready(call.params["id"])
        return _bytes(*ready.picture(call.text("key", 10)))

    def page(self, call: Call) -> Reply:
        """One page of a PDF or a comic as a picture."""
        path, _ = self.library.locate(call.params["id"])
        kind = book_kind(path.name)
        if is_text(kind):
            raise Problem("This book has no pages.")
        edge = min((edge for edge in EDGES if edge >= call.number("edge", 0)), default=EDGES[-1])
        data = self.reader.page(path, kind, call.number("at", -1), edge)
        media_type = picture_type(data[:16])
        if not media_type:
            raise Problem("This page cannot be shown.")
        return _bytes(data, media_type)

    def find(self, call: Call) -> Reply:
        """Look for words in one book."""
        words = " ".join(call.text("words", 100).split())
        if len(words) < 2:
            raise Problem("Write at least two letters.")
        ready, _, _ = self._ready(call.params["id"])
        found: list[dict[str, Any]] = []
        for at, letters in enumerate(ready.letters()):
            if not letters:
                continue
            part = json.loads(ready.section(at))
            hits: list[Hit] = find(part, words, MAX_HITS - len(found)) if ready.listing["text"] else find_in("".join(line[4] for line in part), words, MAX_HITS - len(found))  # fmt: skip
            found += [{"section": at, "start": start, "finish": finish, "before": before, "text": text, "after": after} for start, finish, before, text, after in hits]  # fmt: skip
            if len(found) >= MAX_HITS:
                break
        return {"found": found, "more": len(found) >= MAX_HITS}

    def note_place(self, call: Call) -> Reply:
        ready, _, row = self._ready(call.data.get("id"))
        sizes = ready.letters() if ready.listing["text"] else [1] * len(ready.listing["sizes"])
        section, letter, seconds = (call.data.get(name, 0) for name in ("section", "letter", "seconds"))
        if type(section) is not int or type(letter) is not int or type(seconds) not in {int, float}:
            raise Problem("This place in the book does not exist.")
        return self.reading.note(row["id"], section, letter, sizes, float(seconds))

    # --- Marks ---

    def all_marks(self, call: Call) -> Reply:
        marks, total = self.marks.all(call.text("search", 200), call.number("from", 0))
        return {"marks": marks, "total": total, "keepers": self.context.card_keepers()}

    def save_mark(self, call: Call) -> Reply:
        mark = self.marks.save(call.data)
        self.context.tell_pages()
        return {"mark": mark}

    def delete_mark(self, call: Call) -> Reply:
        self.marks.delete(number_in(call.data.get("id")))
        self.context.tell_pages()
        return {}

    def as_note(self, call: Call) -> Reply:
        """All marked passages of a book as Markdown, for a note or a file."""
        path, row = self.library.locate(call.params["id"])
        ready = self.reader.ready(self.library.key(path, row))
        contents = ready.listing["contents"] if ready else []

        def chapter(section: int) -> str:
            return next((str(title) for _, title, at, _ in reversed(contents) if at <= section), "")

        title, text = self.marks.as_note(row["id"], chapter)
        return {"title": title, "text": text}

    def make_card(self, call: Call) -> Reply:
        """Give a marked passage as a card to an addon for learning."""
        deck, card = self.marks.card(number_in(call.data.get("id")), call.text("front", 5000), call.text("back", 5000))  # fmt: skip
        return asdict(self.context.keep_cards(call.text("to", 50), deck, [card]))

    # --- For the homepage, the search and the statistics ---

    def set_goal(self, call: Call) -> Reply:
        self.reading.set_goal(call.data.get("books"))
        self.context.tell_pages()
        return {"goal": self.reading.goal()}

    def forget(self, call: Call) -> Reply:
        self.reading.forget()
        self.context.tell_pages()
        return {}

    def find_items(self, query: Query) -> Sequence[Found]:
        room = max(2, query.limit // 4)
        books = [Found(book["title"], f"book/{book['id']}", book["author"] or t("Book"), "book-open-text") for book in self.library.books(Choice(search=query.text), 0, query.limit)[0]]  # fmt: skip
        shelves = [Found(shelf["name"], f"shelf/{shelf['id']}", t("Shelf"), "library") for shelf in self.shelves.all() if query.fits(shelf["name"])]  # fmt: skip
        marks = [Found(mark["quote"][:200], f"read/{mark['book']}/mark/{mark['id']}", mark["title"], "highlighter") for mark in self.marks.all(query.text)[0][:room]]  # fmt: skip
        return [*shelves[:room], *books, *marks]

    def glance(self, widget: str) -> Glance | None:
        if widget == "goal":
            goal = self.reading.goal()
            if not goal["goal"]:
                return None
            return Glance(f"{number_text(goal['done'])} / {number_text(goal['goal'])}", t("Books in {year}", year=goal["year"]), "statistics", goal["done"] / goal["goal"])  # fmt: skip
        going = self.library.going_on(1)
        if not going:
            return None
        return Glance(going[0]["title"], going[0]["author"], f"read/{going[0]['id']}", going[0]["percent"] / 100)  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        return self.reading.daily(measure, first.isoformat(), last.isoformat())

    def insight(self, first: date, last: date) -> Details:
        reading, goal = self.reading, self.reading.goal()
        books, authors = (shares([(row["name"], row["seconds"], length_text(row["seconds"])) for row in rows]) for rows in reading.most_read(first.isoformat(), last.isoformat()))  # fmt: skip
        numbers = [Number(t("Streak in days"), number_text(reading.streak()))]
        rankings = [Ranking(t("Most read books"), books), Ranking(t("Most read authors"), authors)]
        if goal["goal"]:
            done = Part(
                t("Books finished"),
                goal["done"] / goal["goal"],
                f"{number_text(goal['done'])} / {number_text(goal['goal'])}",
            )
            rankings.insert(0, Ranking(t("Goal for {year}", year=goal["year"]), [done]))
        return Details(numbers, rankings)

    def figures(self) -> Figures | None:
        found = self.reading.statistics("month")
        library, goal = found["library"], found["goal"]
        if not found["seconds"] and not library["books"]:
            return None
        numbers = [
            Number(t("Read in 30 days"), length_text(found["seconds"])), Number(t("Finished in {year}", year=goal["year"]), number_text(goal["done"])),
            Number(t("Streak in days"), number_text(found["streak"])),
        ]  # fmt: skip
        points = [Point(one["name"], round(one["seconds"] / 60)) for one in found["columns"]]
        return Figures(
            numbers=numbers if found["seconds"] or goal["done"] else [], columns=Columns(t("Minutes of reading each day"), points) if found["seconds"] else None,
            parts=[Part(t("Goal for {year}", year=goal["year"]), goal["done"] / goal["goal"], f"{number_text(goal['done'])} / {number_text(goal['goal'])}")] if goal["goal"] else [],
            media=Media(library["books"], library["size"]),
        )  # fmt: skip


def _bytes(data: bytes, media_type: str) -> StreamReply:
    file = io.BytesIO(data)
    return StreamReply(200, media_type, file.read, file.close, lambda: None, length=len(data), immutable=True)
