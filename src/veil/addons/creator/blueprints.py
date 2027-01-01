# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Designs that work like the addons of Veil, for people who want to change one of them.

Each is a new addon, made of the same parts as everything else in the builder. It is locked in like every addon by somebody
else, begins empty, and knows nothing of what people keep in the original. Nothing is copied out of the files of Veil.
"""

from __future__ import annotations

from collections.abc import Callable

from veil.addons.creator.pieces import (
    Design,
    Item,
    button,
    card,
    design,
    field,
    fold,
    form,
    input_field,
    page,
    reader,
    row,
    text_tool,
)
from veil.core.i18n import N, t

# The name, its icon, which addon it is like, what it can do, and how the new one could be called.
BLUEPRINTS = (
    ("like-notes", "notebook-pen", N("Notes"), N("Notes with labels as cards. Pin the important ones."), N("My notes")),
    ("like-meds", "pill", N("Meds"), N("Medicines, what was taken, and for how many days they last."), N("My medicines")),
    ("like-health", "heart-pulse", N("Health"), N("Weight, sleep and steps with lines, and the body mass index."), N("My health")),
    ("like-kana", "languages", N("Kana"), N("Learn signs or words. What you know comes back later each time."), N("My signs")),
    ("like-text", "file-text", N("Text"), N("Count, tidy, sort and change texts."), N("My text tools")),
    ("like-calendar", "calendar-days", N("Calendar"), N("A month with your dates, and what comes next."), N("My calendar")),
    ("like-finances", "wallet", N("Finances"), N("Income and expenses, what is left, and where it goes."), N("My money")),
    ("like-feeds", "rss", N("Feeds"), N("Load a feed, tick off what you have read, and keep the best."), N("My news")),
    ("like-books", "book-open-text", N("Books"), N("What you read, how far you are, and how you liked it."), N("My shelf")),
    ("like-drop", "inbox", N("Drop"), N("A place for files from everywhere, and a list of what to do with them."), N("My inbox")),
)  # fmt: skip


def _notes(name: str) -> Design:
    notes = {"id": "notes", "label": t("Notes"), "fields": [
        field("title", t("Title"), needed=True), field("text", t("Text"), "long"),
        field("label", t("Label"), "choice", choices=[t("Ideas"), t("Household"), t("Work")]), field("pinned", t("Pinned"), "switch"),
    ]}  # fmt: skip
    return design([notes], page("home", name,
        fold(t("New note"), form("notes")),
        {"kind": "list", "table": "notes", "title": "title", "details": ["text", "label"], "look": "cards", "sort": "pinned", "order": "down", "search": True, "speech": True, "filters": ["label", "pinned"],
         "buttons": [{"label": t("Pin"), "icon": "pin", "actions": [{"do": "update", "table": "notes", "entry": {"pinned": "1"}}]},
                     {"label": t("Copy"), "icon": "copy", "actions": [{"do": "copy", "text": "{text}"}]}],
         "empty": t("No notes yet. Write the first one above.")},
    ))  # fmt: skip


def _meds(name: str) -> Design:
    meds = {"id": "meds", "label": t("Medicines"), "fields": [
        field("title", t("Name"), needed=True), field("dose", t("How much each time")), field("per_day", t("How often a day"), "number", value=1, min=0),
        field("left_over", t("How many are left"), "number", min=0), field("lasts", t("Lasts for"), "formula", formula="round(left_over / per_day)", unit=t("days")),
    ]}  # fmt: skip
    taken = {"id": "taken", "label": t("Taken"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("what", t("Medicine"), needed=True), field("note", t("Note")),
    ]}  # fmt: skip
    return design([meds, taken],
        page("home", t("Today"),
            {"kind": "text", "text": t("This writes down what you took. It knows nothing about medicines and gives no advice.")},
            {"kind": "list", "table": "meds", "title": "title", "details": ["dose", "lasts"], "sort": "title", "order": "up", "change": False, "remove": False,
             "buttons": [{"label": t("Taken"), "icon": "check", "actions": [
                 {"do": "add", "table": "taken", "entry": {"day": "{today}", "what": "{title}"}}, {"do": "update", "table": "meds", "entry": {"left_over": "{left_over} - 1"}},
                 {"do": "say", "text": t("Written down: {title}")}]}],
             "empty": t("Add your medicines on the page “Medicines”.")},
            {"kind": "heading", "text": t("Taken today")},
            {"kind": "list", "table": "taken", "title": "what", "details": ["note"], "filter": {"field": "day", "how": "is", "value": "{today}"}, "empty": t("Nothing yet.")}),
        page("medicines", t("Medicines"), card(t("New medicine"), form("meds")), {"kind": "list", "table": "meds", "title": "title", "details": ["dose", "per_day", "left_over", "lasts"]}),
        page("history", t("History"), {"kind": "calendar", "table": "taken", "day": "day", "title": "what", "details": ["note"]}),
    )  # fmt: skip


def _health(name: str) -> Design:
    days = {"id": "days", "label": t("Days"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("weight", t("Weight"), "number", unit="kg", min=0), field("sleep", t("Sleep"), "number", unit="h", min=0, max=24),
        field("steps", t("Steps"), "number", min=0), field("mood", t("How you felt"), "choice", choices=[t("Good"), t("So-so"), t("Bad")]), field("note", t("Note")),
    ]}  # fmt: skip

    def number(label: str, which: str) -> Item:
        return {
            "kind": "number",
            "label": label,
            "table": "days",
            "of": "average",
            "field": which,
            "trend": "day",
        }

    return design([days],
        page("home", t("Overview"),
            row(number(t("Weight on average"), "weight"), number(t("Sleep on average"), "sleep"), number(t("Steps on average"), "steps")),
            fold(t("Add something"), form("days")),
            {"kind": "chart", "label": t("Weight"), "table": "days", "by": "day", "of": "sum", "field": "weight", "look": "line"},
            {"kind": "chart", "label": t("How you felt"), "table": "days", "by": "mood", "of": "count"}),
        page("entries", t("List"), {"kind": "table", "table": "days", "sort": "day", "order": "down", "filters": ["mood"]}),
        page("index", t("Body mass index"),
            row(input_field("weight", t("Weight in kg"), "number"), input_field("height", t("Height in cm"), "number")),
            {"kind": "result", "label": t("Body mass index"), "formula": "round(weight / (height / 100 * height / 100), 1)"},
            {"kind": "text", "text": t("A rough number for adults. Talk to a doctor about what it means for you.")}),
    )  # fmt: skip


def _kana(name: str) -> Design:
    signs = {"id": "signs", "label": t("Signs"), "fields": [
        field("sign", t("Sign or word"), needed=True), field("sound", t("Answer"), needed=True), field("level", t("Level"), "number", value=0, min=0), field("due", t("Next day"), "date"),
    ]}  # fmt: skip
    first = [{"do": "add", "table": "signs", "entry": {"sign": sign, "sound": sound, "level": "0"}} for sign, sound in (("あ", "a"), ("い", "i"), ("う", "u"), ("え", "e"), ("お", "o"))]  # fmt: skip
    return design([signs],
        page("home", t("Learn"),
            button(t("Begin with five signs"), *first, icon="plus", when={"table": "signs", "how": "empty"}),
            {"kind": "quiz", "table": "signs", "front": "sign", "back": "sound", "level": "level", "due": "due", "empty": t("Done for today. Come back tomorrow."), "when": {"table": "signs", "how": "filled"}},
            row({"kind": "number", "label": t("All"), "table": "signs", "of": "count"}, {"kind": "number", "label": t("You know them well"), "table": "signs", "of": "count", "filter": {"field": "level", "how": "more", "value": "3"}})),
        page("signs", t("Signs"), fold(t("New sign"), form("signs")), {"kind": "table", "table": "signs", "details": ["sign", "sound", "level", "due"], "search": True, "sort": "level", "order": "down"}),
    )  # fmt: skip


def _text(name: str) -> Design:
    kept = {"id": "kept", "label": t("Kept texts"), "fields": [field("title", t("Title"), needed=True), field("text", t("Text"), "long"), field("size", t("Letters"), "formula", formula="letters(text)")]}  # fmt: skip
    keep = {"do": "add", "table": "kept", "entry": {"title": "{title}", "text": "{text}"}}
    return design([kept],
        page("home", name, *text_tool(),
            fold(t("Keep this text"), input_field("title", t("Title")), button(t("Keep"), keep, {"do": "say", "text": t("Kept.")}, icon="save"))),
        page("kept", t("Kept texts"), {"kind": "list", "table": "kept", "title": "title", "details": ["text", "size"], "look": "cards", "search": True,
             "buttons": [{"label": t("Copy"), "icon": "copy", "actions": [{"do": "copy", "text": "{text}"}]}]}),
    )  # fmt: skip


def _calendar(name: str) -> Design:
    dates = {"id": "dates", "label": t("Dates"), "fields": [
        field("title", t("Title"), needed=True), field("day", t("Day"), "date", needed=True, value="today"), field("time", t("Time")), field("place", t("Place")), field("note", t("Note"), "long"),
    ]}  # fmt: skip
    return design([dates],
        page("home", name, {"kind": "calendar", "table": "dates", "day": "day", "title": "title", "details": ["time", "place"]}),
        page("next", t("What comes next"), {"kind": "list", "table": "dates", "title": "title", "details": ["day", "time", "place"], "sort": "day", "order": "up", "search": True, "speech": True,
             "filter": {"field": "day", "how": "more", "value": "{today}"}, "empty": t("Nothing is planned.")}),
    )  # fmt: skip


def _finances(name: str) -> Design:
    entries = {"id": "entries", "label": t("List"), "fields": [
        field("day", t("Day"), "date", needed=True, value="today"), field("what", t("What"), needed=True),
        field("area", t("Group"), "choice", choices=[t("Food"), t("Household"), t("Travel"), t("Fun"), t("Salary")]),
        field("income", t("Income"), "number", value=0, min=0), field("expense", t("Expense"), "number", value=0, min=0),
        field("balance", t("What is left"), "formula", formula="income - expense"),
    ]}  # fmt: skip

    def number(label: str, which: str) -> Item:
        return {
            "kind": "number",
            "label": label,
            "table": "entries",
            "of": "sum",
            "field": which,
            "trend": "day",
        }

    return design([entries],
        page("home", t("Overview"),
            row(number(t("Income"), "income"), number(t("Expenses"), "expense"), number(t("What is left"), "balance")),
            fold(t("Add something"), form("entries")),
            {"kind": "chart", "label": t("Where it goes"), "table": "entries", "by": "area", "of": "sum", "field": "expense"},
            {"kind": "chart", "label": t("Expenses by day"), "table": "entries", "by": "day", "of": "sum", "field": "expense"}),
        page("entries", t("List"), {"kind": "table", "table": "entries", "sort": "day", "order": "down", "search": True, "filters": ["area"]},
            {**button(t("Save as a table"), {"do": "share", "table": "entries", "file": "money"}, icon="download"), "look": "plain"}),
    )  # fmt: skip


def _feeds(name: str) -> Design:
    table, parts = reader()
    shown = parts[-1]
    parts[-1] = {**shown, "filters": ["star"], "filter": {"field": "seen", "how": "is", "value": "0"}, "empty": t("You have read everything.")}  # fmt: skip
    return design([table],
        page("home", t("New"), *parts),
        page("stars", t("Stars"), {**shown, "filters": [], "filter": {"field": "star", "how": "is", "value": "1"}, "empty": t("Mark what you want to keep with the star.")}),
        page("all", t("Everything"), shown),
    )  # fmt: skip


def _books(name: str) -> Design:
    states = [t("To read"), t("Reading"), t("Finished")]
    books = {"id": "books", "label": t("Books"), "fields": [
        field("title", t("Title"), needed=True), field("author", t("Author")), field("state", t("State"), "choice", choices=states, value=states[0]),
        field("pages", t("Pages"), "number", min=1), field("page", t("You are on page"), "number", value=0, min=0), field("part", t("Read so far"), "formula", formula="round(page * 100 / pages)", unit="%"),
        field("stars", t("Stars from 1 to 5"), "number", min=1, max=5), field("note", t("Note"), "long"),
    ]}  # fmt: skip
    return design([books],
        page("home", name,
            row(*({"kind": "number", "label": state, "table": "books", "of": "count", "filter": {"field": "state", "how": "is", "value": state}} for state in states)),
            fold(t("New book"), form("books")),
            {"kind": "list", "table": "books", "title": "title", "details": ["author", "state", "part", "stars", "note"], "look": "cards", "search": True, "speech": True, "filters": ["state"],
             "buttons": [{"label": t("Finished"), "icon": "check", "actions": [{"do": "update", "table": "books", "entry": {"state": states[2], "page": "{pages}"}}]}],
             "empty": t("No books yet. Add the first one above.")}),
    )  # fmt: skip


def _drop(name: str) -> Design:
    tasks = {"id": "tasks", "label": t("Tasks"), "fields": [field("title", t("Task"), needed=True), field("done", t("Done"), "switch")]}  # fmt: skip
    return design([tasks],
        page("home", t("Files"), {"kind": "files", "label": t("Add files"), "kinds": ["image", "video", "audio", "text", "book"], "take": True, "offer": True, "look": "tiles",
             "empty": t("Nothing here. Send something from another tool of Veil, or add a file.")}),
        page("tasks", t("Tasks"), input_field("quick", t("New task"), speech=True),
            button(t("Add"), {"do": "add", "table": "tasks", "entry": {"title": "{quick}"}}, {"do": "set", "into": "quick", "value": ""}, icon="plus", when={"name": "quick", "how": "filled"}),
            {"kind": "list", "table": "tasks", "title": "title", "tick": "done", "sort": "done", "order": "up", "empty": t("Everything is done.")}),
    )  # fmt: skip


MAKERS: dict[str, Callable[[str], Design]] = {
    "like-notes": _notes, "like-meds": _meds, "like-health": _health, "like-kana": _kana, "like-text": _text,
    "like-calendar": _calendar, "like-finances": _finances, "like-feeds": _feeds, "like-books": _books, "like-drop": _drop,
}  # fmt: skip
