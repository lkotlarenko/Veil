# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Seek: a search of the web that asks several engines at once, without advertising and without anybody watching."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from veil.addons.seek.about import AboutSeek
from veil.addons.seek.answers import instant
from veil.addons.seek.store import Store
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.filing import has_room
from veil.core.finding import Found, Query
from veil.core.glances import Glance, one_line
from veil.core.i18n import N, language, many, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.learning import MAX_TEXT, StudyCard
from veil.core.media.cache import PictureCache
from veil.core.media_types import picture_type
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.text.markdown_writer import MarkdownWriter
from veil.core.web.asking import KINDS, NEWS, PICTURES, VIDEOS, Hit, Question
from veil.core.web.links import site_name
from veil.core.web.own_engines import QUERY
from veil.core.web.ranking import HIDE, LOWER, RAISE
from veil.core.web.search import Answer
from veil.security.files import private_folder, write_private

SAFE = {N("No"): "off", N("Some"): "moderate", N("Everything"): "strict"}
OWN_LANGUAGE = N("My language")
MAX_PICTURES = 200 * 1024**2
RULES = {"raise": RAISE, "lower": LOWER, "hide": HIDE, "none": None}
KIND_SHORTCUTS = {"img": PICTURES, "images": PICTURES, "news": NEWS, "vid": VIDEOS, "videos": VIDEOS, "tech": "tech", "science": "science"}  # fmt: skip
_SHORT = re.compile(r"(?:^|\s)!([a-z0-9]{1,20})(?=\s|$)", re.IGNORECASE)
_RESULT = re.compile(r"([A-Za-z0-9_-]{16})\.(\d{1,3})")
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class SeekAddon(AboutSeek, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.store = Store(context.database)
        self.pictures = PictureCache(context.cache / "pictures", MAX_PICTURES, "")

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", self.state),
            Route("POST", "search", self.search),
            Route("GET", "picture/{id}", self.picture),
            Route("POST", "read", self.read),
            Route("POST", "engine/save", self.save_engine),
            Route("POST", "engine/adjust", self.adjust_engine),
            Route("POST", "engine/remove", self.remove_engine),
            Route("POST", "rule", self.rule),
            Route("POST", "lens/save", self.save_lens),
            Route("POST", "lens/remove", self.remove_lens),
            Route("POST", "saved/add", self.save_search),
            Route("POST", "saved/remove", self.remove_saved),
            Route("GET", "pins", self.pins),
            Route("POST", "pin/add", self.pin),
            Route("POST", "card", self.card),
            Route("POST", "pin/remove", self.unpin),
            Route("POST", "shortcut/save", self.save_shortcut),
            Route("POST", "shortcut/remove", self.remove_shortcut),
            Route("POST", "history/forget", self.forget),
        )

    # --- Around the search ---

    def state(self, call: Call) -> Reply:
        rules = {name: number for name, number in RULES.items() if number is not None}
        names = {number: name for name, number in rules.items()}
        return {
            **self.context.web.public(), "kinds": list(KINDS), "lenses": self.store.lenses(), "saved": self.store.saved(), "collections": self.store.collections(),
            "shortcuts": self.store.shortcuts(), "rules": [{"site": site, "rule": names[rule]} for site, rule in self.context.web.rules().items()],
            "history": self.store.history() if self.context.settings.get("history") else [], "keepers": self.context.card_keepers(),
        }  # fmt: skip

    def save_engine(self, call: Call) -> Reply:
        known = self.context.web.save_engine(call.data)
        self.context.tell_pages()
        return {"engine": known.public()}

    def adjust_engine(self, call: Call) -> Reply:
        weight = call.data.get("weight", 1)
        if type(weight) not in {int, float}:
            raise Problem("Choose a number.")
        self.context.web.adjust(call.text("id", 80), on=call.data.get("on") is True, weight=weight)
        self.context.tell_pages()
        return {}

    def remove_engine(self, call: Call) -> Reply:
        self.context.web.remove_engine(call.text("id", 80))
        self.context.tell_pages()
        return {}

    def rule(self, call: Call) -> Reply:
        """Let a website come first, later or never."""
        wanted = call.text("rule", 10)
        if wanted not in RULES:
            raise Problem("Veil does not know this rule.")
        self.context.web.set_rule(call.text("site", 300), RULES[wanted])
        self.context.tell_pages()
        return {}

    def save_lens(self, call: Call) -> Reply:
        number = self.store.save_lens(call.data)
        self.context.tell_pages()
        return {"id": number}

    def remove_lens(self, call: Call) -> Reply:
        self.store.remove_lens(call.number("id", 0))
        self.context.tell_pages()
        return {}

    def save_shortcut(self, call: Call) -> Reply:
        self.store.save_shortcut(call.data.get("short"), call.data.get("name"), call.data.get("address"))
        self.context.tell_pages()
        return {}

    def remove_shortcut(self, call: Call) -> Reply:
        self.store.remove_shortcut(call.text("short", 20))
        self.context.tell_pages()
        return {}

    def forget(self, call: Call) -> Reply:
        self.store.forget(call.number("id", 0))
        self.context.tell_pages()
        return {}

    # --- The search ---

    def _question(self, call: Call) -> Question:
        settings = self.context.settings
        spoken = language() if settings.get("language") == OWN_LANGUAGE else ""
        return Question.checked({**call.data, "safe": SAFE.get(settings.get("safe"), "moderate"), "language": spoken})  # fmt: skip

    def search(self, call: Call) -> Reply:
        question = self._question(call)
        only: list[str] = []
        if found := _SHORT.search(question.words):
            short = found[1].lower()
            rest = " ".join(f"{question.words[: found.start()]} {question.words[found.end() :]}".split())
            page = next((one for one in self.store.shortcuts() if one["short"] == short), None)
            engine = next((known for known in self.context.web.engines() if known.short and known.short == short), None)  # fmt: skip
            if page is not None:
                return {"open": page["address"].replace(QUERY, quote(rest, safe="")), "name": page["name"]}
            if rest and engine is not None:
                kind = question.kind if question.kind in engine.kinds else engine.kinds[0]
                question, only = replace(question, words=rest, kind=kind), [engine.id]
            elif rest and short in KIND_SHORTCUTS:
                question = replace(question, words=rest, kind=KIND_SHORTCUTS[short])
        lens = self.store.lens(call.number("lens", 0))
        if lens is not None:
            only = only or lens["engines"]
            question = replace(question, language=lens["language"] or question.language)
        known = instant(question.words) if question.page == 1 else None
        try:
            answer = self.context.web.search(question, only=only, rules=self.store.rules_of(lens))
        except Problem as exc:
            if known is None or exc.code != "no_engine":
                raise
            return {"id": "", "results": [], "engines": [], "instant": known, "kind": question.kind, "words": question.words, "more": False}  # fmt: skip
        if call.data.get("private") is not True and question.page == 1:
            self.context.count("searched")
            if self.context.settings.get("history"):
                self.store.remember(question.words, question.kind)
        return {**self._shown(answer), "instant": known}

    def _shown(self, answer: Answer) -> dict[str, Any]:
        pictures = bool(self.context.settings.get("pictures"))
        rules = {number: name for name, number in RULES.items()}
        return {
            "id": answer.id, "kind": answer.question.kind, "words": answer.question.words, "seconds": round(answer.took, 1),
            "results": [
                {
                    "at": at, "url": one.hit.url, "title": one.hit.title, "text": one.hit.text, "site": site_name(one.hit.url), "engines": one.engines,
                    "preview": bool(one.hit.preview or one.hit.picture) and pictures, "whole": bool(one.hit.picture), "width": one.hit.width, "height": one.hit.height,
                    "moment": one.hit.moment, "length": one.hit.length, "rule": rules[one.rule],
                }
                for at, one in enumerate(answer.results)
            ],
            "engines": [{"name": one.name, "found": one.found, "problem": t(one.problem), "resting": one.resting} for one in answer.engines],
            "more": bool(answer.results) and answer.question.page < 20,
        }  # fmt: skip

    def _hit(self, number: str) -> Hit:
        """A result by its place in a search, such as ``abc.3``, or one that was kept, such as ``pin.7``."""
        if number.startswith("pin.") and number[4:].isascii() and number[4:].isdigit() and len(number) < 20:
            row = self.store.pinned(int(number[4:]))
            return Hit(row["url"], row["title"], row["text"], row["preview"], row["picture"])
        found = _RESULT.fullmatch(number)
        if not found:
            raise Problem("This search is over. Search again.", status=404)
        return self.context.web.result(found[1], int(found[2]))

    def read(self, call: Call) -> Reply:
        """The text of a page that was found. The website sees Veil, and never the device of the person."""
        hit = self._hit(call.text("id", 40))
        page = self.context.web.pages.page(hit.url)
        if len(page.article.words) < 200:
            raise Problem("Veil found no longer text on this page. Open it in the browser instead.")
        return {"title": page.title or hit.title, "site": page.site, "url": hit.url, "content": page.article.blocks}  # fmt: skip

    # --- Pictures ---

    def _picture(self, hit: Hit, *, whole: bool) -> Path:
        address = (hit.picture or hit.preview) if whole else (hit.preview or hit.picture)
        if not address:
            raise Problem("This result has no picture.", status=404)
        place = self.pictures.place(address)
        if not place.is_file():
            if not has_room(self.context.cache.parent):
                raise Problem("The computer with Veil does not have enough free disk space.", status=507)
            self.pictures.write(place, self.context.web.pages.picture(address, small=not whole))
        return place

    def picture(self, call: Call) -> Reply:
        if not self.context.settings.get("pictures"):
            raise Problem("Pictures are switched off in the settings.", status=404)
        path = self._picture(self._hit(call.params["id"]), whole=call.text("whole", 3) == "1")
        return FileReply(path, _type_of(path), immutable=True)

    # --- What somebody keeps ---

    def save_search(self, call: Call) -> Reply:
        self.store.save_search(call.data.get("name"), self._question(call), call.number("lens", 0))
        self.context.tell_pages()
        return {}

    def remove_saved(self, call: Call) -> Reply:
        self.store.remove_saved(call.number("id", 0))
        self.context.tell_pages()
        return {}

    def pins(self, call: Call) -> Reply:
        return self.store.pins(call.text("collection", 100), call.number("from", 0))

    def pin(self, call: Call) -> Reply:
        kind = call.text("kind", 10)
        name = self.store.pin(call.data.get("collection"), self._hit(call.text("id", 40)), kind if kind in KINDS else "web")  # fmt: skip
        self.context.tell_pages()
        return {"text": t("Kept in {name}.", name=name)}

    def unpin(self, call: Call) -> Reply:
        self.store.unpin(call.number("id", 0))
        self.context.tell_pages()
        return {}

    def card(self, call: Call) -> Reply:
        """Make a card for learning. People write or change both sides before."""
        hit = self._hit(call.text("id", 40))
        front, back = (str(call.data.get(name) or "").strip()[:MAX_TEXT] for name in ("front", "back"))
        if not front or not back:
            raise Problem("Fill in both sides of the card.")
        key = hashlib.sha256(f"{hit.url} {front}".encode("utf-8", "replace")).hexdigest()[:24]
        kept = self.context.keep_cards(call.text("keeper", 40), t("From the web"), [StudyCard(key, front, back)])  # fmt: skip
        return {"text": t("The card is there.") if kept.added else t("The card is changed.")}

    # --- The rest of Veil ---

    def glance(self, name: str) -> Glance | None:
        saved = self.store.saved()
        if not saved:
            return None
        return Glance(many(len(saved), "One saved search", "{n} saved searches"), ", ".join(one["name"] for one in saved[:3]), "kept")  # fmt: skip

    def find_items(self, query: Query) -> Sequence[Found]:
        words = " ".join(query.words)
        saved = [Found(one["name"], f"saved/{one['id']}", t("Saved search"), "bookmark") for one in self.store.saved() if query.fits(one["name"], one["words"])]  # fmt: skip
        kept = [Found(row["title"], f"kept/{quote(row['collection'], safe='')}", site_name(row["url"]), "bookmark") for row in self.store.find_pins(words, 5)]  # fmt: skip
        web = [Found(t("Search the web for “{words}”", words=words), f"find/{quote(words, safe='')}", "", "compass")] if words and self.context.web.is_ready() else []  # fmt: skip
        return [*saved[:3], *kept, *web]

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        """Pictures and pages that were kept. Nothing is asked on the web for this list."""
        pictures = "image" in kinds and bool(self.context.settings.get("pictures"))
        rows, total = self.store.offered(search.strip(), pictures, "text" in kinds, start, limit)
        return FilePage([self._offered(row) for row in rows], total)

    def _offered(self, row: Any) -> dict[str, Any]:
        number, name = f"pin.{row['id']}", _file_name(row["title"])
        if row["kind"] != PICTURES:
            return {"id": f"text:{number}", "name": f"{name}.md", "kind": "text", "size": 0, "thumb": ""}
        return {"id": number, "name": f"{name}.jpg", "kind": "image", "size": 0, "thumb": f"/api/addons/seek/picture/{number}"}  # fmt: skip

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """The picture of a result, or the text of its page, for another tool. ``text:`` asks for the text."""
        wants_text = item_id.startswith("text:")
        try:
            hit = self._hit(item_id.removeprefix("text:"))
        except Problem:
            return None
        try:
            if wants_text:
                page = self.context.web.pages.page(hit.url)
                return self._as_text(hit, page.title or hit.title, MarkdownWriter().write(page.article.blocks))  # fmt: skip
            path = self._picture(hit, whole=True)
        except Problem:
            return self._as_text(hit, hit.title, hit.text) if wants_text else None
        ending = {"image/jpeg": "jpg", "image/svg+xml": "svg"}.get(_type_of(path)) or _type_of(path).partition("/")[2]  # fmt: skip
        return OfferedFile(path, f"{_file_name(hit.title)}.{ending}")

    def _as_text(self, hit: Hit, title: str, body: str) -> OfferedFile:
        text = f"# {one_line(title)}\n\n<{hit.url}>\n\n{body}\n".encode("utf-8", "replace")
        folder = private_folder(self.context.cache / "offered")
        for old in sorted(folder.glob("*.md"), key=lambda path: path.stat().st_mtime)[:-20]:
            old.unlink(missing_ok=True)
        path = folder / f"{hashlib.sha256(text).hexdigest()[:24]}.md"
        write_private(path, text)
        return OfferedFile(path, f"{_file_name(title)}.md")


def _type_of(path: Path) -> str:
    with path.open("rb") as file:
        return picture_type(file.read(32)) or "application/octet-stream"


def _file_name(title: str) -> str:
    return one_line(_UNSAFE.sub(" ", title))[:80].strip(" .") or t("Result")
