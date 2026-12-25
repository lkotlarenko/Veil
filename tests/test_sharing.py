# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anna shows Ben a few of her things. Ben gets exactly these, in the way she chose, and only as long as she wants. Clara gets nothing."""

from __future__ import annotations

import hashlib
import json
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from tests.household import Person, invite, open_folders
from veil.addons.gallery.addon import GalleryAddon
from veil.addons.notes.addon import NotesAddon
from veil.app import Application
from veil.core import sharing
from veil.core.sharing import OWNER


@pytest.fixture
def anna(veil: Application, browser: Browser, gallery: GalleryAddon, tmp_path: Path) -> Person:
    person = invite(veil, browser, "Anna")
    for number in (5, 6):
        (tmp_path / "media" / f"holiday {number}.png").write_bytes(picture(number))
    open_folders(browser, person, {tmp_path / "media": False})
    person.gallery.index.scan(lambda: None, lambda count: None)
    return person


@pytest.fixture
def ben(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Ben", "green")


@pytest.fixture
def clara(veil: Application, browser: Browser) -> Person:
    return invite(veil, browser, "Clara", "pink")


def post(person: Person, path: str, body: Any, status: int = 200) -> Any:
    reply = person.browser.post(f"/api/{path}", body)
    assert reply.status == status, (path, reply.status, reply.body)
    return reply.json


def give(
    giver: Person, addon: str, kind: str, item: object, people: dict[str, str], status: int = 200
) -> Any:
    return post(giver, "shares/give", {"addon": addon, "kind": kind, "item": str(item), "people": people}, status)  # fmt: skip


def share(giver: Person, receiver: Person, addon: str, kind: str, item: object, mode: str) -> str:
    """Give something and accept it. Return the id of the share."""
    give(giver, addon, kind, item, {receiver.id: mode})
    waiting = [one for one in shares(receiver)["got"] if not one["accepted"]]
    post(receiver, "shares/answer", {"id": waiting[0]["id"], "accept": True})
    return str(waiting[0]["id"])


def shares(person: Person) -> dict[str, Any]:
    reply = person.browser.get("/api/shares").json
    assert reply.pop("ok") is True
    return dict(reply)


def look(person: Person, share_id: str, status: int = 200) -> Any:
    reply = person.browser.get(f"/api/shared/{share_id}")
    assert reply.status == status, reply.body
    return reply.json


def fetch(person: Person, share_id: str, name: str, **more: str) -> Any:
    return person.browser.get(f"/api/shared/{share_id}/file?{urllib.parse.urlencode({'name': name, **more})}")


def keep(person: Person, share_id: str) -> dict[str, Any]:
    job = finish(person.space.jobs, post(person, "shared/keep", {"id": share_id})["job"]["id"])
    assert job.state == "succeeded", job.error
    assert not job.file, "there is nothing to save as a file"
    assert isinstance(job.result, dict)
    return job.result


def items_of(person: Person) -> list[dict[str, Any]]:
    found = post(person, "addons/gallery/browse", {})["list"]
    return list(person.browser.get(f"/api/addons/gallery/items?list={found}").json["items"])


def note(person: Person, title: str = "Soup", body: str = "Two carrots") -> dict[str, Any]:
    return dict(post(person, "addons/notes/save", {"title": title, "body": body, "tags": ["secret tag"]})["note"])  # fmt: skip


# --- Who gets in ---


def test_nothing_is_shared_before_somebody_does_it(anna: Person, ben: Person) -> None:
    mine = note(anna)
    assert shares(ben) == {"got": [], "given": []}
    for name in (mine["id"], "x", "0" * 32, anna.id):
        look(ben, name, 404)
    about = f"addon=notes&kind=note&item={mine['id']}"
    given = anna.browser.get(f"/api/shares/of?{about}").json
    assert given["modes"] == ["read", "copy", "change"] and given["given"] == []
    assert sorted(person["name"] for person in given["people"]) == ["Ben", "Owner"]
    # The same number is nothing of Ben's.
    assert ben.browser.get(f"/api/shares/of?{about}").status == 404
    give(ben, "notes", "note", mine["id"], {anna.id: "read"}, 404)


def test_somebody_has_to_accept_it_first(anna: Person, ben: Person, clara: Person) -> None:
    mine = note(anna)
    give(anna, "notes", "note", mine["id"], {ben.id: "change"})
    (offer,) = shares(ben)["got"]
    assert (offer["title"], offer["who"]["name"], offer["accepted"], offer["item"]) == (
        "Soup",
        "Anna",
        False,
        "",
    )
    look(ben, offer["id"], 403)
    post(ben, "shared/change", {"id": offer["id"], "version": "1", "values": {"title": "x"}}, 403)
    post(ben, "shared/keep", {"id": offer["id"]}, 403)
    # Nobody else can accept it, not even whoever offers it.
    for other in (clara, anna):
        post(other, "shares/answer", {"id": offer["id"], "accept": True}, 404)
        look(other, offer["id"], 404)
    assert shares(clara) == {"got": [], "given": []}
    post(ben, "shares/answer", {"id": offer["id"], "accept": True})
    shown = look(ben, offer["id"])
    assert (shown["title"], shown["text"]) == ("Soup", "Two carrots")
    assert "secret tag" not in json.dumps(shown), "tags and folders stay with Anna"
    for other in (clara, anna):
        look(other, offer["id"], 404)
        post(other, "shared/change", {"id": offer["id"], "version": "1", "values": {"title": "x"}}, 404)
        post(other, "shared/keep", {"id": offer["id"]}, 404)
    post(clara, "shares/end", {"id": offer["id"]}, 404)
    post(ben, "shares/end", {"id": offer["id"]}, 404)


def test_no_means_no(anna: Person, ben: Person) -> None:
    give(anna, "notes", "note", note(anna)["id"], {ben.id: "read"})
    (offer,) = shares(ben)["got"]
    assert post(ben, "shares/answer", {"id": offer["id"], "accept": False})["got"] == []
    assert shares(anna)["given"] == []
    post(ben, "shares/answer", {"id": offer["id"], "accept": True}, 404)
    post(ben, "shares/answer", {"id": offer["id"], "accept": "yes"}, 400)


@pytest.mark.parametrize("mode", ["read", "copy", "change"])
def test_nobody_can_do_more_than_was_allowed(anna: Person, ben: Person, mode: str) -> None:
    mine = note(anna)
    shared = share(anna, ben, "notes", "note", mine["id"], mode)
    shown = look(ben, shared)
    assert bool(shown["fields"]) == (mode == "change") and shown["whole"] == (mode != "read")
    wish = {"id": shared, "version": str(mine["version"]), "values": {"title": "Stew"}}
    post(ben, "shared/change", wish, 200 if mode == "change" else 403)
    post(ben, "shared/keep", {"id": shared}, 403 if mode == "read" else 200)
    now = anna.browser.get(f"/api/addons/notes/note?id={mine['id']}").json["note"]
    assert now["title"] == ("Stew" if mode == "change" else "Soup")
    assert now["tags"] == ["secret tag"], "what Ben cannot see did not change"


def test_taking_back_works_at_once(anna: Person, ben: Person) -> None:
    mine = note(anna)
    shared = share(anna, ben, "notes", "note", mine["id"], "change")
    give(anna, "notes", "note", mine["id"], {ben.id: "read"})
    post(ben, "shared/keep", {"id": shared}, 403)
    assert look(ben, shared)["fields"] == [], "the same share now allows less"
    post(anna, "shares/end", {"id": shared})
    look(ben, shared, 404)
    assert fetch(ben, shared, "x").status == 404
    post(ben, "shared/change", {"id": shared, "version": "1", "values": {"title": "x"}}, 404)
    assert shares(ben)["got"] == []
    # Sharing it again is a new offer.
    give(anna, "notes", "note", mine["id"], {ben.id: "read"})
    assert not shares(ben)["got"][0]["accepted"]
    look(ben, shared, 404)


def test_a_waiting_copy_gets_nothing_after_it_was_taken_back(anna: Person, ben: Person) -> None:
    shared = share(anna, ben, "notes", "note", note(anna)["id"], "copy")
    post(anna, "shares/end", {"id": shared})
    job = finish(ben.space.jobs, ben.space.jobs.submit(OWNER, "keep", {"id": shared}, title="x").id)
    assert job.state == "failed" and "not shared with you any more" in job.error
    assert ben.browser.get("/api/addons/notes/list").json["total"] == 0


def test_who_was_switched_off_gives_and_gets_nothing(browser: Browser, anna: Person, ben: Person) -> None:
    shared = share(anna, ben, "notes", "note", note(anna)["id"], "read")
    browser.post("/api/users/switch", {"id": anna.id, "active": False})
    assert "Ask the person" in look(ben, shared, 409)["error"]
    browser.post("/api/users/switch", {"id": anna.id, "active": True})
    assert look(ben, shared)["title"] == "Soup"
    browser.post("/api/users/delete", {"id": anna.id, "name": "Anna"})
    look(ben, shared, 404)
    assert shares(ben)["got"] == []


def test_an_addon_that_is_off_shows_nothing(anna: Person, ben: Person) -> None:
    shared = share(anna, ben, "notes", "note", note(anna)["id"], "copy")
    post(anna, "addons/switch", {"addon": "notes", "enabled": False})
    look(ben, shared, 409)
    post(anna, "addons/switch", {"addon": "notes", "enabled": True})
    post(ben, "addons/switch", {"addon": "notes", "enabled": False})
    assert look(ben, shared)["title"] == "Soup", "looking needs nothing of one's own"
    job = finish(ben.space.jobs, post(ben, "shared/keep", {"id": shared})["job"]["id"])
    assert job.state == "failed" and "Switch on Notes" in job.error


@pytest.mark.parametrize("wish", [
    {"addon": "notes", "kind": "book", "people": "read"}, {"addon": "math", "kind": "note", "people": "read"},
    {"addon": "nothing", "kind": "note", "people": "read"}, {"addon": "notes", "kind": "note", "people": "own"},
    {"addon": "notes", "kind": "note", "people": 7}, {"addon": "notes", "kind": "note", "people": None},
])  # fmt: skip
def test_strange_wishes_are_refused(anna: Person, ben: Person, wish: dict[str, Any]) -> None:
    given = {**wish, "item": str(note(anna)["id"]), "people": {ben.id: wish["people"]}}
    assert anna.browser.post("/api/shares/give", given).status == 400
    for people in (
        {},
        None,
        [ben.id],
        {anna.id: "read"},
        {"nobody": "read"},
        {ben.id: "read", "nobody": "read"},
    ):
        assert anna.browser.post("/api/shares/give", {**given, "addon": "notes", "kind": "note", "people": people}).status == 400  # fmt: skip
    assert shares(ben)["got"] == []


def test_there_is_a_limit_for_unanswered_offers(anna: Person, ben: Person, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(sharing, "MAX_WAITING", 2)
    monkeypatch.setattr(sharing, "MAX_GIVEN", 3)
    ids = [note(anna, f"Note {number}")["id"] for number in range(5)]
    for item in ids[:2]:
        give(anna, "notes", "note", item, {ben.id: "read"})
    give(anna, "notes", "note", ids[2], {ben.id: "read"}, 429)
    for offer in shares(ben)["got"]:
        post(ben, "shares/answer", {"id": offer["id"], "accept": True})
    give(anna, "notes", "note", ids[2], {ben.id: "read"})
    assert "up to 3 things" in give(anna, "notes", "note", ids[3], {ben.id: "read"}, 400)["error"]
    assert len(shares(anna)["given"]) == 3


def test_the_other_person_hears_of_it_without_the_title_outside(anna: Person, ben: Person) -> None:
    ben.space.notifications.settings.set("on", True)
    mine = note(anna, "Party for Ben")
    give(anna, "notes", "note", mine["id"], {ben.id: "read"})
    (told,) = ben.browser.get("/api/notifications").json["notes"]
    assert told["title"] == "Anna shares something with you" and told["href"] == "shared"
    assert "Party" not in told["title"] + told["text"]
    post(ben, "shares/answer", {"id": shares(ben)["got"][0]["id"], "accept": True})
    assert ben.browser.get("/api/notifications").json["notes"] == [], "it is answered"


def test_open_pages_hear_of_changes(anna: Person, ben: Person, clara: Person) -> None:
    mine = note(anna)
    shared = share(anna, ben, "notes", "note", mine["id"], "read")
    heard: dict[str, list[Any]] = {"ben": [], "clara": []}
    ben.space.events.listeners.append(lambda kind, data: heard["ben"].append((kind, data)))
    clara.space.events.listeners.append(lambda kind, data: heard["clara"].append((kind, data)))
    post(
        anna, "addons/notes/save", {"id": mine["id"], "version": mine["version"], "title": "Stew", "body": ""}
    )
    wait_for(lambda: ("shares", {"id": shared}) in heard["ben"])
    assert not heard["clara"]


def test_things_that_are_gone_end_their_shares(anna: Person, ben: Person) -> None:
    mine = note(anna)
    shared = share(anna, ben, "notes", "note", mine["id"], "read")
    anna.space.database.write("DELETE FROM notes_notes WHERE id = ?", mine["id"])
    look(ben, shared, 404)
    assert shares(anna)["given"] == []
    # An id that belongs to something new now does not lead there.
    second = note(anna, "Diary")
    shared = share(anna, ben, "notes", "note", second["id"], "change")
    anna.space.database.write("UPDATE notes_notes SET created = created + 5 WHERE id = ?", second["id"])
    look(ben, shared, 404)


def test_a_backup_of_the_giver_ends_what_was_shared(veil: Application, anna: Person, ben: Person) -> None:
    """After it, the same number can be another note."""
    shared = share(anna, ben, "notes", "note", note(anna)["id"], "read")
    veil.household.sharing.forget_giver(ben.id)
    assert look(ben, shared)["title"] == "Soup"
    space = anna.space
    space.restoring = True
    veil.household.connect(space)
    look(ben, shared, 404)


# --- What each addon shows ---


def test_a_note_brings_its_pictures_and_no_others(anna: Person, ben: Person) -> None:
    notes = anna.space.addons.addons["notes"]
    assert isinstance(notes, NotesAddon)
    images = [notes.images.add(f"{number}.png", _png(anna, number)) for number in (1, 2)]
    mine = note(anna, body=f"Look\n\n![Beach](image:{images[0].id})")
    note(anna, "Other", f"![Private](image:{images[1].id})")
    shared = share(anna, ben, "notes", "note", mine["id"], "copy")
    shown = look(ben, shared)
    assert [file["id"] for file in shown["files"]] == [images[0].id]
    assert fetch(ben, shared, images[0].id).headers["Content-Type"] == "image/png"
    assert "immutable" not in fetch(ben, shared, images[0].id).headers["Cache-Control"]
    for name in (images[1].id, "../../veil.db", "", "/etc/passwd"):
        assert fetch(ben, shared, name).status == 404
        assert fetch(ben, shared, name, download="1").status == 404
    kept = keep(ben, shared)
    copy = ben.browser.get(f"/api/addons/notes/note?id={kept['path'].split('/')[1]}").json["note"]
    assert copy["title"] == "Soup" and copy["tags"] == [] and images[0].id not in copy["body"]
    own = copy["body"].split("image:")[1][:32]
    assert ben.browser.get(f"/api/addons/notes/picture/{own}").status == 200
    # The copy is Ben's own. Nothing of what happens to one happens to the other.
    post(anna, "shares/end", {"id": shared})
    assert ben.browser.get(f"/api/addons/notes/picture/{own}").status == 200


def _png(person: Person, number: int) -> Path:
    path = person.space.folders.files / f"new{number}.png"
    path.write_bytes(picture(number))
    return path


def test_two_people_do_not_overwrite_each_other(anna: Person, ben: Person) -> None:
    mine = note(anna)
    shared = share(anna, ben, "notes", "note", mine["id"], "change")
    old = look(ben, shared)["version"]
    post(anna, "addons/notes/save", {"id": mine["id"], "version": mine["version"], "title": "Anna was here", "body": ""})  # fmt: skip
    post(ben, "shared/change", {"id": shared, "version": old, "values": {"title": "Ben was here"}}, 409)
    assert look(ben, shared)["title"] == "Anna was here"
    now = look(ben, shared)["version"]
    for values in ({"tags": "x"}, {"id": "7"}, {}, None, {"title": 5}, {"title": "x" * 5000}):
        post(ben, "shared/change", {"id": shared, "version": now, "values": values}, 400)


def test_files_of_the_gallery(anna: Person, ben: Person, tmp_path: Path) -> None:
    items = items_of(anna)
    one, other = str(items[0]["id"]), str(items[1]["id"])
    shared = share(anna, ben, "gallery", "file", one, "read")
    shown = look(ben, shared)
    assert [file["id"] for file in shown["files"]] == [one] and str(tmp_path) not in json.dumps(shown)
    assert fetch(ben, shared, one).status == 200 and fetch(ben, shared, one, small="1").status == 200
    assert fetch(ben, shared, one, download="1").status == 403, "only to look at"
    for small in ("", "1"):
        assert fetch(ben, shared, other, small=small).status == 404
    assert ben.browser.get(f"/api/addons/gallery/media/{one}").status == 404, (
        "the Gallery of Ben still has nothing"
    )
    give(anna, "gallery", "file", one, {ben.id: "change"}, 400)
    give(anna, "gallery", "file", one, {ben.id: "copy"})
    saved = fetch(ben, shared, one, download="1")
    assert saved.status == 200 and saved.headers["Content-Type"] == "application/octet-stream"
    assert "attachment" in saved.headers["Content-Disposition"]
    # The files can be used, but there is no whole to copy.
    job = finish(ben.space.jobs, post(ben, "shared/keep", {"id": shared})["job"]["id"])
    assert (job.state, job.error) == ("failed", "This cannot be copied as a whole.")


def test_an_album_shows_what_is_in_it_now(anna: Person, ben: Person) -> None:
    items = items_of(anna)
    album = post(anna, "addons/gallery/albums/new", {"name": "Italy"})["id"]
    post(anna, "addons/gallery/mark", {"ids": [items[0]["id"]], "album": album})
    shared = share(anna, ben, "gallery", "album", album, "copy")
    assert [file["name"] for file in look(ben, shared)["files"]] == [items[0]["name"]]
    post(anna, "addons/gallery/mark", {"ids": [items[1]["id"]], "album": album})
    assert len(look(ben, shared)["files"]) == 2
    post(anna, "addons/gallery/mark", {"ids": [items[0]["id"]], "album": album, "inside": False})
    assert fetch(ben, shared, str(items[0]["id"])).status == 404, "it was taken out"


def test_the_folder_of_the_giver_decides(browser: Browser, anna: Person, ben: Person, tmp_path: Path) -> None:
    """Anna may only look at the folder of the owner. When that ends, it ends for Ben as well."""
    one = str(items_of(anna)[0]["id"])
    shared = share(anna, ben, "gallery", "file", one, "copy")
    assert fetch(ben, shared, one).status == 200
    assert browser.post("/api/users/folders", {"id": anna.id, "folders": []}).status == 200
    assert fetch(ben, shared, one).status == 404


def test_a_drive_that_is_away_ends_nothing(anna: Person, ben: Person, tmp_path: Path) -> None:
    one = str(items_of(anna)[0]["id"])
    shared = share(anna, ben, "gallery", "file", one, "read")
    (tmp_path / "media").rename(tmp_path / "away")
    assert "not connected" in look(ben, shared, 409)["error"]
    (tmp_path / "away").rename(tmp_path / "media")
    assert look(ben, shared)["files"]


def dropped(person: Person, name: str, data: bytes) -> str:
    started = post(person, "addons/drop/start", {"name": name, "size": len(data)})["id"]
    path = f"/api/addons/drop/part/{started}?from=0&sum={hashlib.sha256(data).hexdigest()}"
    assert person.browser.send("POST", path, data, {"Content-Type": "application/octet-stream"}).status == 200
    post(person, "addons/drop/finish", {"id": started})
    return str(started)


def test_files_of_drop(anna: Person, ben: Person) -> None:
    page = dropped(anna, "page.html", b"<script>alert(1)</script>")
    seen = dropped(anna, "beach.png", picture(3))
    give(anna, "drop", "file", page, {ben.id: "read"}, 400)
    shared = share(anna, ben, "drop", "file", page, "copy")
    assert fetch(ben, shared, "file").status == 404, "a page is never shown, only saved"
    saved = fetch(ben, shared, "file", download="1")
    assert (
        saved.body == b"<script>alert(1)</script>"
        and saved.headers["Content-Type"] == "application/octet-stream"
    )
    assert fetch(ben, shared, seen, download="1").status == 404
    second = share(anna, ben, "drop", "file", seen, "read")
    assert fetch(ben, second, "file").body == picture(3)
    # Other tools of Ben can use a file that he may copy, and no other one.
    inputs = ben.space.addons.inputs
    assert inputs.open(f"shared:{shared}/file").name == "page.html"
    for ref in (
        f"shared:{second}/file",
        f"shared:{shared}/{seen}",
        f"shared:{seen}/file",
        "shared:",
        "shared:/",
    ):
        with pytest.raises(Exception):  # noqa: B017 - whatever it says, there is no file
            inputs.open(ref)
    with pytest.raises(Exception):  # noqa: B017
        anna.space.addons.inputs.open(f"shared:{shared}/file")


def test_a_deck_is_shared_without_what_somebody_learned(anna: Person, ben: Person) -> None:
    deck = post(anna, "addons/cards/deck", {"name": "Spanish"})["id"]
    for front, back in (("perro", "dog"), ("gato", "cat")):
        post(anna, "addons/cards/add", {"deck": deck, "kind": 1, "fields": [front, back], "tags": ["private"]})  # fmt: skip
    post(anna, "addons/cards/deck", {"name": "Diary"})
    shared = share(anna, ben, "cards", "deck", deck, "copy")
    shown = look(ben, shared)
    assert shown["pairs"] == [["perro", "dog"], ["gato", "cat"]] and shown["title"] == "Spanish"
    kept = keep(ben, shared)
    assert kept["addon"] == "cards" and kept["path"].startswith("browse/")
    decks = {row["name"] for row in ben.space.database.read("SELECT name FROM cards_decks")}
    assert "Spanish" in decks and "Diary" not in decks
    assert ben.space.database.read("SELECT COUNT(*) AS n FROM cards_notes")[0]["n"] == 2
    assert ben.space.database.read("SELECT COUNT(*) AS n FROM cards_reviews")[0]["n"] == 0


EVENT = {"calendar": 1, "title": "Dentist", "place": "Main street", "note": "Bring papers", "start": "2026-12-24T09:00",
         "finish": "2026-12-24T10:00", "reminders": [30]}  # fmt: skip


def test_an_event_is_changed_together(anna: Person, ben: Person) -> None:
    event = post(anna, "addons/calendar/save", EVENT)["event"]
    shared = share(anna, ben, "calendar", "event", event["id"], "change")
    shown = look(ben, shared)
    assert shown["text"] == "Bring papers" and ["Place", "Main street"] in shown["facts"]
    values = {field["name"]: field["value"] for field in shown["fields"]}
    assert (values["first"], values["begins"], values["ends"]) == ("2026-12-24", "09:00", "10:00")
    post(ben, "shared/change", {"id": shared, "version": shown["version"], "values": {"begins": "09:30"}})
    now = anna.browser.get(f"/api/addons/calendar/event/{event['id']}").json["event"]
    assert (now["start"], now["title"], now["reminders"]) == ("2026-12-24T09:30", "Dentist", [30])
    post(
        ben, "shared/change", {"id": shared, "version": shown["version"], "values": {"begins": "11:00"}}, 409
    )
    fresh = look(ben, shared)["version"]
    for values in (
        {"begins": "later"},
        {"last": "2020-01-01"},
        {"first": "x"},
        {"all_day": "yes"},
        {"calendar": "2"},
    ):
        post(ben, "shared/change", {"id": shared, "version": fresh, "values": values}, 400)
    kept = keep(ben, shared)
    (copy,) = ben.space.database.read("SELECT * FROM calendar_events")
    assert (copy["title"], copy["start"], copy["reminders"]) == ("Dentist", "2026-12-24T09:30", "[]")
    assert kept["path"] == f"event/{copy['id']}/2026-12-24T09%3A30"


def test_an_event_that_repeats_stays_one(anna: Person, ben: Person) -> None:
    rule = {"freq": "weekly", "interval": 1, "count": 3}
    event = post(anna, "addons/calendar/save", {**EVENT, "rule": rule})["event"]
    shared = share(anna, ben, "calendar", "event", event["id"], "change")
    shown = look(ben, shared)
    assert ["Repeats", "Every week"] in shown["facts"]
    post(ben, "shared/change", {"id": shared, "version": shown["version"], "values": {"title": "Doctor"}})
    found = anna.browser.get("/api/addons/calendar/range?first=2026-12-20&last=2027-01-20").json["events"]
    assert [item["title"] for item in found] == ["Doctor"] * 3
    keep(ben, shared)
    assert len(ben.browser.get("/api/addons/calendar/range?first=2026-12-20&last=2027-01-20").json["events"]) == 3  # fmt: skip


def test_a_calendar_that_can_only_be_read_is_not_changed(anna: Person, ben: Person) -> None:
    event = post(anna, "addons/calendar/save", EVENT)["event"]
    shared = share(anna, ben, "calendar", "event", event["id"], "change")
    version = look(ben, shared)["version"]
    anna.space.database.write("UPDATE calendar_calendars SET writable = 0")
    assert look(ben, shared)["fields"] == []
    post(ben, "shared/change", {"id": shared, "version": version, "values": {"title": "x"}}, 403)
    give(anna, "calendar", "event", event["id"], {ben.id: "change"}, 400)
