# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Medicine, health and money of a person: nothing gets lost, and nobody else gets it."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image

from tests.helpers import Browser, FakeWeb
from tests.household import invite
from tests.test_backup import PHRASE, Again, again, make, prepare, quick_keys
from tests.test_inputs import upload
from veil.app import Application
from veil.core.backup.swap import DONE, READY
from veil.space import Space

__all__ = ["again", "quick_keys"]  # Fixtures.
SECRET = "Zebrafinch"
PLAN = {"kind": "daily", "times": ["08:00"], "amount": 1}
OWN_FILES = ["meds/photos", "finances/receipts"]
TOOLS = ("meds", "health", "finances")


def photo() -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (300, 200), "teal").save(data, "JPEG")
    return data.getvalue()


def poster(browser: Browser, tool: str) -> Callable[..., Any]:
    def post(path: str, **data: Any) -> Any:
        reply = browser.post(f"/api/addons/{tool}/{path}", data)
        assert reply.status == 200, (path, reply.json)
        return reply.json

    return post


def fill(browser: Browser) -> None:
    """Write down something of every kind in each of the three."""
    meds, health, money = (poster(browser, tool) for tool in TOOLS)
    kept = upload(browser, "box.jpg", photo()).json["file"]["ref"]
    pill = {"name": f"{SECRET} pill", "strength": 0.125, "unit": "mg", "form": "tablet", "colour": "blue", "note": SECRET, "stock": 20, "low": 5, "remind": True}  # fmt: skip
    needed = {"kind": "needed", "amount": 0.5, "gap": 0, "most": 0}
    medicine = meds("save", **pill, plan=needed)["medicine"]["id"]
    meds("write", medicine=medicine, state="taken", note=f"{SECRET} dose")
    meds("refill", id=medicine, count=30)
    meds("photo", id=medicine, file=kept)

    look = {"icon": "footprints", "colour": "green"}
    health("goal", what="water", low=2500)
    health("add", what="water", value=300)
    health("add", what="weight", value=70.5, note=f"{SECRET} weight")
    health("add", what="pressure", value=120, second=80)
    tracker = health("tracker/save", name=f"{SECRET} steps", kind="number", unit="steps", **look)["id"]
    health("check-in", day=f"{date.today()}", marks={"mood": 4, f"t{tracker}": 12.5}, note=f"{SECRET} day")
    habit = health("habit/save", name=f"{SECRET} habit", kind="quit", icon="cigarette-off", colour="teal", reason="Breathe", helps="Tea")["id"]  # fmt: skip
    health("habit/again", id=habit, note="Began again")
    health("urge", id=habit, strength=3, trigger="Coffee", note="Walked")

    account = money("account/save", name=f"{SECRET} bank", kind="checking", currency="EUR", start=1000, colour="blue")["id"]  # fmt: skip
    entry = money("save", kind="out", account=account, amount=1999, day="2026-03-09", payee=f"{SECRET} shop", tags=["a", "b"])["entry"]  # fmt: skip
    money("receipt", id=entry["id"], file=upload(browser, "receipt.jpg", photo()).json["file"]["ref"])
    money("bill/save", name=f"{SECRET} rent", kind="out", amount=90000, account=account, every=1, unit="month", first="2026-03-31", before=3)  # fmt: skip
    money("budget/save", name=f"{SECRET} budget", category=None, currency="EUR", amount=20000, period="month")


def contents(space: Space) -> dict[str, Any]:
    """All rows and files of the three."""
    found: dict[str, Any] = {}
    for row in space.database.read("SELECT name FROM sqlite_master WHERE type = 'table'"):
        name = row["name"]
        if name.split("_")[0] in TOOLS:
            rows = space.database.read(f"SELECT * FROM {name}")  # noqa: S608 - names of our own tables
            found[name] = sorted(repr(tuple(values)) for values in rows)
    for tool in TOOLS:
        folder = space.folders.files / tool
        for path in folder.rglob("*.webp"):
            found[path.relative_to(space.folders.files).as_posix()] = path.read_bytes()
    return found


def test_a_backup_brings_back_every_row_and_photo(
    veil: Application, browser: Browser, tmp_path: Path, again: Again
) -> None:
    fill(browser)
    before = contents(veil.own)
    empty = {name for name, rows in before.items() if not rows}
    # A table that is empty here would prove nothing. These need more than one device, person or month.
    assert empty <= {"finances_parts", "finances_dues", "finances_guests", "finances_goals", "finances_debts", "finances_payments", "health_cups", "health_ticks"}  # fmt: skip
    assert sum(name.endswith(".webp") for name in before) == 2
    path = make(browser, veil, tmp_path / "backup", files=OWN_FILES)
    assert SECRET.encode() not in path.read_bytes()

    for name in before:  # The worst day: everything is gone.
        if name.endswith(".webp"):
            (veil.folders.files / name).unlink()
    with veil.database.transaction():
        for table in ("meds_medicines", "health_values", "health_marks", "health_notes", "health_trackers", "health_habits", "health_goals", "finances_accounts", "finances_bills", "finances_budgets"):  # fmt: skip
            veil.database.write(f"DELETE FROM {table}")  # noqa: S608 - names of our own tables
    assert contents(veil.own) != before

    assert prepare(browser, veil, path).state == "succeeded"
    assert browser.get("/api/backup").json["restore"]["state"] == READY
    assert browser.post("/api/backup/apply", {}).status == 200
    new = again(veil)
    assert contents(new.own) == before
    new.check_restored(lambda: True)
    assert new.swap.state == DONE and PHRASE not in str(browser)


def test_nobody_else_sees_or_changes_anything(veil: Application, browser: Browser, web: FakeWeb) -> None:
    fill(browser)
    anna = invite(veil, browser, "Anna")
    before = contents(veil.own)
    numbers = range(1, 6)
    for tool in TOOLS:
        for route in veil.addons.addons[tool].routes:
            for number in numbers if "{" in route.path or route.method == "POST" else (1,):
                path = f"/api/addons/{tool}/{re.sub(r'{[^}]+}', str(number), route.path)}"
                if route.method == "GET":
                    assert SECRET not in anna.browser.get(path).body.decode("utf-8", "replace"), path
                else:
                    ids = dict.fromkeys(("id", "medicine", "habit", "bill", "account", "goal", "debt", "batch"), number)  # fmt: skip
                    assert SECRET not in anna.browser.post(path, {**ids, "day": "2026-03-31"}).body.decode("utf-8", "replace"), path  # fmt: skip
    for name in before:
        if name.endswith(".webp"):
            kind = "photo" if name.startswith("meds") else "receipt"
            tool = name.split("/")[0]
            address = f"/api/addons/{tool}/{kind}/{Path(name).stem}"
            assert browser.get(address).status == 200 and anna.browser.get(address).status == 404
    assert contents(veil.own) == before


def test_both_files_of_meds_say_the_same_as_the_database(veil: Application, browser: Browser) -> None:
    fill(browser)
    reply = browser.get("/api/addons/meds/export?form=json").json
    document = json.loads(reply["text"])
    table = browser.get("/api/addons/meds/export?form=csv").json["text"]
    rows = list(csv.DictReader(io.StringIO(table.removeprefix("\ufeff"))))
    medicines = veil.database.read("SELECT * FROM meds_medicines")
    doses = veil.database.read("SELECT * FROM meds_doses")
    assert [one["name"] for one in document["medicines"]] == [row["name"] for row in medicines]
    assert len(document["doses"]) == len(rows) == len(doses) == 1
    assert document["doses"][0]["note"] == rows[0]["Note"] == f"{SECRET} dose"
    assert (document["medicines"][0]["strength"], float(rows[0]["Amount"])) == (0.125, 0.5)
