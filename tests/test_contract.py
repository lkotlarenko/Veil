# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A new addon works without any change to the core or the web layer."""

from __future__ import annotations

import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import Serve
from tests.helpers import PASSWORD, Browser, finish
from veil.app import Application
from veil.core.capabilities import Capabilities
from veil.core.contract import Addon, AddonContext
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.job import FAILED, SUCCEEDED, Job, JobHandler
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.settings import Setting

PROGRAM = Path(sys.executable)


class Paper:
    """Receives an uploaded file and remembers what happened to it."""

    def __init__(self, name: str, length: int, seen: list[str]) -> None:
        self.name, self.length, self.seen, self.data = name, length, seen, b""

    def write(self, data: bytes) -> None:
        self.data += data

    def finish(self) -> Reply:
        return {"name": self.name, "length": self.length, "text": self.data.decode()}

    def close(self) -> None:
        self.seen.append(self.name)


class NotesAddon(Addon):
    """A small addon that uses every part of the contract."""

    id = "notes"
    name = "Notes"
    description = "A place for short notes."
    icon = "notebook"
    settings_schema = (
        Setting("greeting", "text", "Greeting", default="Hello"),
        Setting("token", "secret", "Access token"),
        Setting("folder", "folders", "Folder", default=(), maximum=1),
        Setting("pages", "number", "Pages", default=2, minimum=1, maximum=50, presets=(2, 5), unit="pages"),
    )
    capabilities = Capabilities(folders=("folder",), required_binaries=(PROGRAM.stem,))
    migrations = (("CREATE TABLE notes (text TEXT NOT NULL)",),)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "all", self.all),
            Route("POST", "add", self.add),
            Route("POST", "shout", self.shout),
            Route("GET", "file/{name}", self.file),
            Route("POST", "paper/{name}", upload=self.paper),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"shout": JobHandler(run=self._shout)}

    def paper(self, call: Call, length: int) -> Paper:
        return Paper(call.params["name"] + call.text("ending", 9), length, call.state)

    def new_state(self) -> list[str]:
        return []

    def all(self, call: Call) -> Reply:
        rows = self.context.database.read("SELECT text FROM notes")
        return {"notes": [row["text"] for row in rows], "mine": call.state}

    def add(self, call: Call) -> Reply:
        self.context.database.write("INSERT INTO notes VALUES (?)", call.text("text"))
        call.state.append(call.text("text"))
        return {}

    def shout(self, call: Call) -> Reply:
        return {"job": self.context.submit("shout", {"text": call.text("text")}, title="Shout").snapshot()}

    def _shout(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        code = "import sys; open('out.txt', 'w').write(sys.argv[1].upper())"
        self.context.run(job, PROGRAM, ["-c", code], [params["text"]], timeout=30)
        job.file = "out.txt"
        return {"greeting": self.context.settings.get("greeting")}

    def file(self, call: Call) -> Reply:
        return FileReply(Path(__file__), "text/plain", call.params["name"])


@pytest.fixture
def app(folders: Folders) -> Iterator[Application]:
    application = Application(folders, addons=[NotesAddon], announce=lambda code: None)
    application.owner.set(PASSWORD)
    application.start()
    yield application
    application.close()


@pytest.fixture
def notes(app: Application, serve: Serve) -> Browser:
    browser = serve(app)
    browser.login()
    return browser


def test_a_addon_gets_routes_settings_storage_and_a_state_per_browser(notes: Browser) -> None:
    assert notes.post("/api/addons/notes/add", {"text": "milk"}).status == 200
    other = Browser(notes.port)
    assert other.get("/api/addons/notes/all").status == 401
    other.login()
    assert other.get("/api/addons/notes/all").json["notes"] == ["milk"]
    assert other.get("/api/addons/notes/all").json["mine"] == []
    assert notes.get("/api/addons/notes/all").json["mine"] == ["milk"]
    assert notes.get("/api/addons/notes/file/a.txt").status == 200
    assert notes.get("/api/addons/notes/unknown").status == 404


def test_settings_are_shown_but_secrets_are_not(app: Application, notes: Browser) -> None:
    values = {"greeting": "Hi", "token": "very-secret"}
    assert notes.post("/api/settings", {"addon": "notes", "values": values}).status == 200
    reply = notes.get("/api/addons")
    (addon,) = reply.json["addons"]
    assert (addon["name"], addon["icon"], addon["values"]["greeting"]) == ("Notes", "notebook", "Hi")
    assert addon["values"]["token"] is True
    assert b"very-secret" not in reply.body
    assert app.addons.addons["notes"].context.settings.get("token") == "very-secret"
    for wrong in ({"unknown": 1}, {"greeting": 5}, {"folder": "/does/not/exist"}, {"folder": ["/media"]}):
        assert notes.post("/api/settings", {"addon": "notes", "values": wrong}).status == 400


def test_a_addon_runs_programs_in_jobs(app: Application, notes: Browser) -> None:
    job = notes.post("/api/addons/notes/shout", {"text": "hello; id"}).json["job"]
    done = finish(app.jobs, job["id"])
    assert (done.state, done.result) == (SUCCEEDED, {"greeting": "Hello"})
    assert notes.get(f"/api/jobs/{job['id']}/file").body == b"HELLO; ID"
    job = notes.post("/api/addons/notes/shout", {"text": "--option"}).json["job"]
    assert finish(app.jobs, job["id"]).state == FAILED


def test_an_addon_can_receive_files(notes: Browser) -> None:
    path, kind = "/api/addons/notes/paper/list?ending=.txt", {"Content-Type": "application/octet-stream"}
    reply = notes.send("POST", path, b"milk", dict(kind))
    assert (reply.status, reply.json["name"], reply.json["length"], reply.json["text"]) == (
        200,
        "list.txt",
        4,
        "milk",
    )
    assert notes.get("/api/addons/notes/all").json["mine"] == ["list.txt"], "closed once"
    for headers in (
        {"Origin": "https://evil.example"},
        {"X-Veil-CSRF": ""},
        {"Cookie": None},
        {"Content-Type": "text/plain"},
    ):
        assert notes.send("POST", path, b"milk", {**kind, **headers}).status in {401, 403, 415}
    assert notes.get(path).status in {404, 405}
    assert notes.get("/api/addons/notes/all").json["mine"] == ["list.txt"]


def test_an_addon_can_check_its_settings(app: Application, notes: Browser) -> None:
    def even(value: int) -> None:
        if value % 2:
            raise Problem("Choose an even number.")

    settings = app.addons.addons["notes"].context.settings
    settings.checks["pages"] = even
    (addon,) = notes.get("/api/addons").json["addons"]
    (pages,) = [setting for setting in addon["settings"] if setting["name"] == "pages"]
    assert (pages["presets"], pages["unit"]) == ([2, 5], "pages")
    reply = notes.post("/api/settings", {"addon": "notes", "values": {"pages": 5}})
    assert (reply.status, reply.json["error"], settings.get("pages")) == (400, "Choose an even number.", 2)
    assert notes.post("/api/settings", {"addon": "notes", "values": {"pages": 52}}).status == 400
    assert notes.post("/api/settings", {"addon": "notes", "values": {"pages": 8}}).status == 200
    assert settings.get("pages") == 8


def test_undeclared_access_is_refused(app: Application) -> None:
    context: AddonContext = app.addons.addons["notes"].context
    for action in (lambda: context.outbound, lambda: context.storage, lambda: context.folders("greeting"),
                   lambda: context.find_binary("ffmpeg")):  # fmt: skip
        with pytest.raises(ContractError):
            action()
    context.set_secret("x", "1")
    assert app.secrets.get("tool/notes/x") == "1", "secrets of addons are kept apart"


def test_invalid_addons_are_refused(folders: Folders) -> None:
    class NoIcon(NotesAddon):
        icon = ""

    class BadId(NotesAddon):
        id = "../x"

    class NoSetting(NotesAddon):
        capabilities = Capabilities(folders=("greeting",))

    class BadRoute(NotesAddon):
        @property
        def routes(self) -> Sequence[Route]:
            return (Route("GET", "../secret", self.all),)

    for addons in ([NoIcon], [BadId], [NoSetting], [NotesAddon, NotesAddon]):
        with pytest.raises(ContractError):
            Application(folders, addons=addons)
    # Only the addon itself knows its addresses, so a wrong one is found when somebody needs it.
    app = Application(folders, addons=[BadRoute])
    with pytest.raises(ContractError):
        app.addons.stands["notes"].wake()
    assert app.addons.stands["notes"].present is None and ("notes", "count") not in app.jobs._handlers
    app.close()
