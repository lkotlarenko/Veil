# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Addon Creator: designs become real addons, own code survives, and drafts are locked in like every other addon."""

from __future__ import annotations

import base64
import contextlib
import copy
import io
import json
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.community import allow, ask, manifest, package
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.household import invite
from tests.tools import needs_tools, use_tools
from veil.addons.creator.blueprints import BLUEPRINTS
from veil.addons.creator.design import check_design, flaws, read_design, texts_of, write_design
from veil.addons.creator.starts import STARTS, design_for
from veil.addons.creator.weaving import DESIGN, INDEX, first_files, needs, weave
from veil.app import Application
from veil.core.described import ContractError
from veil.core.errors import Problem
from veil.core.manifest import FILE

API = "/api/addons/creator"
TRY = "x--try"
ALL_STARTS = [name for name, *_ in (*STARTS, *BLUEPRINTS)]
BOOKS: dict[str, Any] = {
    "version": 1,
    "tables": [{"id": "books", "label": "Books", "fields": [{"id": "title", "label": "Title", "kind": "text", "needed": True}, {"id": "pages", "label": "Pages", "kind": "number"}]}],
    "pages": [{"id": "home", "title": "My books", "parts": [{"kind": "form", "table": "books"}, {"kind": "list", "table": "books", "title": "title"}]}],
}  # fmt: skip


@pytest.fixture
def allowed(veil: Application) -> Application:
    allow(veil)
    return veil


def begin(browser: Browser, start: str = "list", name: str = "My things") -> dict[str, Any]:
    answer = browser.post(f"{API}/new", {"start": start, "name": name, "author": "Ada"})
    assert answer.status == 200, answer.json
    return answer.json


def change(browser: Browser, project: dict[str, Any], path: str, /, **data: Any) -> dict[str, Any]:
    answer = browser.post(f"{API}/{path}", {"id": project["project"]["id"], "revision": project["project"]["revision"], **data})  # fmt: skip
    assert answer.status == 200, answer.json
    return answer.json


def post(browser: Browser, project: dict[str, Any], path: str, /, **data: Any) -> Any:
    return browser.post(f"{API}/{path}", {"id": project["project"]["id"], **data})


def run(steps: list[str]) -> sqlite3.Connection:
    database = sqlite3.connect(":memory:")
    for step in steps:
        database.executescript(step)
    return database


# --- Designs ---


@pytest.mark.parametrize("start", ALL_STARTS)
def test_every_beginning_is_a_finished_addon(allowed: Application, browser: Browser, start: str) -> None:
    project = begin(browser, start)
    found = post(browser, project, "check", icons=[icon for _, icon, *_ in (*STARTS, *BLUEPRINTS)]).json  # fmt: skip
    assert (found["wrong"], found["better"], found["flaws"]) == ([], [], [])
    assert found["untranslated"]["es"] > 0
    data = post(browser, project, "package").json
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(data["data"]))) as archive:
        names = archive.namelist()
    assert {FILE, "ui/index.js", "ui/design.js", "ui/builder.js", "ui/style.css", "locales/es.json", "locales/pt-BR.json"} <= set(names)  # fmt: skip


def test_a_design_survives_the_way_through_its_file() -> None:
    for start in ALL_STARTS:
        design = check_design(design_for(start, "Name"))
        assert read_design(write_design(design)) == design
    with pytest.raises(Problem, match="export default"):
        read_design("const x = 1;")
    with pytest.raises(Problem, match="line 4"):
        read_design('// Mine\nexport default {\n  "version": 1,\n  "pages": [run()]\n};\n')


def _broken(**changes: Any) -> dict[str, Any]:
    return {**copy.deepcopy(BOOKS), **changes}


@pytest.mark.parametrize(
    "design",
    [
        [], {}, _broken(version=2), _broken(pages=[]), _broken(surprise=1), _broken(pages=[{"id": "Home", "title": "x"}]),
        _broken(pages=[{"id": "home", "title": 5}]), _broken(pages=[{"id": "home", "title": "x"}] * 2),
        _broken(tables=[{"id": 'x" (a); DROP TABLE y; --', "label": "x", "fields": [{"id": "a", "label": "a", "kind": "text"}]}]),
        _broken(tables=[{"id": "x", "label": "x", "fields": []}]), _broken(tables=[{"id": "x", "label": "x", "fields": [{"id": "id", "label": "a", "kind": "text"}]}]),
        _broken(tables=[{"id": "x", "label": "x", "fields": [{"id": "a", "label": "a", "kind": "blob"}]}]),
        *(_broken(pages=[{"id": "home", "title": "x", "parts": [part]}]) for part in (
            "text", {"kind": "script"}, {"kind": "text", "html": "<b>"}, {"kind": "text", "text": ["a"]}, {"kind": "picture", "file": "../../secret"}, {"kind": "own", "run": "a()"},
            {"kind": "button", "actions": [{"do": "eval", "code": "1"}]}, {"kind": "button", "actions": [{"do": "say", "text": "a"}] * 13}, {"kind": "heading", "text": "x" * 1001},
            {"kind": "list", "table": "books", "filter": {"field": "title; --"}}, {"kind": "list", "table": "books", "search": "yes"}, {"kind": "button", "look": "blinking"},
            {"kind": "card", "parts": [{"kind": "card", "parts": [{"kind": "card", "parts": [{"kind": "card", "parts": [{"kind": "line"}]}]}]}]},
        )),
    ],
)  # fmt: skip
def test_strange_designs_are_refused(design: Any) -> None:
    with pytest.raises(Problem):
        check_design(design)


def test_the_builder_says_what_will_not_work() -> None:
    design = check_design({"version": 1, "tables": [], "pages": [{"id": "home", "title": "x", "parts": [
        {"kind": "card", "parts": [{"kind": "list", "table": "gone"}]}, {"kind": "button", "label": "Go", "actions": [{"do": "fetch", "url": "http://example.org", "into": "nobody"}]},
        {"kind": "picture", "file": "cat.png"},
    ]}]})  # fmt: skip
    found = [(flaw.part, flaw.text) for flaw in flaws(design, {})]
    assert ("0.0", "Choose a table.") in found
    assert sum(part == "1" for part, _ in found) == 2
    assert sum(part == "2" for part, _ in found) == 2


# --- From a design to files ---


def files_for(design: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**first_files("Books", "Ada", check_design(design), "star", ["es", "pt-BR"]), **changes}


def about(files: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(files[FILE])
    return found


def test_tables_grow_without_losing_anything() -> None:
    files = files_for(BOOKS)
    assert about(files)["migrations"] == ["database/1.sql"]
    design = copy.deepcopy(BOOKS)
    design["tables"][0]["fields"].append({"id": "read", "label": "Read", "kind": "switch"})
    # Nobody has the addon yet, so there is still only one step.
    free = weave(files, check_design(design))
    assert about(free)["migrations"] == ["database/1.sql"]
    assert '"read" INTEGER' in free["database/1.sql"]
    # Somebody may have it. The first step never changes again.
    design["tables"].append(
        {"id": "shops", "label": "Shops", "fields": [{"id": "name", "label": "Name", "kind": "text"}]}
    )
    fixed = weave(files, check_design(design), ["database/1.sql"])
    assert fixed["database/1.sql"] == files["database/1.sql"]
    assert about(fixed)["migrations"] == ["database/1.sql", "database/2.sql"]
    database = run([str(files["database/1.sql"])])
    database.execute("INSERT INTO books (made, title, pages) VALUES ('now', 'Dune', 412)")
    database.executescript(str(fixed["database/2.sql"]))
    assert database.execute("SELECT title, pages, read FROM books").fetchall() == [("Dune", 412.0, None)]
    database.execute("INSERT INTO shops (made, name) VALUES ('now', 'Corner')")
    # A field that is taken out of the design stays in the table, and may come back.
    less = weave(fixed, check_design(BOOKS), ["database/1.sql", "database/2.sql"])
    database.close()
    again = weave(less, check_design(design), ["database/1.sql", "database/2.sql"])
    assert about(again)["migrations"] == ["database/1.sql", "database/2.sql"]


def test_own_code_is_never_touched() -> None:
    files = files_for(BOOKS)
    data = about(files)
    data |= {"homepage": "https://example.org/books", "tips": ["Mine"], "settings_schema": [{"name": "size", "kind": "number", "label": "Size", "default": 1, "minimum": 1, "maximum": 9}]}  # fmt: skip
    data["permissions"]["badge"] = True
    files |= {FILE: json.dumps(data), INDEX: "// mine\n", "ui/sums.js": "export const two = 2;\n", "database/9.sql": "CREATE INDEX mine ON books (title);\n"}  # fmt: skip
    data["migrations"].append("database/9.sql")
    files[FILE] = json.dumps(data)
    design = copy.deepcopy(BOOKS)
    design["pages"][0]["title"] = "Another title"
    after = weave(files, check_design(design))
    for name in (INDEX, "ui/sums.js", "database/9.sql"):
        assert after[name] == files[name]
    now = about(after)
    assert {key: now[key] for key in ("homepage", "tips", "settings_schema")} == {key: data[key] for key in ("homepage", "tips", "settings_schema")}  # fmt: skip
    assert now["permissions"] == {"database": True, "badge": True}
    assert "database/9.sql" in now["migrations"]


def button(*actions: dict[str, Any]) -> dict[str, Any]:
    design = copy.deepcopy(BOOKS)
    design["pages"][0]["parts"].append({"kind": "button", "label": "Go", "actions": list(actions)})
    return check_design(design)


def test_permissions_follow_what_is_used() -> None:
    plain = check_design(BOOKS)
    full = button({"do": "fetch", "url": "https://api.example.org/a?q={x}", "into": ""}, {"do": "notify", "title": "Hi"}, {"do": "model", "text": "x"}, {"do": "card", "front": "a", "back": "b"})  # fmt: skip
    assert needs(plain) == {"database": True}
    assert needs(full) == {"database": True, "network": ["api.example.org"], "notifications": True, "language_models": True, "study_cards": True}  # fmt: skip
    files = weave(files_for(BOOKS), full)
    assert about(files)["permissions"] == needs(full)
    assert about(weave(files, plain))["permissions"] == {"database": True}
    # Own code still asks the website, and uses the model.
    files[INDEX] = "fetch('https://api.example.org/b'); host.models.choose();"
    assert about(weave(files, plain))["permissions"] == {"database": True, "network": ["api.example.org"], "language_models": True}  # fmt: skip
    # An address that is put together could be anywhere, so it gets nothing.
    assert "network" not in needs(button({"do": "fetch", "url": "https://{x}.example.org/"}))
    assert "network" not in needs(button({"do": "fetch", "url": "https://localhost/"}))
    assert "network" not in needs(button({"do": "fetch", "url": "https://127.0.0.1/"}))


def test_translations_stay_and_old_texts_go() -> None:
    files = files_for(BOOKS)
    words = json.loads(files["locales/es.json"])
    assert words["page"]["Delete"] == "Eliminar"
    words["page"] |= {"My books": "Mis libros", "Title": "Título", "Own": "Propio"}
    files["locales/es.json"] = json.dumps(words)
    design = copy.deepcopy(BOOKS)
    design["pages"][0]["title"] = "All books"
    after = json.loads(weave(files, check_design(design))["locales/es.json"])
    assert "My books" not in after["page"]
    assert (after["page"]["Title"], after["page"]["Own"]) == ("Título", "Propio")
    assert "All books" in texts_of(design)


# --- Projects ---


def test_a_project_goes_from_the_builder_to_the_code_and_back(browser: Browser) -> None:
    project = begin(browser)
    design = project["design"]
    design["pages"][0]["parts"].insert(0, {"kind": "heading", "text": "Hello"})
    project = change(browser, project, "design", design=design)
    assert project["design"]["pages"][0]["parts"][0] == {"kind": "heading", "text": "Hello"}
    text = project["files"][DESIGN].replace('"Hello"', '"From the code"')
    project = change(browser, project, "file", path=DESIGN, text=text)
    assert project["design"]["pages"][0]["parts"][0]["text"] == "From the code"
    # Code that is no plain design any more is kept, and the builder says why it cannot show it.
    project = change(browser, project, "file", path=DESIGN, text="export default make();")
    assert project["design"] is None
    assert "line 1" in project["design_problem"]
    assert project["files"][DESIGN] == "export default make();"


def test_two_devices_do_not_overwrite_each_other(browser: Browser) -> None:
    project = begin(browser)
    change(browser, project, "file", path="ui/a.js", text="1")
    late = post(browser, project, "file", revision=project["project"]["revision"], path="ui/b.js", text="2")
    assert (late.status, late.json["code"]) == (409, "changed")


@pytest.mark.parametrize("path", ["../x.js", "/x.js", "ui/../../x.js", "C:\\x.js", "ui//x.js", "", "ui/x.js/", "ui/\u202ex.js", "ui/x.exe", 5])  # fmt: skip
def test_strange_file_names_are_refused(browser: Browser, path: Any) -> None:
    project = begin(browser)
    assert post(browser, project, "file", revision=project["project"]["revision"], path=path, text="x").status == 400  # fmt: skip


def test_the_description_is_changed_field_by_field(browser: Browser) -> None:
    project = change(browser, begin(browser), "about", facts={"name": "Reader", "tips": ["One"], "version": "1.2.0", "permissions": {"database": True, "calendar_feeds": True}})  # fmt: skip
    assert (project["project"]["name"], project["project"]["version"], project["about"]["tips"]) == ("Reader", "1.2.0", ["One"])  # fmt: skip
    assert post(browser, project, "about", revision=project["project"]["revision"], facts={"entry_backend": "x"}).status == 400  # fmt: skip


def test_a_package_can_be_opened_again(allowed: Application, browser: Browser, tmp_path: Path) -> None:
    project = begin(browser)
    first = post(browser, project, "package").json
    ref = _send(browser, first["name"], base64.b64decode(first["data"]))
    again = browser.post(f"{API}/open", {"ref": ref}).json
    assert again["design"] == project["design"]
    assert again["locked"] == ["database/1.sql"]
    bad = _send(browser, "x.veiladdon", b"PK no")
    assert browser.post(f"{API}/open", {"ref": bad}).status == 400
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("../veil-addon.json", "{}")
    assert browser.post(f"{API}/open", {"ref": _send(browser, "y.veiladdon", evil.getvalue())}).status == 400


def _send(browser: Browser, name: str, data: bytes) -> str:
    reply = browser.send("POST", "/api/files/upload", data, {"Content-Type": "application/octet-stream", "X-Veil-Name": name})  # fmt: skip
    return str(reply.json["file"]["ref"])


def test_what_is_out_is_never_changed_again(allowed: Application, browser: Browser) -> None:
    project = begin(browser)
    assert post(browser, project, "package").status == 200
    design = project["design"]
    design["tables"][0]["fields"].append({"id": "price", "label": "Price", "kind": "number"})
    after = change(browser, project, "design", design=design)
    assert after["files"]["database/1.sql"] == project["files"]["database/1.sql"]
    assert 'ADD COLUMN "price" REAL' in after["files"]["database/2.sql"]


def test_mistakes_are_found_with_their_line(allowed: Application, browser: Browser) -> None:
    project = begin(browser)
    project = change(browser, project, "file", path="ui/index.js", text="const a = 1;\neval('a');\nexport default () => {};\n")  # fmt: skip
    project = change(
        browser, project, "file", path="locales/es.json", text='{\n "page": {\n  "a": "b",,\n }}'
    )
    found = post(browser, project, "check", icons=[]).json
    assert [(item["file"], item["line"]) for item in found["wrong"]] == [("locales/es.json", 3)]
    project = change(browser, project, "file", path="locales/es.json", text="{}")
    found = post(browser, project, "check", icons=[]).json
    assert ("ui/index.js", 2) in [(item["file"], item["line"]) for item in found["better"]]
    project = change(browser, project, "file", path="database/1.sql", text="CREATE TABLE oh no;")
    found = post(browser, project, "check", icons=[]).json
    assert found["wrong"]
    assert post(browser, project, "package").status == 400


# --- Trying a draft ---


def test_a_draft_runs_like_an_addon_by_somebody_else(allowed: Application, browser: Browser) -> None:
    project = begin(browser)
    addon = post(browser, project, "try").json["addon"]
    assert addon["id"] == TRY
    # It is in no list, so nobody finds it, and no other addon hears of it.
    assert TRY not in [item["id"] for item in browser.get("/api/addons").json["addons"]]
    assert TRY not in json.dumps(browser.get("/api/community").json)
    page = browser.get(f"/guests/{addon['frame']['token']}/")
    assert "sandbox allow-scripts" in page.headers["content-security-policy"]
    assert "connect-src 'none'" in page.headers["content-security-policy"]
    made = ask(browser, TRY, "ask", service="db.run", given={"statements": [["INSERT INTO things (made, title) VALUES (?, ?)", ["now", "Tea"]]]})  # fmt: skip
    assert "answer" in made, made
    rows = ask(
        browser, TRY, "ask", service="db.run", given={"statements": [["SELECT title FROM things", []]]}
    )
    assert "Tea" in json.dumps(rows)
    # The same tables go on, and what it saved is gone when somebody empties it.
    post(browser, project, "try")
    assert "Tea" in json.dumps(ask(browser, TRY, "ask", service="db.run", given={"statements": [["SELECT title FROM things", []]]}))  # fmt: skip
    browser.post(f"{API}/stop", {})
    assert browser.get(f"/guests/{addon['frame']['token']}/").status == 404
    post(browser, project, "try")
    assert "Tea" not in json.dumps(ask(browser, TRY, "ask", service="db.run", given={"statements": [["SELECT title FROM things", []]]}))  # fmt: skip


def test_a_draft_has_only_the_permissions_that_somebody_confirmed(
    allowed: Application, browser: Browser, web: FakeWeb
) -> None:
    web.pages["api.dictionaryapi.dev/x"] = Answer(body=b"{}")
    web.pages["evil.example/x"] = Answer(body=b"{}")
    project = begin(browser, "website")
    refused = post(browser, project, "try")
    assert (refused.status, refused.json["code"]) == (409, "ask")
    trust = post(browser, project, "check", icons=[]).json["addon"]["trust"]
    assert post(browser, project, "try", agreed=trust).status == 200
    assert ask(browser, TRY, "ask", service="fetch", given={"url": "https://evil.example/x"}).get("error")
    assert ask(browser, TRY, "ask", service="models.chosen", given={}).get("error")
    # One more website is a new question.
    more = project["about"]["permissions"] | {"network": ["api.dictionaryapi.dev", "evil.example"]}
    change(browser, project, "about", facts={"permissions": more})
    assert post(browser, project, "try", agreed=trust).status == 409


def test_nothing_runs_before_the_owner_allows_addons_by_others(veil: Application, browser: Browser) -> None:
    project = begin(browser)
    assert post(browser, project, "check", icons=[]).json["wrong"] == []
    refused = post(browser, project, "try")
    assert (refused.status, refused.json["code"]) == (403, "not_allowed")
    assert not veil.addons.drafts


def test_a_draft_cannot_pretend_to_be_something_else(allowed: Application, browser: Browser) -> None:
    project = begin(browser)
    for wrong in ({"id": "gallery"}, {"name": "Gallery"}, {"permissions": {"make_addons": True}}, {"permissions": {"shared_folders": True}}):  # fmt: skip
        now = change(browser, project, "about", facts=wrong)
        assert post(browser, now, "check", icons=[]).json["wrong"], wrong
        assert post(browser, now, "try").status in {400, 409}, wrong
        project = change(browser, now, "file", path=FILE, text=project["files"][FILE])


def test_drafts_leave_nothing_behind_after_a_restart(allowed: Application, browser: Browser) -> None:
    project = begin(browser)
    post(browser, project, "try")
    ask(browser, TRY, "ask", service="db.run", given={"statements": [["INSERT INTO things (made, title) VALUES ('a', 'b')", []]]})  # fmt: skip
    guests = allowed.household.owner.guests
    assert guests.draft_of(TRY)
    guests.clean_up()
    assert not guests.draft_of(TRY)
    assert TRY not in json.dumps(
        [vars(item) if hasattr(item, "__dict__") else str(item) for item in guests.kept()]
    )


@needs_tools
def test_the_program_of_a_draft_is_locked_in(allowed: Application, browser: Browser) -> None:
    use_tools(allowed)
    project = begin(browser)
    design = project["design"]
    design["pages"][0]["parts"].append({"kind": "button", "label": "Ask", "actions": [{"do": "program", "run": "hello", "into": ""}]})  # fmt: skip
    project = change(browser, project, "design", design=design)
    assert project["about"]["entry_backend"] == "backend.js"
    code = project["files"]["backend.js"].replace("async hello(", "async steal() { return Deno.readTextFileSync('/etc/hostname'); },\n    async reach() { return (await fetch('https://example.org')).status; },\n    async hello(")  # fmt: skip
    project = change(browser, project, "file", path="backend.js", text=code)
    trust = post(browser, project, "check", icons=[]).json["addon"]["trust"]
    answer = post(browser, project, "try", agreed=trust)
    assert answer.status == 200, answer.json
    assert "2 fields" in json.dumps(ask(browser, TRY, "run", name="hello", data={"a": 1, "b": 2}))
    for name in ("steal", "reach"):
        assert ask(browser, TRY, "run", name=name, data={}).get("error"), name


# --- Giving it away ---


def test_a_finished_addon_installs_like_any_other_file(allowed: Application, browser: Browser) -> None:
    project = begin(browser, name="Shelf")
    made = post(browser, project, "package").json
    ref = _send(browser, made["name"], base64.b64decode(made["data"]))
    facts = browser.post("/api/community/file", {"ref": ref}).json["addon"]
    assert facts["sha256"] == made["facts"]["sha256"]
    job = browser.post("/api/community/file/install", {"ref": ref, "sha256": facts["sha256"]}).json["job"]
    assert finish(allowed.jobs, job["id"]).state == "succeeded"
    assert "x-shelf" in allowed.addons.stands


def test_the_entry_for_the_community_list_is_written(allowed: Application, browser: Browser) -> None:
    project = change(browser, begin(browser, name="Shelf"), "about", facts={"homepage": "https://github.com/ada/shelf"})  # fmt: skip
    made = post(
        browser, project, "entry", address="https://github.com/ada/shelf/raw/main/shelf-1.0.0.veiladdon"
    ).json
    entry = json.loads(made["text"])
    assert (made["name"], entry["id"], len(entry["sha256"])) == ("shelf.json", "shelf", 64)
    assert entry["sha256"] == post(browser, project, "package").json["facts"]["sha256"]


def test_a_strange_package_is_only_read(allowed: Application, browser: Browser) -> None:
    """Somebody opens the file of a stranger. It is shown as code, and nothing of it starts."""
    data = package(manifest(permissions={"network": ["evil.example"]}), {"ui/index.js": "fetch('https://evil.example')"})  # fmt: skip
    project = browser.post(f"{API}/open", {"ref": _send(browser, "z.veiladdon", data)}).json
    assert project["design"] is None
    assert not allowed.addons.drafts
    assert post(browser, project, "try").status == 409


def test_another_project_never_finds_what_the_last_one_saved(allowed: Application, browser: Browser) -> None:
    first, second = begin(browser, name="First"), begin(browser, name="Second")
    post(browser, first, "try")
    ask(browser, TRY, "ask", service="db.run", given={"statements": [["INSERT INTO things (made, title) VALUES ('a', 'Secret')", []]]})  # fmt: skip
    look = {"statements": [["SELECT title FROM things", []]]}
    assert "Secret" in json.dumps(ask(browser, TRY, "ask", service="db.run", given=look))
    post(browser, second, "try")
    assert "Secret" not in json.dumps(ask(browser, TRY, "ask", service="db.run", given=look))


def test_only_the_creator_gets_the_workshop(allowed: Application) -> None:
    addons = allowed.addons.addons
    with pytest.raises(ContractError):
        _ = addons["gallery"].context.workshop
    assert addons["creator"].context.workshop.allowed


# --- What the builder can do since SDK 3.2 ---


def test_formulas_are_checked_and_never_saved() -> None:
    fields = [
        {"id": "price", "label": "Price", "kind": "number"},
        {"id": "day", "label": "Day", "kind": "date"},
    ]

    def made(formula: str) -> dict[str, Any]:
        whole = [*fields, {"id": "sum", "label": "Sum", "kind": "formula", "formula": formula}]
        return check_design({"version": 1, "tables": [{"id": "x", "label": "X", "fields": whole}], "pages": [{"id": "home", "title": "x"}]})  # fmt: skip

    for right in ("price * 2", "-price", "round(price / (3 - 1), 2)", "days(day, today)", "max(price, 1, 2)", "1.5"):  # fmt: skip
        assert flaws(made(right), {}) == [], right
    for wrong in ("", "price *", "(price", "price 2", "cost + 1", "alert(price)", "price; drop", "round()", "min(1)", "words(price)", "sum + 1", "(" * 30 + "1" + ")" * 30):  # fmt: skip
        assert flaws(made(wrong), {}), wrong
    with pytest.raises(Problem):
        made("1" * 501)
    steps = [text for name, text in first_files("X", "Ada", made("price * 2"), "file", ()).items() if name.endswith(".sql")]  # fmt: skip
    with contextlib.closing(run([str(step) for step in steps])) as database:
        columns = [row[1] for row in database.execute("PRAGMA table_info(x)")]
    assert columns == ["id", "made", "price", "day"]
    with pytest.raises(Problem):  # Something has to be there that can be saved.
        check_design({"version": 1, "tables": [{"id": "x", "label": "X", "fields": [{"id": "a", "label": "A", "kind": "formula", "formula": "1"}]}], "pages": [{"id": "home", "title": "x"}]})  # fmt: skip


def test_speaking_and_feeds_ask_for_their_permissions() -> None:
    def wanted(*parts: dict[str, Any]) -> dict[str, Any]:
        return needs(check_design({**copy.deepcopy(BOOKS), "pages": [{"id": "home", "title": "x", "parts": list(parts)}]}))  # fmt: skip

    assert "voice_input" not in wanted({"kind": "input", "name": "a", "label": "A", "input": "text"})
    assert wanted({"kind": "input", "name": "a", "label": "A", "input": "text", "speech": True})["voice_input"] is True  # fmt: skip
    assert wanted({"kind": "list", "table": "books", "search": True, "speech": True})["voice_input"] is True
    assert "voice_input" not in wanted({"kind": "list", "table": "books", "speech": True})
    load = {"do": "load", "url": "https://feed.example/x", "table": "books", "entry": {"title": "title"}}
    assert wanted({"kind": "button", "label": "Load", "actions": [load]})["network"] == ["feed.example"]


def test_rules_and_new_parts_say_what_is_missing() -> None:
    def found(part: dict[str, Any]) -> list[str]:
        design = {**copy.deepcopy(BOOKS), "pages": [{"id": "home", "title": "x", "parts": [part]}]}
        return [flaw.text for flaw in flaws(check_design(design), {})]

    assert found({"kind": "line", "when": {"name": "nobody", "how": "filled"}})
    assert found({"kind": "line", "when": {"table": "gone", "how": "empty"}})
    assert not found({"kind": "line", "when": {"table": "books", "how": "empty"}})
    assert found({"kind": "calendar", "table": "books", "day": "title"})
    assert found({"kind": "quiz", "table": "books", "front": "title"})
    assert found({"kind": "number", "label": "x", "table": "books", "of": "streak", "field": "title"})
    assert found({"kind": "result", "label": "x", "formula": "unknown + 1"})
    assert found({"kind": "list", "table": "books", "filters": ["gone"]})
    with pytest.raises(Problem):
        found({"kind": "line", "when": {"name": "a", "run": "steal()"}})


# --- Addons that are like one of Veil ---

# Everything that an addon of Veil may do, and nobody else.
OWN_RIGHTS = {"shared_folders", "make_addons", "household", "language_models_own", "servers"}


@pytest.mark.parametrize("start", [name for name, *_ in BLUEPRINTS])
def test_an_addon_like_one_of_veil_is_locked_in_like_every_other(
    allowed: Application, browser: Browser, start: str
) -> None:
    usual = next(usual for name, *_, usual in BLUEPRINTS if name == start)
    project = begin(browser, start, usual)
    about, own = project["about"], start.removeprefix("like-")
    assert about["id"] != own and about["id"] not in allowed.addons.addons
    assert not OWN_RIGHTS & set(about["permissions"])
    for name, content in project["files"].items():
        # Nothing of Veil is in it, and nothing runs that the sandbox would stop.
        assert "veil/addons" not in str(content) and "eval(" not in str(content), name
    checked = post(browser, project, "check", icons=[]).json
    answer = post(browser, project, "try", agreed=checked["addon"]["trust"])
    assert answer.status == 200, answer.json
    frame = browser.get(f"/guests/{answer.json['addon']['frame']['token']}/")
    assert "sandbox allow-scripts" in frame.headers["content-security-policy"]
    assert "connect-src 'none'" in frame.headers["content-security-policy"]
    # Its database is empty and its own. What the real addon keeps has other tables in another file.
    rights = set(about["permissions"])
    if "database" in rights:
        given = {"statements": [["SELECT name FROM sqlite_master WHERE type = 'table'", []]]}
        tables = {row["name"] for row in ask(browser, TRY, "ask", service="db.run", given=given)["answer"][0]["rows"]}  # fmt: skip
        assert tables == {table["id"] for table in project["design"]["tables"]}
        assert not any(table.startswith(f"{own}_") for table in tables)
    # What it did not ask for stays closed.
    refused: dict[str, tuple[str, Any]] = {"network": ("fetch", {"url": "https://example.org/"}), "language_models": ("models.chosen", {}), "input_files": ("files.read", {"ref": "x"}),
               "database": ("db.run", {"statements": [["SELECT 1", []]]}), "storage": ("store.all", {}), "folders": ("folders.list", {}), "calendar": ("calendar.sources", {})}  # fmt: skip
    for right, (service, given) in refused.items():
        if right not in rights:
            assert ask(browser, TRY, "ask", service=service, given=given).get("error"), service


def test_an_addon_cannot_take_the_name_of_the_tool_that_it_is_like(
    allowed: Application, browser: Browser
) -> None:
    project = begin(browser, "like-notes", "Notes")
    assert post(browser, project, "check", icons=[]).json["wrong"]
    assert post(browser, project, "try").status == 400


def test_two_people_never_see_what_the_other_one_keeps(allowed: Application, browser: Browser) -> None:
    """Also a remixed addon has one database for each person, and a draft belongs to whoever tries it."""
    anna = invite(allowed, browser, "Anna")
    add = {"statements": [["INSERT INTO notes (made, title) VALUES ('a', ?)", ["Secret of the owner"]]]}
    look = {"statements": [["SELECT title FROM notes", []]]}
    project = begin(browser, "like-notes", "My notes")
    trust = post(browser, project, "check", icons=[]).json["addon"]["trust"]
    assert post(browser, project, "try", agreed=trust).status == 200
    assert "answer" in ask(browser, TRY, "ask", service="db.run", given=add)
    # Anna sees neither what the draft saved nor the project.
    assert "Secret" not in json.dumps(ask(anna.browser, TRY, "ask", service="db.run", given=look))
    assert anna.browser.get(f"{API}/project?id={project['project']['id']}").status in {403, 404}
    # Installed for both, each of them has own entries.
    made = post(browser, project, "package").json
    ref = _send(browser, made["name"], base64.b64decode(made["data"]))
    facts = browser.post("/api/community/file", {"ref": ref}).json["addon"]
    job = browser.post("/api/community/file/install", {"ref": ref, "sha256": facts["sha256"]}).json["job"]
    assert finish(allowed.jobs, job["id"]).state == "succeeded"
    assert "answer" in ask(browser, "x-my-notes", "ask", service="db.run", given=add)
    found = json.dumps(ask(anna.browser, "x-my-notes", "ask", service="db.run", given=look))
    assert "Secret" not in found
