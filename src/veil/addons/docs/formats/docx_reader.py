# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reads files of Word (.docx). Macros, fields, embedded programs and addresses of pictures elsewhere are left out."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from typing import Any, BinaryIO
from xml.etree.ElementTree import Element

from veil.addons.docs.formats.common import (
    MAX_PICTURE,
    MONOSPACE,
    SIZES,
    Document,
    Item,
    Look,
    Pictures,
    blank,
    child,
    face_of,
    local,
    nest,
    tidy,
    value,
)
from veil.core.media.picture_worker import Refused
from veil.core.packed import Packed
from veil.core.text.blocks import MAX_BLOCKS, Block, Run, joined
from veil.core.text.checked import web_link
from veil.core.text.colours import ink_name, paint_name

_HEADING = re.compile(r"(?:heading|t[ií]tulo|überschrift|titre)\s*([1-6])", re.IGNORECASE)
_OFF = {"0", "false", "off", "none"}
_CHECKED, _OPEN = "☑☒✓✔", "☐□"
_ALIGN = {"center": "center", "right": "right", "end": "right", "both": "justify", "distribute": "justify"}
_MAX_INSIDE = 12


def _on(element: Element | None) -> bool | None:
    return None if element is None else value(element).lower() not in _OFF


class DocxReader:
    def __init__(self, file: BinaryIO) -> None:
        self._box = Packed(file)
        self._main = self._find_main()
        self._folder = posixpath.dirname(self._main)
        self._links = self._relations(self._main)
        self._styles = self._read_styles()
        self._lists = self._read_lists()
        self._pictures = Pictures(self._load)
        self._count = 0
        self._notes: list[tuple[str, str]] = []
        self._width = 9000.0  # Of a line, in twentieths of a point.

    def _find_main(self) -> str:
        """The document says itself which part is the text. Nearly always it is this one."""
        for kind, target, outside in self._relations("").values():
            if kind == "officeDocument" and not outside:
                return target
        return "word/document.xml"

    def _relations(self, part: str) -> dict[str, tuple[str, str, bool]]:
        """What the ids in a part stand for: the kind, the name and whether it is outside."""
        folder, name = posixpath.split(part)
        tree = self._box.tree(posixpath.join(folder, "_rels", f"{name}.rels"))
        found = {}
        for item in tree if tree is not None else ():
            outside = item.get("TargetMode") == "External"
            target = item.get("Target", "")
            if not outside:
                target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target))  # fmt: skip
            found[item.get("Id", "")] = (item.get("Type", "").rpartition("/")[2], target, outside)
        return found

    def _part(self, kind: str) -> str:
        return next((target for name, target, outside in self._links.values() if name == kind and not outside), "")  # fmt: skip

    def _load(self, key: str) -> bytes | None:
        kind, target, outside = self._links.get(key, ("", "", True))
        return None if outside or kind != "image" else self._box.read(target, MAX_PICTURE)

    # --- Looks and lists ---

    def _read_styles(self) -> dict[str, dict[str, Any]]:
        """What each style means, with everything that it takes over from the one below it."""
        tree = self._box.tree(self._part("styles") or f"{self._folder}/styles.xml")
        raw = {value(item, "styleId"): item for item in (tree if tree is not None else ()) if local(item) == "style"}  # fmt: skip
        found: dict[str, dict[str, Any]] = {}

        def read(key: str, depth: int = 0) -> dict[str, Any]:
            if key in found or key not in raw or depth > 20:
                return found.get(key, {})
            item = raw[key]
            look = dict(read(value(child(item, "basedOn")), depth + 1))
            name = value(child(item, "name")) or key
            if heading := _HEADING.match(name) or _HEADING.match(key):
                look["heading"] = int(heading[1])
            elif name.lower() == "title":
                look["heading"] = 1
            elif "quote" in name.lower():
                look["quote"] = True
            elif (
                re.search(r"\bcode\b|preformatted", name, re.IGNORECASE)
                and value(item, "type") == "paragraph"
            ):
                look["pre"] = True
            elif name.lower().startswith("list continue"):
                look["goes on"] = True
            look |= self._paragraph_look(child(item, "pPr"))
            runs = self._run_look(child(item, "rPr"))
            look["run"] = {**look.get("run", {}), **runs}
            found[key] = look
            return look

        for key in raw:
            read(key)
        return found

    @staticmethod
    def _paragraph_look(element: Element | None) -> dict[str, Any]:
        look: dict[str, Any] = {}
        if element is None:
            return look
        if (outline := value(child(element, "outlineLvl"))) in set("012345"):
            look["heading"] = int(outline) + 1
        if (align := child(element, "jc")) is not None:
            look["al"] = _ALIGN.get(value(align), "")
        if (numbers := child(element, "numPr")) is not None:
            look["list"] = (value(child(numbers, "numId")), value(child(numbers, "ilvl")) or "0")
        if (before := child(element, "pageBreakBefore")) is not None:
            look["page"] = _on(before)
        if child(element, "pBdr", "bottom") is not None:
            look["line"] = True
        return look

    @staticmethod
    def _run_look(element: Element | None) -> dict[str, Any]:
        look: dict[str, Any] = {}
        for item in element if element is not None else ():
            name = local(item)
            if name in {"b", "i"}:
                look[name] = _on(item)
            elif name in {"strike", "dstrike"}:
                look["s"] = _on(item)
            elif name == "u":
                look["u"] = value(item).lower() not in _OFF
            elif name == "smallCaps":
                look["sc"] = _on(item)
            elif name == "vanish":
                look["hidden"] = _on(item)
            elif name == "vertAlign":
                look["sup"], look["sub"] = value(item) == "superscript", value(item) == "subscript"
            elif name == "color":
                look["c"] = ink_name(value(item))
            elif name == "highlight":
                look["m"] = paint_name(value(item))
            elif name == "shd":
                look["m"] = paint_name(value(item, "fill"))
            elif name == "rFonts":
                look["code"] = bool(MONOSPACE.search(value(item, "ascii")))
        return look

    def _read_lists(self) -> dict[str, dict[str, tuple[str, int]]]:
        """For each list and depth whether it has numbers, and with which one it begins."""
        tree = self._box.tree(self._part("numbering") or f"{self._folder}/numbering.xml")
        shapes: dict[str, dict[str, tuple[str, int]]] = {}
        found: dict[str, dict[str, tuple[str, int]]] = {}
        for item in tree if tree is not None else ():
            if local(item) == "abstractNum":
                shapes[value(item, "abstractNumId")] = {
                    value(level, "ilvl"): self._level(level) for level in item if local(level) == "lvl"
                }
        for item in tree if tree is not None else ():
            if local(item) == "num":
                levels = dict(shapes.get(value(child(item, "abstractNumId")), {}))
                for change in item:
                    if (
                        local(change) == "lvlOverride"
                        and (start := value(child(change, "startOverride"))).isdigit()
                    ):
                        depth = value(change, "ilvl")
                        levels[depth] = (levels.get(depth, ("ol", 1))[0], int(start[:6]))
                found[value(item, "numId")] = levels
        return found

    @staticmethod
    def _level(level: Element) -> tuple[str, int]:
        start = value(child(level, "start"))
        kind = value(child(level, "numFmt"))
        return ("ul" if kind in {"bullet", "none"} else "ol"), int(start[:6]) if start.isdigit() else 1

    # --- The text ---

    def read(self) -> Document:
        tree = self._box.tree(self._main)
        body = child(tree, "body")
        if body is None:
            raise Refused("broken")
        look = self._paper(child(body, "sectPr"))
        blocks = self._blocks(body, 0)
        blocks += self._read_notes()
        core = self._box.tree("docProps/core.xml")
        title = next((item.text or "" for item in (core if core is not None else ()) if local(item) == "title"), "")  # fmt: skip
        return Document(tidy(blocks), " ".join(title.split())[:200], look, self._pictures.found)

    def _paper(self, section: Element | None) -> Look:
        look = Look()
        size, edges = child(section, "pgSz"), child(section, "pgMar")

        def number(element: Element | None, name: str, usual: float) -> float:
            text = value(element, name)
            return float(text[:9]) if re.fullmatch(r"\d+(\.\d+)?", text) else usual

        width, left = number(size, "w", 11906), number(edges, "left", 1440)
        self._width = max(2000.0, width - left - number(edges, "right", 1440))
        look.paper = min(("a4", "letter", "a5"), key=lambda name: abs(Look(name).page[0] - width / 20))
        self._letters(look)
        for kind, target, outside in self._links.values():
            foot = self._box.tree(target) if kind == "footer" and not outside else None
            for item in foot.iter() if foot is not None else ():
                look.numbers |= "PAGE" in (item.text or value(item, "instr")).split()
        look.margin = min(
            ("narrow", "normal", "wide"), key=lambda name: abs(Look(margin=name).edge - left / 20)
        )
        return look

    def _letters(self, look: Look) -> None:
        """The size and kind of the letters that most of the text has."""
        tree = self._box.tree(self._part("styles") or f"{self._folder}/styles.xml")
        plain = [child(tree, "docDefaults", "rPrDefault", "rPr")]
        plain += [child(item, "rPr") for item in (tree if tree is not None else ()) if value(item, "styleId") == "Normal"]  # fmt: skip
        for item in plain:
            size, name = value(child(item, "sz")), value(child(item, "rFonts"), "ascii")
            if size.isdigit():
                look.size = min(SIZES, key=lambda known: abs(known - int(size[:4]) / 2))
            if name:
                look.face = face_of(name)

    def _inside(self, parent: Element, depth: int) -> Iterator[Element]:
        """The paragraphs and tables, also those in boxes around them. What somebody deleted stays away."""
        for item in parent:
            name = local(item)
            if name in {"p", "tbl"}:
                yield item
            elif (
                name in {"sdt", "sdtContent", "ins", "customXml", "moveTo", "smartTag"}
                and depth < _MAX_INSIDE
            ):
                yield from self._inside(item, depth + 1)

    def _blocks(self, parent: Element, depth: int) -> list[Block]:
        found: list[Block] = []
        items: list[Item] = []
        quotes: list[Block] = []

        def end() -> None:
            nonlocal items, quotes
            if items:
                found.extend(nest(items))
            if quotes:
                found.append({"t": "quote", "b": quotes})
            items, quotes = [], []

        if depth > _MAX_INSIDE:
            return found
        for element in self._inside(parent, 0):
            self._count += 1
            if self._count > MAX_BLOCKS:
                raise Refused("large")
            if local(element) == "tbl":
                end()
                if table := self._table(element, depth):
                    found.append(table)
                continue
            for made in self._paragraph(element, depth):
                if isinstance(made, Item):
                    if quotes:
                        end()
                    items.append(made)
                elif made.pop("goes on", False) and items:
                    items[-1].blocks.append(made)
                elif made["t"] == "quote":
                    if items:
                        end()
                    quotes += made["b"]
                else:
                    end()
                    if made["t"] == "pre" and found and found[-1]["t"] == "pre":
                        found[-1]["x"] += f"\n{made['x']}"
                    else:
                        found.append(made)
        end()
        return found

    def _paragraph(self, element: Element, depth: int) -> list[Block | Item]:
        own = child(element, "pPr")
        style = self._styles.get(value(child(own, "pStyle")), {})
        look = {**style, **self._paragraph_look(own)}
        parts: list[list[Run]] = [[]]
        boxes: list[Block] = []
        if value(child(own, "pStyle")) == "Gap" and child(element, "r") is None:
            return []  # Veil writes it below a table.
        self._runs(element, look.get("run", {}), "", parts, boxes, 0)
        found: list[Block | Item] = [{"t": "page"}] if look.get("page") else []
        for number, runs in enumerate(parts):
            if number:
                found.append({"t": "page"})
            runs = joined(runs)
            if len(parts) > 1 and blank(runs):
                continue
            found.append(self._shaped(runs, look))
        return [*found, *boxes]

    def _shaped(self, runs: list[Run], look: dict[str, Any]) -> Block | Item:
        if look.get("pre"):
            return {"t": "pre", "x": "".join("\n" if not isinstance(run, str) and run.get("br") else run if isinstance(run, str) else run.get("x", "") for run in runs)}  # fmt: skip
        if look.get("line") and blank(runs):
            return {"t": "hr"}
        align = {"al": look["al"]} if look.get("al") else {}
        if level := look.get("heading"):
            for run in runs:  # Headings are bold by themselves.
                if isinstance(run, dict):
                    run.pop("b", None)
            return {"t": "h", "n": level, "r": joined([run if isinstance(run, str) or len(run) > 1 or "x" not in run else run["x"] for run in runs]), **align}  # fmt: skip
        block: Block = {"t": "p", "r": runs, **align}
        first = runs[0] if runs else ""
        words = first if isinstance(first, str) else first.get("x", "")
        listed, level = look.get("list", ("0", "0"))
        deep = min(int(level), 8) if level.isdigit() else 0
        if words[:1] and words[0] in _CHECKED + _OPEN:
            rest = words[1:].lstrip()
            runs[0] = rest if isinstance(first, str) else {**first, "x": rest}
            block["r"] = [run for run in runs if run and not (isinstance(run, dict) and run.get("x") == "")]
            return Item("check", deep, [block], on=words[0] in _CHECKED)
        if listed not in {"", "0"}:
            kind, start = self._lists.get(listed, {}).get(level, ("ul", 1))
            return Item(kind, deep, [block], start, key=listed)
        if look.get("quote"):
            return {"t": "quote", "b": [block]}
        if look.get("goes on"):
            block["goes on"] = True
        return block

    def _runs(self, parent: Element, base: dict[str, Any], link: str, parts: list[list[Run]], boxes: list[Block], depth: int) -> None:  # fmt: skip
        if depth > _MAX_INSIDE:
            return
        for item in parent:
            name = local(item)
            if name == "r":
                self._run(item, base, link, parts, boxes)
            elif name == "hyperlink":
                kind, target, outside = self._links.get(value(item, "id"), ("", "", False))
                self._runs(item, base, web_link(target) if outside and kind == "hyperlink" else link, parts, boxes, depth + 1)  # fmt: skip
            elif name == "sdt":
                box = child(item, "sdtPr", "checkbox", "checked")
                if box is not None:
                    parts[-1].append("☑ " if _on(box) else "☐ ")
                else:
                    self._runs(item, base, link, parts, boxes, depth + 1)
            elif name in {"ins", "moveTo", "smartTag", "sdtContent", "fldSimple", "customXml", "dir", "bdo"}:
                self._runs(item, base, link, parts, boxes, depth + 1)

    def _run(self, element: Element, base: dict[str, Any], link: str, parts: list[list[Run]], boxes: list[Block]) -> None:  # fmt: skip
        own = child(element, "rPr")
        style = self._styles.get(value(child(own, "rStyle")), {}).get("run", {})
        look = {**base, **style, **self._run_look(own)}
        if look.pop("hidden", False):
            return
        # The colour and the line of a link say nothing more than that it is one.
        kept = {name: look[name] if name in {"c", "m"} else 1 for name in look if look[name] and not (link and name in {"c", "u"})}  # fmt: skip

        def add(words: str) -> None:
            if words:
                full = {"x": words, **kept, **({"href": link} if link else {})}
                parts[-1].append(full if len(full) > 1 else words)

        for item in element:
            name = local(item)
            if name == "t":
                add((item.text or "").replace("\n", " "))
            elif name == "tab":
                add("\t")
            elif name == "noBreakHyphen":
                add("\u2011")
            elif name in {"br", "cr"}:
                if value(item, "type") == "page":
                    parts.append([])
                elif value(item, "type") != "column":
                    parts[-1].append({"br": 1})
            elif name in {"footnoteReference", "endnoteReference"}:
                self._notes.append((name.removesuffix("Reference") + "s", value(item, "id")))
                parts[-1].append({"x": str(len(self._notes)), "sup": 1})
            elif name in {"drawing", "pict", "object", "AlternateContent"}:
                self._drawing(item, parts, boxes)

    def _drawing(self, element: Element, parts: list[list[Run]], boxes: list[Block]) -> None:
        """A picture, or a box with a text. Word often writes both twice, for old programs."""
        chosen = child(element, "Choice") if local(element) == "AlternateContent" else element
        if chosen is None:
            return
        for item in chosen.iter():
            name = local(item)
            if name == "txbxContent" and len(boxes) < 1000:
                boxes += self._blocks(item, _MAX_INSIDE - 2)
            elif name in {"blip", "imagedata"}:
                key = self._pictures.take(value(item, "embed") or value(item, "id"))
                if key:
                    self._place(chosen, key, parts)

    def _place(self, drawing: Element, key: str, parts: list[list[Run]]) -> None:
        run: dict[str, Any] = {"img": key}
        for item in drawing.iter():
            if local(item) == "extent" and "p" not in run and (wide := value(item, "cx")).isdigit():
                run["p"] = max(5, min(100, round(int(wide[:12]) / 635 / self._width * 100)))
            elif local(item) == "docPr" and (words := " ".join(value(item, "descr").split())):
                run["alt"] = words[:500]
        parts[-1].append(run)

    def _table(self, element: Element, depth: int) -> Block | None:
        rows: list[list[Block]] = []
        above: dict[int, Block] = {}  # The cell that goes on below, by its column.
        for row in self._rows(element):
            cells: list[Block] = []
            column = 0
            head = _on(child(row, "trPr", "tblHeader"))
            for item in row:
                if local(item) == "sdt":
                    item = child(item, "sdtContent", "tc") or item
                if local(item) != "tc":
                    continue
                about = child(item, "tcPr")
                span = value(child(about, "gridSpan"))
                wide = min(int(span), 100) if span.isdigit() and int(span[:4]) > 1 else 1
                merge = child(about, "vMerge")
                if merge is not None and value(merge) != "restart" and column in above:
                    above[column]["rs"] = above[column].get("rs", 1) + 1
                else:
                    cell: Block = {"b": self._blocks(item, depth + 1)}
                    cell["b"] = [block for block in cell["b"] if block["t"] != "p" or block["r"]]
                    if wide > 1:
                        cell["cs"] = wide
                    if head:
                        cell["h"] = 1
                    cells.append(cell)
                    above.pop(column, None)
                    if merge is not None:
                        above[column] = cell
                column += wide
            if cells:
                rows.append(cells)
        return {"t": "table", "rows": rows} if rows else None

    def _rows(self, element: Element) -> Iterator[Element]:
        for item in element:
            if local(item) == "tr":
                yield item
            elif local(item) in {"sdt", "sdtContent", "ins", "customXml"}:
                yield from self._rows(item)

    def _read_notes(self) -> list[Block]:
        """What stands at the foot of the pages comes at the end."""
        found: list[Block] = []
        trees: dict[str, dict[str, Element]] = {}
        for number, (kind, key) in enumerate(self._notes, 1):
            if kind not in trees:
                tree = self._box.tree(self._part(kind) or f"{self._folder}/{kind}.xml")
                trees[kind] = {value(item, "id"): item for item in (tree if tree is not None else ())}
            if (note := trees[kind].get(key)) is None:
                continue
            blocks = self._blocks(note, _MAX_INSIDE - 2)
            if blocks and blocks[0]["t"] == "p":
                blocks[0]["r"] = joined([{"x": str(number), "sup": 1}, " ", *blocks[0]["r"]])
            found += blocks
        return [{"t": "hr"}, *found] if found else []
