# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A service that searches the web: an own search server, or a cloud that gives a key for programs."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode, urlsplit

from veil.core.i18n import N, t
from veil.core.services.base import BUSY, HERE, HOME, PLAIN, SEARCH, Field, Preset, Service, ServiceProblem
from veil.core.web.asking import (
    KINDS,
    NEWS,
    PICTURES,
    SCIENCE,
    TECH,
    VIDEOS,
    WEB,
    Hit,
    Hits,
    Question,
    moment_of,
)
from veil.security.outbound import OutboundError

MAX_ANSWER = 4 * 1024**2
PATIENCE = 10.0
_MARKED = re.compile(r"</?(?:strong|b|em|mark)>")
_NO_RESULTS = N("The service did not send results that Veil can read. Check the address.")
_KEY = {
    "key": N("You get it from the service, usually after you made an account. Searches may cost money there.")
}
Row = dict[str, Any]


def _cloud(name: str, title: str, url: str) -> Preset:
    return Preset(
        name, title, N("Everything that you search for with it is sent there."), {"url": url}, helps=_KEY
    )


def _cut(text: str) -> str:
    """Some services mark the found words with tags."""
    return _MARKED.sub("", text)


class SearchService(Service):
    type = "search"
    purpose = SEARCH
    name = N("Web search")
    note = N("A search server of your own, or a cloud that searches the web.")
    config_schema = (
        Field("url", "address", N("Address"), placeholder="https://search.example.com"),
        Field("key", "secret", N("API key"), required=False, help=N("Leave it empty if the service needs none.")),
        HERE, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset(
            "search-here", N("SearXNG on this computer"), N("For a search server that runs next to Veil."),
            {"here": True, "url": "http://localhost:8080"},
            helps={"url": N("Results as JSON have to be allowed in its settings (search, formats, json).")},
        ),
        Preset(
            "search-home", N("SearXNG on another computer at home"), N("For a search server in your home network."), {"home": True, "plain": True},
            helps={"url": N("Results as JSON have to be allowed in its settings (search, formats, json).")},
        ),
        Preset(
            "search-server", N("SearXNG on the internet"), N("For a search server of your own, or one of somebody you trust."),
            helps={"url": N("Results as JSON have to be allowed in its settings (search, formats, json).")},
        ),
        _cloud("search-brave", "Brave Search API", "https://api.search.brave.com/res/v1"),
        _cloud("search-tavily", "Tavily", "https://api.tavily.com"),
        _cloud("search-kagi", "Kagi", "https://kagi.com/api/v0"),
    )  # fmt: skip

    @property
    def form(self) -> str:
        return form_of(str(self.values.get("url") or ""))

    def test_connection(self) -> None:
        self.ask(Question("veil"), PATIENCE)

    def ask(self, question: Question, patience: float) -> list[Hit]:
        if question.kind not in kinds_of(str(self.values.get("url") or "")):
            return []
        try:
            hits = _WAYS[self.form](self, question, patience)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise ServiceProblem(_NO_RESULTS) from None
        return [replace(hit, title=_cut(hit.title), text=_cut(hit.text)) for hit in hits]

    def call(self, path: str, patience: float, *, asked: dict[str, str] | None = None, body: Any = None, headers: dict[str, str] | None = None) -> Any:  # fmt: skip
        sent = json.dumps(body).encode() if body is not None else b""
        target = f"{urlsplit(self.place.url).path}{path}{'?' + urlencode(asked) if asked else ''}"
        told = {"Accept": "application/json", **({"Content-Type": "application/json"} if sent else {}), **(headers or {})}  # fmt: skip
        try:
            with self._client.open(self.place, "POST" if sent else "GET", target, headers=told, body=(sent,) if sent else (), size=len(sent),
                                   max_bytes=MAX_ANSWER, total_timeout=patience) as response:  # fmt: skip
                if response.status != 200:
                    raise _refused(response.status)
                return json.loads(response.read_decoded(MAX_ANSWER))
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None

    @property
    def key(self) -> str:
        return str(self.values.get("key") or "")


def form_of(url: str) -> str:
    """Which language a service speaks. Its address says that."""
    host = (urlsplit(url).hostname or "").lower()
    return {"api.search.brave.com": "brave", "api.tavily.com": "tavily", "kagi.com": "kagi"}.get(
        host, "searxng"
    )


def kinds_of(url: str) -> tuple[str, ...]:
    return {"brave": (WEB, PICTURES, VIDEOS, NEWS), "tavily": (WEB, NEWS), "kagi": (WEB,)}.get(form_of(url), KINDS)  # fmt: skip


def _rows(value: Any) -> Iterable[Row]:
    return (row for row in value if isinstance(row, dict)) if isinstance(value, list) else ()


def _searxng(service: SearchService, question: Question, patience: float) -> list[Hit]:
    asked = {"q": question.words, "format": "json", "pageno": str(question.page), "safesearch": str(("off", "moderate", "strict").index(question.safe)),
             "categories": {WEB: "general", PICTURES: "images", VIDEOS: "videos", NEWS: "news", TECH: "it", SCIENCE: "science"}[question.kind]}  # fmt: skip
    if question.since:
        asked["time_range"] = question.since
    if question.language:
        asked["language"] = question.language
    hits = Hits()
    headers = {"Authorization": f"Bearer {service.key}"} if service.key else {}
    for row in _rows(service.call("/search", patience, asked=asked, headers=headers)["results"]):
        sizes = [int(part) for part in str(row.get("resolution") or "").replace("×", "x").split("x") if part.strip().isdigit()]  # fmt: skip
        width, height = sizes if len(sizes) == 2 else (0, 0)
        hits.add(row.get("url"), row.get("title"), row.get("content") or "", preview=row.get("thumbnail_src") or row.get("thumbnail") or row.get("img_src"),
                 picture=row.get("img_src"), width=width, height=height, moment=moment_of(row.get("publishedDate")), length=row.get("length") or "")  # fmt: skip
    return hits.found


def _brave(service: SearchService, question: Question, patience: float) -> list[Hit]:
    name = {WEB: "web", PICTURES: "images", VIDEOS: "videos", NEWS: "news"}[question.kind]
    safe = "strict" if question.safe == "strict" else "off" if question.safe == "off" or question.kind == PICTURES else "moderate"  # fmt: skip
    if question.kind == PICTURES and question.safe != "off":
        safe = "strict"  # It knows nothing in between for pictures.
    asked = {"q": question.words, "safesearch": safe, "count": "50" if question.kind == PICTURES else "20"}
    if question.kind != PICTURES:
        asked["offset"] = str(min(question.page - 1, 9))
        if question.since:
            asked["freshness"] = f"p{question.since[0]}"
    elif question.page > 1:
        return []
    language, _, region = question.language.partition("-")
    if language:
        asked["search_lang"] = {"pt": "pt-br" if region.upper() == "BR" else "pt-pt"}.get(language, language)
    answer = service.call(
        f"/{name}/search", patience, asked=asked, headers={"X-Subscription-Token": service.key}
    )
    hits = Hits()
    for row in _rows((answer.get("web") or {}).get("results") if question.kind == WEB else answer.get("results")):  # fmt: skip
        about, small = row.get("properties") or {}, (row.get("thumbnail") or {}).get("src")
        picture = {"picture": about.get("url"), "width": about.get("width"), "height": about.get("height")} if question.kind == PICTURES else {}  # fmt: skip
        hits.add(row.get("url"), row.get("title"), row.get("description"), preview=small, moment=moment_of(row.get("page_age")),
                 length=(row.get("video") or {}).get("duration") or "", **picture)  # fmt: skip
    return hits.found


def _tavily(service: SearchService, question: Question, patience: float) -> list[Hit]:
    if question.page > 1:
        return []
    asked: Row = {"query": question.words, "topic": "news" if question.kind == NEWS else "general", "max_results": 20}  # fmt: skip
    if question.since:
        asked["time_range"] = question.since
    hits = Hits()
    for row in _rows(service.call("/search", patience, body=asked, headers={"Authorization": f"Bearer {service.key}"})["results"]):  # fmt: skip
        hits.add(row.get("url"), row.get("title"), row.get("content") or "", moment=moment_of(row.get("published_date")))  # fmt: skip
    return hits.found


def _kagi(service: SearchService, question: Question, patience: float) -> list[Hit]:
    if question.page > 1:
        return []
    answer = service.call("/search", patience, asked={"q": question.words, "limit": "30"}, headers={"Authorization": f"Bot {service.key}"})  # fmt: skip
    hits = Hits()
    for row in _rows(answer["data"]):
        if row.get("t") == 0:  # Everything else is a list of related searches.
            hits.add(row.get("url"), row.get("title"), row.get("snippet") or "", moment=moment_of(row.get("published")))  # fmt: skip
    return hits.found


_WAYS: dict[str, Callable[[SearchService, Question, float], list[Hit]]] = {
    "searxng": _searxng, "brave": _brave, "tavily": _tavily, "kagi": _kagi,
}  # fmt: skip


def _refused(status: int) -> ServiceProblem:
    if status in {401, 403}:
        return ServiceProblem("The service refused the API key, or does not allow this.")
    if 300 <= status < 400:
        return ServiceProblem("The server sends Veil to another address. Enter the right address.")
    if status in BUSY:
        return ServiceProblem("The service is busy or out of order. Try again later.", later=True)
    if status in {400, 404, 405, 415, 422}:
        return ServiceProblem(_NO_RESULTS)
    return ServiceProblem(t("The service answered with an error ({status}).", status=status))
