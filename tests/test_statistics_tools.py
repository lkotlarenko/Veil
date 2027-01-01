# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One tool, looked at closely: its numbers in some time and before it, for one person only."""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Any

import pytest

from tests.helpers import Browser
from tests.household import invite
from veil.app import Application
from veil.core.described import ContractError
from veil.core.figures import Details, Ranking, shares
from veil.core.measures import Measure, MeasureError, by_day, check_measures
from veil.core.statistics import RANGES

TODAY = date.today()


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def moment(days: int) -> float:
    return time.mktime((TODAY - timedelta(days=days)).timetuple()) + 12 * 3600


def look(browser: Browser, tool: str, span: str = "30") -> dict[str, Any]:
    reply = browser.get(f"/api/statistics/tool?id={tool}&range={span}")
    assert reply.status == 200, reply.body
    return dict(reply.json)


def measured(found: dict[str, Any]) -> dict[str, Any]:
    return {one["id"]: one for one in found["measures"]}


def write(app: Application, sql: str, *rows: tuple[Any, ...]) -> None:
    for row in rows:
        app.own.database.write(sql, *row)


SONG = "INSERT INTO tunes_songs (id, folder, relative, directory, size, modified, title, genre, lead, artist_id, sort, search, added) VALUES (?, 1, ?, '', 1, 0, ?, ?, ?, ?, '', '', 0)"
BOOK = "INSERT INTO books_items (id, folder, relative, directory, size, modified, title, sort, search, added, author, pages) VALUES (?, 1, ?, '', 1, 0, ?, '', '', 0, ?, 200)"


@pytest.fixture
def music(veil: Application) -> None:
    write(veil, "INSERT INTO tunes_folders (id, path) VALUES (?, ?)", (1, "music"))
    write(veil, SONG, (1, "a", "One", "Jazz", "Ann", "ann"), (2, "b", "Two", "Folk", "Bo", "bo"))
    write(veil, "INSERT INTO tunes_days VALUES (?, ?, ?, ?)",
          (ago(0), 1, 600, 3), (ago(2), 2, 1200, 5), (ago(40), 1, 3600, 9), (ago(900), 1, 60, 1))  # fmt: skip


def test_a_tool_tells_its_numbers_and_those_before(browser: Browser, music: None) -> None:
    found = look(browser, "tunes")
    listened = measured(found)["listened"]
    assert (listened["total"], listened["before"], listened["unit"]) == (30, 60, "min")
    assert found["step"] == "day" and len(listened["points"]) == 30
    assert listened["points"][-1] == {"name": ago(0), "value": 10}
    assert [ranking["title"] for ranking in found["rankings"]] == ["Top genres", "Top artists"]
    assert [(part["label"], part["part"]) for part in found["rankings"][0]["parts"]] == [("Folk", 1), ("Jazz", 0.5)]  # fmt: skip


def test_every_range_has_columns_that_can_be_read(browser: Browser, music: None) -> None:
    expected = {
        "7": ("day", 7, 30),
        "30": ("day", 30, 30),
        "365": ("month", 12, 90),
        "all": ("month", None, 91),
    }
    assert set(expected) == set(RANGES)
    for span, (step, count, total) in expected.items():
        found = look(browser, "tunes", span)
        listened = measured(found)["listened"]
        assert (found["step"], listened["total"]) == (step, total), span
        assert sum(point["value"] for point in listened["points"]) == total
        assert count is None or len(listened["points"]) == count
        assert (listened["before"] is None) == (span == "all")
    assert found["first"] == ago(900), "all time begins with the first day that has something"
    assert len(listened["points"][0]["name"]) == 7
    for wrong in ("id=tunes&range=8", "id=tunes&range=0", "id=tunes&range=x"):
        assert browser.get(f"/api/statistics/tool?{wrong}").status == 400
    assert browser.get("/api/statistics/tool?id=nothing").status == 404


def test_a_book_counts_pages_that_were_really_read(veil: Application, browser: Browser) -> None:
    write(veil, "INSERT INTO books_folders (id, path) VALUES (?, ?)", (1, "books"))
    write(veil, BOOK, (1, "a", "Harbour", "Kim"))
    reading: Any = veil.own.addons.addons["books"].reading  # type: ignore[attr-defined]
    pages = [1] * 200
    reading.note(1, 20, 0, pages, 1200.0)  # Twenty pages. At most a quarter of an hour counts at once.
    reading.note(1, 10, 0, pages, 60.0)  # Going back is not reading.
    reading.note(1, 190, 0, pages, 30.0)  # Neither is jumping to the end.
    reading.note(1, 191, 0, pages, 0.0)
    write(veil, "INSERT INTO books_done VALUES (?, ?)", (1, ago(0)))
    reading.set_goal(4)
    found = look(browser, "books")
    numbers = measured(found)
    assert numbers["pages"]["total"] == 23 and numbers["finished"]["total"] == 1
    assert numbers["read"]["total"] == pytest.approx(16.5)
    goal, books, _authors = found["rankings"]
    assert goal["parts"] == [{"label": "Books finished", "part": 0.25, "value": "1 / 4"}]
    assert books["parts"][0]["label"] == "Harbour"


@pytest.fixture
def money(veil: Application, browser: Browser) -> None:
    def post(path: str, data: dict[str, Any]) -> Any:
        reply = browser.post(f"/api/addons/finances/{path}", data)
        assert reply.status == 200, reply.body
        return reply.json

    account = post("account/save", {"name": "Bank", "kind": "checking", "currency": "EUR", "start": 0, "colour": "blue"})["id"]  # fmt: skip
    food = next(one["id"] for one in browser.get("/api/addons/finances/basics").json["categories"] if one["name"] == "Groceries")  # fmt: skip
    for kind, amount, category in (("in", 100_000, None), ("out", 30_000, food), ("out", 10_000, None)):
        post(
            "save", {"kind": kind, "account": account, "amount": amount, "day": ago(0), "category": category}
        )
    post(
        "budget/save",
        {"name": "Food", "category": food, "currency": "EUR", "amount": 60_000, "period": "month"},
    )


def test_amounts_stay_hidden_until_somebody_wants_them(veil: Application, browser: Browser, money: None) -> None:  # fmt: skip
    found = look(browser, "finances")
    assert set(measured(found)) == {"entries"}
    assert found["numbers"] == [] and "hidden" in found["note"]
    assert found["rankings"] == [{"title": "Budgets now", "parts": [{"label": "Food", "part": 0.5, "value": "50 %"}]}]  # fmt: skip
    assert "300" not in str(found) and "1,000" not in str(found)
    veil.own.addons.addons["finances"].context.settings.set("amounts", True)
    found = look(browser, "finances")
    numbers = measured(found)
    assert (numbers["in"]["total"], numbers["out"]["total"], numbers["out"]["unit"]) == (1000, 400, "EUR")
    assert {one["label"]: one["value"] for one in found["numbers"]} == {"Remaining": "€600.00", "Part of the income that was saved": "60 %"}  # fmt: skip
    most, budgets = found["rankings"]
    assert [(one["label"], one["value"]) for one in most["parts"]] == [("Groceries", "€300.00"), ("Without a category", "€100.00")]  # fmt: skip
    assert budgets["parts"][0]["value"] == "€300.00 / €600.00"
    assert "finances" not in {one["source"] for one in veil.own.addons.measures.offered("health")}


def test_percent_of_a_long_time_is_not_the_average_of_its_days(veil: Application, browser: Browser) -> None:
    answers = [(1, 1, moment(0), (TODAY - timedelta(days=1)).toordinal(), 3, 2, 30, 40, 1000)] * 9
    answers.append((1, 1, moment(0), TODAY.toordinal(), 1, 2, 30, 0, 1000))
    write(veil, "INSERT INTO cards_reviews (card, deck, at, day, rating, state, days, next, took) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", *answers)  # fmt: skip
    kept = measured(look(browser, "cards"))["remembered"]
    assert kept["total"] == 90
    assert [point["value"] for point in kept["points"]][-3:] == [None, 100, 0]
    write(veil, "INSERT INTO kana_days (day, answers, correct) VALUES (?, ?, ?)", (TODAY.toordinal(), 10, 9), (TODAY.toordinal() - 1, 90, 45), (TODAY.toordinal() - 2, 50, None))  # fmt: skip
    kana = measured(look(browser, "kana"))
    assert (kana["answers"]["total"], kana["right"]["total"], kana["right"]["days"]) == (150, 54, 2)


def test_files_that_left_again_were_still_counted(veil: Application, browser: Browser) -> None:
    context = veil.own.addons.addons["drop"].context
    ids = [veil.own.addons.addons["drop"].store.add("a.txt", path)["id"] for path in _files(veil)]  # type: ignore[attr-defined]
    assert browser.post("/api/addons/drop/remove", {"ids": ids}).status == 200
    numbers = measured(look(browser, "drop"))
    assert (numbers["files"]["total"], numbers["size"]["total"], numbers["size"]["unit"]) == (2, 30, "B")
    with pytest.raises(ContractError):
        context.count("nothing")
    browser.post("/api/statistics/choice", {"counts": False})
    context.count("files")
    assert look(browser, "drop", "all")["measures"] == []


def _files(veil: Application) -> list[Any]:
    found = []
    for number, size in enumerate((10, 20)):
        path = veil.own.folders.data / f"try-{number}"
        path.write_bytes(b"x" * size)
        found.append(path)
    return found


@pytest.mark.parametrize(("tool", "measure", "table"), [
    ("notes", "new", "INSERT INTO notes_notes (title, body, folder, tags, pinned, created, changed, version, words) VALUES ('', '', '', '', 0, ?, 0, 1, '')"),
    ("docs", "papers", "INSERT INTO docs_papers (title, body, folder, pinned, created, changed, version, words) VALUES ('', '', '', 0, ?, 0, 1, '')"),
    ("gallery", "taken", "INSERT INTO gallery_media (folder, relative, directory, sort_name, search, mime, size, modified) VALUES (1, ?1, '', '', '', '', 1, ?1)"),
])  # fmt: skip
def test_what_somebody_made_is_counted_on_its_day(veil: Application, browser: Browser, tool: str, measure: str, table: str) -> None:  # fmt: skip
    write(veil, table, (moment(3),), (moment(3) + 1,), (moment(20),))
    found = look(browser, tool, "7")
    numbers = measured(found)[measure]
    assert (numbers["total"], numbers["before"]) == (2, 0)
    assert numbers["points"][-4] == {"name": ago(3), "value": 2}
    assert found["numbers"][0]["value"] in {"3", "0"}


def test_health_and_medicines_name_nothing_private(veil: Application, browser: Browser) -> None:
    write(veil, "INSERT INTO health_values (day, time, what, value) VALUES (?, ?, ?, ?)", (ago(1), "", "water", 2500), (ago(2), "", "water", 300))  # fmt: skip
    found = look(browser, "health", "7")
    assert measured(found)["water"]["total"] == pytest.approx(2.8)
    assert found["numbers"][0] == {"label": "Days with enough water", "value": "1"}
    times = [{"at": "23:59", "amount": 1}]
    plan = {"kind": "times", "times": times, "days": {"kind": "all"}, "from": ago(20), "until": ""}
    medicine = {"name": "Secret pills", "strength": 1, "unit": "mg", "form": "tablet", "colour": "teal", "note": "", "stock": None, "low": 0, "remind": False, "plan": plan}  # fmt: skip
    assert browser.post("/api/addons/meds/save", medicine).status == 200
    (dose,) = browser.get("/api/addons/meds/day").json["doses"]
    taken = {"medicine": dose["medicine"], "slot": dose["slot"], "state": "taken"}
    reply = browser.post("/api/addons/meds/write", taken)
    assert reply.status == 200, reply.body
    found = look(browser, "meds", "7")
    assert measured(found)["taken"]["total"] == 100
    assert "Secret" not in str(found)
    assert found["rankings"][0]["title"] == "Planned doses"


def test_everybody_only_sees_the_own_numbers(veil: Application, browser: Browser, music: None) -> None:
    anna = invite(veil, browser, "Anna")
    assert look(anna.browser, "tunes", "all")["measures"] == []
    assert "Jazz" not in str(look(anna.browser, "tunes", "all"))
    assert measured(look(browser, "tunes"))["listened"]["total"] == 30


def test_a_tool_that_fails_does_not_break_the_page(
    veil: Application, browser: Browser, music: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:  # fmt: skip
    def fails(*_: object) -> None:
        raise ValueError("private words")

    tunes = veil.own.addons.addons["tunes"]
    browser.post("/api/navigation/opened", {"addon": "tunes"})
    monkeypatch.setattr(tunes, "insight", fails)
    with caplog.at_level(logging.WARNING):
        assert measured(look(browser, "tunes"))["songs"]["total"] == 8
        monkeypatch.setattr(tunes, "measured", fails)
        assert set(measured(look(browser, "tunes"))) == {"opened"}
    assert "private words" not in caplog.text


def test_every_tool_can_be_looked_at_without_anything_in_it(veil: Application, browser: Browser) -> None:
    for tool in veil.own.addons.stands:
        for span in RANGES:
            assert look(browser, tool, span)["measures"] == [], tool
    offered = browser.get("/api/statistics").json["tools"]
    assert {"tunes", "books", "finances", "health", "meds", "cards", "kana", "gallery", "drop", "fetch", "docs", "notes", "caption", "chat", "feeds", "seek"} == {one["id"] for one in offered}  # fmt: skip


def test_the_parts_of_details() -> None:
    assert shares([("a", 4, "4"), ("b", 0, "0"), ("c", 1, "1")])[1].part == 0.25
    assert Details(rankings=(Ranking("Empty", ()),)).public()["rankings"] == []
    rows = [{"day": "2026-03-09", "n": 1}, {"day": None, "n": 2}, {"day": "-4713-11-24", "n": 3}]
    assert by_day(rows) == {date(2026, 3, 9): 1}
    for wrong in (Measure("a", "A", counted=True), Measure("a", "A", counted=True, private=True, mean=True)):
        with pytest.raises(MeasureError):
            check_measures([wrong])
