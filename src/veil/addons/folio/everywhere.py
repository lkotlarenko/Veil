# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One search on all sites at once. Each site answers when it can, and one that fails stops none of the others."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from veil.addons.folio.engine import NO_DENO
from veil.addons.folio.sites import Sites
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import N, in_this_language, t
from veil.core.job import Job, Stopped

log = logging.getLogger("veil")
WORKERS = 3  # Sites that are asked at the same time. One place of the engine stays free for whoever reads.
MAX_SITES = 100
MAX_WORKS = (
    20  # Of each site. All of them together stay below MAX_VISITED, so no work is forgotten meanwhile.
)
MAX_WORDS = 300
KEPT = 4  # Searches whose answers are remembered.
ANY = ("multi", "all", "mul")  # How extensions write that a site has many languages.


class Everywhere:
    def __init__(self, context: AddonContext, sites: Sites) -> None:
        self._context = context
        self._sites = sites
        self._lock = threading.Lock()
        self._answers: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()

    def chosen(self, language: str, level: int) -> list[dict[str, Any]]:
        """The installed sites that can be searched and fit. ``level`` is the highest rating somebody wants to see."""
        return [{"id": item["id"], "name": item["name"]} for item in self._fitting(language) if item["rating"] <= level]  # fmt: skip

    def _fitting(self, language: str) -> list[dict[str, Any]]:
        return [
            item for item in self._sites.extensions.all()
            if item["search"] and (not language or {language, *ANY} & set(item["languages"]))
        ]  # fmt: skip

    def start(self, words: str, language: str, level: int | None) -> dict[str, Any]:
        """Without a ``level``, only the mildest sites are asked that somebody has. So there always is one to ask."""
        words = " ".join(words.split())[:MAX_WORDS]
        if not words:
            raise Problem("Enter what you are looking for.")
        if not self._sites.extensions.engine.ready:
            raise Problem(NO_DENO, status=409, code="setup")
        if not self._fitting(""):
            raise Problem("None of your sites can be searched. Add an extension that can.")
        fitting = self._fitting(language)
        if level is None:
            level = min((item["rating"] for item in fitting), default=0)
        sites = self.chosen(language, level)
        if not sites:
            raise Problem("None of your sites fits this choice.", code="none_fits")
        params = {"words": words, "sites": sites[:MAX_SITES]}
        job = self._context.submit("everywhere", params, title=t("Searching for “{words}”", words=words[:100]), total=len(params["sites"]))  # fmt: skip
        with (
            self._lock
        ):  # Whoever asks before the search has begun gets no answers yet, and not that it does not exist.
            self._answers.setdefault(job.id, [])
        return {"job": job.snapshot(), "sites": len(params["sites"]), "left_out": len(sites) - len(params["sites"]),
                "level": level, "stricter": len(fitting) - len(sites)}  # fmt: skip

    def run(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            answers = self._answers.setdefault(job.id, [])
            while len(self._answers) > KEPT:
                self._answers.popitem(last=False)
        job.told = True  # Whoever searches is looking at the answers.

        def ask(site: Mapping[str, str]) -> None:
            job.check()
            answer: dict[str, Any] = {**site, "works": [], "more": False, "problem": ""}
            try:
                answer |= self._sites.browse(site["id"], {"words": params["words"]}, job=job, most=MAX_WORKS)
            except Stopped:
                raise
            except Problem as exc:
                job.check()  # A site whose connection was just ended did nothing wrong.
                answer["problem"] = t(str(exc))
            except Exception:
                log.exception("Searching a site failed")
                answer["problem"] = t(N("Something went wrong. Please try again."))
            with self._lock:
                answers.append(answer)
                done = len(answers)
            job.progress(done=done, current=site["name"], step=True)

        # While somebody plays or works with another program, fewer sites are asked at once.
        workers = max(1, min(WORKERS, int(job.threads()), len(params["sites"])))
        with ThreadPoolExecutor(workers, "folio-search") as pool:
            list(pool.map(in_this_language(ask), params["sites"]))
        return {"sites": len(answers), "works": sum(len(answer["works"]) for answer in answers)}

    def answers(self, job_id: str, start: int) -> dict[str, Any]:
        """The answers that came after the first ``start`` ones."""
        with self._lock:
            known = self._answers.get(job_id)
            if known is None:
                raise Problem("This search is over. Please search again.", status=404)
            return {"items": known[max(0, start) :]}
