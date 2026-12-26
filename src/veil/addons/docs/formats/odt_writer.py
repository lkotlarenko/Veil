# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes a document as an OpenDocument text (.odt)."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Mapping
from typing import Any, BinaryIO
from xml.sax.saxutils import escape, quoteattr

from veil.addons.docs.formats.common import MAX_DEPTH, Document, Picture, grid
from veil.addons.docs.formats.docx_writer import FONTS, HEADINGS
from veil.core.text.blocks import Block, Run
from veil.core.text.colours import INKS, PAINTS

_HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'
_MIME = "application/vnd.oasis.opendocument.text"
_O = "urn:oasis:names:tc:opendocument:xmlns"
_SPACES = " ".join(
    f'xmlns:{short}="{_O}:{name}:1.0"'
    for short, name in (("office", "office"), ("text", "text"), ("style", "style"), ("table", "table"), ("draw", "drawing"), ("fo", "xsl-fo-compatible"), ("svg", "svg-compatible"), ("meta", "meta"))
) + ' xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.2"'  # fmt: skip
_BULLETS = "•◦▪"
_ALIGN = {"center": "center", "right": "end", "justify": "justify"}
_LOOKS = (
    ("b", 'fo:font-weight="bold"'), ("i", 'fo:font-style="italic"'), ("sc", 'fo:font-variant="small-caps"'),
    ("u", 'style:text-underline-style="solid" style:text-underline-width="auto" style:text-underline-color="font-color"'), ("s", 'style:text-line-through-style="solid"'),
    ("sup", 'style:text-position="super 58%"'), ("sub", 'style:text-position="sub 58%"'), ("code", 'style:font-name="Mono" fo:font-family="\'Courier New\'"'),
)  # fmt: skip


class OdtWriter:
    def __init__(self, document: Document, pictures: Mapping[str, Picture]) -> None:
        self._document = document
        self._look = document.look
        self._pictures = pictures
        self._used: dict[str, str] = {}
        self._texts: dict[str, str] = {}  # What a style says, and its name.
        self._paragraphs: dict[tuple[str, str], str] = {}
        self._tables: dict[int, str] = {}
        self._frames = 0
        wide, high = self._look.page
        self._line = wide - 2 * self._look.edge
        self._high = high - 2 * self._look.edge - 24

    def write(self, file: BinaryIO) -> None:
        body = self._blocks(self._document.blocks, "Standard", self._line)
        content = f"{_HEAD}<office:document-content {_SPACES}><office:automatic-styles>{self._automatic()}</office:automatic-styles><office:body><office:text>{body}</office:text></office:body></office:document-content>"  # fmt: skip
        meta = f"{_HEAD}<office:document-meta {_SPACES}><office:meta><dc:title>{escape(self._document.title)}</dc:title></office:meta></office:document-meta>"  # fmt: skip
        kinds = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif"}
        listed = {"/": _MIME, "content.xml": "text/xml", "styles.xml": "text/xml", "meta.xml": "text/xml"}
        listed |= {f"Pictures/{name}": kinds[name.rpartition(".")[2]] for name in self._used.values()}
        entries = "".join(f'<manifest:file-entry manifest:full-path="{name}" manifest:media-type="{kind}"/>' for name, kind in listed.items())  # fmt: skip
        manifest = f'{_HEAD}<manifest:manifest xmlns:manifest="{_O}:manifest:1.0" manifest:version="1.2">{entries}</manifest:manifest>'  # fmt: skip
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:

            def put(name: str, data: bytes, packing: int = zipfile.ZIP_DEFLATED) -> None:
                archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, packing)

            put(
                "mimetype", _MIME.encode(), zipfile.ZIP_STORED
            )  # First and not packed: that is how it is recognised.
            for name, text in (("content.xml", content), ("styles.xml", self._styles()), ("meta.xml", meta), ("META-INF/manifest.xml", manifest)):  # fmt: skip
                put(name, text.encode("utf-8", "replace"))
            for key, name in self._used.items():
                put(f"Pictures/{name}", self._pictures[key].data, zipfile.ZIP_STORED)

    # --- The text ---

    def _blocks(self, blocks: list[Block], style: str, line: float) -> str:
        text = ""
        page = False
        for block in blocks:
            if block["t"] == "page":
                text += self._paragraph("", style, page=True) if page else ""
                page = True
                continue
            if page and block["t"] not in {"p", "h"}:
                text += self._paragraph("", "Gap", page=True)
                page = False
            text += self._block(block, style, line, page)
            page = False
        return text + (self._paragraph("", style, page=True) if page else "")

    def _block(self, block: Block, style: str, line: float, page: bool) -> str:
        kind = block["t"]
        if kind == "p":
            return self._paragraph(self._runs(block["r"]), style, block.get("al", ""), page)
        if kind == "h":
            name = self._named(f"Heading_20_{block['n']}", block.get("al", ""), page)
            return f'<text:h text:style-name="{name}" text:outline-level="{block["n"]}">{self._runs(block["r"])}</text:h>'  # fmt: skip
        if kind == "pre":
            return "".join(self._paragraph(_words(words), "Preformatted_20_Text") for words in block["x"].split("\n"))  # fmt: skip
        if kind in {"quote", "note"}:
            return self._blocks(block["b"], "Quotations", line - 20)
        if kind == "list":
            return self._list(block, 1, line, True)
        if kind == "table":
            return self._table(block, line)
        if kind == "img":
            return self._paragraph(self._frame(block, line), "Standard", block.get("al", ""))
        return self._paragraph("", "Horizontal_20_Line")

    def _list(self, block: Block, level: int, line: float, first: bool) -> str:
        text = f'<text:list text:style-name="{ {"ul": "Dots", "ol": "Numbers", "check": "Checks"}[block["k"]] }">'
        for number, item in enumerate(block["items"]):
            start = f' text:start-value="{block["start"]}"' if not number and block.get("start") else ""
            sign = "" if block["k"] != "check" else "☑ " if item.get("on") else "☐ "
            inside = item["b"] or [{"t": "p", "r": []}]
            text += f"<text:list-item{start}>"
            if inside[0]["t"] not in {"p", "h"}:
                text += self._paragraph(sign, "List")
            for at, part in enumerate(inside):
                if part["t"] == "list" and level < MAX_DEPTH:
                    text += self._list(part, level + 1, line, False)
                elif part["t"] in {"p", "h"}:
                    text += self._paragraph((sign if not at else "") + self._runs(part["r"]), "List", part.get("al", ""))  # fmt: skip
                else:
                    text += self._blocks([part], "List", line - 20 * level)
            text += "</text:list-item>"
        return text + "</text:list>"

    def _table(self, block: Block, line: float) -> str:
        rows, columns = grid(block["rows"])
        wide = round(line / columns)
        self._tables.setdefault(wide, f"Column{len(self._tables) + 1}")
        text = f'<table:table table:style-name="Table"><table:table-column table:style-name="{self._tables[wide]}" table:number-columns-repeated="{columns}"/>'  # fmt: skip
        inside_head = False
        for at, row in enumerate(rows):
            head = any(cell and cell.get("h") for _, cell, _ in row) and (inside_head or not at)
            if head and not inside_head:
                text += "<table:table-header-rows>"
            elif inside_head and not head:
                text += "</table:table-header-rows>"
            inside_head = head
            text += "<table:table-row>"
            for _, cell, span in row or [(0, {"b": []}, 1)]:
                if cell is None:
                    text += "<table:covered-table-cell/>" * span
                    continue
                spans = f' table:number-columns-spanned="{span}" table:number-rows-spanned="{cell.get("rs", 1)}"' if span > 1 or cell.get("rs", 1) > 1 else ""  # fmt: skip
                text += f'<table:table-cell table:style-name="{"HeadCell" if cell.get("h") else "Cell"}"{spans} office:value-type="string">'  # fmt: skip
                text += (self._blocks(cell["b"], "Standard", wide * span - 12) or "<text:p/>") + "</table:table-cell>"  # fmt: skip
                text += "<table:covered-table-cell/>" * (span - 1)
            text += "</table:table-row>"
        return f"{text}{'</table:table-header-rows>' if inside_head else ''}</table:table>"

    def _runs(self, runs: list[Run]) -> str:
        text = ""
        for run in runs:
            if isinstance(run, str):
                text += _words(run)
            elif run.get("br"):
                text += "<text:line-break/>"
            elif "x" in run:
                words = _words(run["x"])
                if look := self._text_look(run):
                    name = self._texts.setdefault(look, f"T{len(self._texts) + 1}")
                    words = f'<text:span text:style-name="{name}">{words}</text:span>'
                if address := run.get("href"):
                    words = f'<text:a xlink:type="simple" xlink:href={quoteattr(address)}>{words}</text:a>'
                text += words
        return text

    @staticmethod
    def _text_look(run: dict[str, Any]) -> str:
        look = [words for name, words in _LOOKS if run.get(name)]
        if run.get("c") in INKS:
            look.append(f'fo:color="#{INKS[run["c"]]}"')
        if run.get("m") in PAINTS:
            look.append(f'fo:background-color="#{PAINTS[run["m"]]}"')
        return " ".join(look)

    def _frame(self, block: Block, line: float) -> str:
        picture = self._pictures.get(block["src"])
        words = block.get("alt", "")
        if picture is None:
            return _words(words)
        name = self._used.setdefault(block["src"], f"image{len(self._used) + 1}.{picture.kind}")
        wide, high = picture.placed(block, line, self._high)
        self._frames += 1
        about = f"<svg:desc>{escape(words)}</svg:desc>" if words else ""
        return f'<draw:frame draw:name="Picture {self._frames}" text:anchor-type="as-char" svg:width="{wide:.2f}pt" svg:height="{high:.2f}pt"><draw:image xlink:href="Pictures/{name}" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/>{about}</draw:frame>'  # fmt: skip

    def _named(self, style: str, align: str, page: bool) -> str:
        look = f' fo:text-align="{_ALIGN[align]}"' if align in _ALIGN else ""
        look += ' fo:break-before="page"' if page else ""
        return self._paragraphs.setdefault((style, look), f"P{len(self._paragraphs) + 1}") if look else style

    def _paragraph(self, inside: str, style: str, align: str = "", page: bool = False) -> str:
        return f'<text:p text:style-name="{self._named(style, align, page)}">{inside}</text:p>'

    # --- What belongs to it ---

    def _automatic(self) -> str:
        text = "".join(f'<style:style style:name="{name}" style:family="paragraph" style:parent-style-name="{style}"><style:paragraph-properties{look}/></style:style>' for (style, look), name in self._paragraphs.items())  # fmt: skip
        text += "".join(f'<style:style style:name="{name}" style:family="text"><style:text-properties {look}/></style:style>' for look, name in self._texts.items())  # fmt: skip
        text += "".join(f'<style:style style:name="{name}" style:family="table-column"><style:table-column-properties style:column-width="{wide}pt"/></style:style>' for wide, name in self._tables.items())  # fmt: skip
        text += '<style:style style:name="Table" style:family="table"><style:table-properties table:align="left" fo:margin-bottom="8pt"/></style:style>'  # fmt: skip
        for name, back in (("Cell", ""), ("HeadCell", ' fo:background-color="#f2f2f2"')):
            text += f'<style:style style:name="{name}" style:family="table-cell"><style:table-cell-properties fo:padding="4pt" fo:border="0.5pt solid #999999"{back}/></style:style>'  # fmt: skip
        for name, kind in (("Dots", "ul"), ("Numbers", "ol"), ("Checks", "check")):
            text += f'<text:list-style style:name="{name}">'
            for level in range(1, 11):
                place = f'<style:list-level-properties text:list-level-position-and-space-mode="label-alignment"><style:list-level-label-alignment text:label-followed-by="listtab" fo:text-indent="-20pt" fo:margin-left="{level * 20}pt"/></style:list-level-properties>'  # fmt: skip
                signs = "1ai"[(level - 1) % 3]
                if kind == "ul":
                    text += f'<text:list-level-style-bullet text:level="{level}" text:bullet-char="{_BULLETS[(level - 1) % 3]}">{place}</text:list-level-style-bullet>'  # fmt: skip
                else:
                    form = f' style:num-suffix="." style:num-format="{signs}"' if kind == "ol" else ' style:num-format=""'  # fmt: skip
                    text += f'<text:list-level-style-number text:level="{level}"{form}>{place}</text:list-level-style-number>'  # fmt: skip
            text += "</text:list-style>"
        return text

    def _styles(self) -> str:
        size, font = self._look.size, FONTS[self._look.face]
        wide, high = self._look.page

        def style(name: str, paragraph: str = "", text: str = "", base: str = "Standard") -> str:
            shown = re.sub("_20_", " ", name)
            return f'<style:style style:name="{name}" style:display-name="{shown}" style:family="paragraph"{f" style:parent-style-name={quoteattr(base)}" if name != "Standard" else ""}><style:paragraph-properties {paragraph}/><style:text-properties {text}/></style:style>'  # fmt: skip

        text = f"""<style:default-style style:family="paragraph"><style:text-properties fo:font-size="{size}pt" fo:font-family="'{font}'"/></style:default-style>"""  # fmt: skip
        text += style("Standard", f'fo:margin-bottom="{size * 0.6:.1f}pt" fo:line-height="125%"')
        for level, times in enumerate(HEADINGS, 1):
            text += style(f"Heading_20_{level}", f'fo:margin-top="{size}pt" fo:margin-bottom="{size * 0.4:.1f}pt" fo:keep-with-next="always"', f'fo:font-weight="bold" fo:font-size="{size * times:.1f}pt"')  # fmt: skip
        text += style("List", f'fo:margin-bottom="{size * 0.2:.1f}pt"')
        text += style("Quotations", 'fo:margin-left="20pt" fo:padding-left="8pt" fo:border-left="2pt solid #bbbbbb"')  # fmt: skip
        text += style("Preformatted_20_Text", 'fo:margin-bottom="0pt" fo:background-color="#f5f5f5"', f"""fo:font-family="'{FONTS["mono"]}'" fo:font-size="{size - 1}pt\"""")  # fmt: skip
        text += style("Horizontal_20_Line", 'fo:border-bottom="0.75pt solid #999999"')
        text += style("Gap", 'fo:margin-bottom="0pt"', 'fo:font-size="2pt"')
        foot = '<style:footer><text:p text:style-name="Foot"><text:page-number text:select-page="current">1</text:page-number></text:p></style:footer>' if self._look.numbers else ""  # fmt: skip
        text += style("Foot", 'fo:text-align="center"') if foot else ""
        edge = f"{self._look.edge:.2f}pt"
        layout = f'<style:page-layout style:name="Page"><style:page-layout-properties fo:page-width="{wide:.2f}pt" fo:page-height="{high:.2f}pt" fo:margin-top="{edge}" fo:margin-bottom="{edge}" fo:margin-left="{edge}" fo:margin-right="{edge}"/></style:page-layout>'  # fmt: skip
        return f'{_HEAD}<office:document-styles {_SPACES}><office:styles>{text}</office:styles><office:automatic-styles>{layout}</office:automatic-styles><office:master-styles><style:master-page style:name="Standard" style:page-layout-name="Page">{foot}</style:master-page></office:master-styles></office:document-styles>'  # fmt: skip


def _words(text: str) -> str:
    """Rows of spaces would count as one, and a space at the beginning as none."""

    def spaces(found: re.Match[str]) -> str:
        count = len(found[0])
        lead = "" if found.start() == 0 or (count == 1 and found.end() == len(text)) else " "
        rest = count - len(lead)
        return lead + (f'<text:s text:c="{rest}"/>' if rest else "")

    inside = re.sub(r"^ +| {2,}| $", spaces, escape(text))
    return inside.replace("\t", "<text:tab/>").replace("\n", "<text:line-break/>")
