# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One search on all sites of Folio at once: which are asked, what a broken one does, and stopping."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]
from tests.comics import API, folio_of
from tests.extensions import ComicSite, source
from tests.helpers import Browser, FakeWeb, finish, wait_for
from tests.test_folio_extensions import added, install
from tests.test_ui_folio import PHONE
from tests.test_ui_folio_extensions import look
from tests.tools import needs_tools, use_tools
from veil.addons.folio.addon import FolioAddon
from veil.app import Application
from veil.core.errors import Problem
from veil.core.job import CANCELLED, SUCCEEDED

expect = playwright.expect


@pytest.fixture
def folio(veil: Application) -> FolioAddon:
    use_tools(veil)
    return folio_of(veil)


@pytest.fixture
def sites(folio: FolioAddon, veil: Application, browser: Browser, web: FakeWeb) -> ComicSite:
    """Three sites, in two languages, and one of them for adults."""
    comics = ComicSite(web)
    comics.offer(source(info={"languages": ["en"]}))
    comics.offer(source("de.other", info={"name": "Zweite Seite", "languages": ["de"]}))
    comics.offer(source("en.adult", info={"name": "Late Shelf", "contentRating": 2, "languages": ["en"]}))
    folio.context.settings.set("extensions", True)
    added(veil, browser)
    repository = folio.desk.repositories.all()[0]["id"]
    for name in ("de.other", "en.adult"):
        assert install(veil, browser, offers=[{"repository": repository, "id": name}]).state == SUCCEEDED
    return comics


def ask(browser: Browser, words: str = "garden 2", **more: Any) -> dict[str, Any]:
    reply = browser.post(f"{API}everywhere", {"words": words, "level": 2, **more})
    assert reply.status == 200, reply.json
    return dict(reply.json)


@needs_tools
def test_every_site_that_fits_is_asked(veil: Application, browser: Browser, sites: ComicSite) -> None:
    started = ask(browser)
    job = finish(veil.jobs, started["job"]["id"])
    assert job.state == SUCCEEDED and job.result == {"sites": 3, "works": 3}
    items = browser.get(f"{API}everywhere/{job.id}?from=0").json["items"]
    assert {item["id"] for item in items} == {"en.shelf", "de.other", "en.adult"}
    assert all([work["title"] for work in item["works"]] == ["Moon Garden 2"] for item in items)
    assert len(browser.get(f"{API}everywhere/{job.id}?from=2").json["items"]) == 1
    assert browser.get(f"{API}everywhere/unknown").status == 404
    for choice, count in (({"level": 0}, 2), ({"language": "de"}, 1), ({"level": 0, "language": "en"}, 1)):
        assert ask(browser, **choice)["sites"] == count
    for wrong in ({"words": "  "}, {"language": "fr"}):
        assert browser.post(f"{API}everywhere", {"words": "x", **wrong}).status == 400
    usual = browser.post(f"{API}everywhere", {"words": "x"}).json
    assert (usual["sites"], usual["level"], usual["stricter"]) == (2, 0, 1)


@needs_tools
def test_somebody_with_sites_for_adults_only_can_search_too(
    veil: Application, browser: Browser, sites: ComicSite, open_page: OpenPage
) -> None:
    """Without a choice, the mildest sites are asked that are there. It must never be none of them."""
    for name in ("en.shelf", "de.other"):
        assert browser.post(f"{API}uninstall", {"id": name}).status == 200
    started = browser.post(f"{API}everywhere", {"words": "garden 2"}).json
    assert (started["sites"], started["level"], started["stricter"]) == (1, 2, 0)
    assert finish(veil.jobs, started["job"]["id"]).result == {"sites": 1, "works": 1}
    refused = browser.post(f"{API}everywhere", {"words": "garden 2", "level": 0})
    assert refused.status == 400 and refused.json["code"] == "none_fits"

    page = open_page("#/folio/everywhere/garden%202", expect="400")
    expect(page.get_by_role("region", name="Late Shelf")).to_be_visible()
    page.get_by_role("button", name="Everything").click()
    # What Veil 2.9.0 kept in the browser was nobody's choice.
    changed = page.evaluate("""() => {
      const keys = Object.keys(localStorage).filter(key => key.includes('veil-folio-everywhere'));
      for (const key of keys) localStorage.setItem(key, JSON.stringify({ language: '', level: '0' }));
      return keys.length;
    }""")
    assert changed == 1
    page.reload()
    expect(page.get_by_role("region", name="Late Shelf")).to_be_visible()
    expect(page.get_by_role("button", name="Everything")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="All ages").click()
    expect(page.get_by_text("None of your sites fits this choice.")).to_be_visible()
    expect(page.get_by_role("button", name="All ages")).to_be_focused()
    page.get_by_role("button", name="Ask all my sites").click()
    expect(page.get_by_role("region", name="Late Shelf")).to_be_visible()


@needs_tools
def test_one_broken_site_does_not_stop_the_others(
    veil: Application, browser: Browser, folio: FolioAddon, sites: ComicSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    browse = folio.desk.sites.browse

    def sometimes(extension: str, *args: Any, **more: Any) -> dict[str, Any]:
        if extension == "de.other":
            raise Problem("The site could not be reached.")
        if extension == "en.adult":
            raise RuntimeError("secret detail")
        return browse(extension, *args, **more)

    monkeypatch.setattr(folio.desk.sites, "browse", sometimes)
    job = finish(veil.jobs, ask(browser)["job"]["id"])
    assert job.state == SUCCEEDED
    items = {item["id"]: item for item in browser.get(f"{API}everywhere/{job.id}?from=0").json["items"]}
    assert len(items["en.shelf"]["works"]) == 1 and not items["en.shelf"]["problem"]
    assert items["de.other"]["problem"] == "The site could not be reached."
    assert items["en.adult"]["problem"] and "secret" not in items["en.adult"]["problem"]


def test_only_a_few_are_asked_at_once_and_stopping_ends_all(
    veil: Application, browser: Browser, folio: FolioAddon, monkeypatch: pytest.MonkeyPatch
) -> None:
    many = [{"id": f"s{at}", "name": f"Site {at}", "search": True, "rating": 0, "languages": ["en"]} for at in range(130)]  # fmt: skip
    asked: list[str] = []
    go = threading.Event()

    def browse(extension: str, wanted: Any, job: Any, most: int) -> dict[str, Any]:
        asked.append(extension)
        while not go.wait(0.01):
            job.check()
        return {"works": [], "more": False}

    desk = folio.desk
    monkeypatch.setattr(desk.extensions, "all", lambda: many)
    monkeypatch.setattr("veil.addons.folio.engine.Engine.ready", True)
    monkeypatch.setattr(desk.sites, "browse", browse)
    started = ask(browser)
    assert (started["sites"], started["left_out"]) == (100, 30)
    wait_for(lambda: len(asked) == min(3, int(veil.jobs.get(started["job"]["id"]).threads())))  # type: ignore[union-attr]
    assert browser.post("/api/jobs/cancel", {"id": started["job"]["id"]}).status == 200
    assert finish(veil.jobs, started["job"]["id"]).state == CANCELLED
    assert len(asked) <= 3
    go.set()
    first = ask(browser)["job"]["id"]
    finish(veil.jobs, first)
    for _ in range(4):
        finish(veil.jobs, ask(browser)["job"]["id"])
    assert browser.get(f"{API}everywhere/{first}").status == 404, "only the last searches are kept"


@needs_tools
@pytest.mark.parametrize("screen", [{}, PHONE], ids=["desktop", "phone"])
def test_the_page(open_page: OpenPage, filled: Application, sites: ComicSite, screen: Any, folio: FolioAddon, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    browse = folio.desk.sites.browse
    go = threading.Event()

    def sometimes(extension: str, wanted: Any, **more: Any) -> dict[str, Any]:
        if extension == "de.other" and more:
            while not go.wait(0.02):
                more["job"].check()
            raise Problem("The site could not be reached.")
        return browse(extension, wanted, **more)

    monkeypatch.setattr(folio.desk.sites, "browse", sometimes)
    page = open_page("#/folio/discover", **screen)
    page.get_by_role("searchbox", name="Search all sites").fill("garden 2")
    page.keyboard.press("Enter")
    # The first site is shown while another one still thinks.
    region = page.get_by_role("region", name="Test Shelf")
    expect(region.get_by_role("button", name="Moon Garden 2")).to_be_visible()
    expect(page.get_by_text("1 of 2 sites answered.")).to_be_visible()
    look(page, "everywhere")
    go.set()
    expect(page.get_by_text("1 work on 1 site.")).to_be_visible()
    page.get_by_text("1 site did not answer").click()
    expect(page.get_by_text("The site could not be reached.")).to_be_visible()

    # Back from a work, everything is still there without asking anybody again.
    before = len(sites.asked)
    region.get_by_role("button", name="Moon Garden 2").click()
    expect(page.get_by_role("heading", name="Moon Garden 2")).to_be_visible()
    page.get_by_role("button", name="Back").click()
    expect(region.get_by_role("button", name="Moon Garden 2")).to_be_visible()
    assert not any("search" in seen.path for seen in sites.asked[before:])
    region.get_by_role("button", name="Show all").click()
    expect(page.get_by_role("group", name="Works").get_by_role("button")).to_have_count(1)
    page.get_by_role("button", name="Back").click()

    go.clear()
    page.get_by_role("button", name="Everything").click()
    expect(page.get_by_role("region", name="Late Shelf")).to_be_visible()
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_text("Stopped. 2 works on 2 sites.")).to_be_visible()
    go.set()
    page.get_by_role("searchbox", name="Search all sites").fill("nothing like this")
    page.keyboard.press("Enter")
    expect(page.get_by_text("Nothing was found.")).to_be_visible()
    look(page, "everywhere-nothing")
