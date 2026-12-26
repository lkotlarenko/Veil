# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What addons by other people show elsewhere in Veil, and that none of it reaches further than its permission."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from typing import Any

import pytest

from tests.community import Repository, install, manifest
from tests.helpers import Browser, FakeWeb, finish, wait_for
from tests.household import Person, invite
from veil.app import Application
from veil.core.community import told
from veil.core.finding import Query
from veil.core.manifest import ManifestError, check_manifest
from veil.core.permissions import describe

LISTS = {name: [{"id": "one", "label": "One"}] for name in ("notifications", "dates", "measures")}
ALL = {**dict.fromkeys(("notifications", "dates", "search", "measures", "sharing", "stay_awake"), True)}
TODAY = date.today()


def second(**changes: Any) -> dict[str, Any]:
    return manifest(sdk_version=2, **{"permissions": ALL, **LISTS, **changes})


@pytest.fixture
def shop(web: FakeWeb) -> Repository:
    return Repository(web)


@pytest.fixture
def ready(shop: Repository, veil: Application) -> Application:
    veil.community.allow(True)
    shop.offer(second())
    install(veil)
    return veil


def tell(browser: Browser, service: str, status: int = 200, /, **given: Any) -> Any:
    reply = browser.post("/api/addons/x-hello/ask", {"service": service, "given": given})
    assert reply.status == status, (service, reply.status, reply.body)
    return reply.json.get("answer") if status == 200 else reply.json


def want(veil: Application) -> None:
    veil.notifications.change({"on": True})
    veil.notifications.choose("x-hello", "", True)


# --- The description ---


def test_the_first_version_of_the_rules_still_works() -> None:
    assert not check_manifest(manifest()).capabilities.search
    with pytest.raises(ManifestError, match=r"does not exist in version 1.*Use sdk_version 2"):
        check_manifest(manifest(permissions={"search": True}))
    with pytest.raises(ManifestError, match="does not exist in version 1"):
        check_manifest(manifest(dates=LISTS["dates"]))


@pytest.mark.parametrize("changes", [
    {"dates": []}, {"dates": [{"id": "One", "label": "One"}]}, {"dates": [{"id": "one"}]}, {"dates": LISTS["dates"] * 2}, {"dates": LISTS["dates"][0]},
    {"measures": [{"id": "one", "label": "One", "digits": 9}]}, {"measures": [{"id": "one", "label": "One", "private": False}]},
    {"measures": [{"id": "one", "label": "One", "counted": True}]}, {"notifications": [{"id": "one", "label": "One", "usual": True}]},
    {"notifications": [{"id": str(n), "label": "One"} for n in range(9)]}, {"permissions": {**ALL, "dates": False}}, {"permissions": {**ALL, "search": "yes"}},
])  # fmt: skip
def test_wrong_lists_are_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ManifestError):
        check_manifest(second(**changes))


def test_people_read_every_new_permission() -> None:
    plain, wanting = check_manifest(manifest()), check_manifest(second())
    wants = describe(wanting, plain.capabilities)
    assert len(wants) == 6 and all(want["new"] and want["text"] for want in wants)
    assert not any(want["new"] for want in describe(wanting, wanting.capabilities))
    assert all(measure.private for measure in wanting.measures)  # No other addon gets the numbers.


@pytest.mark.parametrize(("service", "right"), [
    ("notify", "notifications"), ("remind", "notifications"), ("reminders.cancel", "notifications"), ("reminders.list", "notifications"),
    ("dates.set", "dates"), ("search.set", "search"), ("measures.set", "measures"), ("measures.add", "measures"), ("sharing.put", "sharing"),
    ("sharing.remove", "sharing"), ("sharing.list", "sharing"), ("sharing.received", "sharing"), ("stay_awake", "stay_awake"),
])  # fmt: skip
def test_nothing_works_without_its_permission(shop: Repository, veil: Application, browser: Browser, service: str, right: str) -> None:  # fmt: skip
    veil.community.allow(True)
    others = {name: True for name in ALL if name != right}
    shop.offer(second(permissions=others) if right not in LISTS else {k: v for k, v in second(permissions=others).items() if k != right})  # fmt: skip
    install(veil)
    given = {"topic": "one", "title": "A", "key": "a", "id": "a", "at": time.time() + 60, "feed": "one", "items": [], "measure": "one", "days": {}, "seconds": 5}  # fmt: skip
    assert right in tell(browser, service, 403, **given)["error"]


# --- Notifications ---


def test_a_note_is_heard_only_by_whoever_wants_it(ready: Application, browser: Browser) -> None:
    note = {"topic": "one", "title": "Hello <b>", "text": "Now", "path": "text/1", "key": "a"}
    assert tell(browser, "notify", **note) is False
    want(ready)
    assert tell(browser, "notify", **note) is True
    (kept,) = [one for one in browser.get("/api/notifications").json["notes"] if one["title"] == "Hello <b>"]
    assert "Hello" in json.dumps(kept) and "x-hello" in json.dumps(kept)
    for wrong in ({"topic": "two"}, {"title": ""}, {"title": 5}, {"text": "x" * 301}, {"path": "../../settings"}, {"path": "https://a"}, {"key": "a b"}):  # fmt: skip
        tell(browser, "notify", 400, **{**note, **wrong})


def test_an_addon_cannot_shout_all_day(ready: Application, browser: Browser) -> None:
    for _ in range(told.MAX_NOTES):
        tell(browser, "notify", topic="one", title="Again")
    assert "a lot already" in tell(browser, "notify", 429, topic="one", title="Again")["error"]


def test_reminders_come_although_the_addon_rests(ready: Application, browser: Browser) -> None:
    want(ready)
    at = time.time() + 1.2
    tell(browser, "remind", topic="one", title="It is time", key="a", at=at)
    tell(browser, "remind", topic="one", title="Never", key="b", at=time.time() + 900)
    assert [one["key"] for one in tell(browser, "reminders.list")] == ["a", "b"]
    tell(browser, "reminders.cancel", key="b")
    stand = ready.addons.stands["x-hello"]
    wait_for(stand.rest)
    wait_for(lambda: "It is time" in json.dumps(browser.get("/api/notifications").json))
    assert tell(browser, "reminders.list") == []


def test_reminders_are_planned_again_when_somebody_wants_them_later(
    ready: Application, browser: Browser
) -> None:
    tell(browser, "remind", topic="one", title="Later", key="a", at=time.time() + 900)
    assert ready.notifications.waits == 0 or not ready.notifications.wants("x-hello", "one")
    want(ready)
    wait_for(lambda: ready.database.read("SELECT 1 FROM notification_plans WHERE owner = 'x-hello'"))
    for at in (time.time() - 5, time.time() + 3 * 366 * 86400, "soon", True, None):
        tell(browser, "remind", 400, topic="one", title="Wrong", key="c", at=at)


def test_there_is_an_end_to_reminders(ready: Application, browser: Browser) -> None:
    for number in range(told.MAX_REMINDERS):
        tell(browser, "remind", topic="one", title="A", key=str(number), at=time.time() + 900)
    tell(browser, "remind", topic="one", title="B", key="0", at=time.time() + 900)  # The same one again.
    tell(browser, "remind", 400, topic="one", title="A", key="more", at=time.time() + 900)


# --- Dates, search and statistics ---


def test_calendars_show_its_dates(ready: Application, browser: Browser) -> None:
    items = [{"title": "One", "day": "2026-03-09", "time": "09:30", "until": "10:00", "path": "text/1"}, {"title": "Two", "day": "2026-04-01"}]  # fmt: skip
    tell(browser, "dates.set", feed="one", items=items)
    feeds = ready.addons.calendar_feeds
    found = json.dumps(feeds.read("x-hello", "one", date(2026, 3, 1), date(2026, 3, 31)), default=str)
    assert "One" in found and "Two" not in found
    for wrong in ({"day": "9.3."}, {"day": "2026-02-30"}, {"title": ""}, {"time": "25:00"}, {"path": "/x"}, {"icon": "<svg>"}):  # fmt: skip
        tell(browser, "dates.set", 400, feed="one", items=[{**items[0], **wrong}])
    tell(browser, "dates.set", 400, feed="two", items=[])
    tell(browser, "dates.set", 400, feed="one", items=[items[0]] * (told.MAX_DATES + 1))
    assert "One" in json.dumps(feeds.read("x-hello", "one", date(2026, 3, 1), date(2026, 3, 31)), default=str)
    tell(browser, "dates.set", feed="one", items=[])
    assert "One" not in json.dumps(feeds.read("x-hello", "one", date(2026, 3, 1), date(2026, 3, 31)), default=str)  # fmt: skip


def test_the_search_finds_what_it_wrote_down(ready: Application, browser: Browser) -> None:
    tell(browser, "search.set", items=[{"title": "Apfelkuchen", "path": "text/1", "words": "cake dessert"}, {"title": "Soup", "path": "text/2"}])  # fmt: skip
    (group,) = [one for one in browser.get("/api/search?text=dessert").json["groups"] if one["addon"] == "x-hello"]  # fmt: skip
    assert [(item["title"], item["path"]) for item in group["items"]] == [("Apfelkuchen", "text/1")]
    assert "cake" not in json.dumps(group)
    for wrong in ({"path": ""}, {"path": "../settings"}, {"title": "  "}, {"words": "x" * 1001}):
        tell(browser, "search.set", 400, items=[{"title": "A", "path": "a", **wrong}])


def test_its_numbers_are_in_the_statistics(ready: Application, browser: Browser) -> None:
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    tell(browser, "measures.set", measure="one", days={yesterday: 4, "2020-01-01": 5})
    tell(browser, "measures.add", measure="one", amount=2, day=yesterday)
    tell(browser, "measures.add", measure="one")
    values = ready.addons.stands["x-hello"].measured("one", TODAY - timedelta(days=5), TODAY)
    assert values == {TODAY - timedelta(days=1): 6, TODAY: 1}
    assert "7" in json.dumps(browser.get("/api/statistics/habits").json)
    assert not [one for one in ready.addons.measures.offered("calendar") if one["source"] == "x-hello"]
    tell(browser, "measures.set", measure="one", days={yesterday: None})
    assert list(ready.addons.stands["x-hello"].measured("one", TODAY - timedelta(days=5), TODAY)) == [TODAY]
    for wrong in ({"measure": "two"}, {"amount": "1"}, {"amount": 1e300}, {"amount": True}, {"day": "today"}):
        tell(browser, "measures.add", 400, **{"measure": "one", **wrong})


def test_no_program_starts_because_somebody_looks(ready: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    tell(browser, "search.set", items=[{"title": "Soup", "path": "a"}])
    monkeypatch.setattr("veil.core.community.runner.Runner.run", lambda *_a, **_k: pytest.fail("A program was started."))  # fmt: skip
    browser.get("/api/search?text=soup")
    browser.get("/api/statistics/habits")
    ready.addons.calendar_feeds.read("x-hello", "one", TODAY, TODAY)


# --- Sharing ---


def give(giver: Browser, receiver: Person, mode: str = "copy", item: str = "soup") -> str:
    body = {"addon": "x-hello", "kind": "item", "item": item, "people": {receiver.id: mode}}
    assert giver.post("/api/shares/give", body).status == 200
    share = str(receiver.browser.get("/api/shares").json["got"][0]["id"])
    assert receiver.browser.post("/api/shares/answer", {"id": share, "accept": True}).status == 200
    return share


SOUP: dict[str, Any] = {"id": "soup", "title": "Soup", "text": "Boil **it**.", "facts": [["Time", "10 min"]], "data": {"salt": [1, "2"]}}  # fmt: skip


def test_sharing_from_one_person_to_another(ready: Application, browser: Browser) -> None:
    ben = invite(ready, browser, "Ben")
    tell(browser, "sharing.put", **SOUP)
    assert ben.browser.get("/api/shares").json["got"] == []  # Preparing it gives it to nobody.
    share = give(browser, ben)
    seen = ben.browser.get(f"/api/shared/{share}").json
    assert seen["title"] == "Soup" and seen["text"] == "Boil **it**." and seen["whole"] is True
    assert "salt" not in json.dumps(seen)
    tell(browser, "sharing.put", **{**SOUP, "title": "Better soup"})
    assert ben.browser.get(f"/api/shared/{share}").json["title"] == "Better soup"
    if "x-hello" not in ben.space.addons.stands:
        assert ben.browser.post("/api/addons", {"id": "x-hello", "enabled": True}).status == 200
    job = ben.browser.post("/api/shared/keep", {"id": share}).json["job"]
    assert finish(ben.space.jobs, job["id"]).state == "succeeded"
    (copy,) = tell(ben.browser, "sharing.received")
    assert copy["title"] == "Better soup" and copy["data"] == SOUP["data"]
    assert tell(browser, "sharing.received") == [] and tell(ben.browser, "sharing.list") == []
    tell(ben.browser, "sharing.remove", id=copy["id"], received=True)
    assert tell(ben.browser, "sharing.received") == [] and len(tell(browser, "sharing.list")) == 1
    tell(browser, "sharing.remove", id="soup")
    assert ben.browser.get(f"/api/shared/{share}").status == 404
    tell(
        browser, "sharing.put", **{**SOUP, "text": "A secret"}
    )  # Another thing with the same name is not shared.
    assert "A secret" not in ben.browser.get(f"/api/shared/{share}").body.decode()


def test_an_addon_never_shares_by_itself(ready: Application, browser: Browser) -> None:
    """Only the page of Veil can give something away, and only what was prepared by the same person."""
    ben = invite(ready, browser, "Ben")
    for service in ("shares.give", "sharing.choose", "sharing.give", "share"):
        tell(browser, service, 400, id="soup", people={ben.id: "read"})
    body = {"addon": "x-hello", "kind": "item", "item": "soup", "people": {ben.id: "read"}}
    assert browser.post("/api/shares/give", body).status in {400, 404}
    tell(browser, "sharing.put", **SOUP)
    assert ben.browser.post("/api/shares/give", body).status in {400, 404}
    without = {key: value for key, value in SOUP.items() if key != "data"}
    tell(browser, "sharing.put", **{**without, "id": "tea"})
    assert browser.get("/api/shares/of?addon=x-hello&kind=item&item=tea").json["modes"] == ["read"]


@pytest.mark.parametrize("wrong", [
    {"id": ""}, {"id": "../a"}, {"title": ""}, {"text": "x" * 100_001}, {"facts": [["a"]]}, {"facts": [["a", 5]]}, {"facts": "ab"}, {"pairs": [["a", "b"]] * 201},
    {"data": "x" * 1024**2}, {"text": ["a"]},
])  # fmt: skip
def test_wrong_things_cannot_be_prepared(ready: Application, browser: Browser, wrong: dict[str, Any]) -> None:
    tell(browser, "sharing.put", 400, **{**SOUP, **wrong})
    assert tell(browser, "sharing.list") == []


def test_there_is_an_end_to_prepared_things(ready: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(told, "MAX_ITEMS", 2)
    for name in ("a", "b", "a"):
        tell(browser, "sharing.put", id=name, title=name)
    tell(browser, "sharing.put", 400, id="c", title="c")


def test_received_copies_have_an_end_and_are_not_passed_on(ready: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    ben, clara = invite(ready, browser, "Ben"), invite(ready, browser, "Clara", "pink")
    tell(browser, "sharing.put", **SOUP)
    share = give(browser, ben)
    if "x-hello" not in ben.space.addons.stands:
        assert ben.browser.post("/api/addons", {"id": "x-hello", "enabled": True}).status == 200

    def keep() -> str:
        job = ben.browser.post("/api/shared/keep", {"id": share}).json["job"]
        return finish(ben.space.jobs, job["id"]).state

    assert keep() == "succeeded"
    (copy,) = tell(ben.browser, "sharing.received")
    again = {"addon": "x-hello", "kind": "item", "item": copy["id"], "people": {clara.id: "read"}}
    assert ben.browser.post("/api/shares/give", again).status == 404
    monkeypatch.setattr(told, "MAX_ITEMS", 1)
    assert keep() == "failed"
    assert len(tell(ben.browser, "sharing.received")) == 1


# --- Rest, and what happens to all of it ---


def test_an_addon_may_ask_for_a_little_time(ready: Application, browser: Browser) -> None:
    tell(browser, "stay_awake", seconds=600)
    stand = ready.addons.stands["x-hello"]
    wait_for(lambda: stand.present is not None)
    assert not stand.rest()
    tell(browser, "stay_awake", seconds=0)
    wait_for(stand.rest)
    for seconds in (-1, told.MAX_AWAKE + 1, "long", None, True):
        tell(browser, "stay_awake", 400, seconds=seconds)


def test_addons_and_people_never_see_each_other(
    shop: Repository, ready: Application, browser: Browser
) -> None:
    shop.offer(second(id="other", name="Other"))
    install(ready, "other")
    ben = invite(ready, browser, "Ben")
    tell(browser, "search.set", items=[{"title": "Soup", "path": "a"}])
    tell(browser, "sharing.put", **SOUP)
    assert ready.addons.stands["x-other"].find_items(Query.of("soup")) == []
    reply = browser.post("/api/addons/x-other/ask", {"service": "sharing.list", "given": {}})
    assert reply.json["answer"] == []
    assert not [one for one in ben.browser.get("/api/search?text=soup").json["groups"] if one["addon"] == "x-hello"]  # fmt: skip


def test_forgetting_an_addon_removes_what_it_told(ready: Application, browser: Browser) -> None:
    tell(browser, "remind", topic="one", title="A", key="a", at=time.time() + 900)
    tell(browser, "dates.set", feed="one", items=[{"title": "One", "day": "2026-03-09"}])
    tell(browser, "search.set", items=[{"title": "Soup", "path": "a"}])
    tell(browser, "measures.add", measure="one")
    tell(browser, "sharing.put", **SOUP)
    tables = ("reminders", "dates", "findable", "numbers", "shared")

    def rows() -> list[int]:
        return [ready.database.read(f"SELECT COUNT(*) AS n FROM community_{name}")[0]["n"] for name in tables]  # noqa: S608 - fixed names

    assert rows() == [1] * 5
    ready.community.remove("x-hello", keep_data=False)
    wait_for(lambda: rows() == [0] * 5)
