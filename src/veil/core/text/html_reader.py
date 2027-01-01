# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns HTML of strangers into blocks, see blocks.py.

This is no filter that lets good markup through. It only takes over what it knows: texts, a few looks, pictures and
links. Scripts, styles, forms, frames, handlers and everything unknown have no way into the result.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from veil.core.markup import tokens
from veil.core.text.blocks import ALIGN, MARKS, MAX_BLOCKS, MAX_DEPTH, Block, Run
from veil.core.text.css import Look, Sheet, declared

MAX_OPEN = 400  # Elements inside of each other. Deeper ones count like their parents.
MAX_CELLS = 100
MAX_ID = 200

_WIDE = re.compile(r"(?:^|[;\s])width:\s*(\d{1,3})(?:\.\d+)?%")
_TINY = re.compile(r"[0-3](?:\.\d+)?(?:px)?")
_SPACE = re.compile(r"[ \t\n\r\f]+")
_SHORT = re.compile(r"""<([a-zA-Z][\w:.-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)/>""")
# Nothing in these is a text of the document.
_LEFT_OUT = {"script", "style", "template", "iframe", "object", "audio", "video", "canvas", "select", "button", "textarea", "title", "noembed", "noframes", "svg", "math", "head", "map"}  # fmt: skip
_INLINE: dict[str, Look] = {
    "b": {"b": True}, "strong": {"b": True}, "i": {"i": True}, "em": {"i": True}, "cite": {"i": True}, "dfn": {"i": True}, "var": {"i": True}, "u": {"u": True}, "ins": {"u": True},
    "s": {"s": True}, "strike": {"s": True}, "del": {"s": True}, "sup": {"sup": True}, "sub": {"sub": True}, "code": {"code": True}, "kbd": {"code": True}, "samp": {"code": True}, "tt": {"code": True},
    "mark": {"mark": "yellow"},
}  # fmt: skip
_HEADINGS = {f"h{level}": level for level in range(1, 7)}
_BLOCKS = {"p", "div", "section", "article", "main", "header", "footer", "nav", "figure", "figcaption", "address", "center", "body", "html", "form", "fieldset", "hgroup", "details", "summary", "dl", "dt", "dd", "legend", "caption", *_HEADINGS}  # fmt: skip
_EMPTY = {"br", "hr", "img", "image", "input", "link", "meta", "col", "wbr", "area", "base", "embed", "source", "track", "param", "mbp:pagebreak"}  # fmt: skip


@dataclass
class _Open:
    """An element that has not ended yet."""

    tag: str
    look: Look
    link: str = ""
    into: list[Block] | None = None  # Where blocks inside of it go.
    align: str = ""
    kind: str = ""


@dataclass
class Told:
    """What a text consists of, and where its names lead."""

    blocks: list[Block] = field(default_factory=list)
    title: str = ""


def as_html(xhtml: str) -> str:
    """Write out the ends of short elements such as ``<i/>``. In HTML, these would never end."""
    return _SHORT.sub(r"<\1\2></\1>", xhtml)


class HtmlReader:
    """Reads one text. ``picture`` returns a key for the address of a picture, or "". ``link`` does the same for links.

    ``colour`` returns the name of a colour that Veil knows, and ``paint`` of one behind a text. Without
    them, all colours are left out. ``names`` keeps the names that links in the text lead to. Without ``tiny``, pictures that
    are too small to be seen are left out. They only tell somebody that the text was opened.
    """

    def __init__(
        self, picture: Callable[[str], str], link: Callable[[str], str], sheet: Sheet | None = None,
        colour: Callable[[str], str] | None = None, paint: Callable[[str], str] | None = None, *, names: bool = True, tiny: bool = True,
    ) -> None:  # fmt: skip
        self._picture = picture
        self._link = link
        self._sheet = sheet or Sheet()
        self._colour = colour
        self._paint = paint
        self._names = names
        self._tiny = tiny
        self._told = Told()
        self._open: list[_Open] = []
        self._into = self._told.blocks
        self._depth = 0
        self._count = 0
        self._runs: list[Run] | None = None  # Of the paragraph that is being filled.
        self._block: Block | None = None
        self._ids: list[str] = []
        self._space = True  # The text before ends with a space, so another one is left out.
        self._hidden = 0  # So many elements are open in which nothing counts.
        self._ruby: str | None = None  # What is read above a word, while it is being read.
        self._fresh = False  # The next text does not belong to the one before.
        self._lists: list[Block] = []
        self._tables: list[Block] = []

    def read(self, html: str) -> Told:
        skipping, inside = "", 0
        for kind, name, attributes in tokens(html):
            if skipping:
                if kind == "start" and name == skipping:
                    inside += 1
                elif kind == "end" and name == skipping:
                    inside -= 1
                    skipping = skipping if inside else ""
                elif kind == "start" and name in {"image", "img"} and skipping == "svg":
                    self._add_picture(attributes)  # The cover of a book is often drawn this way.
                elif kind == "text" and skipping == "title" and not self._told.title:
                    self._told.title = " ".join(name.split())[:300]
                elif kind == "start" and skipping == "head":
                    if name == "body":
                        skipping = ""
                        self._start(name, attributes)
                    elif name == "title":
                        skipping, inside = "title", 1
                continue
            name = name if kind == "text" else name.rpartition(":")[2] if name != "mbp:pagebreak" else name
            if kind == "text":
                self._text(name)
            elif kind == "end":
                self._end(name)
            elif name in _LEFT_OUT:
                skipping, inside = name, 1
            else:
                self._start(name, attributes)
        self._close_paragraph()
        return self._told

    # --- Elements ---

    def _start(self, tag: str, attributes: dict[str, str]) -> None:
        look = {**_INLINE.get(tag, {}), **self._sheet.look(tag, attributes.get("class", ""))}
        if style := attributes.get("style"):
            look.update(declared(style))
        if "hidden" in attributes:
            look["hidden"] = True
        if self._names and (name := attributes.get("id") or (attributes.get("name") if tag == "a" else "")):
            self._ids.append(name[:MAX_ID])
        if tag in _EMPTY:
            if not self._hidden and not look.get("hidden"):
                self._empty(tag, attributes)
            return
        element = _Open(tag, look)
        if len(self._open) >= MAX_OPEN:
            return
        self._imply(tag)
        if look.get("hidden"):
            element.kind = "hidden"
            self._hidden += 1
        elif not self._hidden:
            self._begin(tag, attributes, element)
        self._open.append(element)

    def _imply(self, tag: str) -> None:
        """Some elements end others that were left open."""
        ends = {"li": ("li",), "tr": ("tr", "td", "th"), "td": ("td", "th"), "th": ("td", "th"), "p": ("p",), "dt": ("dt", "dd"), "dd": ("dt", "dd"), "rt": ("rt", "rp"), "rp": ("rt", "rp")}.get(tag)  # fmt: skip
        if ends is None:
            return
        stops = {"ul", "ol", "table", "dl", "blockquote"} if tag != "p" else {"li", "td", "th", "blockquote", "table", "dd", "aside"}  # fmt: skip
        for at in range(len(self._open) - 1, -1, -1):
            if self._open[at].tag in stops:
                return
            if self._open[at].tag in ends:
                self._leave(at)
                return

    def _begin(self, tag: str, attributes: dict[str, str], element: _Open) -> None:
        align = attributes.get("align", "").lower()
        if "al" in element.look:
            element.align = str(element.look["al"]) or "left"
        elif align in ALIGN or align == "left":
            element.align = align
        elif tag == "center":
            element.align = "center"
        if element.look.get("page"):
            self._add({"t": "page"})
        if tag == "a" and (href := attributes.get("href", "").strip()):
            element.link = self._link(href)
        elif tag in _BLOCKS or tag == "pre":
            self._close_paragraph()
            if tag == "pre":
                self._block, self._runs = {"t": "pre", "x": ""}, []
            elif tag in _HEADINGS:
                self._open_paragraph({"t": "h", "n": _HEADINGS[tag]}, element.align)
        elif tag in {"ul", "ol", "menu", "dir"}:
            kind = "ol" if tag == "ol" else "ul"
            block: Block = {"t": "list", "k": kind, "items": []}
            start = attributes.get("start", "")
            if kind == "ol" and start.isascii() and start.isdigit() and int(start[:6]) > 1:
                block["start"] = int(start[:6])
            self._enter(element, block, None)
        elif tag == "li":
            holder = next((item for item in reversed(self._open) if item.kind == "list"), None)
            self._close_paragraph()
            if holder is not None:
                item: Block = {"b": []}
                self._lists[-1]["items"].append(item)
                self._into_new(element, item["b"])
        elif tag == "blockquote":
            self._enter(element, {"t": "quote", "b": []}, "b")
        elif tag == "aside":
            self._enter(element, {"t": "note", "b": []}, "b")
        elif tag == "table":
            self._enter(element, {"t": "table", "rows": []}, None)
        elif tag == "tr":
            self._close_paragraph()
            if self._tables:
                self._tables[-1]["rows"].append([])
        elif tag in {"td", "th"}:
            self._close_paragraph()
            if self._tables:
                self._cell(tag, attributes, element)
        elif tag == "ruby":
            self._fresh = True
        elif tag == "rt":
            self._ruby = ""
        elif tag == "rp":
            element.kind = "hidden"
            self._hidden += 1

    def _enter(self, element: _Open, block: Block, inside: str | None) -> None:
        self._close_paragraph()
        if self._depth >= MAX_DEPTH or not self._add(block):
            return
        if inside:
            self._into_new(element, block[inside])
        else:
            element.kind = block["t"]
            (self._lists if block["t"] == "list" else self._tables).append(block)

    def _into_new(self, element: _Open, target: list[Block]) -> None:
        element.into, self._into = self._into, target
        self._depth += 1

    def _cell(self, tag: str, attributes: dict[str, str], element: _Open) -> None:
        rows = self._tables[-1]["rows"]
        if not rows:
            rows.append([])
        if len(rows[-1]) >= MAX_CELLS:
            element.kind = "hidden"
            self._hidden += 1
            return
        cell: Block = {"b": []}
        if tag == "th":
            cell["h"] = 1
        for name, short in (("colspan", "cs"), ("rowspan", "rs")):
            value = attributes.get(name, "")
            if value.isascii() and value.isdigit() and 1 < int(value[:4]) <= MAX_CELLS:
                cell[short] = int(value[:4])
        rows[-1].append(cell)
        self._into_new(element, cell["b"])

    def _empty(self, tag: str, attributes: dict[str, str]) -> None:
        if tag == "br":
            if self._block is not None and self._block["t"] == "pre":
                self._block["x"] += "\n"
            elif self._runs:
                self._runs.append({"br": 1})
                self._space = True
        elif tag == "hr":
            self._close_paragraph()
            self._add({"t": "hr"})
        elif tag == "mbp:pagebreak":
            self._close_paragraph()
            self._add({"t": "page"})
        elif tag in {"img", "image"}:
            self._add_picture(attributes)
        elif tag == "input" and attributes.get("type", "").lower() == "checkbox" and self._lists and self._lists[-1]["items"]:  # fmt: skip
            self._lists[-1]["k"] = "check"
            if "checked" in attributes:
                self._lists[-1]["items"][-1]["on"] = 1

    def _add_picture(self, attributes: dict[str, str]) -> None:
        if not self._tiny and any(
            _TINY.fullmatch(attributes.get(side, "").strip()) for side in ("width", "height")
        ):
            return
        address = attributes.get("src") or attributes.get("xlink:href") or attributes.get("href") or ""
        if not address and attributes.get("recindex"):
            address = f"recindex:{attributes['recindex']}"
        key = self._picture(address.strip()) if address else ""
        if not key or self._hidden:
            return
        picture: dict[str, Any] = {"alt": _SPACE.sub(" ", attributes.get("alt", "")).strip()[:500]}
        if self._runs and any(
            run.strip() if isinstance(run, str) else run.get("x", "").strip() for run in self._runs
        ):
            self._runs.append({"img": key, **({"alt": picture["alt"]} if picture["alt"] else {})})
            self._space = False
            return
        block = {"t": "img", "src": key, **({"alt": picture["alt"]} if picture["alt"] else {})}
        if wide := _WIDE.search(attributes.get("style", "")):
            block["p"] = max(5, min(100, int(wide[1])))
        align = next((item.align for item in reversed(self._open) if item.align), "")
        if align in {"center", "right"}:
            block["al"] = align
        self._add(block)

    def _end(self, tag: str) -> None:
        for at in range(len(self._open) - 1, -1, -1):
            if self._open[at].tag == tag:
                self._leave(at)
                return
            if self._open[at].tag in {"td", "th", "table"} and tag not in {
                "table",
                "tr",
                "tbody",
                "thead",
                "tfoot",
            }:
                return

    def _leave(self, at: int) -> None:
        """Close an element, and everything that is still open inside of it."""
        while len(self._open) > at:
            element = self._open.pop()
            if element.kind == "hidden":
                self._hidden -= 1
                continue
            if element.tag == "rt" and self._ruby is not None:
                self._above(self._ruby.strip())
                self._ruby, self._fresh = None, True
            if element.tag in _BLOCKS or element.tag in {"pre", "li", "blockquote", "td", "th", "tr", "table", "ul", "ol", "aside", "menu", "dir"}:  # fmt: skip
                self._close_paragraph()
            if element.kind == "list":
                self._finish(self._lists.pop(), "items")
            elif element.kind == "table":
                table = self._tables.pop()
                table["rows"] = [row for row in table["rows"] if row]
                self._finish(table, "rows")
            if element.into is not None:
                self._into = element.into
                self._depth -= 1

    def _finish(self, block: Block, part: str) -> None:
        """Leave out a list or table in which nothing is."""
        if not block[part] and self._into and self._into[-1] is block:
            self._into.pop()

    # --- Texts ---

    def _text(self, text: str) -> None:
        if self._hidden:
            return
        text = text.replace("\0", "")
        if self._ruby is not None:
            self._ruby += text[:200]
            return
        if self._block is not None and self._block["t"] == "pre":
            self._block["x"] += text.removeprefix("\n") if not self._block["x"] else text
            return
        text = _SPACE.sub(" ", text)
        if self._space:
            text = text.lstrip(" ")
        if not text:
            return
        if self._runs is None:
            if self._tables and self._into is not None and self._open and self._open[-1].kind == "table":
                return
            align = next((item.align for item in reversed(self._open) if item.align), "")
            self._open_paragraph({"t": "p"}, align)
            text = text.lstrip(" ")
            if not text:
                return
        self._space = text.endswith(" ")
        self._put(text)

    def _put(self, text: str) -> None:
        if self._runs is None:
            return
        look: Look = {}
        link = ""
        for element in self._open:
            if element.look:
                look.update(element.look)
            link = element.link or link
        run: dict[str, Any] = {name: 1 for name in MARKS if look.get(name)}
        if self._block is not None and self._block["t"] == "h":
            run.pop("b", None)
        if self._colour is not None and look.get("colour") and (colour := self._colour(str(look["colour"]))):
            run["c"] = colour
        if mark := look.get("mark"):
            paint = self._paint(str(mark)) if self._paint is not None else mark if mark == "yellow" else ""
            if paint:
                run["m"] = paint
        if link:
            run["href"] = link
        last = self._runs[-1] if self._runs else None
        if self._fresh:
            self._fresh = False
            self._runs.append({"x": text, **run})
        elif not run:
            if isinstance(last, str):
                self._runs[-1] = last + text
            else:
                self._runs.append(text)
        elif isinstance(last, dict) and {key: value for key, value in last.items() if key != "x"} == run and "x" in last:  # fmt: skip
            last["x"] += text
        else:
            self._runs.append({"x": text, **run})

    def _above(self, text: str) -> None:
        """What stands above the word before, such as how it is read."""
        if not text or not self._runs:
            return
        last = self._runs[-1]
        if isinstance(last, dict) and "x" in last and "ruby" not in last:
            last["ruby"] = text

    def _open_paragraph(self, block: Block, align: str) -> None:
        if align in ALIGN:
            block["al"] = align
        self._block, self._runs = block, []
        self._space = True

    def _close_paragraph(self) -> None:
        block, runs = self._block, self._runs
        self._block = self._runs = None
        self._space = True
        if block is None or runs is None:
            return
        if block["t"] == "pre":
            block["x"] = block["x"].rstrip("\n")
            if block["x"].strip():
                self._add(block)
            return
        while runs and isinstance(runs[-1], dict) and runs[-1].get("br"):
            runs.pop()
        if runs and isinstance(runs[-1], str):
            runs[-1] = runs[-1].rstrip(" ")
        elif runs and isinstance(runs[-1], dict) and "x" in runs[-1]:
            runs[-1]["x"] = runs[-1]["x"].rstrip(" ")
        if any(
            run.strip() if isinstance(run, str) else run.get("x", "").strip() or run.get("img")
            for run in runs
        ):
            block["r"] = [run for run in runs if run]
            self._add(block)

    def _add(self, block: Block) -> bool:
        if self._count >= MAX_BLOCKS:
            return False
        self._count += 1
        if self._ids and block["t"] != "page":
            block["ids"], self._ids = self._ids[:20], []
        self._into.append(block)
        return True
