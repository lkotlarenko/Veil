# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An addon that is switched off is gone for everybody, and comes back with everything it had."""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, wait_for
from tests.test_contract import NotesAddon
from tests.test_server import Events
from veil.app import ADDONS, Application
from veil.core.capabilities import Capabilities
from veil.core.contract import Addon, AddonContext
from veil.core.described import ContractError
from veil.core.folders import Folders
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import CANCELLED, QUEUED, RUNNING, Job, JobHandler
from veil.core.routes import Call, Reply, Route
from veil.core.settings import Setting


class ShelfAddon(Addon):
    """Offers files, keeps files, shares a folder and works for a long time."""

    id = "shelf"
    name = "Shelf"
    description = "A place for files."
    icon = "archive"
    offers_files = keeps_files = True
    settings_schema = (Setting("folders", "folders", "Folders", default=(), maximum=4, shared=True),)
    capabilities = Capabilities(folders=("folders",))
    living: list[ShelfAddon] = []  # noqa: RUF012 - emptied by the fixture

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.living.append(self)
        self.began = threading.Event()

    @property
    def routes(self) -> Sequence[Route]:
        return (Route("POST", "work", self.work), Route("GET", "me", self.me))

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"work": JobHandler(run=self._work)}

    def new_state(self) -> dict[str, int]:
        return {"seen": 0}

    def me(self, call: Call) -> Reply:
        call.state["seen"] += 1
        return dict(call.state)

    def work(self, call: Call) -> Reply:
        return {"job": self.context.submit("work", {}, title="Work").snapshot()}

    def _work(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        assert self in self.living
        self.began.set()
        while True:
            job.pause(5)

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        return FilePage([], 0)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        return OfferedFile(Path(__file__), "file.png")

    def keep_file(self, name: str, path: Path) -> str:
        return name

    def close(self) -> None:
        assert not [job for job in self.context._jobs.all() if job.state == RUNNING], "its work ends first"
        self.living.remove(self)


@pytest.fixture
def app(folders: Folders, tmp_path: Path) -> Iterator[Application]:
    ShelfAddon.living.clear()
    application = Application(folders, addons=[ShelfAddon, NotesAddon], announce=lambda code: None)
    application.owner.set(PASSWORD)
    (tmp_path / "shared").mkdir()
    application.addons.addons["shelf"].context.settings.set("folders", [str(tmp_path / "shared")])
    application.start()
    yield application
    application.close()


@pytest.fixture
def page(app: Application, serve: Serve) -> Browser:
    browser = serve(app)
    browser.login()
    return browser


def switch(page: Browser, addon: str, enabled: bool) -> Any:
    reply = page.post("/api/addons/switch", {"addon": addon, "enabled": enabled})
    assert reply.status == 200, reply.json
    return reply.json


def test_an_addon_that_is_off_is_gone_everywhere(app: Application, page: Browser) -> None:
    assert page.get("/api/addons/shelf/me").json["seen"] == 1
    before = page.get("/api/files").json
    assert [source["id"] for source in before["sources"]] == ["shelf"]
    answer = switch(page, "shelf", False)
    assert [addon["id"] for addon in answer["addons"]] == ["notes"]
    assert [(item["id"], item["enabled"]) for item in answer["all"]] == [("shelf", False), ("notes", True)]
    assert page.get("/api/addons/shelf/me").status == 404
    assert page.get("/addons/shelf/index.js").status == 404
    files = page.get("/api/files").json
    assert files["sources"] == files["keepers"] == []
    assert page.get("/api/files?source=shelf&kinds=image").status == 404
    shared = page.get("/api/shared-folders").json
    assert shared["folders"] == shared["owners"] == []
    assert page.post("/api/settings", {"addon": "shelf", "values": {}}).status == 400
    assert ShelfAddon.living == [], "nothing of it runs"
    assert page.get("/api/addons/notes/all").status == 200, "the others go on"


def test_it_comes_back_with_its_settings_and_a_fresh_memory(app: Application, page: Browser) -> None:
    page.get("/api/addons/shelf/me")
    switch(page, "shelf", False)
    answer = switch(page, "shelf", True)
    assert [addon["id"] for addon in answer["addons"]] == ["shelf", "notes"], "at its old place"
    assert page.get("/api/addons/shelf/me").json["seen"] == 1
    assert len(page.get("/api/shared-folders").json["folders"]) == 1
    assert len(page.get("/api/files").json["sources"]) == 1
    assert len(ShelfAddon.living) == 1
    switch(page, "shelf", True)
    assert len(ShelfAddon.living) == 1, "switching on twice starts nothing twice"


def test_the_choice_lasts_and_nothing_of_the_addon_is_started(
    app: Application, page: Browser, folders: Folders
) -> None:
    page.post("/api/addons/notes/add", {"text": "milk"})
    switch(page, "shelf", False)
    switch(page, "notes", False)
    app.server.stop()
    app.close()
    ShelfAddon.living.clear()
    again = Application(folders, addons=[ShelfAddon, NotesAddon], announce=lambda code: None)
    try:
        assert again.addons.addons == {} and ShelfAddon.living == []
        again.addons.switch("notes", True)
        rows = again.database.read("SELECT text FROM notes")
        assert [row["text"] for row in rows] == ["milk"]
    finally:
        again.close()


def test_running_and_waiting_work_is_cancelled(app: Application, page: Browser) -> None:
    (shelf,) = ShelfAddon.living
    first, second = (page.post("/api/addons/shelf/work").json["job"]["id"] for _ in range(2))
    assert shelf.began.wait(10)
    assert app.jobs.get(second).state == QUEUED  # type: ignore[union-attr]
    switch(page, "shelf", False)
    states = {job.id: job.state for job in app.jobs.all()}
    assert states == {first: CANCELLED, second: CANCELLED}
    with pytest.raises(ValueError, match="switched off"):
        shelf.context.submit("work", {}, title="Too late")


def test_every_open_page_hears_about_it(app: Application, page: Browser) -> None:
    stream = Events(page)
    stream.until("hello")
    switch(page, "notes", False)
    stream.until("event: addons")
    stream.close()


def test_wrong_questions_are_refused(app: Application, page: Browser) -> None:
    assert page.post("/api/addons/switch", {"addon": "nobody", "enabled": False}).status == 404
    assert page.post("/api/addons/switch", {"addon": "notes", "enabled": "no"}).status == 400
    assert Browser(page.port).post("/api/addons/switch", {"addon": "notes", "enabled": False}).status == 401
    assert list(app.addons.addons) == ["shelf", "notes"]


def test_an_addon_that_cannot_start_stays_off(
    app: Application, page: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    switch(page, "shelf", False)
    monkeypatch.setattr(ShelfAddon, "routes", (Route("GET", "../bad", lambda call: {}),))
    assert page.post("/api/addons/switch", {"addon": "shelf", "enabled": True}).status == 500
    assert list(app.addons.addons) == ["notes"]
    assert page.get("/api/files").json["sources"] == []
    ShelfAddon.living.clear()


@pytest.mark.parametrize("name", ["veil", "addons", "upload"])
def test_names_of_veil_itself_are_taken(folders: Folders, name: str) -> None:
    class Imposter(NotesAddon):
        id = name

    with pytest.raises(ContractError):
        Application(folders, addons=[Imposter])


@pytest.mark.parametrize("addon", ADDONS, ids=lambda addon: addon.id)
def test_every_real_addon_can_be_switched(veil: Application, serve: Serve, addon: type[Addon]) -> None:
    """Also with open pages. No thread stays behind."""
    veil.owner.set(PASSWORD)
    page = serve(veil)
    page.login()
    for enabled in (False, True, False):
        answer = switch(page, addon.id, enabled)
        assert (addon.id in [item["id"] for item in answer["addons"]]) is enabled
    wait_for(lambda: not [job for job in veil.jobs.all() if job.state == RUNNING])
    assert addon.id not in veil.addons.addons
