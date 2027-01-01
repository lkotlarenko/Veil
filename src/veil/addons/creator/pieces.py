# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pieces out of which the designs to begin with are made."""

from __future__ import annotations

from typing import Any

from veil.core.i18n import t

Item = dict[str, Any]
Design = dict[str, Any]
# The news of Veil itself, so that the example asks nobody else. People write their own address there.
NEWS = "https://github.com/lkotlarenko/Veil/releases.atom"


def design(tables: list[Item], *pages: Item) -> Design:
    return {"version": 1, "tables": tables, "pages": list(pages)}


def page(name: str, title: str, *parts: Item) -> Item:
    return {"id": name, "title": title, "parts": list(parts)}


def field(name: str, label: str, kind: str = "text", **more: Any) -> Item:
    return {"id": name, "label": label, "kind": kind, **more}


def input_field(name: str, label: str, kind: str = "text", **more: Any) -> Item:
    return {"kind": "input", "name": name, "label": label, "input": kind, **more}


def button(label: str, *actions: Item, icon: str = "", **more: Any) -> Item:
    return {
        "kind": "button",
        "label": label,
        "icon": icon,
        "look": "primary",
        "actions": list(actions),
        **more,
    }


def card(title: str, *parts: Item) -> Item:
    return {"kind": "card", "title": title, "parts": list(parts)}


def fold(title: str, *parts: Item) -> Item:
    return {"kind": "fold", "title": title, "parts": list(parts)}


def row(*parts: Item, **more: Any) -> Item:
    return {"kind": "row", "parts": list(parts), **more}


def form(table: str) -> Item:
    return {"kind": "form", "table": table}


def reader() -> tuple[Item, list[Item]]:
    """A table for the entries of a feed, and the parts that load and show them."""
    table = {"id": "news", "label": t("News"), "fields": [
        field("title", t("Title"), needed=True), field("day", t("Day"), "date"), field("text", t("Text"), "long"), field("link", t("Address")),
        field("seen", t("Already read"), "switch"), field("star", t("Star"), "switch"),
    ]}  # fmt: skip
    load = {"do": "load", "url": NEWS, "table": "news", "key": "link", "entry": {"title": "title", "day": "date", "text": "text", "link": "link"}}  # fmt: skip
    shown = {"kind": "list", "table": "news", "title": "title", "details": ["day", "text"], "look": "wide", "sort": "day", "order": "down", "most": 100, "tick": "seen", "change": False,
             "buttons": [{"label": t("Open the website"), "icon": "external-link", "actions": [{"do": "link", "url": "{link}"}, {"do": "update", "table": "news", "entry": {"seen": "1"}}]},
                         {"label": t("Star"), "icon": "star", "actions": [{"do": "update", "table": "news", "entry": {"star": "1"}}]}]}  # fmt: skip
    return table, [
        {"kind": "text", "text": t("This loads the news about Veil. Write the address of another feed into the button “Load the news”."), "when": {"table": "news", "how": "empty"}},
        button(t("Load the news"), load, icon="refresh-cw"),
        {**shown, "search": True, "filters": ["seen", "star"], "empty": t("Nothing here yet. Load the news first.")},
    ]  # fmt: skip


def text_tool() -> list[Item]:
    def change(label: str, how: str) -> Item:
        return {
            **button(label, {"do": "reshape", "from": "text", "how": how, "into": "text"}),
            "look": "plain",
        }

    return [
        input_field("text", t("Your text"), "long", speech=True),
        row({"kind": "result", "label": t("Words"), "formula": "words(text)"}, {"kind": "result", "label": t("Letters"), "formula": "letters(text)"},
            {"kind": "result", "label": t("Minutes to read"), "formula": "round(words(text) / 200, 1)"}),
        row(change(t("CAPITAL LETTERS"), "upper"), change(t("small letters"), "lower"), change(t("Take out spare spaces"), "tidy")),
        row(change(t("Sort the lines"), "sort"), change(t("Take out double lines"), "unique"), change(t("Turn the order of lines around"), "reverse")),
        row(button(t("Copy"), {"do": "copy", "text": "{text}"}, icon="copy"),
            {**button(t("Save as a file"), {"do": "share", "text": "{text}", "file": "text"}, icon="download"), "look": "plain"}, when={"name": "text", "how": "filled"}),
    ]  # fmt: skip
