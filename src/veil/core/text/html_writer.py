# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes blocks as a web page that is one file. It has no scripts, and loads nothing from anywhere."""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from typing import Any

from veil.core.text.blocks import Block, Run
from veil.core.text.colours import INKS, PAINTS

_TAGS = (
    ("code", "code"),
    ("sup", "sup"),
    ("sub", "sub"),
    ("s", "s"),
    ("u", "u"),
    ("i", "em"),
    ("b", "strong"),
)
_STYLE = """:root{color-scheme:light dark}body{max-width:46rem;margin:2rem auto;padding:0 1rem;font:1.05rem/1.6 %s;overflow-wrap:anywhere}\
img{max-width:100%%;height:auto}table{border-collapse:collapse}td,th{border:1px solid #888;padding:.3rem .6rem;text-align:left;vertical-align:top}\
blockquote{margin-inline:0;padding-inline-start:1rem;border-inline-start:3px solid #888}pre{white-space:pre-wrap}li:has(>input){list-style:none}\
.page{break-before:page}mark{color:#1c1f1e}"""
_FACES = {"serif": "serif", "sans": "sans-serif", "mono": "monospace"}


class HtmlWriter:
    """``picture`` returns the address for the key of a picture, or an empty text."""

    def __init__(self, picture: Callable[[str], str] = lambda _key: "") -> None:
        self._picture = picture

    def write(self, blocks: list[Block], title: str, face: str = "sans", language: str = "") -> str:
        named = f' lang="{escape(language)}"' if language else ""
        return (
            f'<!doctype html>\n<html{named}>\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width">\n'
            f"<title>{escape(title)}</title>\n<style>{_STYLE % _FACES.get(face, 'sans-serif')}</style>\n</head>\n<body>\n{self.inside(blocks)}\n</body>\n</html>\n"
        )

    def inside(self, blocks: list[Block]) -> str:
        return "\n".join(filter(None, map(self._block, blocks)))

    def _block(self, block: Block) -> str:
        kind = block["t"]
        align = f' style="text-align:{block["al"]}"' if block.get("al") else ""
        if kind in {"p", "h"}:
            tag = f"h{block['n']}" if kind == "h" else "p"
            return f"<{tag}{align}>{self.runs(block['r']) or '<br>'}</{tag}>"
        if kind == "pre":
            return f"<pre>\n{escape(block['x'])}</pre>"
        if kind in {"quote", "note"}:
            tag = "blockquote" if kind == "quote" else "aside"
            return f"<{tag}>\n{self.inside(block['b'])}\n</{tag}>"
        if kind == "list":
            return self._list(block)
        if kind == "table":
            return "<table>\n" + "\n".join(f"<tr>{''.join(map(self._cell, row))}</tr>" for row in block["rows"]) + "\n</table>"  # fmt: skip
        if kind == "img":
            address = self._picture(block["src"])
            wide = f' style="width:{block["p"]}%"' if block.get("p") else ""
            words = escape(block.get("alt", ""))
            return f'<p{align}><img src="{escape(address)}" alt="{words}"{wide}></p>' if address else f"<p>{words}</p>" if words else ""  # fmt: skip
        return "<hr>" if kind == "hr" else '<div class="page" style="break-before:page"></div>'

    def _list(self, block: Block) -> str:
        tag = "ol" if block["k"] == "ol" else "ul"
        start = f' start="{block["start"]}"' if block.get("start") else ""
        items = []
        for item in block["items"]:
            box = "" if block["k"] != "check" else f'<input type="checkbox" disabled{" checked" if item.get("on") else ""}> '  # fmt: skip
            items.append(f"<li>{box}{self._short(item['b'])}</li>")
        return f"<{tag}{start}>\n" + "\n".join(items) + f"\n</{tag}>"

    def _short(self, blocks: list[Block]) -> str:
        """A single line needs no paragraph around it."""
        if blocks and blocks[0]["t"] == "p" and not blocks[0].get("al") and all(block["t"] == "list" for block in blocks[1:]):  # fmt: skip
            return "\n".join(filter(None, (self.runs(blocks[0]["r"]), self.inside(blocks[1:]))))
        return self.inside(blocks)

    def _cell(self, cell: Block) -> str:
        tag = "th" if cell.get("h") else "td"
        spans = "".join(f' {name}="{cell[short]}"' for name, short in (("colspan", "cs"), ("rowspan", "rs")) if cell.get(short))  # fmt: skip
        return f"<{tag}{spans}>{self._short(cell['b'])}</{tag}>"

    def runs(self, runs: list[Run]) -> str:
        return "".join(self._run(run) for run in runs)

    def _run(self, given: Run) -> str:
        run: dict[str, Any] = {"x": given} if isinstance(given, str) else given
        if run.get("br"):
            return "<br>"
        if "img" in run:
            address = self._picture(run["img"])
            return f'<img src="{escape(address)}" alt="{escape(run.get("alt", ""))}">' if address else ""
        text = escape(run.get("x", ""), quote=False)
        for name, tag in _TAGS:
            if run.get(name):
                text = f"<{tag}>{text}</{tag}>"
        if run.get("m") in PAINTS:
            text = f'<mark style="background-color:#{PAINTS[run["m"]]}">{text}</mark>'
        style = [f"color:#{INKS[run['c']]}"] if run.get("c") in INKS else []
        style += ["font-variant:small-caps"] if run.get("sc") else []
        if style:
            text = f'<span style="{";".join(style)}">{text}</span>'
        if link := run.get("href"):
            text = f'<a href="{escape(link)}" rel="noopener noreferrer">{text}</a>'
        return text
