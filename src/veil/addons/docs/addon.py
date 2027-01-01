# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Docs: formatted documents, and an editor for the pages of PDFs."""

from __future__ import annotations

import io
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from veil.addons.docs.exchange import MAX_PASTE, READS, WRITES, Exchange
from veil.addons.docs.given import SharedDocuments
from veil.addons.docs.papers import MAX_SOURCE, PaperStore
from veil.addons.docs.pictures import PictureStore, shown_in
from veil.addons.docs.store import MAX_LETTERS, DocumentStore, line
from veil.addons.docs.tools import DocumentTools
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Details, Number
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import many, number_text, t
from veil.core.inputs import InputFile
from veil.core.job import Job, JobHandler
from veil.core.measures import by_day
from veil.core.media.arriving import Arrivals
from veil.core.pdf.paper import Papers, is_pdf
from veil.core.routes import Call, FileReply, Receiver, Reply, Route, StreamReply
from veil.core.zipping import safe_name

MAX_REQUEST = 8 * MAX_LETTERS
MAX_REMOVED = 1000
MAX_BROUGHT = 20
KINDS = ("document", "text", "book")
_PAPERS = {"a4": (595.28, 841.89), "letter": (612.0, 792.0), "a5": (419.53, 595.28)}


class DocsAddon(SharedDocuments, DocumentTools):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """A document says that a picture is missing. A PDF without its file cannot be shown at all."""
        pictures = PictureStore(database, storage / "pictures")
        pictures.restored()
        PaperStore(database, storage / "papers", pictures, lambda: None).restored()

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.pictures = PictureStore(context.database, context.storage / "pictures")
        self.documents = DocumentStore(context.database, self.pictures, context.tell_pages)
        self.papers = PaperStore(
            context.database, context.storage / "papers", self.pictures, context.tell_pages
        )
        self.exchange = Exchange(self.pictures, context.cache / "work")
        self.sheets = Papers(context.cache)
        self.arrivals = Arrivals(context.cache / "incoming")
        self.forget_offered()

    def close(self) -> None:
        self.exchange.close()
        self.sheets.close()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        limits: dict[str, Any] = {"timeout": 1800.0, "max_bytes": 8 * 1024**3}
        return {
            "read": JobHandler(run=self._run_read, **limits),
            "write": JobHandler(run=self._run_write, **limits),
            "gather": JobHandler(run=self._run_gather, **limits),
        }

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "list", self.overview),
            Route("POST", "remove", self.remove),
            Route("POST", "open", self.open),
            Route("POST", "write", self.write),
            Route("POST", "keep", self.keep),
            # Documents
            Route("GET", "document", lambda call: self._opened(self.documents.get(call.text("id", 20)))),
            Route(
                "POST",
                "save",
                lambda call: self._opened(self.documents.save(call.data)),
                max_body=MAX_REQUEST,
            ),
            Route("POST", "copy", lambda call: self._opened(self.documents.copy(call.data.get("id")))),
            Route("POST", "paste", self.paste, max_body=MAX_PASTE + 1000),
            Route("GET", "versions", lambda call: {"versions": self.documents.versions(call.text("id", 20))}),
            Route("GET", "version", self.old_version),
            Route("POST", "versions/keep", self.keep_version),
            Route("POST", "versions/take", self.take_version),
            Route("POST", "versions/remove", self.remove_version),
            # Pictures
            Route("POST", "picture", upload=self.receive),
            Route("POST", "pictures", self.bring_pictures),
            Route("GET", "picture/{id}", self.picture),
            # PDFs
            Route("GET", "paper", lambda call: {"paper": self.papers.get(call.text("id", 20))}),
            Route("POST", "paper/new", self.new_paper),
            Route("POST", "paper/save", self.save_paper, max_body=MAX_REQUEST),
            Route("POST", "paper/add", self.add_pages),
            Route("GET", "paper/page", self.sheet),
            Route("GET", "paper/fields", self.fields),
            Route("GET", "signatures", lambda call: {"signatures": self.papers.signatures()}),
            Route("POST", "signatures/keep", self.keep_signature, max_body=2 * 1024**2),
            Route("POST", "signatures/remove", self.remove_signature),
        )

    # --- Everything ---

    def overview(self, call: Call) -> Reply:
        found = self.documents.find(
            call.text("search", 200), call.text("folder", 100), call.number("start", 0)
        )
        return {**found, "folders": self.documents.folders()}

    def remove(self, call: Call) -> Reply:
        documents, papers = call.data.get("documents", []), call.data.get("papers", [])
        if not isinstance(documents, list) or not isinstance(papers, list) or not 0 < len(documents) + len(papers) <= MAX_REMOVED:  # fmt: skip
            raise Problem("Choose at least one document.")
        self.documents.remove(documents)
        self.papers.remove(papers)
        self.forget_offered()
        return {}

    def _files(self, refs: object) -> list[InputFile]:
        files = self.context.inputs.open_all(refs, KINDS)
        for file in files:
            if is_pdf(file):
                self.sheets.check(file)
                if file.size > MAX_SOURCE:
                    raise Problem(t("“{name}” is too large for Docs.", name=file.name), status=413)
            elif Path(file.name).suffix.lower() not in READS:
                raise Problem(t("Docs cannot open “{name}”.", name=file.name))
        return files

    def open(self, call: Call) -> Reply:
        """Open files of other programs. PDFs go together into one project, and each other file becomes a document."""
        files = self._files(call.data.get("files"))
        what = f"“{files[0].name[:100]}”" if len(files) == 1 else many(len(files), "{n} file", "{n} files")
        params = {"files": [[file.ref, file.name] for file in files]}
        return {"job": self.context.submit("read", params, title=t("Opening {what}", what=what), total=len(files)).snapshot()}  # fmt: skip

    def _run_read(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        files = [(self.context.inputs.open(ref), name) for ref, name in params["files"]]
        documents, papers, opened = [], [], []
        for done, (file, name) in enumerate(files):
            job.progress(done=done, current=name)
            if is_pdf(file):
                papers.append((name, file.path, self._looked(file)))
                continue
            found = self.exchange.read(job, file.path, name)
            title = found.pop("title") or Path(name).stem
            documents.append(self.documents.save({"title": title, **found})["id"])
        if papers:
            job.check(sum(path.stat().st_size for _, path, _ in papers))
            opened.append(self.papers.make(Path(papers[0][0]).stem, papers))
        return {"documents": documents, "papers": opened}

    def _looked(self, file: InputFile) -> dict[str, Any]:
        about = self.sheets.look(file)
        if about["protected"]:
            raise Problem(
                "The author of this PDF protected it against changes. Veil does not get around that."
            )
        return about

    def write(self, call: Call) -> Reply:
        """Make a file from a document or a PDF."""
        form, paper = call.text("format", 5), call.data.get("paper") is not None
        if form not in WRITES or (paper and form != "pdf"):
            raise Problem("Choose a format.")
        source = self.papers.get(call.data["paper"]) if paper else self.documents.get(call.data.get("id"))
        if paper and not source["pages"]:
            raise Problem("There are no pages in this PDF.")
        name = f"{line(source['title'], 100) or t('Document')}.{form}"
        params = {"paper" if paper else "document": source["id"], "format": form, "name": name}
        return {"job": self.context.submit("write", params, title=t("Making “{name}”", name=name)).snapshot()}

    def _run_write(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        if "paper" in params:
            paper = self.papers.get(params["paper"])
            places = {source["id"]: self.papers.place(source["id"]) for source in paper["sources"]}
            made, missing = self.exchange.paper(job, job.folder, paper, places)
        else:
            document = self.documents.get(params["document"])
            made, missing = self.exchange.write(job, job.folder, document["title"], document["blocks"], document["look"], params["format"])  # fmt: skip
        name = safe_name(params["name"], "document").lstrip(".- ") or f"document.{params['format']}"
        made.replace(job.folder / name)
        for rest in job.folder.iterdir():
            if rest.name != name and rest.is_file():
                rest.unlink()
        job.file = name
        return {"missing": missing, "size": (job.folder / name).stat().st_size}

    def keep(self, call: Call) -> Reply:
        """Give the result of a task to another addon, such as Drop."""
        return {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 50))}

    # --- Documents ---

    def _opened(self, document: dict[str, Any]) -> Reply:
        return {"document": {**document, "pictures": self.pictures.about(shown_in(document["blocks"]))}}

    def paste(self, call: Call) -> Reply:
        html = call.data.get("html")
        if not isinstance(html, str) or len(html) > MAX_PASTE:
            raise Problem("This is too much to paste in one go.", status=413)
        found = self.exchange.paste(html)
        return {"blocks": found["blocks"], "pictures": self.pictures.about(shown_in(found["blocks"]))}

    def old_version(self, call: Call) -> Reply:
        found = self.documents.version(call.text("id", 20))
        return {"version": {**found, "pictures": self.pictures.about(shown_in(found["blocks"]))}}

    def keep_version(self, call: Call) -> Reply:
        self.documents.keep_version(call.data.get("id"), call.data.get("name"))
        return {"versions": self.documents.versions(call.data.get("id"))}

    def take_version(self, call: Call) -> Reply:
        return self._opened(self.documents.go_back(call.data.get("id"), call.data.get("version")))

    def remove_version(self, call: Call) -> Reply:
        return {"versions": self.documents.versions(self.documents.remove_version(call.data.get("id")))}

    # --- Pictures ---

    def receive(self, call: Call, length: int) -> Receiver:
        return self.arrivals.receive(length, lambda path: {"picture": self.exchange.picture(path)})

    def bring_pictures(self, call: Call) -> Reply:
        """Take pictures of other addons."""
        files = self.context.inputs.open_all(call.data.get("files"), ("image",))
        if len(files) > MAX_BROUGHT:
            raise Problem(t("Choose up to {most} pictures at once.", most=MAX_BROUGHT))
        return {"pictures": [self.exchange.picture(file.path) for file in files]}

    def picture(self, call: Call) -> Reply:
        kept = self.pictures.find(call.params["id"])
        if kept is None:
            raise Problem("This picture no longer exists.", status=404, code="gone")
        return FileReply(self.pictures.file(kept), kept.media_type, immutable=True)

    # --- PDFs ---

    def new_paper(self, call: Call) -> Reply:
        size = _PAPERS.get(call.text("size", 10) or "a4")
        if size is None:
            raise Problem("Choose a size for the pages.")
        return {"id": self.papers.make("", [], size)}

    def save_paper(self, call: Call) -> Reply:
        saved = self.papers.save(call.data)
        return {name: saved[name] for name in ("version", "changed", "title")}

    def add_pages(self, call: Call) -> Reply:
        """Bring the pages of other PDFs. The page puts them where somebody wants them."""
        files = self._files(call.data.get("files"))
        if not all(map(is_pdf, files)):
            raise Problem("Choose PDFs to add their pages.")
        paper = self.papers.get(call.data.get("id"))
        params = {"paper": paper["id"], "files": [[file.ref, file.name] for file in files]}
        return {
            "job": self.context.submit("gather", params, title=t("Adding pages"), total=len(files)).snapshot()
        }

    def _run_gather(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        found = []
        for ref, name in params["files"]:
            file = self.context.inputs.open(ref)
            job.check(file.size)
            found.append((name, file.path, self._looked(file)))
        return {"sources": self.papers.add_pages(params["paper"], found)}

    def _source(self, call: Call) -> InputFile:
        source = self.papers.source(call.text("source", 40))
        return InputFile(
            source["id"], source["name"], "book", source["size"], self.papers.place(source["id"])
        )

    def sheet(self, call: Call) -> Reply:
        file = self._source(call)
        data = self.sheets.page(InputFile(file.ref, "page.pdf", file.kind, file.size, file.path), max(0, call.number("at", 0)), call.text("size", 5) == "large")  # fmt: skip
        return StreamReply(200, "image/webp", io.BytesIO(data).read, lambda: None, lambda: None, length=len(data), immutable=True)  # fmt: skip

    def fields(self, call: Call) -> Reply:
        return {"fields": self.exchange.fields(self._source(call).path)}

    def keep_signature(self, call: Call) -> Reply:
        self.papers.keep_signature(call.data)
        return {"signatures": self.papers.signatures()}

    def remove_signature(self, call: Call) -> Reply:
        self.papers.remove_signature(call.data.get("id"))
        return {"signatures": self.papers.signatures()}

    # --- Other parts of Veil ---

    def find_items(self, query: Query) -> Sequence[Found]:
        rows = self.documents.find(" ".join(query.words), "", 0, query.limit)["items"]
        found = [
            Found(row["title"] or row["excerpt"] or (t("Document") if row["type"] == "document" else "PDF"), f"{row['type']}/{row['id']}",
                  row["excerpt"] if row["title"] and row["excerpt"] else row["folder"], "file-pen-line" if row["type"] == "document" else "file-stack")
            for row in rows
        ]  # fmt: skip
        return best_first(found, query)

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        table = "docs_documents" if measure == "documents" else "docs_papers"
        return by_day(self.context.database.read(
            f"SELECT day, COUNT(*) AS n FROM (SELECT date(created, 'unixepoch', 'localtime') AS day FROM {table}) WHERE day BETWEEN ? AND ? GROUP BY day",  # noqa: S608
            first.isoformat(), last.isoformat(),
        ))  # fmt: skip

    def insight(self, first: date, last: date) -> Details:
        found = self.context.database.read("SELECT (SELECT COUNT(*) FROM docs_documents) AS documents, (SELECT COUNT(*) FROM docs_papers) AS papers")[0]  # fmt: skip
        return Details(
            (
                Number(t("Total documents"), number_text(found["documents"])),
                Number(t("Total PDFs"), number_text(found["papers"])),
            )
        )

    def glance(self, name: str) -> Glance | None:
        """What somebody worked on last."""
        items = self.documents.find("", "", 0, 1)["items"]
        if not items:
            return None
        item = items[0]
        return Glance(item["title"] or item["excerpt"] or t("Document"), item["excerpt"] if item["title"] else "", f"{item['type']}/{item['id']}")  # fmt: skip
