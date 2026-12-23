# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The simple way to format own cards: a small Markdown, and the way back from HTML.

Everything a person writes stays visible: a "<" is a "<", except for a few harmless elements without
attributes. The HTML from here still goes through ``content.build`` like that of any stranger.
"""

from __future__ import annotations

import re
from html import escape

from veil.addons.cards.content import TONES, Media, Node, build

_TAGS = (
    "b",
    "i",
    "s",
    "mark",
    "u",
    "sub",
    "sup",
    "small",
    "br",
    "ruby",
    "rt",
    "rp",
    "table",
    "tr",
    "td",
    "th",
    "center",
    *TONES,
)
_TOKEN = re.compile(
    r"\\([\\`*_~=\[\]!#<>&+.)-])"  # An escaped sign
    r"|`([^`\n]{1,2000})`"
    r"|!\[([^\[\]\n]{0,300})\]\(([^()\n]{1,300})\)"  # A picture
    r"|\[([^\[\]\n]{1,300})\]\((https?://[^()\s]{1,2000})\)"
    rf"|</?(?:{'|'.join(_TAGS)})>"
    r"|\*{1,20}|_{1,20}|~{1,20}|={1,20}"
)
_MARKS = {"**": "b", "*": "i", "_": "i", "~~": "s", "==": "mark"}
_SIGNS = set("*_~=")
_HEADING = re.compile(r"(#{1,3}) +(.+)")
_ITEM = re.compile(r"( {0,8})(?:([-*+])|(\d{1,4})[.)]) +(.*)")
_RULE = re.compile(r" {0,3}(-{3,}|\*{3,}) *")
_ESCAPED = re.compile(
    r"([\\`*~]|==|(?<![^\W_])_|_(?![^\W_])|!(?=\[)|\[(?=[^\[\]\n]{0,300}\]\()|<(?=/?[a-z]))"
)


_START = re.compile(r"\s{0,8}(?:[-+>#]|\d{1,4}(?=[.)]))")  # Would begin a list, a heading or a quote.


def _is_word(char: str) -> bool:
    return char.isascii() and char.isalnum()


def _first(nodes: list[Node]) -> str:
    """Return the first sign of what follows. An element may begin with a sign of its own."""
    if not nodes:
        return ""
    return (
        nodes[0][:1] if isinstance(nodes[0], str) else "" if nodes[0][0] in {"br", "div", "p", "hr"} else "*"
    )


def _inline(text: str) -> str:
    """Format one line. Each mark can be open once, so this takes one pass however wild the text is."""
    parts: list[str] = []
    opened: dict[str, int] = {}
    end = 0
    for found in _TOKEN.finditer(text):
        parts.append(escape(text[end : found.start()], quote=False))
        end = found.end()
        token = found[0]
        if found[1]:
            parts.append(escape(found[1], quote=False))
        elif found[2]:
            parts.append(f"<code>{escape(found[2], quote=False)}</code>")
        elif found[4]:
            parts.append(f'<img src="{escape(found[4])}" alt="{escape(found[3])}">')
        elif found[5]:
            parts.append(f'<a href="{escape(found[6])}">{escape(found[5], quote=False)}</a>')
        elif token[0] == "<" or token not in _MARKS:
            parts.append(token)
        else:
            before, behind = text[found.start() - 1 : found.start()] or " ", text[end : end + 1] or " "
            tag = _MARKS[token]
            if token in opened and not before.isspace() and not _is_word(behind):
                start = opened[token]
                parts[start] = f"<{tag}>"
                parts.append(f"</{tag}>")
                # What was opened in between and never closed is just a sign.
                opened = {name: at for name, at in opened.items() if at < start}
            else:
                if not behind.isspace() and not _is_word(before):
                    opened.setdefault(token, len(parts))
                parts.append(token)
    parts.append(escape(text[end:], quote=False))
    return "".join(parts)


def to_html(text: str) -> str:
    """Return HTML for ``content.build``."""
    parts: list[str] = []
    lists: list[tuple[int, str]] = []
    lines: list[str] = []
    quote = False

    def end_lines() -> None:
        while lines and not lines[-1]:
            lines.pop()
        if lines:
            parts.append(f"<div>{'<br>'.join(lines)}</div>")
            lines.clear()

    def end_lists(depth: int = -1) -> None:
        while lists and lists[-1][0] > depth:
            parts.append(f"</li></{lists.pop()[1]}>")

    code: list[str] | None = None
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith("```"):
            if code is None:
                end_lines()
                end_lists()
                code = []
            else:
                parts.append(f"<pre>{escape(chr(10).join(code), quote=False)}</pre>")
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        quoted = line.startswith("> ") or line == ">"
        if quoted != quote:
            end_lines()
            end_lists()
            parts.append("<blockquote>" if quoted else "</blockquote>")
            quote = quoted
        line = line[2:] if quoted else line
        heading, item = _HEADING.fullmatch(line), _ITEM.fullmatch(line)
        if _RULE.fullmatch(line):
            end_lines()
            end_lists()
            parts.append("<hr>")
        elif heading:
            end_lines()
            end_lists()
            level = len(heading[1]) + 2
            parts.append(f"<h{level}>{_inline(heading[2])}</h{level}>")
        elif item:
            end_lines()
            depth, kind = len(item[1]) // 2, "ul" if item[2] else "ol"
            end_lists(depth)
            if lists and lists[-1][0] == depth:
                parts.append("</li>")
            else:
                parts.append(f"<{kind}>")
                lists.append((depth, kind))
            parts.append(f"<li>{_inline(item[4])}")
        elif not line.strip():
            end_lists()
            if lines:
                lines.append("")
        else:
            end_lists()
            lines.append(_inline(line))
    if code is not None:
        parts.append(f"<pre>{escape(chr(10).join(code), quote=False)}</pre>")
    end_lines()
    end_lists()
    if quote:
        parts.append("</blockquote>")
    return "".join(parts)


def from_html(html: str) -> str:
    """Write imported HTML in the simple way, so that a person can edit it without seeing code."""

    def find(name: str, kind: str) -> Media:
        return Media("", kind)

    # Pictures and sounds keep their names, whether they exist or not.
    tree = build(html, find)
    marks = {"b": "**", "i": "*", "s": "~~", "mark": "=="}
    looks = {"bold": "**", "italic": "*"}

    def words(nodes: list[Node], depth: int = 0) -> str:
        parts: list[str] = []

        def block(text: str) -> None:
            if parts and not parts[-1].endswith("\n"):
                parts.append("\n")
            parts.append(f"{text.strip(chr(10))}\n")

        for index, node in enumerate(nodes):
            if isinstance(node, str):
                text = _ESCAPED.sub(r"\\\1", " ".join(node.split("\n")))
                if (not parts or parts[-1].endswith("\n")) and (start := _START.match(text)):
                    at = start.end() - (not start[0][-1].isdigit())
                    text = f"{text[:at]}\\{text[at:]}"
                parts.append(text)
                continue
            name, values, children = node
            inside = words(children, depth + (name in {"ul", "ol"}))
            mark = marks.get(name) or looks.get(values.get("look", ""), "")
            if name == "br":
                parts.append("\n")
            elif name == "hr":
                block("---")
            elif name == "sound":
                parts.append(f"[sound:{values['name']}]")
            elif name == "img":
                parts.append(f"![]({values['name']})")
            elif name == "missing":
                continue
            elif name == "a":
                parts.append(f"[{inside}]({values['href']})")
            elif name == "code":
                parts.append(f"`{inside}`")
            elif name == "pre":
                block(f"```\n{inside}\n```")
            elif name in {"h3", "h4", "h5"}:
                block(f"{'#' * (int(name[1]) - 2)} {inside}")
            elif name in {"ul", "ol", "blockquote", "p", "div"}:
                block(
                    "\n".join(f"> {line}" for line in inside.strip().split("\n"))
                    if name == "blockquote"
                    else inside
                )
            elif name == "li":
                block(f"{'  ' * (depth - 1)}- {inside.strip()}")
            elif mark and inside.strip() and "\n" not in inside:
                stripped = inside.strip()
                before, _, behind = inside.partition(stripped)
                last = before[-1:] or "".join(parts[-1:])[-1:]
                following = behind[:1] or _first(nodes[index + 1 : index + 2])
                # Signs only work around whole words. Inside of a word, or next to other signs, it takes elements.
                close = (
                    _is_word(last)
                    or _is_word(following)
                    or {last, following, stripped[0], stripped[-1]} & _SIGNS
                )
                left, right = (f"<{_MARKS[mark]}>", f"</{_MARKS[mark]}>") if close else (mark, mark)
                parts.append(f"{before}{left}{stripped}{right}{behind}")
            elif name in _TAGS:
                parts.append(f"<{name}>{inside}</{name}>")
            elif values.get("look") == "under":
                parts.append(f"<u>{inside}</u>")
            elif "tone" in values:
                parts.append(f"<{values['tone']}>{inside}</{values['tone']}>")
            else:
                parts.append(inside)
        return "".join(parts)

    return re.sub(r"\n{3,}", "\n\n", words(tree)).replace("\xa0", " ").strip()
