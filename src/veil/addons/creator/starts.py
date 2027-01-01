# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The designs that people can begin with. Their texts come in the language of whoever asks."""

from __future__ import annotations

from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import N, t

STARTS = (
    ("empty", "file", N("Empty page"), N("Begin with a heading, and add what you need.")),
    ("list", "list-checks", N("A list of things"), N("Write things down, search them and tick them off.")),
    ("log", "chart-column", N("A diary with numbers"), N("Write down a number every day, and see it as a chart.")),
    ("website", "globe", N("Something from the internet"), N("Ask one website for a word, and show the answer.")),
)  # fmt: skip


def icon_of(start: str) -> str:
    return next((icon for name, icon, _, _ in STARTS if name == start), "blocks")


def design_for(start: str, name: str) -> dict[str, Any]:
    match start:
        case "empty":
            tables: list[dict[str, Any]] = []
            parts: list[dict[str, Any]] = [{"kind": "text", "text": t("This is your new addon. Change this text, and add more parts.")}]  # fmt: skip
        case "list":
            tables = [{"id": "things", "label": t("Things"), "fields": [
                {"id": "title", "label": t("Title"), "kind": "text", "needed": True},
                {"id": "note", "label": t("Note"), "kind": "long"},
                {"id": "done", "label": t("Done"), "kind": "switch"},
            ]}]  # fmt: skip
            parts = [
                {"kind": "card", "title": t("Add something"), "parts": [{"kind": "form", "table": "things"}]},
                {"kind": "list", "table": "things", "title": "title", "details": ["note", "done"], "search": True,
                 "buttons": [{"label": t("Done"), "icon": "check", "actions": [{"do": "update", "table": "things", "entry": {"done": "1"}}]}],
                 "empty": t("Nothing here yet. Add the first one above.")},
            ]  # fmt: skip
        case "log":
            tables = [{"id": "days", "label": t("Days"), "fields": [
                {"id": "day", "label": t("Day"), "kind": "date", "needed": True, "value": "today"},
                {"id": "amount", "label": t("Number"), "kind": "number", "needed": True},
                {"id": "note", "label": t("Note"), "kind": "text"},
            ]}]  # fmt: skip
            parts = [
                {"kind": "row", "parts": [
                    {"kind": "number", "label": t("Entries"), "table": "days", "of": "count"},
                    {"kind": "number", "label": t("Average"), "table": "days", "of": "average", "field": "amount"},
                ]},
                {"kind": "chart", "label": t("Each day"), "table": "days", "by": "day", "of": "sum", "field": "amount"},
                {"kind": "card", "title": t("New entry"), "parts": [{"kind": "form", "table": "days"}]},
                {"kind": "table", "table": "days", "sort": "day", "order": "down"},
            ]  # fmt: skip
        case "website":
            tables = []
            parts = [
                {"kind": "text", "text": t("This asks a free dictionary on the internet. Change the address to ask another website.")},
                {"kind": "input", "name": "word", "label": t("A word in English"), "input": "text", "value": "toolbox"},
                {"kind": "button", "label": t("Look it up"), "icon": "search", "look": "primary", "actions": [
                    {"do": "fetch", "url": "https://api.dictionaryapi.dev/api/v2/entries/en/{word}", "path": "0.meanings.0.definitions.0.definition", "into": "answer"},
                ]},
                {"kind": "input", "name": "answer", "label": t("Answer"), "input": "long"},
            ]  # fmt: skip
        case _:
            raise Problem("Veil could not read this request.")
    return {"version": 1, "tables": tables, "pages": [{"id": "home", "title": name, "parts": parts}]}
