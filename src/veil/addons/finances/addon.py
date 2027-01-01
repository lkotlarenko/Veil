# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finances: accounts, entries, bills and budgets. It only adds up what somebody wrote down, and never gives advice."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from veil.addons.finances.about import BILL, OVER
from veil.addons.finances.checked import CURRENCIES, IN, MOVE, OUT, digits, key, money_text
from veil.addons.finances.exchange import Exporter, Importer, Plan, look
from veil.addons.finances.given import SharedBudgets
from veil.addons.finances.insights import SPANS, Insights
from veil.addons.finances.ledger import ICONS, PAGE, Choice, Ledger
from veil.addons.finances.planning import Planning, due_days
from veil.addons.finances.tools import FinanceTools
from veil.core.calendar_feeds import DatedItem
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Columns, Details, Figures, Number, Part, Point, Ranking
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import N, day_text, many, number_text, t
from veil.core.job import Job, JobHandler
from veil.core.measures import by_day
from veil.core.media.kept_pictures import ENDING, KeptPictures
from veil.core.media.pictures import picture_workers
from veil.core.notifications.notes import Action, Note, Reminder
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.sheets.cells import write_csv
from veil.core.sheets.reading import SheetReader
from veil.core.sheets.xlsx_writer import write_xlsx
from veil.core.times import check_time, read_time

NEXT = "next"  # The key of the one reminder that is planned.
TITLE = N("A bill is coming up")
RECEIPT_EDGE = 1800  # So that small print can still be read.
MAX_FOUND = 200
ROOM = 64 * 1024**2  # More than an export of all entries can need.


class FinancesAddon(SharedBudgets, FinanceTools):
    def __init__(self, context: AddonContext, clock: Callable[[], float] = time.time) -> None:
        super().__init__(context)
        self._clock = clock
        context.settings.checks["remind_at"] = check_time
        self.ledger = Ledger(context.database, clock)
        self.planning = Planning(context.database, self.ledger, self._over)
        self.insights = Insights(context.database, self.ledger)
        self.importer = Importer(context.database, self.ledger)
        self.exporter = Exporter(self.ledger, self.planning, self.insights)
        self._tables = SheetReader()
        self._workers = picture_workers(1)
        self.receipts = KeptPictures(context.storage / "receipts", self._workers, RECEIPT_EDGE, self.ledger.receipts)  # fmt: skip

    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id, receipt FROM finances_entries WHERE receipt != ''"):
            if not (storage / "receipts" / f"{row['receipt']}{ENDING}").is_file():
                database.write("UPDATE finances_entries SET receipt = '' WHERE id = ?", row["id"])

    def close(self) -> None:
        self._workers.close()
        self._tables.close()

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "look": JobHandler(run=self._run_look, timeout=300.0, max_bytes=ROOM),
            "import": JobHandler(run=self._run_import, timeout=1800.0, max_bytes=ROOM),
            "export": JobHandler(run=self._run_export, timeout=1800.0, max_bytes=8 * ROOM),
        }

    @property
    def routes(self) -> Sequence[Route]:
        changing, planning = self._changing, self.planning
        return (
            Route("GET", "overview", self._overview),
            Route("GET", "basics", lambda call: self._basics()),
            Route("GET", "entries", self._entries),
            Route("GET", "entry/{id}", lambda call: {"entry": self.ledger.entry(call.params["id"])}),
            Route("GET", "names", lambda call: {"payees": self.ledger.payees(), "tags": self.ledger.tags()}),
            Route("GET", "plans", lambda call: self._plans()),
            Route("GET", "guests/{id}", lambda call: {"guests": planning.guests(planning.budget(call.params["id"])["id"])}),
            Route("GET", "insights", self._insights),
            Route("GET", "receipt/{name}", lambda call: FileReply(self.receipts.path(call.params["name"]), "image/webp", immutable=True)),
            Route("POST", "save", changing(lambda call: {"entry": self.ledger.entry(self.ledger.save(call.data))})),
            Route("POST", "remove", changing(self._remove)),
            Route("POST", "receipt", changing(self._set_receipt)),
            Route("POST", "account/save", changing(lambda call: {"id": self.ledger.save_account(call.data)})),
            Route("POST", "account/remove", changing(self._remove_account)),
            Route("POST", "category/save", changing(lambda call: {"id": self.ledger.save_category(call.data)})),
            Route("POST", "category/remove", changing(_plain(self.ledger.remove_category))),
            Route("POST", "bill/save", changing(lambda call: {"id": planning.save_bill(call.data)})),
            Route("POST", "bill/remove", changing(_plain(planning.remove_bill))),
            Route("POST", "bill/pay", changing(self._pay)),
            Route("POST", "bill/skip", changing(self._skip)),
            Route("POST", "budget/save", changing(lambda call: {"id": planning.save_budget(call.data)})),
            Route("POST", "budget/remove", changing(_plain(planning.remove_budget))),
            Route("POST", "budget/guest/remove", changing(_plain(planning.remove_guest))),
            Route("POST", "goal/save", changing(lambda call: {"id": planning.save_goal(call.data)})),
            Route("POST", "goal/add", changing(self._put_aside)),
            Route("POST", "goal/remove", changing(_plain(planning.remove_goal))),
            Route("POST", "debt/save", changing(lambda call: {"id": planning.save_debt(call.data)})),
            Route("POST", "debt/pay", changing(self._pay_debt)),
            Route("POST", "debt/undo", changing(_plain(planning.undo_payment))),
            Route("POST", "debt/remove", changing(_plain(planning.remove_debt))),
            Route("POST", "import/look", self._look),
            Route("POST", "import/run", self._import),
            Route("POST", "import/undo", changing(lambda call: {"count": self.importer.undo(call.data.get("created"))})),
            Route("POST", "export", self._export),
            Route("POST", "keep", lambda call: {"name": self.context.keep_result(call.text("job", 64), call.text("keeper", 50))}),
        )  # fmt: skip

    def _changing(self, handler: Callable[[Call], Reply]) -> Callable[[Call], Reply]:
        def handle(call: Call) -> Reply:
            reply = handler(call)
            self.planning.look_at_budgets()
            self._changed()
            return reply

        return handle

    def _changed(self) -> None:
        """The pages on other devices show the new state, and the next reminder is the right one."""
        self.plan_reminders(self._clock())
        self.context.tell_pages()

    # --- Reading ---

    def _basics(self) -> dict[str, Any]:
        used = self.insights.currencies()
        return {
            "accounts": self.ledger.accounts(), "categories": self.ledger.categories(), "today": self.ledger.today().isoformat(), "used": used,
            "currencies": {name: digits(name) for name in CURRENCIES}, "icons": ICONS,
        }  # fmt: skip

    def _overview(self, call: Call) -> Reply:
        """Everything for the first page: accounts, this month, what is due, and the newest entries."""
        basics = self._basics()
        months = {currency: self.insights.cashflow(currency, 2) for currency in basics["used"]}
        return {
            **basics, "months": months, "coming": self.planning.coming()[:12], "budgets": self.planning.budgets(),
            "newest": self.ledger.find(Choice(last=basics["today"]), 0, 8)["entries"],
        }  # fmt: skip

    def _choice(self, data: Mapping[str, Any]) -> Choice:
        def text(name: str, most: int) -> str:
            value = data.get(name, "")
            return value[:most] if isinstance(value, str) else ""

        kind = text("kind", 5)
        category = -1 if data.get("category") in (-1, "-1") else key(data.get("category"))
        return Choice(
            account=key(data.get("account")), category=category, kind=kind if kind in {IN, OUT, MOVE} else "", first=text("first", 10),
            last=text("last", 10), tag=text("tag", 30), search=text("search", 200),
        )  # fmt: skip

    def _entries(self, call: Call) -> Reply:
        return self.ledger.find(self._choice(call.data), call.number("start", 0), call.number("limit", PAGE))

    def _plans(self) -> dict[str, Any]:
        return {
            **self._basics(), "bills": self.planning.bills(), "coming": self.planning.coming(), "budgets": self.planning.budgets(),
            "goals": self.planning.goals(), "debts": self.planning.debts(),
        }  # fmt: skip

    def _insights(self, call: Call) -> Reply:
        used, length = self.insights.currencies(), call.text("length", 10) or "month"
        currency = call.text("currency", 3) or (used[0] if used else "")
        if length not in SPANS or (currency and currency not in used):
            raise Problem("There is nothing to show for this currency.", status=404)
        shown = self.insights.show(currency, length) if currency else None
        return {**self._basics(), "shown": shown, "budgets": self.planning.budgets()}

    # --- Changing ---

    def _remove(self, call: Call) -> Reply:
        self.receipts.drop(self.ledger.remove(call.data.get("id")))
        return {}

    def _remove_account(self, call: Call) -> Reply:
        before = self.ledger.receipts()
        self.ledger.remove_account(call.data.get("id"))
        for name in before - self.ledger.receipts():
            self.receipts.drop(name)
        return {}

    def _set_receipt(self, call: Call) -> Reply:
        entry = self.ledger.entry(call.data.get("id"))["id"]
        if call.data.get("file"):
            (file, *_) = self.context.inputs.open_all([call.data["file"]], ("image",))
            self.receipts.put(file.path, lambda name: self.ledger.set_receipt(entry, name))
        else:
            self.receipts.drop(self.ledger.set_receipt(entry, ""))
        return {"entry": self.ledger.entry(entry)}

    def _pay(self, call: Call) -> Reply:
        entry = self.planning.pay(call.data)
        self._withdraw(call.data)
        return {"entry": self.ledger.entry(entry)}

    def _put_aside(self, call: Call) -> Reply:
        self.planning.put_aside(call.data.get("id"), call.data.get("amount"))
        return {}

    def _pay_debt(self, call: Call) -> Reply:
        self.planning.pay_debt(call.data)
        return {}

    def _skip(self, call: Call) -> Reply:
        self.planning.skip(call.data)
        self._withdraw(call.data)
        return {}

    def _withdraw(self, data: Mapping[str, Any]) -> None:
        self.context.withdraw_note(f"{BILL}:{key(data.get('bill'))}:{data.get('day')}")

    # --- Other programs ---

    def _look(self, call: Call) -> Reply:
        (file, *_) = self.context.inputs.open_all([call.data.get("file")], ("table", "text"))
        return {"job": self.context.submit("look", {"file": file.ref}, title=t("Reading “{name}”", name=file.name)).snapshot()}  # fmt: skip

    def _run_look(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return {"sheets": look(self._tables.read(self.context.inputs.open(params["file"]).path, job))}

    def _import(self, call: Call) -> Reply:
        (file, *_) = self.context.inputs.open_all([call.data.get("file")], ("table", "text"))
        Plan.of(call.data)
        params = {
            name: value for name, value in call.data.items() if name in {*Plan.__annotations__, "write"}
        }
        return {"job": self.context.submit("import", {**params, "file": file.ref}, title=t("Importing entries from “{name}”", name=file.name)).snapshot()}  # fmt: skip

    def _run_import(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        write = params.get("write") is True
        tables = self._tables.read(self.context.inputs.open(params["file"]).path, job)
        outcome = self.importer.run(job, tables, Plan.of(params), write=write)
        if write:
            self.planning.look_at_budgets()
            self._changed()
        return outcome.public()

    def _export(self, call: Call) -> Reply:
        form = call.text("format", 5)
        if form not in {"csv", "xlsx"}:
            raise Problem("Choose a format.")
        choice = {name: value for name, value in call.data.items() if name in Choice.__annotations__}
        return {"job": self.context.submit("export", {"format": form, "choice": choice}, title=t("Exporting your finances")).snapshot()}  # fmt: skip

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.check(ROOM)
        choice, name = self._choice(params["choice"]), self.exporter.name(params["format"])
        path = job.folder / name
        if params["format"] == "csv":
            with path.open("w", encoding="utf-8", newline="") as text:
                write_csv(text, self.exporter.entries(job, choice))
        else:
            with path.open("wb") as file:
                write_xlsx(file, self.exporter.sheets(job, choice))
        job.file = name
        return {"size": path.stat().st_size}

    # --- Reminders ---

    def settings_changed(self, name: str) -> None:
        if name == "remind_at":
            self.plan_reminders(self._clock())

    def _reminders(self, since: datetime, until: datetime | None) -> list[tuple[datetime, dict[str, Any], date]]:  # fmt: skip
        """When to speak about open bills, after ``since``. Without ``until``, only the next time of each bill."""
        hour, minute = read_time(self.context.settings.get("remind_at")) or (9, 0)
        found = []
        for bill in self.planning.bills():
            if bill["archived"] or bill["before"] < 0:
                continue
            for day in self.planning.open_days(
                bill, (until or since).date() + timedelta(days=61 + 4 * 366), since.date()
            ):
                at = datetime(day.year, day.month, day.day, hour, minute) - timedelta(days=bill["before"])
                if at > since and (until is None or at <= until):
                    found.append((at, bill, day))
                if at > (until or since):
                    break
        return sorted(found, key=lambda one: one[0])

    def plan_reminders(self, now: float) -> None:
        """There is only ever one planned reminder, for the next moment at which there is something to say."""
        found = self._reminders(datetime.fromtimestamp(now), None)
        if found:
            self.context.remind(Reminder(BILL, TITLE, key=NEXT, at=found[0][0].timestamp(), path="plans"))
        else:
            self.context.cancel_reminder(NEXT)

    def reminder_due(self, reminder: Reminder) -> Note | None:
        now = self._clock()
        self.plan_reminders(now)
        found = self._reminders(datetime.fromtimestamp(reminder.at - 1), datetime.fromtimestamp(now))
        if not found:
            return None
        said = ", ".join(f"{bill['name']} ({money_text(bill['amount'], bill['currency'])})" for _, bill, _ in found[:5])  # fmt: skip
        if len(found) > 1:
            text = many(len(found), "One bill is due soon.", "{n} bills are due soon.")
            return Note(BILL, TITLE, text, private=said, key=f"{BILL}:{self.ledger.today()}", path="plans")
        _, bill, day = found[0]
        text = t("Due today.") if day <= self.ledger.today() else t("Due on {day}.", day=day_text(day))
        paid = Action("paid", t("Paid") if bill["kind"] == OUT else t("It came"))
        return Note(BILL, TITLE, text, private=said, key=f"{BILL}:{bill['id']}:{day}", path="plans", actions=(paid,))  # fmt: skip

    def note_action(self, key: str, action: str) -> None:
        """The button writes the entry with the planned amount, for today."""
        kind, _, rest = key.partition(":")
        bill, _, day = rest.partition(":")
        if kind == BILL and day and action == "paid":
            self.planning.pay({"bill": bill, "day": day, "on": self.ledger.today().isoformat()})
            self.planning.look_at_budgets()
            self._changed()

    def _over(self, budget: dict[str, Any]) -> None:
        too_much = money_text(budget["spent"] - budget["amount"], budget["currency"])
        self.context.notify(Note(OVER, t("A budget is used up"), t("Look at it in Finances."), private=t("{name}: {amount} more than planned", name=self._name(budget), amount=too_much), path="plans", key=f"{OVER}:{budget['id']}"))  # fmt: skip

    # --- For other parts of Veil ---

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        found = []
        for bill in self.planning.bills():
            if bill["archived"]:
                continue
            rows = self.context.database.read(
                "SELECT day, entry FROM finances_dues WHERE bill = ?", bill["id"]
            )
            done = {row["day"]: row["entry"] for row in rows}
            for day in due_days(bill, max(first, date.fromisoformat(bill["asked"])), last):
                answered = day.isoformat() in done
                text = (t("Paid") if bill["kind"] == OUT else t("It came")) if done.get(day.isoformat()) else t("Skipped") if answered else ""  # fmt: skip
                found.append(DatedItem(bill["name"], day, text=text, path="plans", icon="repeat", done=answered))  # fmt: skip
        return found

    def find_items(self, query: Query) -> Sequence[Found]:
        entries = self.ledger.find(Choice(search=query.text), 0, MAX_FOUND)["entries"]
        found = [
            Found(entry["payee"] or entry["note"][:80], f"entry/{entry['id']}", f"{money_text(entry['amount'], entry['currency'])} · {entry['day']}", "banknote")
            for entry in entries if query.fits(entry["payee"], entry["note"], *entry["tags"])
        ]  # fmt: skip
        found += [Found(bill["name"], "plans", t("Bill"), "repeat") for bill in self.planning.bills() if query.fits(bill["name"], bill["note"])]  # fmt: skip
        found += [Found(one["name"], f"account/{one['id']}", t("Account"), "wallet") for one in self.ledger.accounts() if query.fits(one["name"])]  # fmt: skip
        return best_first(found, query)

    def glance(self, name: str) -> Glance | None:
        """No amounts on the homepage, because other people may see it as well."""
        coming = self.planning.coming(7)
        if name == "bills":
            if not coming:
                return Glance(t("Nothing due"), t("in the next seven days"), "plans") if self.planning.bills() else None  # fmt: skip
            when = date.fromisoformat(coming[0]["day"])
            return Glance(many(len(coming), "{n} bill", "{n} bills"), t("Next: {day}", day=day_text(when)), "plans")  # fmt: skip
        budgets = [one for one in self.planning.budgets() if one["period"] == "month"]
        if not budgets:
            return None
        chosen = max(budgets, key=lambda one: (one["category"] is None, one["spent"] / one["amount"]))
        part = chosen["spent"] / chosen["amount"]
        return Glance(f"{number_text(round(part * 100))} %", t("used: {name}", name=self._name(chosen)), "plans", min(1.0, part))  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        """Amounts are in the currency that is used most, and only there if somebody switched that on."""
        if measure == "entries":
            return by_day(self.context.database.read("SELECT day, COUNT(*) AS n FROM finances_entries WHERE day BETWEEN ? AND ? GROUP BY day", first.isoformat(), last.isoformat()))  # fmt: skip
        used = self.insights.currencies()
        if not used or not self.context.settings.get("amounts"):
            return {}
        found = by_day(self.insights.by_day(used[0], measure, first.isoformat(), last.isoformat()))
        return {day: cents / 10 ** digits(used[0]) for day, cents in found.items()}

    def insight(self, first: date, last: date) -> Details:
        """Budgets and savings are parts of a whole, so they can be shown without any amount."""
        used, shown = self.insights.currencies(), bool(self.context.settings.get("amounts"))

        def percent(done: int, whole: int) -> str:
            return f"{number_text(round(100 * done / max(1, whole)))} %"

        def amounts(done: int, whole: int, currency: str) -> str:
            return f"{money_text(done, currency)} / {money_text(whole, currency)}" if shown else percent(done, whole)  # fmt: skip

        rankings = [
            Ranking(t("Budgets now"), [Part(self._name(one), one["spent"] / one["amount"], amounts(one["spent"], one["amount"], one["currency"])) for one in self.planning.budgets()]),
            Ranking(t("Savings goals now"), [Part(one["name"], one["saved"] / one["target"], amounts(one["saved"], one["target"], one["currency"])) for one in self.planning.goals()]),
        ]  # fmt: skip
        if not used or not shown:
            return Details((), rankings, note=t("Amounts are hidden here. You can show them in the settings of Finances.") if used else "")  # fmt: skip
        currency, days = used[0], (first.isoformat(), last.isoformat())
        came, went = (
            sum(row["n"] for row in self.insights.by_day(currency, kind, *days)) for kind in (IN, OUT)
        )
        spent = self.insights.by_category(currency, OUT, *days)
        names = {one["id"]: one["name"] for one in self.ledger.categories()}
        rankings.insert(0, Ranking(t("Spent most on"), [Part(names.get(one["category"]) or t("Without a category"), one["amount"] / max(1, went), money_text(one["amount"], currency)) for one in spent]))  # fmt: skip
        numbers = [Number(t("Remaining"), money_text(came - went, currency))]
        if came > 0:
            numbers.append(Number(t("Part of the income that was saved"), percent(max(0, came - went), came)))
        note = t("Only amounts in {currency} are counted here.", currency=currency) if len(used) > 1 else ""
        return Details(numbers, rankings, units={"in": currency, "out": currency}, note=note)

    def figures(self) -> Figures | None:
        """Amounts only appear in the statistics if somebody switched that on."""
        used = self.insights.currencies()
        if not used:
            return None
        currency, today = used[0], self.ledger.today()
        month = self.ledger.find(Choice(first=f"{today:%Y-%m}-01", last=today.isoformat()), 0, 1)
        numbers = [Number(t("Entries this month"), number_text(month["count"])), Number(t("Bills in the next 31 days"), number_text(len(self.planning.coming())))]  # fmt: skip
        parts = [Part(self._name(one), one["spent"] / one["amount"], f"{number_text(round(100 * one['spent'] / one['amount']))} %") for one in self.planning.budgets()]  # fmt: skip
        if not self.context.settings.get("amounts"):
            return Figures(numbers, None, parts)
        flow = self.insights.cashflow(currency)
        numbers += [Number(t("Income this month"), money_text(flow[-1]["in"], currency)), Number(t("Spent this month"), money_text(flow[-1]["out"], currency))]  # fmt: skip
        points = [Point(one["month"], one["out"] / 10 ** digits(currency)) for one in flow]
        return Figures(numbers, Columns(t("Spent in each month"), points, currency), parts)


def _plain(remove: Callable[[object], None]) -> Callable[[Call], Reply]:
    def handle(call: Call) -> Reply:
        remove(call.data.get("id"))
        return {}

    return handle
