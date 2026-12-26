# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes a document as a file of Word (.docx). It has no macros, no fields but the page number, and no hidden details."""

from __future__ import annotations

import zipfile
from collections.abc import Mapping
from typing import BinaryIO
from xml.sax.saxutils import escape, quoteattr

from veil.addons.docs.formats.common import MAX_DEPTH, Document, Picture, grid
from veil.core.text.blocks import Block, Run
from veil.core.text.colours import INKS, PAINTS

FONTS = {"serif": "Times New Roman", "sans": "Arial", "mono": "Courier New"}
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_KINDS = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_SPACES = (
    f'xmlns:w="{_W}" xmlns:r="{_R}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
)
_BULLETS = "•◦▪"
_JC = {"center": "center", "right": "right", "justify": "both"}
_STEP = 400  # Twentieths of a point that a list or quote moves to the right.
HEADINGS = (2.0, 1.55, 1.3, 1.15, 1.05, 1.0)  # Times the size of the text.


class DocxWriter:
    def __init__(self, document: Document, pictures: Mapping[str, Picture]) -> None:
        self._document = document
        self._look = document.look
        self._pictures = pictures
        self._links: dict[str, str] = {}
        self._used: dict[str, str] = {}
        self._lists: list[tuple[str, int, int]] = []  # Kind, depth and first number.
        self._drawings = 0
        wide, high = self._look.page
        self._line = wide - 2 * self._look.edge
        self._high = high - 2 * self._look.edge - 24

    def write(self, file: BinaryIO) -> None:
        body = self._blocks(self._document.blocks, 0, self._line)
        parts = {
            "[Content_Types].xml": self._types(),
            "_rels/.rels": _relations([("officeDocument", "word/document.xml", False), ("core", "docProps/core.xml", False)]),
            "docProps/core.xml": f'{_HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{escape(self._document.title)}</dc:title></cp:coreProperties>',
            "word/document.xml": f"{_HEAD}<w:document {_SPACES}><w:body>{body}{self._section()}</w:body></w:document>",
            "word/styles.xml": self._styles(),
            "word/numbering.xml": self._numbering(),
        }  # fmt: skip
        relations = [("styles", "styles.xml", False), ("numbering", "numbering.xml", False)]
        if self._look.numbers:
            relations.append(("footer", "footer1.xml", False))
            parts["word/footer1.xml"] = f'{_HEAD}<w:ftr {_SPACES}><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>'  # fmt: skip
        named = [(f"rId{at}", *item) for at, item in enumerate(relations, 1)]
        named += [(key, "hyperlink", address, True) for address, key in self._links.items()]
        named += [(f"img{key}", "image", f"media/{name}", False) for key, name in self._used.items()]
        parts["word/_rels/document.xml.rels"] = _relations([], named)
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, text in parts.items():
                archive.writestr(_entry(name), text.encode("utf-8", "replace"), zipfile.ZIP_DEFLATED)
            for key, name in self._used.items():
                archive.writestr(_entry(f"word/media/{name}"), self._pictures[key].data, zipfile.ZIP_STORED)

    # --- The text ---

    def _blocks(self, blocks: list[Block], indent: int, line: float, style: str = "") -> str:
        return "".join(self._block(block, indent, line, style) for block in blocks)

    def _block(self, block: Block, indent: int, line: float, style: str) -> str:
        kind = block["t"]
        if kind == "p":
            return _paragraph(self._runs(block["r"]), style, indent, block.get("al", ""))
        if kind == "h":
            return _paragraph(self._runs(block["r"]), f"Heading{block['n']}", indent, block.get("al", ""))
        if kind == "pre":
            return "".join(_paragraph(_run(words) if words else "", "Code", indent) for words in block["x"].split("\n"))  # fmt: skip
        if kind in {"quote", "note"}:
            return self._blocks(block["b"], indent + _STEP, line - _STEP / 20, "Quote")
        if kind == "list":
            return self._list(block, 0, indent, line)
        if kind == "table":
            return self._table(block, indent, line)
        if kind == "img":
            return _paragraph(self._drawing(block, line), "", indent, block.get("al", ""))
        if kind == "page":
            return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
        return _paragraph("", "", indent, extra='<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="999999"/></w:pBdr>')  # fmt: skip

    def _list(self, block: Block, depth: int, indent: int, line: float) -> str:
        self._lists.append((block["k"], depth, block.get("start", 1)))
        number = len(self._lists)
        numbers = f'<w:numPr><w:ilvl w:val="{depth}"/><w:numId w:val="{number}"/></w:numPr>'
        here = indent + _STEP * (depth + 1)
        text = ""
        for item in block["items"]:
            sign = "" if block["k"] != "check" else _run("☑ " if item.get("on") else "☐ ")
            first, *rest = item["b"] or [{"t": "p", "r": []}]
            if first["t"] in {"p", "h"}:
                text += _paragraph(sign + self._runs(first["r"]), "ListParagraph", here, first.get("al", ""), numbers, _STEP)  # fmt: skip
            else:
                text += _paragraph(sign, "ListParagraph", here, "", numbers, _STEP)
                rest = [first, *rest]
            for part in rest:
                if part["t"] == "list" and depth + 1 < MAX_DEPTH:
                    text += self._list(part, depth + 1, indent, line)
                else:
                    text += self._block(part, here, line - here / 20, "ListContinue")
        return text

    def _table(self, block: Block, indent: int, line: float) -> str:
        rows, columns = grid(block["rows"])
        wide = max(200, int(line * 20 / columns))
        text = f'<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="{wide * columns}" w:type="dxa"/>'
        text += f'<w:tblInd w:w="{indent}" w:type="dxa"/>' if indent else ""
        column = f'<w:gridCol w:w="{wide}"/>'
        text += f"</w:tblPr><w:tblGrid>{column * columns}</w:tblGrid>"
        for row in rows:
            head = any(cell and cell.get("h") for _, cell, _ in row)
            text += "<w:tr>" + ("<w:trPr><w:tblHeader/></w:trPr>" if head else "")
            for _, cell, span in row or [(0, {"b": []}, 1)]:
                text += f'<w:tc><w:tcPr><w:tcW w:w="{wide * span}" w:type="dxa"/>'
                text += f'<w:gridSpan w:val="{span}"/>' if span > 1 else ""
                if cell is None:
                    text += "<w:vMerge/></w:tcPr><w:p/></w:tc>"
                    continue
                text += '<w:vMerge w:val="restart"/>' if cell.get("rs", 1) > 1 else ""
                text += '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' if cell.get("h") else ""
                inside = self._blocks(cell["b"], 0, wide * span / 20 - 12)
                # Word calls a file damaged if a cell does not end with a paragraph.
                text += f"</w:tcPr>{inside if inside.endswith('</w:p>') else inside + '<w:p/>'}</w:tc>"
            text += "</w:tr>"
        return text + '</w:tbl><w:p><w:pPr><w:pStyle w:val="Gap"/></w:pPr></w:p>'

    def _runs(self, runs: list[Run]) -> str:
        text = ""
        for run in runs:
            if isinstance(run, str):
                text += _run(run)
            elif run.get("br"):
                text += "<w:r><w:br/></w:r>"
            elif "x" in run:
                look = '<w:rStyle w:val="Hyperlink"/>' if run.get("href") else ""
                look += '<w:rStyle w:val="CodeWords"/>' if run.get("code") and not look else ""
                look += "".join(sign for name, sign in (("b", "<w:b/>"), ("i", "<w:i/>"), ("sc", "<w:smallCaps/>"), ("s", "<w:strike/>")) if run.get(name))  # fmt: skip
                look += f'<w:color w:val="{INKS[run["c"]].upper()}"/>' if run.get("c") in INKS else ""
                look += '<w:u w:val="single"/>' if run.get("u") else ""
                look += f'<w:shd w:val="clear" w:color="auto" w:fill="{PAINTS[run["m"]].upper()}"/>' if run.get("m") in PAINTS else ""  # fmt: skip
                look += f'<w:vertAlign w:val="{"superscript" if run.get("sup") else "subscript"}"/>' if run.get("sup") or run.get("sub") else ""  # fmt: skip
                words = _run(run["x"], look)
                if address := run.get("href"):
                    key = self._links.setdefault(address, f"link{len(self._links) + 1}")
                    words = f'<w:hyperlink r:id="{key}">{words}</w:hyperlink>'
                text += words
        return text

    def _drawing(self, block: Block, line: float) -> str:
        picture = self._pictures.get(block["src"])
        if picture is None:
            return _run(block.get("alt", "")) if block.get("alt") else ""
        self._used.setdefault(block["src"], f"image{len(self._used) + 1}.{picture.kind}")
        self._drawings += 1
        wide, high = (max(1, round(size * 12_700)) for size in picture.placed(block, line, self._high))
        name = (
            f'id="{self._drawings}" name="Picture {self._drawings}" descr={quoteattr(block.get("alt", ""))}'
        )
        return (
            f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{wide}" cy="{high}"/><wp:docPr {name}/>'
            f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr {name}/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed={quoteattr("img" + block["src"])}/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{wide}" cy="{high}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
        )  # fmt: skip

    # --- What belongs to it ---

    def _section(self) -> str:
        wide, high = (round(size * 20) for size in self._look.page)
        edge = round(self._look.edge * 20)
        foot = '<w:footerReference w:type="default" r:id="rId3"/>' if self._look.numbers else ""
        return f'<w:sectPr>{foot}<w:pgSz w:w="{wide}" w:h="{high}"/><w:pgMar w:top="{edge}" w:right="{edge}" w:bottom="{edge}" w:left="{edge}" w:header="{edge // 2}" w:footer="{edge // 2}" w:gutter="0"/></w:sectPr>'  # fmt: skip

    @staticmethod
    def _types() -> str:
        usual = {"rels": "application/vnd.openxmlformats-package.relationships+xml", "xml": "application/xml", "png": "image/png", "jpg": "image/jpeg", "gif": "image/gif"}  # fmt: skip
        special = {"word/document.xml": f"{_KINDS}.document.main+xml", "word/styles.xml": f"{_KINDS}.styles+xml", "word/numbering.xml": f"{_KINDS}.numbering+xml", "word/footer1.xml": f"{_KINDS}.footer+xml",
                   "docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml"}  # fmt: skip
        text = "".join(f'<Default Extension="{name}" ContentType="{kind}"/>' for name, kind in usual.items())
        text += "".join(
            f'<Override PartName="/{name}" ContentType="{kind}"/>' for name, kind in special.items()
        )
        return f'{_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">{text}</Types>'  # fmt: skip

    def _styles(self) -> str:
        size = self._look.size
        font = FONTS[self._look.face]

        def style(key: str, name: str, paragraph: str = "", run: str = "", kind: str = "paragraph", base: str = "Normal") -> str:  # fmt: skip
            below = f'<w:basedOn w:val="{base}"/>' if base and key != "Normal" else ""
            usual = ' w:default="1"' if key == "Normal" else ""
            return f'<w:style w:type="{kind}"{usual} w:styleId="{key}"><w:name w:val="{name}"/>{below}<w:qFormat/>{f"<w:pPr>{paragraph}</w:pPr>" if paragraph else ""}{f"<w:rPr>{run}</w:rPr>" if run else ""}</w:style>'  # fmt: skip

        text = f'<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/><w:sz w:val="{size * 2}"/><w:szCs w:val="{size * 2}"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="{size * 12}" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'  # fmt: skip
        text += style("Normal", "Normal")
        for level, times in enumerate(HEADINGS, 1):
            text += style(f"Heading{level}", f"heading {level}", f'<w:keepNext/><w:spacing w:before="{size * 20}" w:after="{size * 8}"/><w:outlineLvl w:val="{level - 1}"/>', f'<w:b/><w:sz w:val="{round(size * times) * 2}"/>')  # fmt: skip
        text += style("ListParagraph", "List Paragraph", f'<w:spacing w:after="{size * 4}"/>')
        text += style("ListContinue", "List Continue", f'<w:spacing w:after="{size * 4}"/>')
        text += style("Quote", "Quote", '<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="BBBBBB"/></w:pBdr>')  # fmt: skip
        text += style("Code", "HTML Preformatted", '<w:shd w:val="clear" w:color="auto" w:fill="F5F5F5"/><w:spacing w:after="0"/>', f'<w:rFonts w:ascii="{FONTS["mono"]}" w:hAnsi="{FONTS["mono"]}" w:cs="{FONTS["mono"]}"/><w:sz w:val="{size * 2 - 2}"/>')  # fmt: skip
        text += style("Gap", "Gap", '<w:spacing w:after="0" w:line="120" w:lineRule="exact"/>')
        text += style("CodeWords", "Code Words", "", f'<w:rFonts w:ascii="{FONTS["mono"]}" w:hAnsi="{FONTS["mono"]}" w:cs="{FONTS["mono"]}"/>', "character", "")  # fmt: skip
        text += style("Hyperlink", "Hyperlink", "", '<w:color w:val="0A6157"/><w:u w:val="single"/>', "character", "")  # fmt: skip
        lines = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="999999"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))  # fmt: skip
        text += f'<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>{lines}</w:tblBorders><w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="110" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'  # fmt: skip
        return f'{_HEAD}<w:styles xmlns:w="{_W}">{text}</w:styles>'

    def _numbering(self) -> str:
        shapes, numbers = "", ""
        for at, kind in enumerate(("ul", "ol", "check")):
            shapes += f'<w:abstractNum w:abstractNumId="{at}"><w:multiLevelType w:val="multilevel"/>'
            for depth in range(9):
                form, sign = {"ul": ("bullet", _BULLETS[depth % 3]), "ol": (("decimal", "lowerLetter", "lowerRoman")[depth % 3], f"%{depth + 1}."), "check": ("none", "")}[kind]  # fmt: skip
                shapes += f'<w:lvl w:ilvl="{depth}"><w:start w:val="1"/><w:numFmt w:val="{form}"/><w:lvlText w:val="{sign}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{_STEP * (depth + 1)}" w:hanging="{_STEP}"/></w:pPr></w:lvl>'  # fmt: skip
            shapes += "</w:abstractNum>"
        for number, (kind, depth, start) in enumerate(self._lists, 1):
            shape = ("ul", "ol", "check").index(kind)
            numbers += f'<w:num w:numId="{number}"><w:abstractNumId w:val="{shape}"/><w:lvlOverride w:ilvl="{depth}"><w:startOverride w:val="{start}"/></w:lvlOverride></w:num>'  # fmt: skip
        return f'{_HEAD}<w:numbering xmlns:w="{_W}">{shapes}{numbers}</w:numbering>'


def _entry(name: str) -> zipfile.ZipInfo:
    """Without the time, so that a file says nothing about its making."""
    return zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))


def _relations(
    items: list[tuple[str, str, bool]], named: list[tuple[str, str, str, bool]] | None = None
) -> str:
    text = ""
    for key, kind, target, outside in named or [(f"rId{at}", *item) for at, item in enumerate(items, 1)]:
        base = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" if kind == "core" else f"{_R}/{kind}"  # fmt: skip
        mode = ' TargetMode="External"' if outside else ""
        text += f'<Relationship Id={quoteattr(key)} Type="{base}" Target={quoteattr(target)}{mode}/>'  # fmt: skip
    return f'{_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{text}</Relationships>'


def _run(words: str, look: str = "") -> str:
    inside = "<w:tab/>".join(f'<w:t xml:space="preserve">{escape(part)}</w:t>' if part else "" for part in words.split("\t"))  # fmt: skip
    return f"<w:r>{f'<w:rPr>{look}</w:rPr>' if look else ''}{inside}</w:r>"


def _paragraph(inside: str, style: str = "", indent: int = 0, align: str = "", extra: str = "", hang: int = 0) -> str:  # fmt: skip
    """The order of the parts matters to Word."""
    look = f'<w:pStyle w:val="{style}"/>' if style else ""
    look += extra
    hanging = f' w:hanging="{hang}"' if hang else ""
    if indent:
        look += f'<w:ind w:left="{indent}"{hanging}/>'
    look += f'<w:jc w:val="{_JC[align]}"/>' if align in _JC else ""
    return f"<w:p>{f'<w:pPr>{look}</w:pPr>' if look else ''}{inside}</w:p>"
