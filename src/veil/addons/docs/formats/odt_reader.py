# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads text documents of the OpenDocument format (.odt). Macros and addresses of pictures elsewhere are left out."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element

from veil.addons.docs.formats.common import (
    MARGINS,
    MAX_PICTURE,
    MONOSPACE,
    PAPERS,
    SIZES,
    Document,
    Look,
    Pictures,
    blank,
    child,
    face_of,
    local,
    tidy,
    value,
)
from veil.core.media.picture_worker import Refused
from veil.core.packed import Packed
from veil.core.text.blocks import MAX_BLOCKS, Block, Run, joined
from veil.core.text.checked import web_link
from veil.core.text.colours import ink_name, paint_name

_UNITS = {"cm": 28.3465, "mm": 2.83465, "in": 72.0, "pt": 1.0, "pc": 12.0, "px": 0.75}
_LENGTH = re.compile(r"(\d{1,6}(?:\.\d{1,6})?)(cm|mm|in|pt|pc|px)")
_ALIGN = {"center": "center", "end": "right", "right": "right", "justify": "justify"}
_MAX_INSIDE = 12
_CHECKED, _OPEN = "☑☒✓✔", "☐□"


def points(text: str) -> float:
    """A length in points, or 0."""
    found = _LENGTH.fullmatch(text.strip())
    return float(found[1]) * _UNITS[found[2]] if found else 0.0


class OdtReader:
    def __init__(self, file: BinaryIO) -> None:
        self._box = Packed(file)
        if b"encryption-data" in (self._box.read("META-INF/manifest.xml") or b""):
            raise Refused("locked")
        content, styles = self._box.tree("content.xml"), self._box.tree("styles.xml")
        if content is None:
            raise Refused("broken")
        self._content = content
        self._sheet = styles
        self._raw: dict[tuple[str, str], Element] = {}
        self._lists: dict[str, dict[str, tuple[str, int]]] = {}
        for tree in (styles, content):
            for group in tree if tree is not None else ():
                if local(group) in {"styles", "automatic-styles"}:
                    for item in group:
                        self._remember(item)
        self._styles: dict[tuple[str, str], dict[str, Any]] = {}
        self._pictures = Pictures(self._load)
        self._look = self._paper()
        self._count = 0
        self._notes: list[Element] = []

    def _remember(self, item: Element) -> None:
        if local(item) == "style":
            self._raw[value(item, "family"), value(item, "name")] = item
        elif local(item) == "list-style":
            self._lists[value(item, "name")] = {
                value(level, "level"): (
                    "ol"
                    if local(level) == "list-level-style-number" and value(level, "num-format")
                    else "ul",
                    int(start[:6]) if (start := value(level, "start-value")).isdigit() else 1,
                )
                for level in item
            }

    def _load(self, name: str) -> bytes | None:
        return None if ":" in name or ".." in name else self._box.read(name.removeprefix("./"), MAX_PICTURE)

    def _paper(self) -> Look:
        look = Look()
        sheet = self._sheet
        for item in sheet.iter() if sheet is not None else ():
            if local(item) == "page-layout-properties":
                wide, left = points(value(item, "page-width")), points(value(item, "margin-left")) or points(value(item, "margin"))  # fmt: skip
                if wide:
                    look.paper = min(PAPERS, key=lambda name: abs(PAPERS[name][0] - wide))
                    look.margin = min(MARGINS, key=lambda name: abs(MARGINS[name] - left))
                break
        for item in sheet.iter() if sheet is not None else ():
            standard = local(item) == "default-style" or (
                local(item) == "style" and value(item, "name") == "Standard"
            )
            if standard and value(item, "family") == "paragraph":
                about = child(item, "text-properties")
                if size := points(value(about, "font-size")):
                    look.size = min(SIZES, key=lambda known: abs(known - size))
                if name := value(about, "font-name") or value(about, "font-family"):
                    look.face = face_of(name)
            elif local(item) == "footer":
                look.numbers = look.numbers or any(local(part) == "page-number" for part in item.iter())
        return look

    def _style(self, family: str, name: str, depth: int = 0) -> dict[str, Any]:
        """What a style means, with everything that it takes over from the one below it."""
        key = (family, name)
        if key in self._styles or key not in self._raw or depth > 20:
            return self._styles.get(key, {})
        item = self._raw[key]
        look = dict(self._style(family, value(item, "parent-style-name"), depth + 1))
        words = (value(item, "display-name") or name).replace("_20_", " ").lower()
        if words in {"quotations", "quote", "block text"}:
            look["quote"] = True
        elif words.startswith("preformatted"):
            look["pre"] = True
        elif words == "title":
            look["heading"] = 1
        paragraph, text = child(item, "paragraph-properties"), child(item, "text-properties")
        if align := value(paragraph, "text-align"):
            look["al"] = _ALIGN.get(align, "")
        if before := value(paragraph, "break-before"):
            look["page"] = before == "page"
        if value(paragraph, "break-after") == "page":
            look["page after"] = True
        if (line := value(paragraph, "border-bottom")) and line != "none":
            look["line"] = True
        look["run"] = {**look.get("run", {}), **self._run_look(text)}
        self._styles[key] = look
        return look

    @staticmethod
    def _run_look(element: Element | None) -> dict[str, Any]:
        look: dict[str, Any] = {}
        for key, text in element.items() if element is not None else ():
            name = key.rpartition("}")[2]
            if name == "font-weight":
                look["b"] = text == "bold" or (text.isdigit() and int(text[:4]) >= 600)
            elif name == "font-style":
                look["i"] = text in {"italic", "oblique"}
            elif name == "text-underline-style":
                look["u"] = text != "none"
            elif name == "text-line-through-style":
                look["s"] = text != "none"
            elif name == "font-variant":
                look["sc"] = text == "small-caps"
            elif name == "text-position":
                look["sup"], look["sub"] = text.startswith("super"), text.startswith("sub")
            elif name == "color":
                look["c"] = ink_name(text)
            elif name == "background-color":
                look["m"] = paint_name(text)
            elif name in {"font-name", "font-family"}:
                look["code"] = bool(MONOSPACE.search(text))
            elif name == "display":
                look["hidden"] = text == "none"
        return look

    # --- The text ---

    def read(self) -> Document:
        body = child(self._content, "body", "text")
        if body is None:
            raise Refused("broken")
        blocks = self._blocks(body, 0)
        found: list[Block] = []
        for number, note in enumerate(self._notes, 1):
            inside = self._blocks(note, _MAX_INSIDE - 2)
            if inside and inside[0]["t"] == "p":
                inside[0]["r"] = joined([{"x": str(number), "sup": 1}, " ", *inside[0]["r"]])
            found += inside
        if found:
            blocks += [{"t": "hr"}, *found]
        meta = self._box.tree("meta.xml")
        title = next((item.text or "" for item in (meta.iter() if meta is not None else ()) if local(item) == "title"), "")  # fmt: skip
        return Document(tidy(blocks), " ".join(title.split())[:200], self._look, self._pictures.found)

    def _inside(self, parent: Element, depth: int) -> Iterator[Element]:
        for item in parent:
            name = local(item)
            if name in {"p", "h", "list", "table"}:
                yield item
            elif name in {"section", "index-body", "table-of-content", "numbered-paragraph"} and depth < _MAX_INSIDE:  # fmt: skip
                yield from self._inside(item, depth + 1)

    def _blocks(self, parent: Element, depth: int) -> list[Block]:
        found: list[Block] = []
        if depth > _MAX_INSIDE:
            return found
        for element in self._inside(parent, 0):
            self._count += 1
            if self._count > MAX_BLOCKS:
                raise Refused("large")
            name = local(element)
            if name == "list":
                found.append(self._list(element, 1, value(element, "style-name"), depth))
            elif name == "table":
                if table := self._table(element, depth):
                    found.append(table)
            else:
                for block in self._paragraph(element, depth):
                    last = found[-1] if found else {"t": ""}
                    if last["t"] == block["t"] == "pre":
                        last["x"] += f"\n{block['x']}"
                    elif last["t"] == block["t"] == "quote":
                        last["b"] += block["b"]
                    else:
                        found.append(block)
        return [block for block in found if block["t"] != "list" or block["items"]]

    def _list(self, element: Element, level: int, style: str, depth: int) -> Block:
        kind, start = self._lists.get(style, {}).get(str(level), ("ul", 1))
        block: Block = {"t": "list", "k": kind, "items": []}
        for item in element:
            if local(item) not in {"list-item", "list-header"}:
                continue
            first = value(item, "start-value")
            if first.isdigit() and not block["items"]:
                start = int(first[:6])
            inside: list[Block] = []
            for part in self._inside(item, 0) if depth + level < _MAX_INSIDE else ():
                if local(part) == "list":
                    inside.append(self._list(part, level + 1, value(part, "style-name") or style, depth))
                elif local(part) == "table":
                    inside += [table] if (table := self._table(part, depth + level)) else []
                else:
                    inside += self._paragraph(part, depth + level)
            entry: Block = {"b": inside}
            words = inside[0]["r"][0] if inside and inside[0].get("r") else ""
            text = words if isinstance(words, str) else words.get("x", "")
            if text[:1] and text[0] in _CHECKED + _OPEN:
                block["k"] = "check"
                rest = text[1:].lstrip()
                runs = [rest if isinstance(words, str) else {**words, "x": rest}, *inside[0]["r"][1:]]
                inside[0]["r"] = [run for run in runs if run and not (isinstance(run, dict) and run.get("x") == "")]  # fmt: skip
                if text[0] in _CHECKED:
                    entry["on"] = 1
            block["items"].append(entry)
        if block["k"] == "ol" and start > 1:
            block["start"] = start
        return block

    def _paragraph(self, element: Element, depth: int) -> list[Block]:
        look = self._style("paragraph", value(element, "style-name"))
        runs: list[Run] = []
        boxes: list[Block] = []
        self._runs(element, look.get("run", {}), "", runs, boxes, depth, 0)
        runs = joined(runs)
        before: list[Block] = [{"t": "page"}] if look.get("page") else []
        after: list[Block] = [*boxes, *([{"t": "page"}] if look.get("page after") else [])]
        align = {"al": look["al"]} if look.get("al") else {}
        level = value(element, "outline-level") if local(element) == "h" else str(look.get("heading", ""))
        block: Block
        if level.isdigit() and int(level[:3]) > 0:
            for run in runs:  # Headings are bold by themselves.
                if isinstance(run, dict):
                    run.pop("b", None)
            words = [run["x"] if isinstance(run, dict) and set(run) == {"x"} else run for run in runs]
            block = {"t": "h", "n": min(6, int(level[:3])), "r": joined(words), **align}
        elif look.get("pre"):
            block = {"t": "pre", "x": "".join(run if isinstance(run, str) else "\n" if run.get("br") else run.get("x", "") for run in runs)}  # fmt: skip
        elif look.get("line") and blank(runs):
            block = {"t": "hr"}
        else:
            block = {"t": "p", "r": runs, **align}
            if look.get("quote"):
                block = {"t": "quote", "b": [block]}
            elif not runs and (before or after):
                return [*before, *after]
        return [*before, block, *after]

    def _runs(self, parent: Element, base: dict[str, Any], link: str, runs: list[Run], boxes: list[Block], depth: int, deep: int) -> None:  # fmt: skip
        kept = {name: base[name] if name in {"c", "m"} else 1 for name in base if base[name] and not (link and name in {"c", "u"})}  # fmt: skip

        def add(words: str | None) -> None:
            if words and not base.get("hidden"):
                full = {"x": words, **kept, **({"href": link} if link else {})}
                runs.append(full if len(full) > 1 else words)

        def spaced(words: str | None) -> str:
            """Rows of spaces count as one, and there is none at the beginning."""
            text = re.sub(r"[ \t\n\r]+", " ", words or "")
            last = runs[-1] if runs else " "
            before = last if isinstance(last, str) else last.get("x", "\n" if last.get("br") else "x")
            return text.lstrip(" ") if before[-1:] in {" ", "\n"} else text

        add(spaced(parent.text))
        for item in parent:
            name = local(item)
            if deep > _MAX_INSIDE:
                break
            if name == "span":
                look = self._style("text", value(item, "style-name")).get("run", {})
                self._runs(item, {**base, **look}, link, runs, boxes, depth, deep + 1)
            elif name == "a":
                self._runs(item, base, web_link(value(item, "href")) or link, runs, boxes, depth, deep + 1)
            elif name == "s":
                count = value(item, "c")
                add(" " * (min(int(count[:4]), 1000) if count.isdigit() else 1))
            elif name == "tab":
                add("\t")
            elif name == "line-break":
                runs.append({"br": 1})
            elif name == "note":
                if (body := child(item, "note-body")) is not None and len(self._notes) < 10_000:
                    self._notes.append(body)
                    runs.append({"x": str(len(self._notes)), "sup": 1})
            elif name == "frame":
                self._frame(item, runs, boxes, depth)
            elif name in {"date", "time", "title", "subject", "author-name", "page-number", "page-count", "sequence", "bookmark-ref", "reference-ref", "ruby", "ruby-base", "meta", "meta-field", "g"}:  # fmt: skip
                self._runs(item, base, link, runs, boxes, depth, deep + 1)
            add(spaced(item.tail))

    def _frame(self, frame: Element, runs: list[Run], boxes: list[Block], depth: int) -> None:
        for item in frame:
            if local(item) == "text-box":
                boxes += self._blocks(item, depth + 2)
                return
            if local(item) == "image" and (key := self._pictures.take(value(item, "href"))):
                run: dict[str, Any] = {"img": key}
                line = self._look.page[0] - 2 * self._look.edge
                if value(frame, "rel-width").removesuffix("%").isdigit():
                    run["p"] = max(5, min(100, int(value(frame, "rel-width").removesuffix("%")[:4])))
                elif wide := points(value(frame, "width")):
                    run["p"] = max(5, min(100, round(wide / line * 100)))
                words = next((part.text or "" for name in ("desc", "title") for part in frame if local(part) == name), "")  # fmt: skip
                if words.strip():
                    run["alt"] = " ".join(words.split())[:500]
                runs.append(run)
                return

    def _table(self, element: Element, depth: int) -> Block | None:
        rows: list[list[Block]] = []
        for row, head in self._rows(element, False, 0):
            cells: list[Block] = []
            for item in row:
                if local(item) != "table-cell" or len(cells) >= 100:
                    continue
                cell: Block = {"b": [block for block in self._blocks(item, depth + 1) if block["t"] != "p" or block["r"]]}  # fmt: skip
                for name, short in (("number-columns-spanned", "cs"), ("number-rows-spanned", "rs")):
                    count = value(item, name)
                    if count.isdigit() and 1 < int(count[:4]) <= 100:
                        cell[short] = int(count[:4])
                if head:
                    cell["h"] = 1
                times = value(item, "number-columns-repeated")
                cells += [cell] * (min(int(times[:3]), 100 - len(cells)) if times.isdigit() and not cell["b"] else 1)  # fmt: skip
            if cells:
                rows.append(cells)
        return {"t": "table", "rows": rows} if rows else None

    def _rows(self, element: Element, head: bool, depth: int) -> Iterator[tuple[Element, bool]]:
        for item in element:
            if local(item) == "table-row":
                yield item, head
            elif local(item) in {"table-header-rows", "table-rows", "table-row-group"} and depth < 5:
                yield from self._rows(item, head or local(item) == "table-header-rows", depth + 1)
