# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes: texts for every device, and notes that several devices change."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser, wait_for
from veil.addons.notes import clips, store
from veil.addons.notes.addon import NotesAddon
from veil.app import Application
from veil.core.contract import Addon
from veil.core.errors import Problem


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        addon: Addon = veil.addons.addons["notes"]
        assert isinstance(addon, NotesAddon)
        self.veil, self.browser, self.addon = veil, browser, addon

    def get(self, path: str) -> Any:
        return self.browser.get(f"/api/addons/notes/{path}")

    def post(self, path: str, **data: Any) -> Any:
        return self.browser.post(f"/api/addons/notes/{path}", data)

    def save(self, **data: Any) -> dict[str, Any]:
        reply = self.post("save", **data)
        assert reply.status == 200, reply.json
        return dict(reply.json["note"])

    def titles(self, query: str = "") -> list[str]:
        return [note["title"] for note in self.get(f"list?{query}").json["notes"]]

    def alarm(self) -> float | None:
        return self.veil.addons.alarms.of("notes")

    def clips(self) -> list[str]:
        return [clip["text"] for clip in self.get("clips").json["clips"]]

    def keep(self, value: str) -> None:
        reply = self.browser.post("/api/settings", {"addon": "notes", "values": {"keep": value}})
        assert reply.status == 200, reply.json


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    return Desk(veil, browser)


# --- Notes ---


def test_a_note_is_made_changed_found_and_deleted(desk: Desk) -> None:
    note = desk.save(
        title="  Shopping \n list ",
        body="- [ ] Milk\r\n- [x] Äpfel",
        folder="Home",
        tags=["Food", "food", " this week "],
    )
    assert (note["title"], note["body"], note["tags"], note["version"]) == (
        "Shopping list",
        "- [ ] Milk\n- [x] Äpfel",
        ["food", "this week"],
        1,
    )
    desk.save(title="Other", body="nothing")
    for search in ("milk", "ÄPFEL", "shop LIST", "home", "week", "food milk"):
        assert desk.titles(f"search={search.replace(' ', '%20').replace('Ä', '%C3%84')}") == [
            "Shopping list"
        ], search
    assert (
        desk.titles("search=milk%20bread") == [] and desk.titles("search=%25") == []
    )  # A percent sign is only a sign.
    assert desk.titles("folder=Home") == desk.titles("tag=food") == ["Shopping list"]
    listed = desk.get("list").json
    assert listed["folders"] == [{"name": "Home", "count": 1}]
    assert listed["tags"] == [{"name": "food", "count": 1}, {"name": "this week", "count": 1}]
    assert listed["notes"][1]["excerpt"] == "Milk Äpfel"
    note = desk.save(id=note["id"], version=1, title="Groceries")
    assert (note["title"], note["body"], note["version"]) == ("Groceries", "- [ ] Milk\n- [x] Äpfel", 2)
    assert desk.titles() == ["Groceries", "Other"]
    assert desk.post("remove", ids=[note["id"]]).status == 200
    assert desk.titles() == ["Other"]
    assert desk.get(f"note?id={note['id']}").status == 404


def test_pinned_notes_come_first_and_keep_their_date(desk: Desk) -> None:
    first = desk.save(title="first")
    desk.save(title="second")
    pinned = desk.save(id=first["id"], version=1, pinned=True)
    assert desk.titles() == ["first", "second"] and pinned["changed"] == first["changed"]


def test_two_devices_never_overwrite_each_other(desk: Desk) -> None:
    note = desk.save(title="a", body="start")
    desk.save(id=note["id"], version=1, body="from the phone")
    reply = desk.post("save", id=note["id"], version=1, body="from the computer")
    assert (reply.status, reply.json["code"]) == (409, "changed")
    assert desk.get(f"note?id={note['id']}").json["note"]["body"] == "from the phone"
    # At the same moment, exactly one of them wins.
    results: list[int] = []
    threads = [
        threading.Thread(target=lambda text=str(number): results.append(_try(desk, note["id"], text)))
        for number in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [0] * 7 + [1]


def _try(desk: Desk, note_id: int, text: str) -> int:
    try:
        desk.addon.notes.save({"id": note_id, "version": 2, "body": text})
    except Exception:
        return 0
    return 1


@pytest.mark.parametrize(
    "data",
    [
        {"title": 5}, {"body": None}, {"body": ["a"]}, {"folder": {}}, {"tags": "a"}, {"tags": [1]}, {"tags": ["a"] * 21}, {"body": "x" * 400_001},
        {"id": "1"}, {"id": True}, {"id": 99}, {"id": 10**30}, {"id": -1}, {"id": 1.5}, {"id": [1]},
    ],
)  # fmt: skip
def test_requests_that_make_no_sense_are_refused(desk: Desk, data: dict[str, Any]) -> None:
    reply = desk.post("save", **data)
    assert reply.status in {400, 404, 413} and reply.json["error"]
    assert desk.titles() == []


def test_strange_texts_are_stored_safely(desk: Desk) -> None:
    note = desk.save(title="a\0b\u2028c", body="half \ud83d and nul \0 end <script>alert(1)</script>")
    assert (
        note["title"] == "ab c"
        and "\0" not in note["body"]
        and note["body"].endswith("<script>alert(1)</script>")
    )
    for query in (
        "search=%00",
        "start=-5",
        "start=99999999999999999999",
        "tag=%27%20OR%201",
        "folder=%22",
        "search=" + "a%20" * 100,
    ):
        assert desk.get(f"list?{query}").status == 200


def test_there_is_a_limit_for_notes(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "MAX_NOTES", 2)
    monkeypatch.setattr(store, "MAX_ALL", 100)
    note = desk.save(body="x" * 60)
    assert desk.post("save", body="y" * 60).status == 507
    desk.save(body="z")
    assert "up to 2 notes" in desk.post("save", body="z").json["error"]
    desk.save(id=note["id"], version=1, body="short")  # Less is always possible.


def test_many_notes_are_found_quickly(desk: Desk) -> None:
    rows = [(f"Note {at}", f"word{at} " * 200) for at in range(5000)]
    database = desk.addon.context.database
    with database.transaction():
        for title, body in rows:
            database.write("INSERT INTO notes_notes (title, body, folder, tags, pinned, created, changed, version, words)"
                           " VALUES (?, ?, '', '[]', 0, 1, 1, 1, ?)", title, body, f"{title}\n{body}".casefold())  # fmt: skip
    started = time.monotonic()
    found = desk.get("list?search=word4321%20note").json
    assert [note["title"] for note in found["notes"]] == ["Note 4321"]
    assert time.monotonic() - started < 1.5


# --- Shared texts ---


def test_a_shared_text_reaches_every_device(desk: Desk, veil: Application) -> None:
    assert (
        desk.post("share", text="https://example.org/a\n").json["clips"][0]["text"] == "https://example.org/a"
    )
    desk.post("share", text="  indented\n  code")
    desk.post("share", text="https://example.org/a")  # It comes to the front instead of appearing twice.
    assert desk.clips() == ["https://example.org/a", "  indented\n  code"]
    last = desk.get("clips").json["clips"][1]["id"]
    desk.post("pin", id=last, pinned=True)
    assert desk.clips()[0] == "  indented\n  code"
    desk.post("unshare", all=True)
    assert desk.clips() == ["  indented\n  code"]
    desk.post("unshare", id=last)
    assert desk.clips() == []


def test_shared_texts_disappear_by_themselves(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    desk.post("share", text="stays")
    assert desk.alarm() is None, "Without a time, nothing waits."
    desk.keep("1 hour")
    desk.post("share", text="goes")
    desk.post("pin", id=desk.get("clips").json["clips"][1]["id"], pinned=True)
    at = desk.alarm()
    assert at is not None and 3500 < at - time.time() <= 3600
    now = time.time()
    monkeypatch.setattr("veil.addons.notes.clips.time.time", lambda: now + 3601)
    desk.addon.time_has_come()
    assert desk.clips() == ["stays"]
    assert desk.alarm() is None
    # Gone means gone, not hidden.
    assert desk.addon.context.database.read("SELECT COUNT(*) AS n FROM notes_clips")[0]["n"] == 1


def test_the_alarm_really_deletes(desk: Desk) -> None:
    desk.keep("1 hour")
    desk.post("share", text="goes")
    desk.addon.context.database.write("UPDATE notes_clips SET expires = ?", time.time() + 0.2)
    desk.addon.clips._schedule()
    wait_for(lambda: not desk.addon.context.database.read("SELECT 1 FROM notes_clips"), 5)


def test_a_new_time_counts_from_now(desk: Desk) -> None:
    desk.post("share", text="a")
    desk.keep("24 hours")
    left = desk.get("clips").json["clips"][0]["expires"] - time.time()
    assert 86000 < left <= 86400
    desk.keep("Until I delete them")
    assert desk.get("clips").json["clips"][0]["expires"] is None


def test_there_is_a_limit_for_shared_texts(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clips, "MAX_CLIPS", 2)
    for text in ("a", "b", "c"):
        assert desk.post("share", text=text).status == 200
    assert desk.clips() == ["c", "b"]
    for clip in desk.get("clips").json["clips"]:
        desk.post("pin", id=clip["id"], pinned=True)
    reply = desk.post("share", text="d")
    assert reply.status == 507 and "pinned" in reply.json["error"]
    assert desk.post("share", text="x" * 100_001).status == 413
    for wrong in ("", " \n ", None, 5, ["a"]):
        assert desk.post("share", text=wrong).status == 400


# --- Other addons ---


def test_notes_go_to_other_addons_and_come_from_files(desk: Desk) -> None:
    note = desk.save(title="Plan: a/b", body="hidden\u200bsign")
    (item,) = desk.browser.get("/api/files?source=notes&limit=60").json["items"]
    assert (item["name"], item["kind"], item["size"]) == ("Plan a b.md", "text", 13)
    reply = desk.browser.get(f"/api/addons/text/file?ref=notes:{note['id']}")
    assert reply.body.decode() == "hidden\u200bsign"
    desk.save(id=note["id"], version=1, body="new")
    assert desk.browser.get(f"/api/addons/text/file?ref=notes:{note['id']}").body == b"new"
    assert len(list(desk.addon._offered.iterdir())) == 1
    desk.post("remove", ids=[note["id"]])
    assert not list(desk.addon._offered.iterdir()), "No copy of a deleted note is left."
    for wrong in ("1", "../../veil.db", "-1", "%D9%A3", "9" * 40):
        assert desk.browser.get(f"/api/addons/text/file?ref=notes:{wrong}").status in {400, 404}


@pytest.mark.parametrize(
    ("data", "body"),
    [("\ufeffGrüße\r\nok".encode(), "Grüße\nok"), ("Grüße".encode("utf-16"), "Grüße"), ("Grüße".encode("cp1252"), "Grüße"), (b"\xff\xfe\x00", "\ufffd")],
)  # fmt: skip
def test_text_files_become_notes(desk: Desk, data: bytes, body: str) -> None:
    upload = desk.veil.addons.inputs.upload("My file.txt", len(data))
    upload.write(data)
    ref = upload.finish().ref
    desk.veil.addons.inputs.arrived(upload)
    note = desk.post("import", file=ref).json["note"]
    assert (note["title"], note["body"]) == ("My file", body)


def test_what_somebody_deleted_is_not_left_in_the_database(desk: Desk) -> None:
    note = desk.save(title="x", body="VERYSECRETNOTE " * 50)
    desk.post("share", text="VERYSECRETCLIP " * 50)
    desk.post("remove", ids=[note["id"]])
    desk.post("unshare", all=True)
    database = desk.addon.context.database
    database.read("PRAGMA wal_checkpoint(TRUNCATE)")
    data = database.path.read_bytes()
    assert b"VERYSECRETNOTE" not in data and b"VERYSECRETCLIP" not in data


def test_a_text_of_another_addon_becomes_a_note(desk: Desk, tmp_path: Path) -> None:
    file = tmp_path / "made"
    file.write_bytes("A café by the sea".encode())
    assert desk.addon.keep_file("Marked passages.md", file) == "Marked passages"
    assert desk.titles("search=caf%C3%A9") == ["Marked passages"]
    file.write_bytes(b"x" * (4 * store.MAX_BODY + 1))
    with pytest.raises(Problem, match="too large"):
        desk.addon.keep_file("large.txt", file)
