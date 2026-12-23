# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns the text of a card into a tree of allowed elements.

Cards can come from strangers. So no HTML of a card ever reaches a browser: it gets this tree as
JSON, and the page builds each element itself. Whatever is not named here does not exist there: no
scripts, styles, frames, forms, events or addresses of pictures on the internet.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

MAX_NODES = 20_000
MAX_DEPTH = 40
MAX_NAME = 300
MAX_SPAN = 50


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Elements that keep their name.
_KEPT = _words(
    "b i u s sub sup small mark br hr p div span h3 h4 h5 h6 ul ol li dl dt dd blockquote pre code kbd"
    " table thead tbody tfoot tr td th caption ruby rt rp details summary"
)
_RENAMED = {
    "strong": "b", "em": "i", "ins": "u", "del": "s", "strike": "s", "h1": "h3", "h2": "h3", "center": "div",
    "font": "span", "tt": "code", "samp": "code", "var": "i", "cite": "i", "section": "div", "article": "div",
}  # fmt: skip
# Everything inside of these disappears too.
_DROPPED = _words(
    "script style iframe object embed applet svg math template noscript noembed noframes title head textarea"
    " select option button form frameset audio video canvas map dialog portal xmp plaintext"
)
_EMPTY = _words("br hr img input wbr col area base link meta param source track embed frame")
_BLOCKS = _words("p div h3 h4 h5 h6 ul ol li dl dt dd blockquote pre table tr hr details")
# Own elements, which only the code of this addon writes on purpose. In a card they are harmless.
GAP, SOLVED, TYPED = "veil-gap", "veil-solved", "veil-typed"
TONES = ("red", "green", "amber", "blue")
_OWN = {GAP: "gap", SOLVED: "solved", TYPED: "typed"}
_SOUND = re.compile(r"\[sound:([^\[\]\r\n]{1,300})\]")
_LANGUAGE = re.compile(r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8}){0,3}")
_COLOUR = re.compile(r"(?:^|;)\s*color\s*:\s*([^;]{1,40})", re.IGNORECASE)
_HEX = re.compile(r"#([0-9a-f]{6}|[0-9a-f]{3})")
_RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})")
_NAMED = {
    "red": "red", "crimson": "red", "darkred": "red", "maroon": "red", "tomato": "red", "green": "green",
    "darkgreen": "green", "lime": "green", "limegreen": "green", "seagreen": "green", "orange": "amber",
    "darkorange": "amber", "gold": "amber", "yellow": "amber", "brown": "amber", "blue": "blue",
    "darkblue": "blue", "navy": "blue", "teal": "blue", "cyan": "blue", "purple": "blue", "magenta": "blue",
    "violet": "blue", "royalblue": "blue", "steelblue": "blue",
}  # fmt: skip
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufdd0-\ufdef\ufffe\uffff]")

Node = str | list[Any]  # A text, or [name, attributes, children].


@dataclass(frozen=True)
class Media:
    """A picture or sound of a card, as the page may know it."""

    id: str
    kind: str


FindMedia = Callable[[str, str], Media | None]  # A name, and "image" or "audio".


def without_control(text: str) -> str:
    return _CONTROL.sub("", text)


def _tone(value: str) -> str:
    """Return the nearest colour that Veil can show in both themes. Greys count as normal text."""
    value = value.strip().lower()
    if value in _NAMED:
        return _NAMED[value]
    if found := _HEX.match(value):
        digits = found[1] if len(found[1]) == 6 else "".join(digit * 2 for digit in found[1])
        red, green, blue = (int(digits[at : at + 2], 16) for at in (0, 2, 4))
    elif found := _RGB.match(value):
        red, green, blue = (min(int(part), 255) for part in found.groups())
    else:
        return ""
    if max(red, green, blue) - min(red, green, blue) < 60:
        return ""
    if blue >= max(red, green):
        return "blue"
    if red > green * 1.7:
        return "red"
    return "amber" if red > green * 0.9 else "green"


class _Builder(HTMLParser):
    """Python reads the HTML, never the browser. Broken HTML only gives a strange tree."""

    def __init__(self, find: FindMedia) -> None:
        super().__init__(convert_charrefs=True)
        self._find = find
        self.root: list[Node] = []
        self._open: list[tuple[str, list[Node]]] = []  # What the source calls it, and where children go.
        self._nodes = 0
        self._skipping = ""
        self._skipped = 0

    def _add(self, node: Node) -> None:
        self._nodes += 1
        if self._nodes <= MAX_NODES:
            (self._open[-1][1] if self._open else self.root).append(node)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping:
            self._skipped += tag == self._skipping
            return
        if tag in _DROPPED:
            if tag not in _EMPTY:
                self._skipping, self._skipped = tag, 1
            return
        values = {name: value or "" for name, value in reversed(attrs)}
        if tag == "img":
            self._picture(values)
            return
        name = _RENAMED.get(tag, tag)
        look: dict[str, Any] = {}
        if tag in _OWN:
            name, look = "span", {"look": _OWN[tag]}
        elif tag in TONES:
            name, look = "span", {"tone": tag}
        elif tag == "a":
            address = _web_address(values.get("href", ""))
            name, look = ("a", {"href": address}) if address else ("span", {})
        elif name not in _KEPT:
            return
        else:
            look = self._attributes(tag, values)
        children: list[Node] = []
        self._add([name, look, children])
        if tag not in _EMPTY and len(self._open) < MAX_DEPTH:
            self._open.append((tag, children))

    @staticmethod
    def _attributes(tag: str, values: dict[str, str]) -> dict[str, Any]:
        """Only what a card needs, each with its own check. Styles never pass: they become a tone or a look."""
        found: dict[str, Any] = {}
        style = values.get("style", "")[:2000]
        colour = _COLOUR.search(style)
        if tone := _tone(values.get("color", "") if tag == "font" else colour[1] if colour else ""):
            found["tone"] = tone
        compact = style.lower().replace(" ", "")
        for text, look in (
            ("font-weight:bold", "bold"),
            ("font-weight:700", "bold"),
            ("font-style:italic", "italic"),
            ("text-decoration:underline", "under"),
            ("text-decoration-line:underline", "under"),
        ):
            if text in compact:
                found["look"] = look
        if tag == "center" or values.get("align") == "center" or "text-align:center" in compact:
            found["center"] = True
        if tag in {"td", "th"}:
            for name, key in (("colspan", "cols"), ("rowspan", "rows")):
                number = values.get(name, "")
                if number.isascii() and number.isdigit() and 1 < int(number[:4]) <= MAX_SPAN:
                    found[key] = int(number[:4])
        if values.get("dir") in {"rtl", "ltr", "auto"}:
            found["dir"] = values["dir"]
        if _LANGUAGE.fullmatch(values.get("lang", "")):
            found["lang"] = values["lang"]
        return found

    def _picture(self, values: dict[str, str]) -> None:
        name = values.get("src", "").strip()
        name = name[:MAX_NAME]
        media = self._find(name, "image") or self._find(unquote(name), "image")
        described = values.get("alt", "")[:MAX_NAME]
        if media:
            self._add(["img", {"media": media.id, "name": unquote(name), "alt": described}, []])
        elif name:
            shown = "" if ":" in name[:12] or name.startswith("//") else unquote(name)[:MAX_NAME]
            self._add(["missing", {"name": shown}, []])

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self._skipping:
            self._skipped -= tag == self._skipping
            if not self._skipped:
                self._skipping = ""
            return
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                del self._open[index:]
                return

    def handle_data(self, data: str) -> None:
        if self._skipping:
            return
        end = 0
        for found in _SOUND.finditer(data):
            if found.start() > end:
                self._add(data[end : found.start()])
            media = self._find(found[1], "audio") or self._find(unquote(found[1]), "audio")
            if media:
                self._add(["sound", {"media": media.id, "name": found[1]}, []])
            else:
                self._add(["missing", {"name": found[1]}, []])
            end = found.end()
        if end < len(data):
            self._add(data[end:])


def _web_address(value: str) -> str:
    """Only normal websites. A link is opened by a person, in its own tab."""
    value = value.strip()
    if len(value) > 2000 or not value.isprintable() or set(value) & set(" \"'<>\\`"):
        return ""
    try:
        parts = urlsplit(value)
        fine = parts.scheme.lower() in {"http", "https"} and bool(parts.hostname) and "@" not in parts.netloc
    except ValueError:
        return ""
    return value if fine else ""


def _nothing(name: str, kind: str) -> Media | None:
    return None


def build(html: str, find: FindMedia = _nothing) -> list[Node]:
    """Return the allowed part of the HTML as a tree."""
    builder = _Builder(find)
    # Python keeps the content of an element that never ends. Its rest must not appear as text.
    builder.feed(without_control(html))
    if not builder._skipping:
        builder.close()
    return builder.root


def plain(tree: list[Node], *, sounds: bool = False) -> str:
    """Return only the words, on as few lines as possible."""
    parts: list[str] = []

    def walk(nodes: list[Node]) -> None:
        for node in nodes:
            if isinstance(node, str):
                parts.append(node)
                continue
            name, values, children = node
            if name == "br" or name in _BLOCKS:
                parts.append("\n")
            elif sounds and name in {"sound", "img", "missing"}:
                parts.append(f" {values.get('name', '')} ")
            walk(children)
            if name in _BLOCKS:
                parts.append("\n")
            elif name in {"td", "th"}:
                parts.append(" ")

    walk(tree)
    return " ".join("".join(parts).replace("\xa0", " ").split())


def media_names(html: str) -> set[str]:
    """Return the names of all pictures and sounds that a text uses."""
    names: set[str] = set()

    def find(name: str, kind: str) -> None:
        names.add(name)

    build(html, find)
    return names


def to_html(tree: list[Node]) -> str:
    """Write a tree as plain HTML for other programs."""
    parts: list[str] = []
    looks = {
        "bold": "font-weight: bold",
        "italic": "font-style: italic",
        "under": "text-decoration: underline",
    }
    colours = {"red": "#c62828", "green": "#2e7d32", "amber": "#b26a00", "blue": "#1565c0"}

    def walk(nodes: list[Node]) -> None:
        for node in nodes:
            if isinstance(node, str):
                parts.append(escape(node, quote=False).replace("\xa0", "&nbsp;"))
                continue
            name, values, children = node
            if name == "sound" or (name == "missing" and not values["name"]):
                parts.append(f"[sound:{values['name']}]" if name == "sound" else "")
                continue
            if name in {"img", "missing"}:
                parts.append(f'<img src="{escape(values["name"])}">')
                continue
            style = [looks[values["look"]]] if values.get("look") in looks else []
            if "tone" in values:
                style.append(f"color: {colours[values['tone']]}")
            if "center" in values:
                style.append("text-align: center")
            pairs = {"href": values.get("href"), "colspan": values.get("cols"), "rowspan": values.get("rows"),
                     "dir": values.get("dir"), "lang": values.get("lang"), "style": "; ".join(style)}  # fmt: skip
            written = "".join(f' {key}="{escape(str(value))}"' for key, value in pairs.items() if value)
            parts.append(f"<{name}{written}>")
            if name not in _EMPTY:
                walk(children)
                parts.append(f"</{name}>")

    walk(tree)
    return "".join(parts)
