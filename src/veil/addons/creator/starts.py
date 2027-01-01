# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The designs that people can begin with. Their texts come in the language of whoever asks."""

from __future__ import annotations

from collections.abc import Callable

from veil.addons.creator.blueprints import BLUEPRINTS, MAKERS
from veil.addons.creator.pieces import (
    Design,
    Item,
    button,
    card,
    design,
    field,
    form,
    input_field,
    page,
    reader,
    row,
    text_tool,
)
from veil.core.errors import Problem
from veil.core.i18n import N, t

STARTS = (
    ("empty", "file", N("Empty page"), N("Begin with a heading, and add what you need.")),
    ("list", "list-checks", N("A list of things"), N("Write things down, search them and tick them off.")),
    ("log", "chart-column", N("A diary with numbers"), N("Write down a number every day, and see it as a chart.")),
    ("website", "globe", N("Something from the internet"), N("Ask one website for a word, and show the answer.")),
    ("media", "images", N("Pictures and videos"), N("A wall of pictures and videos. Other addons can send some here.")),
    ("tracker", "flame", N("Habits and days in a row"), N("Press once a day, and see how long you have kept going.")),
    ("checklist", "square-check", N("Lists to tick off"), N("Tasks with a day and an area. Filter them, and speak instead of typing.")),
    ("reader", "rss", N("Reader for a feed"), N("Loads the news of one website, and remembers what you have read.")),
    ("calculator", "calculator", N("Calculator and text tool"), N("Works things out while you type, and tidies texts up.")),
    ("dashboard", "layout-dashboard", N("Dashboard with charts"), N("Numbers with small lines, charts, and a page for the entries.")),
    ("talk", "bot", N("Talk with a model"), N("A chat with your own instructions. It remembers what was said.")),
)  # fmt: skip


def icon_of(start: str) -> str:
    return next((icon for name, icon, *_ in (*STARTS, *BLUEPRINTS) if name == start), "blocks")


def design_for(start: str, name: str) -> Design:
    make = _MAKERS.get(start) or MAKERS.get(start)
    if make is None:
        raise Problem("Veil could not read this request.")
    return make(name)


def _empty(name: str) -> Design:
    return design([], page("home", name, {"kind": "text", "text": t("This is your new addon. Change this text, and add more parts.")}))  # fmt: skip


def _list(name: str) -> Design:
    things = {"id": "things", "label": t("Things"), "fields": [
        field("title", t("Title"), needed=True), field("note", t("Note"), "long"), field("done", t("Done"), "switch"),
    ]}  # fmt: skip
    return design([things], page("home", name,
        card(t("Add something"), form("things")),
        {"kind": "list", "table": "things", "title": "title", "details": ["note", "done"], "search": True,
         "buttons": [{"label": t("Done"), "icon": "check", "actions": [{"do": "update", "table": "things", "entry": {"done": "1"}}]}],
         "empty": t("Nothing here yet. Add the first one above.")},
    ))  # fmt: skip


def _log(name: str) -> Design:
    days = {"id": "days", "label": t("Days"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("amount", t("Number"), "number", needed=True), field("note", t("Note")),
    ]}  # fmt: skip
    return design([days], page("home", name,
        row({"kind": "number", "label": t("Days"), "table": "days", "of": "count"},
            {"kind": "number", "label": t("Average"), "table": "days", "of": "average", "field": "amount"}),
        {"kind": "chart", "label": t("Each day"), "table": "days", "by": "day", "of": "sum", "field": "amount"},
        card(t("Add something"), form("days")),
        {"kind": "table", "table": "days", "sort": "day", "order": "down"},
    ))  # fmt: skip


def _website(name: str) -> Design:
    return design([], page("home", name,
        {"kind": "text", "text": t("This asks a free dictionary on the internet. Change the address to ask another website.")},
        input_field("word", t("A word in English"), value="toolbox"),
        button(t("Look it up"), {"do": "fetch", "url": "https://api.dictionaryapi.dev/api/v2/entries/en/{word}", "path": "0.meanings.0.definitions.0.definition", "into": "answer"}, icon="search"),
        input_field("answer", t("Answer"), "long"),
    ))  # fmt: skip


def _media(name: str) -> Design:
    return design([], page("home", name,
        {"kind": "text", "text": t("Press a picture to see it large. In other tools of Veil, this addon is under “Save in Veil”.")},
        {"kind": "files", "label": t("Add pictures and videos"), "kinds": ["image", "video"], "look": "tiles", "take": True, "offer": True,
         "empty": t("No pictures yet. Add the first one.")},
    ))  # fmt: skip


def _tracker(name: str) -> Design:
    habits = {"id": "habits", "label": t("Habits"), "fields": [
        field("title", t("What you want to do"), needed=True), field("why", t("Why it matters to you")),
    ]}  # fmt: skip
    days = {"id": "days", "label": t("Days"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("habit", t("Habit"), needed=True), field("note", t("Note")),
    ]}  # fmt: skip
    return design([habits, days],
        page("home", t("Today"),
            row({"kind": "number", "label": t("Days in a row"), "table": "days", "of": "streak", "field": "day"},
                {"kind": "number", "label": t("Done so far"), "table": "days", "of": "count", "trend": "day"}),
            {"kind": "list", "table": "habits", "title": "title", "details": ["why"], "look": "cards",
             "buttons": [{"label": t("Done today"), "icon": "check", "actions": [
                 {"do": "add", "table": "days", "entry": {"day": "{today}", "habit": "{title}"}}, {"do": "say", "text": t("Well done. “{title}” is in your days.")}]}],
             "empty": t("Write down below what you want to do every day.")},
            {"kind": "fold", "title": t("New habit"), "parts": [form("habits")]}),
        page("history", t("Days"),
            {"kind": "calendar", "table": "days", "day": "day", "title": "habit", "details": ["note"]},
            {"kind": "chart", "label": t("How often"), "table": "days", "by": "habit", "of": "count"}),
    )  # fmt: skip


def _checklist(name: str) -> Design:
    tasks = {"id": "tasks", "label": t("Tasks"), "fields": [
        field("title", t("Task"), needed=True), field("area", t("Topic"), "choice", choices=[t("Household"), t("Work"), t("Shopping")]),
        field("due", t("Until"), "date"), field("done", t("Done"), "switch"),
    ]}  # fmt: skip
    return design([tasks], page("home", name,
        row({"kind": "number", "label": t("Still open"), "table": "tasks", "of": "count", "filter": {"field": "done", "how": "is", "value": "0"}},
            {"kind": "number", "label": t("Done"), "table": "tasks", "of": "count", "filter": {"field": "done", "how": "is", "value": "1"}}),
        input_field("quick", t("New task"), speech=True),
        button(t("Add"), {"do": "add", "table": "tasks", "entry": {"title": "{quick}"}}, {"do": "set", "into": "quick", "value": ""}, icon="plus", when={"name": "quick", "how": "filled"}),
        {"kind": "list", "table": "tasks", "title": "title", "details": ["area", "due"], "tick": "done", "sort": "due", "order": "up", "search": True, "speech": True,
         "filters": ["area", "done"], "empty": t("Everything is done.")},
        {"kind": "fold", "title": t("New task with all details"), "parts": [form("tasks")]},
    ))  # fmt: skip


def _reader(name: str) -> Design:
    table, parts = reader()
    return design([table], page("home", name, *parts))


def _calculator(name: str) -> Design:
    return design([],
        page("home", t("Share a bill"),
            row(input_field("amount", t("Amount"), "number"), input_field("people", t("People"), "slider", min=1, max=20, value=2)),
            input_field("tip", t("Tip in percent"), "slider", min=0, max=30, value=10),
            row({"kind": "result", "label": t("Each person pays"), "formula": "round(amount * (1 + tip / 100) / people, 2)"},
                {"kind": "result", "label": t("In total"), "formula": "round(amount * (1 + tip / 100), 2)"}, when={"name": "amount", "how": "more", "value": "0"}),
            {"kind": "text", "text": t("Write an amount to see who pays what."), "when": {"name": "amount", "how": "empty"}}),
        page("days", t("Days between"),
            row(input_field("from", t("From"), "date", value="today"), input_field("to", t("To"), "date", value="today")),
            {"kind": "result", "label": t("Days between"), "formula": "days(from, to)"}),
        page("text", t("Text"), *text_tool()),
    )  # fmt: skip


def _dashboard(name: str) -> Design:
    sales = {"id": "sales", "label": t("Sales"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("what", t("What"), needed=True),
        field("area", t("Group"), "choice", choices=[t("Online"), t("Shop"), t("Market")]),
        field("price", t("Price"), "number", needed=True, min=0), field("cost", t("Cost"), "number", value=0, min=0),
        field("profit", t("Profit"), "formula", formula="price - cost"),
    ]}  # fmt: skip
    return design([sales],
        page("home", t("Overview"),
            {"kind": "text", "text": t("There are no entries yet. Write the first ones on the page “List”."), "when": {"table": "sales", "how": "empty"}},
            row(*({"kind": "number", "label": label, "table": "sales", "of": of, "field": "price" if of == "average" else which, "trend": "day"} for label, of, which in
                  ((t("Income"), "sum", "price"), (t("Profit"), "sum", "profit"), (t("Average price"), "average", "price")))),
            {"kind": "chart", "label": t("Income by day"), "table": "sales", "by": "day", "of": "sum", "field": "price"},
            {"kind": "chart", "label": t("Profit by group"), "table": "sales", "by": "area", "of": "sum", "field": "profit"}),
        page("entries", t("List"),
            {"kind": "fold", "title": t("Add something"), "parts": [form("sales")]},
            {"kind": "table", "table": "sales", "sort": "day", "order": "down", "search": True, "filters": ["area"]}),
    )  # fmt: skip


def _talk(name: str) -> Design:
    talk = {"id": "talk", "label": t("Talk"), "fields": [field("question", t("Question"), "long", needed=True), field("answer", t("Answer"), "long")]}  # fmt: skip
    ask: Item = {"do": "model", "text": "{words}", "system": t("You are a friendly helper. Answer briefly and in plain words."), "into": "reply", "table": "talk", "asked": "question", "answered": "answer"}  # fmt: skip
    return design([talk], page("home", name,
        {"kind": "text", "text": t("Ask something. The first time, you choose the model."), "when": {"table": "talk", "how": "empty"}},
        {"kind": "list", "table": "talk", "title": "question", "details": ["answer"], "look": "wide", "order": "up", "change": False, "when": {"table": "talk", "how": "filled"}},
        input_field("reply", t("The answer is being written"), "long", when={"name": "reply", "how": "filled"}),
        input_field("words", t("Your message"), "long", speech=True),
        row(button(t("Send"), ask, {"do": "set", "into": "reply", "value": ""}, {"do": "set", "into": "words", "value": ""}, icon="send"),
            {**button(t("New talk"), {"do": "empty", "table": "talk"}, icon="eraser"), "look": "quiet", "when": {"table": "talk", "how": "filled"}}),
    ))  # fmt: skip


_MAKERS: dict[str, Callable[[str], Design]] = {
    "empty": _empty, "list": _list, "log": _log, "website": _website, "media": _media, "tracker": _tracker, "checklist": _checklist,
    "reader": _reader, "calculator": _calculator, "dashboard": _dashboard, "talk": _talk,
}  # fmt: skip
