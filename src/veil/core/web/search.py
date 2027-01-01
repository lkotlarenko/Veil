# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Searches the web for one person: asks all chosen engines at once, and makes one list of what they say.

Nothing happens here without a question. Engines that want to be left alone are left alone, and the others answer without them.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.glances import one_line
from veil.core.i18n import N
from veil.core.services.base import ServiceProblem
from veil.core.web.asking import KINDS, PICTURES, WEB, Engine, EngineProblem, Hit, Known, Question
from veil.core.web.fetching import Fetcher
from veil.core.web.links import is_website, site_name, web_address
from veil.core.web.own_engines import FORMS, PAGE, QUERY, WIKI, OwnEngine
from veil.core.web.ranking import RULES, Result, merge
from veil.security.outbound import OutboundClient

if TYPE_CHECKING:
    from veil.core.services.registry import Services

MAX_ENGINES, MAX_RULES = 30, 2000
MOST_AT_ONCE = 12
MOST_SHOWN = 80
PATIENCE = 3.5  # Seconds for everybody. After that, the page shows what is there.
LONGEST = 9.0  # Only as long as nobody has answered yet.
TEST_TIME = 10.0
KEPT, MOST_KEPT = 300.0, 24  # Answers stay that many seconds, so that going back costs nothing.
LONGEST_REST = 6 * 3600.0
MAX_NAME, MAX_SHORT = 40, 12
SERVICE = "service:"


@dataclass
class Asked:
    """What one engine did in a search."""

    id: str
    name: str
    found: int = 0
    problem: str = ""
    resting: bool = False


@dataclass
class Answer:
    id: str
    question: Question
    results: list[Result] = field(default_factory=list)
    engines: list[Asked] = field(default_factory=list)
    took: float = 0
    until: float = 0


@dataclass
class _Rest:
    until: float
    seconds: float
    reason: str


class WebSearch:
    def __init__(self, database: Database, outbound: OutboundClient, services: Services, clock: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        self._database, self._outbound, self._services, self._clock = database, outbound, services, clock
        self.pages = Fetcher(outbound)
        self._lock = threading.Lock()  # For the two below.
        self._answers: OrderedDict[tuple[Any, ...], Answer] = OrderedDict()
        self._rests: dict[str, _Rest] = {}

    # --- Engines ---

    def engines(self) -> list[Known]:
        rows = {
            row["id"]: row for row in self._database.read("SELECT * FROM web_engines ORDER BY created, id")
        }
        found = []
        for service in self._services.searchers():
            row = rows.pop(SERVICE + service["id"], None)
            weight, on = (row["weight"], bool(row["active"])) if row else (1.0, True)
            found.append(Known(SERVICE + service["id"], service["name"], "service", tuple(service["kinds"]), weight=weight, on=on,
                               service=service["id"], where=service["where"]))  # fmt: skip
        for row in rows.values():
            if not row["id"].startswith(SERVICE):
                found.append(Known(row["id"], row["name"], row["form"], tuple(json.loads(row["kinds"])), row["address"], row["short"], row["weight"], bool(row["active"])))  # fmt: skip
        return found

    def public(self) -> dict[str, Any]:
        now = self._clock()
        with self._lock:
            rests = {name: rest for name, rest in self._rests.items() if rest.until > now}
        return {
            "engines": [
                {**known.public(), "rest": int(rests[known.id].until - now) if known.id in rests else 0, "problem": rests[known.id].reason if known.id in rests else ""}
                for known in self.engines()
            ],
            "forms": FORMS, "ready": self.is_ready(),
        }  # fmt: skip

    def is_ready(self) -> bool:
        return any(known.on for known in self.engines())

    def save_engine(self, given: Mapping[str, Any]) -> Known:
        """Add or change an engine. It is asked once first, so that nobody keeps one that Veil cannot read."""
        number = str(given.get("id") or "")
        before = next((known for known in self.engines() if known.id == number and not known.service), None)
        if number and before is None:
            raise Problem("This search engine is no longer there.", status=404)
        known = self._checked(given, number or secrets.token_hex(8))
        others = [other for other in self.engines() if other.id != known.id]
        if before is None and len([other for other in others if not other.service]) >= MAX_ENGINES:
            raise Problem("There are too many search engines. Remove one first.")
        if known.short and any(other.short == known.short for other in others):
            raise Problem("Another search engine has this shortcut already.")
        changed = before is None or (before.address, before.form) != (known.address, known.form)
        if changed and not OwnEngine(known, self._outbound).ask(Question("test", known.kinds[0]), TEST_TIME):
            raise Problem("Veil found no results there. Many websites build their results with a script, and Veil cannot read those.")  # fmt: skip
        self._database.write(
            "INSERT INTO web_engines (id, name, form, address, short, kinds, weight, active, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name, form = excluded.form, address = excluded.address, short = excluded.short, kinds = excluded.kinds",
            known.id, known.name, known.form, known.address, known.short, json.dumps(known.kinds), known.weight, int(known.on), time.time(),
        )  # fmt: skip
        self._forget(known.id)
        return known

    @staticmethod
    def _checked(given: Mapping[str, Any], number: str) -> Known:
        name = one_line(str(given.get("name") or ""))[:MAX_NAME]
        form, typed = str(given.get("form") or PAGE), str(given.get("address") or "").strip()
        if form not in FORMS:
            raise Problem("Choose what kind of search engine this is.")
        for usual in ("%s", "{searchTerms}", "{searchterms}"):  # As browsers write it.
            typed = typed.replace(usual, QUERY)
        address = web_address(typed.replace(QUERY, "0veil0")).replace("0veil0", QUERY)
        if not address or not is_website(address) or QUERY in site_name(address):
            raise Problem("Enter an address that begins with https://.")
        if form == WIKI:
            address = address.partition("?")[0].partition("#")[0]
            if not address.endswith("/api.php"):
                address = f"https://{urlsplit(address).netloc}/w/api.php"
        elif QUERY not in address:
            raise Problem("Search for the word test on that website, copy the address, and replace the word test by {query}.")  # fmt: skip
        chosen = given.get("kinds")
        kinds = tuple(kind for kind in KINDS if isinstance(chosen, list) and kind in chosen) or (WEB,)
        if form != WIKI and PICTURES in kinds:
            raise Problem("Veil can only look for pictures in wikis and with services.")
        short = "".join(sign for sign in str(given.get("short") or "").lower() if sign.isalnum())[:MAX_SHORT]
        return Known(number, name or site_name(address), form, kinds, address, short)

    def adjust(self, engine: str, *, on: bool, weight: float) -> None:
        """Switch an engine on or off, or let it count more or less. Services are only switched for this person."""
        known = next((known for known in self.engines() if known.id == engine), None)
        if known is None:
            raise Problem("This search engine is no longer there.", status=404)
        weight = min(3.0, max(0.25, float(weight)))
        self._database.write(
            "INSERT INTO web_engines (id, name, form, address, short, kinds, weight, active, created) VALUES (?, '', 'service', '', '', '[]', ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET weight = excluded.weight, active = excluded.active",
            known.id, weight, int(on), time.time(),
        )  # fmt: skip
        self._forget(known.id)

    def remove_engine(self, engine: str) -> None:
        self._database.write("DELETE FROM web_engines WHERE id = ? AND form != 'service'", engine)
        self._forget(engine)

    def _forget(self, engine: str) -> None:
        with self._lock:
            self._rests.pop(engine, None)
            self._answers.clear()

    # --- Websites that somebody likes more or less ---

    def rules(self) -> dict[str, int]:
        return {row["site"]: row["rule"] for row in self._database.read("SELECT site, rule FROM web_rules ORDER BY site")}  # fmt: skip

    def set_rule(self, site: str, rule: int | None) -> None:
        site = site_name(site if "://" in site else f"https://{site.strip()}")
        if "." not in site or len(site) > 253:
            raise Problem("Enter the name of a website, such as example.org.")
        if rule is None:
            self._database.write("DELETE FROM web_rules WHERE site = ?", site)
        elif rule in RULES:
            if site not in (known := self.rules()) and len(known) >= MAX_RULES:
                raise Problem("There are too many rules. Remove some first.")
            self._database.write("INSERT OR REPLACE INTO web_rules VALUES (?, ?)", site, rule)
        with self._lock:
            self._answers.clear()

    # --- Searching ---

    def search(self, question: Question, *, only: Collection[str] = (), rules: Mapping[str, int] | None = None) -> Answer:  # fmt: skip
        """Ask everybody who can answer this kind of question. ``only`` names some of them, and ``rules`` come on top of the usual ones."""
        known = [one for one in self.engines() if question.kind in one.kinds and (one.id in only if only else one.on)][:MOST_AT_ONCE]  # fmt: skip
        if not known:
            raise Problem("No search engine is there for this. Add one first.", code="no_engine")
        every = {**self.rules(), **(rules or {})}
        key = (question, tuple(one.id for one in known), tuple(sorted((rules or {}).items())))
        now = self._clock()
        with self._lock:
            kept = self._answers.get(key)
            if kept is not None and kept.until > now:
                self._answers.move_to_end(key)
                return kept
        answer = self._ask(question, known, every)
        if answer.results:
            with self._lock:
                answer.until = self._clock() + KEPT
                self._answers[key] = answer
                while len(self._answers) > MOST_KEPT:
                    self._answers.popitem(last=False)
        return answer

    def result(self, answer: str, index: int) -> Hit:
        """A result that was shown. Pages only name its place, never an address."""
        with self._lock:
            found = next((one for one in self._answers.values() if one.id == answer), None)
        if found is None or not 0 <= index < len(found.results):
            raise Problem("This search is over. Search again.", status=404, code="over")
        return found.results[index].hit

    def _engine(self, known: Known) -> Engine:
        return self._services.searcher(known.service) if known.service else OwnEngine(known, self._outbound)

    def _ask(self, question: Question, engines: Sequence[Known], rules: Mapping[str, int]) -> Answer:
        started = self._clock()
        told = {known.id: Asked(known.id, known.name) for known in engines}
        found: dict[str, list[Hit]] = {}
        news, open_questions = threading.Condition(), set()

        def ask(known: Known) -> None:
            hits: list[Hit] = []
            problem: Exception | None = None
            try:
                hits = self._engine(known).ask(question, LONGEST)
            except Exception as exc:  # One engine never stops the others.
                problem = exc
            with news:
                if problem is None:
                    self._is_well(known.id)
                else:
                    told[known.id].problem = str(problem) if isinstance(problem, Problem) else str(N("This search engine could not answer."))  # fmt: skip
                    self._let_rest(known.id, problem)
                if known.id in open_questions:
                    found[known.id] = hits
                    told[known.id].found = len(hits)
                    open_questions.discard(known.id)
                news.notify()

        for known in engines:
            with self._lock:
                rest = self._rests.get(known.id)
            if rest is not None and rest.until > started:
                told[known.id].problem, told[known.id].resting = rest.reason, True
                continue
            open_questions.add(known.id)
            threading.Thread(target=ask, args=(known,), name="search", daemon=True).start()
        with news:
            news.wait_for(lambda: not open_questions, PATIENCE)
            news.wait_for(lambda: not open_questions or any(found.values()), LONGEST - PATIENCE)
            late = list(open_questions)
            open_questions.clear()  # Whoever answers now is too late.
            answers = [(known.name, known.weight, found.get(known.id, [])) for known in engines]
            engines_now = [replace(one) for one in told.values()]
        for one in engines_now:
            if one.id in late:
                one.problem = str(N("This search engine took too long."))
        results = merge(answers, rules, question.kind, MOST_SHOWN)
        return Answer(secrets.token_urlsafe(12), question, results, engines_now, self._clock() - started)

    def _is_well(self, engine: str) -> None:
        with self._lock:
            self._rests.pop(engine, None)

    def _let_rest(self, engine: str, problem: Exception) -> None:
        """Leave an engine alone that asked for it. Every time in a row takes longer."""
        rest = problem.rest if isinstance(problem, EngineProblem) else 120.0 if isinstance(problem, ServiceProblem) and problem.later else 0  # fmt: skip
        if not rest:
            return
        with self._lock:
            before = self._rests.get(engine)
            seconds = min(LONGEST_REST, max(rest, before.seconds * 2 if before else 0))
            self._rests[engine] = _Rest(self._clock() + seconds, seconds, str(problem))
