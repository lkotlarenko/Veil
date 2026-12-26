# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The statistics of one person: counted on this computer only, for nobody else, and only as long as that person wants it."""

from __future__ import annotations

import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, finish
from tests.household import Person, invite
from veil.app import Application
from veil.core.errors import Problem
from veil.core.jobs import JobHandler
from veil.core.lifecycle import WARM
from veil.core.statistics import KEPT_DAYS, PAUSE, Meter

HABITS = {"cards", "kana", "meds"}


@pytest.fixture
def anna(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Anna")


def open_addon(browser: Browser, addon: str) -> int:
    return browser.post("/api/navigation/opened", {"addon": addon}).status


def used(browser: Browser, days: int = 30) -> dict[str, int]:
    reply = browser.get(f"/api/statistics?range={days}")
    assert reply.status == 200, reply.body
    return {item["id"]: item["times"] for item in reply.json["opened"]}


def test_opened_addons_are_counted_once_a_minute(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [time.time()]
    monkeypatch.setattr(veil.own.statistics, "_clock", lambda: now[0])
    for addon in ("math", "math", "notes"):
        assert open_addon(browser, addon) == 200
    assert used(browser) == {"math": 1, "notes": 1}
    now[0] += PAUSE + 1
    open_addon(browser, "math")
    found = browser.get("/api/statistics?range=7").json
    assert [(item["id"], item["times"]) for item in found["opened"]] == [("math", 2), ("notes", 1)]
    assert len(found["points"]) in {7, 8} and sum(point["value"] for point in found["points"]) == 3
    assert open_addon(browser, "nothing") == 404


def test_a_year_is_shown_in_weeks_and_old_days_are_forgotten(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    statistics, today = veil.own.statistics, time.time()
    for days in (KEPT_DAYS + 5, 200, 10, 0):
        monkeypatch.setattr(statistics, "_clock", lambda days=days: today - days * 86400)
        statistics.opened("math")
        statistics._last.clear()
    found = browser.get("/api/statistics?range=365").json
    assert found["step"] == "week" and len(found["points"]) == 53
    assert sum(point["value"] for point in found["points"]) == 3
    assert date.fromisoformat(found["points"][-1]["name"]) + timedelta(days=6) == date.fromtimestamp(today)
    assert found["points"][-1]["value"] == 1
    rows = veil.own.database.read("SELECT MIN(day) AS day FROM statistics")
    assert rows[0]["day"] > date.fromtimestamp(today).toordinal() - KEPT_DAYS
    for wrong in ("8", "0", "-7", "x", "99999"):
        assert browser.get(f"/api/statistics?range={wrong}").status == 400


def test_nothing_is_kept_after_a_reset_or_while_it_is_off(veil: Application, browser: Browser) -> None:
    open_addon(browser, "math")
    assert browser.post("/api/statistics/forget", {}).status == 200
    assert used(browser) == {}
    open_addon(browser, "math")
    assert used(browser) == {"math": 1}  # The pause was forgotten as well.
    assert browser.post("/api/statistics/choice", {"counts": False}).json["counts"] is False
    assert browser.get("/api/addons").json["counts"] is False
    open_addon(browser, "notes")
    assert used(browser) == {}
    assert veil.own.database.read("SELECT COUNT(*) AS n FROM statistics")[0]["n"] == 0
    browser.post("/api/statistics/choice", {"counts": True})
    open_addon(browser, "notes")
    assert used(browser) == {"notes": 1}
    assert browser.post("/api/statistics/choice", {"counts": 1}).status == 400


def test_finished_tasks_count_and_failed_ones_do_not(veil: Application, browser: Browser) -> None:
    def work(job: Any, params: dict[str, Any]) -> dict[str, Any]:
        if params["fails"]:
            raise RuntimeError("no")
        return {}

    veil.jobs.register("pdf", {"try": JobHandler(run=work)})
    for fails in (False, True, False):
        finish(veil.jobs, veil.jobs.submit("pdf", "try", {"fails": fails}, title="Try").id)
    found = browser.get("/api/statistics").json
    assert [(item["id"], item["times"]) for item in found["done"]] == [("pdf", 2)]
    browser.post("/api/statistics/choice", {"counts": False})
    finish(veil.jobs, veil.jobs.submit("pdf", "try", {"fails": False}, title="Try").id)
    veil.jobs.close()  # Now everybody has heard about it.
    assert veil.own.database.read("SELECT COUNT(*) AS n FROM statistics")[0]["n"] == 0


def test_only_addons_that_exist_are_counted(veil: Application, browser: Browser) -> None:
    with pytest.raises(Problem):
        veil.own.statistics.opened("nothing")
    assert used(browser) == {}


def test_everybody_only_has_the_own_statistics(veil: Application, browser: Browser, anna: Person) -> None:
    open_addon(browser, "math")
    open_addon(anna.browser, "kana")
    assert used(browser) == {"math": 1}
    assert used(anna.browser) == {"kana": 1}
    browser.post("/api/addons/kana/answer", {"answers": [{"id": "h-a", "skill": "read", "right": True}]})
    (kana,) = browser.get("/api/statistics/habits").json["habits"]
    assert kana["id"] == "kana" and kana["numbers"][0] == {"label": "Answers in all", "value": "1"}
    assert [part["label"] for part in kana["parts"]] == ["Hiragana", "Katakana"]
    assert anna.browser.get("/api/statistics/habits").json["habits"] == []
    assert anna.browser.post("/api/statistics/forget", {}).status == 200
    assert used(browser) == {"math": 1}


def test_only_addons_that_tell_something_are_woken(veil: Application, browser: Browser) -> None:
    for stand in veil.own.addons.stands.values():
        if stand.state == WARM:
            stand.rest()
    before = {stand.id for stand in veil.own.addons.awake}
    used(browser)
    assert {stand.id for stand in veil.own.addons.awake} == before
    browser.get("/api/statistics/habits")
    woken = {stand.id for stand in veil.own.addons.awake} - before
    assert woken | before >= HABITS
    assert not woken & {"booru", "editor", "notes", "math", "drop"}


def test_the_room_of_files_and_the_database_is_shown(
    veil: Application, browser: Browser, tmp_path: Path
) -> None:
    folder = veil.own.folders.files / "notes" / "images"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "one").write_bytes(b"x" * 5000)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "large").write_bytes(b"x" * 100_000)
    try:
        (folder / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pass  # Windows does not let everybody make links.
    found = browser.get("/api/statistics/room").json
    sizes = {item["id"] or item["key"]: item for item in found["items"]}
    assert 5000 <= sizes["notes"]["size"] < 100_000
    assert "Pictures in Notes" in sizes["notes"]["text"]
    assert sizes["database"]["size"] > 0
    assert found["complete"] is True
    assert str(tmp_path) not in str(found)


def test_measuring_ends_in_time(tmp_path: Path) -> None:
    for number in range(20):
        (tmp_path / str(number)).write_bytes(b"12345")
    meter = Meter(files=10)
    assert meter.measure(tmp_path) == 50 and not meter.complete
    meter = Meter(patience=-1)
    assert meter.measure(tmp_path) == 0 and not meter.complete
    meter = Meter()
    assert meter.measure(tmp_path) == 100 and meter.complete
    assert meter.measure(tmp_path / "nothing") == 0
