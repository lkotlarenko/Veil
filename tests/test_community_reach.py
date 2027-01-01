# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people reach with the third version of the SDK, and everything that stays closed to them."""

from __future__ import annotations

import base64
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.community import Repository, allow, ask, install, manifest
from tests.helpers import Answer, Browser, FakeWeb, finish
from tests.speaking import Mouth, open_mouth, says
from tests.tools import needs_tools, use_tools
from veil.app import Application
from veil.core.link_finders import LinkFinders, LinkSource
from veil.core.manifest import ManifestError, check_manifest, needed_version

TOOL = {"name": "look_up", "title": "Look around", "description": "Looks.", "inputs": {"word": {"type": "string", "text": "What to look for"}}}  # fmt: skip
NEW = {
    "language_models": True, "agent_tools": True, "calendar_feeds": True, "other_measures": True, "captions": True, "tools": True,
    "speech": True, "read_text": True, "voice_input": True, "own_times": True, "folders": ["places"], "library": True, "input_files": True,
    "network": ["media.example"], "resolve_links": ["media.example"],
}  # fmt: skip
FIELDS: dict[str, Any] = {
    "sdk_version": 3, "entry_backend": "backend.js", "tools": [TOOL],
    "settings_schema": [{"name": "places", "kind": "folders", "label": "Places"}],
}  # fmt: skip
PROGRAM = """
export default {
  routes: {
    async models(data, veil) { return veil.models.chosen(); },
    async early(data, veil) { await veil.wakeAt(Date.now() / 1000 + 5); },
    async later(data, veil) { await veil.wakeAt(new Date(Date.now() + 3600e3)); },
    async settings(data, veil) { return veil.settings; },
    async steal(data, veil) { return (await veil.fetch('https://evil.example/take')).status; },
    async askNow(data, veil) { return veil.models.ask(data); },
  },
  tasks: {
    async ask(data, veil) { return veil.models.ask(data); },
    async wake(data, veil) { await veil.store.set('woke', true); },
  },
  tools: {
    async look_up({ word }) { return { text: `Found ${word}`, title: 'A look', path: 'found/1' }; },
  },
  links: {
    async find({ url }) { return [{ url: 'https://files.media.example/film.mp4', name: 'Film.mp4' }, { url: 'http://127.0.0.1/secret' }, { url: 5 }, null]; },
  },
};
"""


@pytest.fixture
def shop(veil: Application, web: FakeWeb) -> Repository:
    allow(veil)
    return Repository(web)


@pytest.fixture
def able(shop: Repository, veil: Application) -> str:
    shop.offer(manifest(permissions=NEW, **FIELDS), {"backend.js": PROGRAM})
    return install(veil)


@pytest.fixture
def mouth(veil: Application) -> Iterator[Mouth]:
    with open_mouth() as found:
        yield found


def service(browser: Browser, addon_id: str, name: str, /, **given: Any) -> Any:
    return ask(browser, addon_id, "ask", service=name, given=given)


# --- The description ---


@pytest.mark.parametrize("name", ["language_models", "agent_tools", "calendar_feeds", "other_measures", "captions", "folders", "tools", "resolve_links", "speech", "read_text", "voice_input", "own_times"])  # fmt: skip
def test_older_rules_do_not_know_the_new_permissions(name: str) -> None:
    for version in (1, 2):
        with pytest.raises(ManifestError, match="Use sdk_version 3"):
            check_manifest(manifest(sdk_version=version, permissions={name: NEW[name]}))


def test_the_oldest_version_that_fits() -> None:
    assert needed_version(manifest()) == 1
    assert needed_version(manifest(permissions={"search": True})) == 2
    assert needed_version(manifest(permissions={"search": True, "speech": True})) == 3
    assert needed_version(manifest(accepts_links={"action": "Take"})) == 3


@pytest.mark.parametrize("changes", [
    {"tools": []}, {"tools": [{**TOOL, "name": "Look"}]}, {"tools": [TOOL, TOOL]}, {"tools": [{**TOOL, "title": ""}]},
    {"tools": [{**TOOL, "schema": {"$ref": "file:///etc/passwd"}}]}, {"tools": [{**TOOL, "inputs": {"a": {"type": "object", "text": "x"}}}]},
    {"tools": [{**TOOL, "inputs": {"a": {"type": "string"}}}]}, {"tools": [{**TOOL, "changes": "no"}]}, {"entry_backend": ""},
    {"settings_schema": []}, {"settings_schema": [{"name": "other", "kind": "folders", "label": "Other"}]},
    {"permissions": {**NEW, "resolve_links": ["other.example"]}}, {"permissions": {**NEW, "network": ["*"], "resolve_links": ["*"]}},
    {"permissions": {**NEW, "link_finders": True}}, {"permissions": {**NEW, "web_search": True}}, {"permissions": {**NEW, "own_servers": True}}, {"permissions": {**NEW, "shared_folders": True}},
])  # fmt: skip
def test_wrong_descriptions_are_refused(changes: dict[str, Any]) -> None:
    check_manifest(manifest(permissions=NEW, **FIELDS))
    with pytest.raises(ManifestError):
        check_manifest(manifest(**{"permissions": NEW, **FIELDS, **changes}))


# --- Without permission ---


NAMES = ("models.chosen", "models.ask", "folders.list", "folders.read", "folders.keep", "captions.of", "calendar.sources", "calendar.read",
         "statistics.sources", "statistics.read", "speech.options", "speech.write", "texts.languages", "texts.read", "tools.list", "wake")  # fmt: skip


def test_without_permission_nothing_new_works(shop: Repository, veil: Application, browser: Browser) -> None:
    shop.offer(manifest())
    addon_id = install(veil)
    for name in NAMES:
        reply = browser.post(f"/api/addons/{addon_id}/ask", {"service": name, "given": {}})
        assert reply.status == 403 and "no permission" in reply.json["error"], name
    for path in ("think", "tool", "models", "models/forget"):
        assert browser.post(f"/api/addons/{addon_id}/{path}", {}).status == 404
    for path in ("models", "folder/abc"):
        assert browser.get(f"/api/addons/{addon_id}/{path}").status == 404


# --- Language models ---


def test_a_model_has_to_be_chosen_first(able: str, browser: Browser, veil: Application, mouth: Mouth) -> None:
    model = f"service:{mouth.connect(veil, key='very-secret')}/small"
    question = {"model": model, "turns": [{"role": "person", "text": "Hello?"}]}
    assert service(browser, able, "models.chosen")["answer"] == []
    assert browser.post(f"/api/addons/{able}/think", question).status == 403
    assert not mouth.asked
    chosen = ask(browser, able, "models", model=model)
    assert chosen["id"] == model and set(chosen) <= {"ok", "id", "name", "where", "sees"}
    mouth.answers = lambda asked: says("It ", "works.")
    job = finish(veil.jobs, ask(browser, able, "think", **question, stream="a")["job"]["id"])
    assert job.result["answer"]["text"] == "It works."
    assert "very-secret" not in str(service(browser, able, "models.chosen")) + str(job.result)
    ask(browser, able, "models/forget", model=model)
    assert browser.post(f"/api/addons/{able}/think", question).status == 403


def test_a_service_with_another_address_needs_a_new_answer(able: str, browser: Browser, veil: Application, mouth: Mouth) -> None:  # fmt: skip
    model = f"service:{mouth.connect(veil)}/small"
    ask(browser, able, "models", model=model)
    veil.database.write("UPDATE community_models SET goal = 'service:x@somewhere.else'")
    assert service(browser, able, "models.chosen")["answer"] == []
    assert browser.post(f"/api/addons/{able}/think", {"model": model, "turns": [{"role": "person", "text": "a"}]}).status == 403  # fmt: skip


@pytest.mark.parametrize("turns", [None, [], [{"role": "tool", "text": "a"}], [{"role": "person", "text": 5}], ["a"], [{"role": "person", "text": "a", "pictures": ["x"]}]])  # fmt: skip
def test_strange_questions_are_refused(
    able: str, browser: Browser, veil: Application, mouth: Mouth, turns: Any
) -> None:
    model = f"service:{mouth.connect(veil)}/small"
    ask(browser, able, "models", model=model)
    job = finish(veil.jobs, ask(browser, able, "think", model=model, turns=turns)["job"]["id"])
    assert job.state == "failed" and not mouth.asked


@needs_tools
def test_a_program_can_ask_the_chosen_model(
    able: str, browser: Browser, veil: Application, mouth: Mouth
) -> None:
    use_tools(veil)
    model = f"service:{mouth.connect(veil)}/small"
    question = {"model": model, "turns": [{"role": "person", "text": "Hi"}]}
    job = finish(veil.jobs, ask(browser, able, "task", name="ask", data=question)["job"]["id"])
    assert job.state == "failed" and not mouth.asked
    ask(browser, able, "models", model=model)
    assert ask(browser, able, "run", name="models")["result"][0]["id"] == model
    job = finish(veil.jobs, ask(browser, able, "task", name="ask", data=question)["job"]["id"])
    assert job.result["answer"]["text"] == "Hello there."
    assert (
        "task" in browser.post(f"/api/addons/{able}/run", {"name": "askNow", "data": question}).json["error"]
    )


# --- Tools of others, and for others ---


def test_it_sees_no_private_tools_and_uses_none_by_itself(
    able: str, browser: Browser, veil: Application
) -> None:
    found = {one["name"] for one in service(browser, able, "tools.list")["answer"]}
    assert "notes_create" in found
    assert not [name for name in found if name.startswith(("meds", "health", "finances", "x_"))]
    # Only the page of Veil has a way to use one, and the frame cannot name it.
    assert browser.post(f"/api/addons/{able}/ask", {"service": "tools.use", "given": {}}).status == 400
    assert (
        browser.post(f"/api/addons/{able}/tool", {"name": "health_overview", "arguments": {}}).status == 404
    )
    job = finish(veil.jobs, ask(browser, able, "tool", name="notes_create", arguments={"title": "From outside", "text": "a"})["job"]["id"])  # fmt: skip
    assert job.state == "succeeded", job.error
    job = finish(
        veil.jobs, ask(browser, able, "tool", name="notes_create", arguments={"nonsense": 1})["job"]["id"]
    )
    assert job.state == "failed"


@needs_tools
def test_its_own_tools_always_ask(able: str, browser: Browser, veil: Application) -> None:
    use_tools(veil)
    source = next(one for one in veil.addons.tools.sources() if one.id == able)
    assert source.off and not source.private
    known = veil.addons.tools.chosen([able])["x_hello_look_up"]
    assert known.tool.always_ask and not known.tool.only_reads
    job = veil.jobs.get(ask(browser, able, "task", name="wake")["job"]["id"])
    assert job is not None
    answer = veil.addons.tools.use(job, known, {"word": "home"})
    assert (answer.text, answer.title, answer.path) == ("Found home", "A look", f"{able}/found/1")
    finish(veil.jobs, job.id)


# --- Folders ---


@pytest.fixture
def places(able: str, veil: Application, tmp_path: Path) -> Path:
    folder = tmp_path / "places"
    (folder / "inside").mkdir(parents=True)
    (folder / "a.txt").write_text("Hello")
    (folder / "inside" / "b.txt").write_text("There")
    (folder / ".hidden.txt").write_text("no")
    (folder / "program.xyz").write_text("no")
    (tmp_path / "secret.txt").write_text("secret")
    try:
        (folder / "link.txt").symlink_to(tmp_path / "secret.txt")
    except OSError:
        pass  # Windows only lets some people make links.
    veil.addons.addons[able].context.settings.set("places", [str(folder)])
    return folder


def test_folders_are_read_without_their_path(able: str, places: Path, browser: Browser) -> None:
    (root,) = service(browser, able, "folders.list")["answer"]["folders"]
    found = service(browser, able, "folders.list", folder=root["id"])["answer"]
    assert [one["name"] for one in found["files"]] == ["a.txt"] and [one["name"] for one in found["folders"]] == ["inside"]  # fmt: skip
    assert str(places) not in str(found) + str(root)
    file = found["files"][0]["file"]
    assert base64.b64decode(service(browser, able, "folders.read", file=file)["answer"]["body"]) == b"Hello"
    assert service(browser, able, "folders.keep", file=file)["answer"]["name"] == "a.txt"
    inside = service(browser, able, "folders.list", folder=found["folders"][0]["id"])["answer"]
    assert browser.get(f"/api/addons/{able}/folder/{inside['files'][0]['file']}").body == b"There"


def test_a_folder_that_was_taken_away_is_gone_at_once(able: str, places: Path, browser: Browser, veil: Application) -> None:  # fmt: skip
    (root,) = service(browser, able, "folders.list")["answer"]["folders"]
    file = service(browser, able, "folders.list", folder=root["id"])["answer"]["files"][0]["file"]
    for wrong in ("../secret.txt", str(places / "a.txt"), "0" * 32, 5, None):
        assert browser.post(f"/api/addons/{able}/ask", {"service": "folders.read", "given": {"file": wrong}}).status == 404  # fmt: skip
    (places / "a.txt").unlink()
    (places / "a.txt").mkdir()
    assert (
        browser.post(f"/api/addons/{able}/ask", {"service": "folders.read", "given": {"file": file}}).status
        == 404
    )
    veil.addons.addons[able].context.settings.set("places", [])
    assert service(browser, able, "folders.list")["answer"]["folders"] == []
    assert browser.post(f"/api/addons/{able}/ask", {"service": "folders.list", "given": {"folder": root["id"]}}).status == 403  # fmt: skip


@needs_tools
def test_a_program_only_learns_that_there_is_a_folder(able: str, places: Path, browser: Browser, veil: Application) -> None:  # fmt: skip
    use_tools(veil)
    assert ask(browser, able, "run", name="settings")["result"] == {"places": True}


# --- What the rest of Veil knows ---


def test_dates_and_numbers_of_others(able: str, browser: Browser, veil: Application) -> None:
    feeds = service(browser, able, "calendar.sources")["answer"]
    assert {"notes"} <= {feed["source"] for feed in feeds}
    found = service(browser, able, "calendar.read", source="notes", feed=next(feed["feed"] for feed in feeds if feed["source"] == "notes"), first="2027-01-01", last="2027-01-31")["answer"]  # fmt: skip
    assert found == {"items": [], "more": False, "failed": False}
    assert browser.post(f"/api/addons/{able}/ask", {"service": "calendar.read", "given": {"source": "notes", "feed": "a", "first": "2000-01-01", "last": "2027-01-01"}}).status == 400  # fmt: skip
    offered = service(browser, able, "statistics.sources")["answer"]
    assert not [one for one in offered if one["source"] in {"finances", "meds", "health"}]
    closed = [(source, measure.id) for source in ("finances", "meds", "health") for measure in veil.own.addons.measures.of(source) if not measure.private]  # fmt: skip
    assert closed
    for source, measure in closed:
        assert service(browser, able, "statistics.read", source=source, measure=measure)["answer"] is None, (
            source
        )


def test_captions_of_its_own_files_only(able: str, browser: Browser, veil: Application, serve: Any) -> None:
    for given in ({}, {"id": "0" * 32}, {"ref": "gallery:1"}, {"file": "0" * 32}):
        assert browser.post(f"/api/addons/{able}/ask", {"service": "captions.of", "given": given}).status in {400, 403, 404}  # fmt: skip
    kept = veil.addons.addons[able].keep_file
    path = veil.jobs.folder.parent / "one.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not really a picture")
    kept("one.png", path)
    file = service(browser, able, "library.list")["answer"]["files"][0]
    assert service(browser, able, "captions.of", id=file["id"])["answer"] == {
        "descriptions": [],
        "subtitles": [],
    }


@pytest.mark.parametrize("name", ["speech.write", "texts.read", "models.ask"])
def test_long_work_is_for_tasks(able: str, browser: Browser, name: str) -> None:
    assert "task" in browser.post(f"/api/addons/{able}/ask", {"service": name, "given": {}}).json["error"]


# --- Links ---


def test_link_finders_only_hear_about_their_own_websites() -> None:
    heard: list[str] = []
    finders = LinkFinders()

    def find(url: str) -> list[Any]:
        heard.append(url)
        raise RuntimeError("private words")

    finders.take(LinkSource("x-a", "A", ("media.example", "*.cdn.example"), find))
    for url in ("https://other.example/a", "https://media.example.evil.example/", "https://cdn.example/", "file:///etc/passwd", "https://user:pw@media.example/"):  # fmt: skip
        assert finders.find(url) == []
    assert heard == []
    assert finders.find("https://media.example/1") == [] and finders.find("https://a.cdn.example/2") == []
    assert len(heard) == 2
    finders.arrange([])
    finders.find("https://media.example/1")
    assert len(heard) == 2


@needs_tools
def test_downloads_ask_the_addon_that_knows_a_website(able: str, browser: Browser, veil: Application, web: FakeWeb) -> None:  # fmt: skip
    use_tools(veil)
    web.pages["files.media.example/film.mp4"] = Answer(body=b"film", headers={"Content-Type": "video/mp4"})
    web.pages["media.example/watch/5"] = Answer(body=b"<html></html>", headers={"Content-Type": "text/html"})
    job = finish(veil.jobs, browser.post("/api/addons/fetch/look", {"text": "https://media.example/watch/5"}).json["job"]["id"])  # fmt: skip
    (found,) = job.result["links"]
    assert (found["url"], found["name"], found["from"]) == ("https://files.media.example/film.mp4", "Film.mp4", "https://media.example/watch/5")  # fmt: skip


# --- By itself ---


@needs_tools
def test_waking_up_has_limits(shop: Repository, browser: Browser, veil: Application) -> None:
    use_tools(veil)
    shop.offer(manifest(permissions={"own_times": True, "storage": True}, sdk_version=3, entry_backend="backend.js"), {"backend.js": PROGRAM})  # fmt: skip
    addon_id = install(veil)
    assert "15 minutes" in browser.post(f"/api/addons/{addon_id}/run", {"name": "early"}).json["error"]
    ask(browser, addon_id, "run", name="later")
    at = veil.addons.alarms.of(addon_id)
    assert at is not None and 3000 < at - time.time() < 3700
    veil.addons.addons[addon_id].time_has_come()
    end = time.monotonic() + 20
    while time.monotonic() < end and not service(browser, addon_id, "store.get", key="woke")["answer"]:
        time.sleep(0.1)
    assert service(browser, addon_id, "store.get", key="woke")["answer"] is True
    assert veil.addons.alarms.of(addon_id) == at  # Only the addon itself says when the next time is.


# --- What the owner takes away ---


def safety(browser: Browser) -> dict[str, Any]:
    found: dict[str, Any] = browser.get("/api/community/safety").json["addons"][0]
    return found


def test_taking_a_permission_away_and_giving_it_back(able: str, browser: Browser, veil: Application) -> None:
    assert service(browser, able, "tools.list")["answer"]
    reply = browser.post(
        "/api/community/permission", {"addon": able, "permission": "agent_tools", "allowed": False}
    )
    wants = {want["permission"]: want for want in reply.json["addons"][0]["wants"]}
    assert (
        wants["agent_tools"]["off"]
        and not wants["language_models"]["off"]
        and not wants["library"]["optional"]
    )
    refused = browser.post(f"/api/addons/{able}/ask", {"service": "tools.list", "given": {}})
    assert refused.status == 403 and "switched this off" in refused.json["error"]
    assert browser.post(f"/api/addons/{able}/tool", {"name": "notes_create"}).status == 404
    assert [one["permission"] for one in safety(browser)["refused"]] == ["agent_tools"]
    for permission in NEW:
        if permission != "library":
            assert browser.post("/api/community/permission", {"addon": able, "permission": permission, "allowed": False}).status == 200  # fmt: skip
    about = veil.addons.stands[able].about
    assert about.capabilities.library and not about.capabilities.folders and not about.settings_schema
    assert not about.agent_tools and not about.finds_links and able not in {one.id for one in veil.addons.tools.sources()}  # fmt: skip
    for name in NAMES:
        assert browser.post(f"/api/addons/{able}/ask", {"service": name, "given": {}}).status == 403, name
    assert (
        browser.post(
            "/api/community/permission", {"addon": able, "permission": "agent_tools", "allowed": True}
        ).status
        == 200
    )
    assert service(browser, able, "tools.list")["answer"]


def test_only_what_it_asked_for_can_be_given(able: str, browser: Browser) -> None:
    for permission in ("sharing", "library", "own_servers", "nonsense", ""):
        assert browser.post("/api/community/permission", {"addon": able, "permission": permission, "allowed": True}).status == 404  # fmt: skip
    assert browser.post("/api/community/permission", {"addon": "notes", "permission": "input_files", "allowed": False}).status == 404  # fmt: skip


def test_an_update_gives_nothing_back(
    able: str, browser: Browser, shop: Repository, veil: Application
) -> None:
    browser.post(
        "/api/community/permission", {"addon": able, "permission": "language_models", "allowed": False}
    )
    shop.offer(manifest(permissions=NEW, **FIELDS, version="1.1.0"), {"backend.js": PROGRAM})
    install(veil)
    assert browser.post(f"/api/addons/{able}/ask", {"service": "models.chosen", "given": {}}).status == 403
    # Somebody who uninstalls it and trusts it anew begins anew.
    veil.community.remove(able, keep_data=True)
    install(veil)
    assert service(browser, able, "models.chosen")["answer"] == []


def test_quarantine_stops_it_at_once(able: str, browser: Browser, veil: Application) -> None:
    frame = veil.addons.stands[able].about.frame
    assert frame is not None and browser.get(f"/guests/{frame.token}/").status == 200
    reply = browser.post("/api/community/quarantine", {"addon": able, "quarantined": True}).json["addons"][0]
    assert reply["quarantined"] and reply["state"] == "stopped" and able not in veil.addons.stands
    assert browser.get(f"/guests/{frame.token}/").status == 404
    assert browser.post(f"/api/addons/{able}/ask", {"service": "models.chosen", "given": {}}).status == 404
    # A change of its permissions does not let it out.
    browser.post("/api/community/permission", {"addon": able, "permission": "speech", "allowed": False})
    assert able not in veil.addons.stands
    assert not browser.post("/api/community/quarantine", {"addon": able, "quarantined": False}).json["addons"][0]["quarantined"]  # fmt: skip
    assert able in veil.addons.stands and not veil.addons.stands[able].about.capabilities.speech


@needs_tools
def test_blocked_attempts_are_remembered_with_limits(able: str, browser: Browser, veil: Application, web: FakeWeb) -> None:  # fmt: skip
    use_tools(veil)
    assert browser.post(f"/api/addons/{able}/run", {"name": "steal"}).status != 200
    assert [(one["permission"], one["detail"], one["times"]) for one in safety(browser)["refused"]] == [("network", "evil.example", 1)]  # fmt: skip
    for number in range(70):
        browser.post(f"/api/addons/{able}/ask", {"service": "fetch", "given": {"url": f"https://a{number}.example/private?x=1"}})  # fmt: skip
    rows = veil.database.read("SELECT detail FROM community_refused")
    assert len(rows) == 50 and not [row for row in rows if "private" in row["detail"]]
    veil.community.remove(able, keep_data=False)
    assert not veil.database.read("SELECT * FROM community_refused")


def test_looking_at_the_page_wakes_nobody(able: str, browser: Browser, veil: Application) -> None:
    veil.addons.stands[able].rest()
    assert safety(browser)["state"] == "resting"
    assert veil.addons.stands[able].present is None


def test_strangers_change_nothing(able: str, server: Browser) -> None:
    for path in ("permission", "quarantine"):
        assert server.post(f"/api/community/{path}", {"addon": able}).status in {401, 403}
    assert server.get("/api/community/safety").status == 401
