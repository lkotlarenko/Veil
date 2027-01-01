# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documents that people share with each other. Folders, pins and older versions stay with the giver.

Somebody else sees and changes the text as Markdown, like everything that is shared. Paragraphs that stay the same keep
their colours and everything else that Markdown cannot say.
"""

from __future__ import annotations

import difflib
import re
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.docs.about import AboutDocs
from veil.addons.docs.exchange import Exchange
from veil.addons.docs.pictures import PictureStore, shown_in
from veil.addons.docs.store import MAX_LETTERS, MAX_TITLE, DocumentStore, line, number
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import Job
from veil.core.sharing import MAX_LISTED, Parcel, SharedField, SharedFile, SharedItem
from veil.core.text.blocks import Block, walk
from veil.core.text.checked import web_link
from veil.core.text.markdown_reader import MarkdownReader
from veil.core.text.markdown_writer import MarkdownWriter
from veil.security.files import private_folder, write_private

_PICTURE = "image:"
_UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


def as_markdown(blocks: list[Block]) -> str:
    return MarkdownWriter(lambda key: f"{_PICTURE}{key}").write(blocks)


def merged(old: list[Block], text: str) -> list[Block]:
    """Read a changed text. Each block that says the same as before stays as it was."""
    known = shown_in(old)

    def picture(address: str) -> str:
        key = address.removeprefix(_PICTURE)
        return key if key in known else ""

    from veil.addons.docs.formats.common import tidy

    new = tidy(MarkdownReader(web_link, picture).read(text))
    before, after = ([as_markdown([block]) for block in blocks] for blocks in (old, new))
    found: list[Block] = []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if kind == "equal":
            found += old[a:b]
            continue
        # What cannot be said in Markdown would seem to be deleted, such as an empty line. It stays.
        first = next((at for at in range(a, b) if before[at].strip()), b)
        found += [*old[a:first], *new[c:d], *(old[at] for at in range(first, b) if not before[at].strip())]
    return found


def _file_name(title: str) -> str:
    return f"{line(_UNSAFE.sub(' ', title), 80).strip(' .') or t('Document')}.md"


class SharedDocuments(AboutDocs, Addon):
    documents: DocumentStore
    pictures: PictureStore
    exchange: Exchange

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        try:
            document = self.documents.get(number(item))
        except Problem:
            return None
        pictures = [kept for key in sorted(shown_in(document["blocks"]))[:MAX_LISTED] if (kept := self.pictures.find(key))]  # fmt: skip
        text = as_markdown(document["blocks"])
        return SharedItem(
            document["title"] or t("Document"), mark=str(document["created"]), text=text, version=str(document["version"]),
            files=[SharedFile(kept.id, f"{t('Picture')}.{kept.kind}", "image", kept.size, small=True, inside=True) for kept in pictures],
            fields=(SharedField("title", t("Title"), document["title"], most=MAX_TITLE), SharedField("text", t("Text"), text, "long", MAX_LETTERS)),
        )  # fmt: skip

    # --- The same for other addons, such as one that asks a question about a document ---

    @property
    def _offered(self) -> Path:
        return private_folder(self.context.cache / "offered")

    def forget_offered(self) -> None:
        for old in self._offered.iterdir():
            old.unlink(missing_ok=True)

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        if "text" not in kinds:
            return FilePage([], 0)
        rows, total = self.documents.titles(search, start, limit)
        return FilePage([{"id": str(row["id"]), "name": _file_name(row["title"]), "kind": "text", "size": row["size"], "thumb": ""} for row in rows], total)  # fmt: skip

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Write a copy of the document for the other addon. Only the newest one of each document is kept."""
        try:
            document = self.documents.get(number(item_id))
        except Problem:
            return None
        folder = self._offered
        path = folder / f"{document['id']}-{document['version']}.md"
        if not path.is_file():
            for old in folder.glob(f"{document['id']}-*.md"):
                old.unlink(missing_ok=True)
            # A picture is only a name there, as the other addon cannot open it.
            write_private(
                path, MarkdownWriter(lambda key: "").write(document["blocks"]).encode("utf-8", "replace")
            )
        return OfferedFile(path, _file_name(document["title"]))

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        kept = self.pictures.find(file_id)
        return OfferedFile(self.pictures.file(kept), f"{t('Picture')}.{kept.kind}") if kept else None

    def change_shared(self, kind: str, item: str, values: Mapping[str, Any], version: str) -> None:
        document = self.documents.get(number(item))
        changes: dict[str, Any] = {"id": document["id"], "version": number(version)}
        if "title" in values:
            changes["title"] = values["title"]
        if isinstance(values.get("text"), str):
            changes["blocks"] = merged(document["blocks"], values["text"])
        self.documents.save(changes)

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        document = self.documents.get(number(item))
        files: dict[str, Path] = {}
        for kept in filter(None, map(self.pictures.find, sorted(shown_in(document["blocks"])))):
            job.check(kept.size)
            files[kept.id] = Path(
                shutil.copyfile(self.pictures.file(kept), job.folder / f"{kept.id}.{kept.kind}")
            )
        return Parcel({name: document[name] for name in ("title", "blocks", "look")}, files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """The pictures get new names, because those of the giver mean nothing here."""
        new = {}
        for old, path in parcel.files.items():
            job.check()
            new[old] = self.exchange.picture(path)["id"]
        blocks = parcel.data["blocks"]
        for block in walk(blocks):
            if block["t"] == "img":
                block["src"] = new.get(block["src"], "")
        saved = self.documents.save(
            {"title": parcel.data["title"], "blocks": blocks, "look": parcel.data["look"]}
        )
        return f"document/{saved['id']}"
