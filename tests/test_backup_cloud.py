# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatic backups at a service: when they happen, what is deleted, and that nothing happens if they are off."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pytest

from tests.helpers import Browser, finish, wait_for
from tests.storage_servers import DAV, S3, Storage
from tests.test_backup import API, PHRASE, quick_keys
from veil.app import Application
from veil.core.backup import cloud, schedule
from veil.core.backup.archive import Archive
from veil.core.backup.center import Backups
from veil.core.errors import Problem
from veil.core.services.base import ServiceProblem
from veil.core.services.folder import MARK

__all__ = ["quick_keys"]
DAY = 24 * 3600.0
PLAN: dict[str, Any] = {
    "often": "daily", "at": "", "files": [], "encrypted": True, "passphrase": PHRASE, "keep": 3,
}  # fmt: skip


@pytest.fixture
def storage() -> Iterator[Storage]:
    server = Storage()
    yield server
    server.close()


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 3, 10, 12, 0).timestamp()

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(veil: Application) -> Clock:
    found = Clock()
    veil.backups._clock = veil.backups.alarm._clock = found
    return found


@pytest.fixture(params=["s3", "webdav"])
def service(request: pytest.FixtureRequest, veil: Application, browser: Browser, storage: Storage, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> str:  # fmt: skip
    monkeypatch.setattr("veil.core.services.base.WAITS", ())
    veil.services._client = storage.client()
    values = S3 if request.param == "s3" else DAV
    reply = browser.post("/api/services", {"type": request.param, "name": "My cloud", "values": values})
    return str(reply.json["id"])


def plan(browser: Browser, place: str, /, **values: Any) -> Any:
    return browser.post(f"{API}/plan", {"plan": {**PLAN, "service": place, **values}})


def there(storage: Storage) -> list[str]:
    return sorted(
        name.rsplit("/", 1)[-1]
        for name in storage.files
        if "veil-backups/" in name and not name.endswith(MARK)
    )


def ring(veil: Application, clock: Clock) -> Any:
    """Wait for the time of the next backup, and for the backup."""
    before = {job.id for job in veil.jobs.all()}
    assert veil.backups.alarm.at is not None
    clock.now = max(clock.now, veil.backups.alarm.at)
    veil.backups.look()
    (job,) = [job for job in veil.jobs.all() if job.id not in before]
    return finish(veil.jobs, job.id)


# --- The plan ---


def alarms() -> list[threading.Timer]:
    return [
        thread for thread in threading.enumerate()
        if isinstance(thread, threading.Timer) and "Alarm" in getattr(thread.function, "__qualname__", "")
    ]  # fmt: skip


def test_without_automatic_backups_nothing_waits(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    assert alarms() == [] and not veil.backups.alarm.waits
    clock.now += 400 * DAY
    veil.backups.look()
    assert not any(job.addon == "backup" for job in veil.jobs.all()) and there(storage) == []
    assert plan(browser, service).status == 200
    assert len(alarms()) == 1 and veil.backups.alarm.waits
    assert plan(browser, service, often="off").status == 200
    wait_for(lambda: alarms() == [])
    assert browser.get(API).json["next"] == 0


def moment(*parts: int) -> float:
    return datetime(*parts).timestamp()  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("before", "often", "at", "after"),
    [
        ((2027, 3, 10, 12, 0), "daily", "", (2027, 3, 11, 12, 0)),
        ((2027, 3, 10, 3, 31), "daily", "03:30", (2027, 3, 11, 3, 30)),
        ((2027, 3, 10, 12, 0), "three_days", "", (2027, 3, 13, 12, 0)),
        ((2027, 12, 30, 12, 0), "weekly", "23:59", (2028, 1, 6, 23, 59)),
        ((2027, 1, 31, 12, 0), "monthly", "", (2027, 2, 28, 12, 0)),
        ((2027, 12, 31, 12, 0), "monthly", "00:00", (2028, 1, 31, 0, 0)),
    ],
)
def test_the_next_time(before: tuple[int, ...], often: str, at: str, after: tuple[int, ...]) -> None:
    assert schedule.following(moment(*before), often, at) == moment(*after)


def test_the_first_backup_comes_soon_or_at_the_chosen_time(
    veil: Application, browser: Browser, service: str, clock: Clock
) -> None:
    assert plan(browser, service).json["next"] == clock.now + schedule.SOON
    plan(browser, service, often="off")
    assert plan(browser, service, at="18:30").json["next"] == moment(2027, 3, 10, 18, 30)
    assert plan(browser, service, at="08:15").json["next"] == moment(2027, 3, 11, 8, 15)


@pytest.mark.parametrize(
    "values",
    [
        {"often": "hourly"}, {"at": "25:00"}, {"at": "3 o'clock"}, {"keep": 4}, {"keep": 0}, {"keep": "5"},
        {"files": ["../x"]}, {"files": "cards"}, {"encrypted": "yes"}, {"passphrase": "short"}, {"passphrase": 5},
        {"passphrase": ""}, {"service": ""}, {"service": "unknown"}, {"service": 5}, {"more": 1},
    ],
)  # fmt: skip
def test_a_strange_plan_is_refused(
    veil: Application, browser: Browser, service: str, values: dict[str, Any]
) -> None:
    assert plan(browser, service, **values).status in {400, 404}
    assert veil.backups.alarm.at is None and browser.get(API).json["plan"]["often"] == "off"


def test_the_passphrase_never_comes_back(veil: Application, browser: Browser, service: str) -> None:
    reply = plan(browser, service)
    assert reply.json["plan"]["has_passphrase"] is True and PHRASE.encode() not in reply.body
    assert PHRASE.encode() not in browser.get(API).body
    # Without a new one, the one before stays.
    assert plan(browser, service, passphrase="", keep=10).status == 200
    assert veil.backups.settings.get("passphrase") == PHRASE


def test_a_service_in_use_stays(veil: Application, browser: Browser, service: str) -> None:
    plan(browser, service)
    reply = browser.post("/api/services/remove", {"id": service})
    assert reply.status == 409 and "Backups" in reply.json["error"]


# --- Backups that happen by themselves ---


def test_backups_come_and_the_oldest_go(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    plan(browser, service)
    made = []
    for number in range(5):
        job = ring(veil, clock)
        assert job.state == "succeeded", job.error
        made.append(job.result["name"])
        assert there(storage) == made[-3:], number
        state = browser.get(API).json
        assert state["last"] == clock.now and state["next"] == clock.now + DAY and state["problem"] == ""
    listed = browser.get(f"{API}/snapshots?service={service}").json["snapshots"]
    assert [item["name"] for item in listed] == made[:1:-1]
    assert all(item["encrypted"] and item["own"] and item["version"] for item in listed)


def test_only_own_backups_are_deleted(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    plan(browser, service)
    first = ring(veil, clock).result["name"]
    folder = next(name for name in storage.files if name.endswith(first)).removesuffix(first)
    other = cloud.new_name("0" * 16, True, True, 1.0)
    strange = [other, "holiday.jpg", "veil-notes.txt", f"{first}.old", first.replace("veil-", "veil-x", 1)]
    for name in strange:
        storage.files[folder + name] = b"mine"
    storage.files["photos/2027/a.jpg"] = b"mine"
    for _ in range(5):
        ring(veil, clock)
    assert all(storage.files[folder + name] == b"mine" for name in strange)
    assert storage.files["photos/2027/a.jpg"] == b"mine"
    assert (
        len([name for name in there(storage) if veil.services.installation in name and name not in strange])
        == 3
    )
    listed = browser.get(f"{API}/snapshots?service={service}").json["snapshots"]
    assert [item["own"] for item in listed] == [True] * 3 + [False]


def test_the_alarm_does_not_start_a_second_one(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    plan(browser, service)
    go = threading.Event()
    real = cloud.send
    monkeypatch.setattr(cloud, "send", lambda *given: (go.wait(20), real(*given)))
    job = veil.backups.send_now()
    veil.backups._ring()
    with pytest.raises(Problem, match="on its way"):
        veil.backups.send_now()
    go.set()
    assert finish(veil.jobs, job.id).state == "succeeded"
    assert len([item for item in veil.jobs.all() if item.kind == "send"]) == 1 == len(there(storage))


def test_nothing_is_deleted_if_the_service_hides_the_new_backup(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    """Such a service may also be wrong about the old ones."""
    plan(browser, service, keep=3)
    for _ in range(4):
        clock.now += 24 * 3600
        assert finish(veil.jobs, veil.backups.send_now().id).state == "succeeded"
    folder, own = veil.backups._folder(), veil.services.installation
    kept = there(storage)
    clock.now += 24 * 3600
    assert cloud.prune(folder, cloud.new_name(own, False, True, clock.now), own, 1) == 0
    assert there(storage) == kept and len(kept) == 3
    assert cloud.prune(folder, kept[-1], own, 1) == 2 and there(storage) == kept[-1:]


@pytest.mark.parametrize("fault", ["upload", "damaged", "listing"])
def test_a_failed_backup_deletes_nothing(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:  # fmt: skip
    plan(browser, service)
    made = [ring(veil, clock).result["name"] for _ in range(3)]
    deleted: list[str] = []
    monkeypatch.setattr(cloud, "prune", lambda *_: deleted.extend(["asked"]))
    if fault == "listing":
        monkeypatch.undo()
        monkeypatch.setattr(cloud, "snapshots", lambda folder: [])  # The service hides the new one.
        assert ring(veil, clock).result["removed"] == 0
        assert set(made) < set(there(storage))
        return
    if fault == "upload":

        def broken(*_: Any) -> None:
            raise ServiceProblem("The service does not answer.", later=True)

        monkeypatch.setattr("veil.core.services.folder.ScopedFolder.upload", broken)
    else:
        monkeypatch.setattr(cloud, "_read", lambda *_: b"something else")
    job = ring(veil, clock)
    assert job.state == "failed" and there(storage) == made and deleted == []
    state = browser.get(API).json
    assert state["problem"] == job.error and state["failures"] == 1 and state["last"] < clock.now


def test_it_tries_again_a_few_times_and_then_waits(
    veil: Application, browser: Browser, service: str, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> None:
        raise ServiceProblem("The service does not answer.", later=True)

    plan(browser, service)
    with monkeypatch.context() as patch:
        patch.setattr("veil.core.services.folder.ScopedFolder.upload", broken)
        waits = []
        for _ in range(6):
            ring(veil, clock)
            waits.append(browser.get(API).json["next"] - clock.now)
    assert waits == [*schedule.PAUSES, DAY, DAY]
    assert ring(veil, clock).state == "succeeded"
    state = browser.get(API).json
    assert state["failures"] == 0 and state["problem"] == "" and state["next"] == clock.now + DAY


def test_a_missed_backup_is_made_after_sleep_and_after_a_restart(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    plan(browser, service, often="weekly")
    ring(veil, clock)
    # The computer slept for a month. Nothing rang, but somebody opens a page.
    clock.now += 30 * DAY
    assert len(there(storage)) == 1
    browser.get("/api/addons")
    wait_for(lambda: len(there(storage)) == 2 and veil.backups.alarm.at == clock.now + 7 * DAY)
    # Veil was closed for a month. One backup is enough, soon after the start.
    clock.now += 30 * DAY
    veil.backups.plan()
    assert veil.backups.alarm.at == clock.now + schedule.SOON
    browser.get("/api/addons")
    assert len(there(storage)) == 2


def test_the_alarm_sleeps_until_the_exact_time(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    class Timer:
        daemon = False

        def __init__(self, seconds: float, *_: Any) -> None:
            waits.append(seconds)

        def start(self) -> None: ...

        def cancel(self) -> None: ...

    monkeypatch.setattr("threading.Timer", Timer)
    clock, rang = Clock(), []
    alarm = schedule.Alarm(lambda: rang.append(clock.now), clock)
    start = clock.now
    alarm.set(start + 5000)
    assert waits == [5000]
    alarm.set(start + 30 * DAY)
    assert waits[-1] == schedule.LONGEST and schedule.LONGEST >= 3600
    clock.now += 30 * DAY - 100
    alarm.look(True)
    assert waits[-1] == 100 and rang == []
    clock.now += 100
    alarm.look(True)
    alarm.look()
    assert len(rang) == 1 and len(waits) == 3
    alarm.close()
    alarm.set(start)
    assert len(waits) == 3


def test_a_cancelled_backup_is_not_repeated_at_once(
    veil: Application, browser: Browser, service: str, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan(browser, service)
    started = threading.Event()

    def slow(folder: Any, name: str, path: Any, tell: Any) -> None:
        started.set()
        while True:
            tell(0)
            time.sleep(0.01)

    monkeypatch.setattr(cloud, "send", slow)
    job = browser.post(f"{API}/send", {}).json["job"]["id"]
    assert started.wait(5) and browser.post(f"{API}/send", {}).status == 409
    veil.jobs.cancel(job)
    assert finish(veil.jobs, job).state == "cancelled"
    assert browser.get(API).json["next"] == clock.now + DAY


def test_closing_veil_is_no_failure(
    veil: Application, browser: Browser, service: str, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan(browser, service)
    started = threading.Event()

    def slow(folder: Any, name: str, path: Any, tell: Any) -> None:
        started.set()
        while True:
            tell(0)
            time.sleep(0.01)

    monkeypatch.setattr(cloud, "send", slow)
    browser.post(f"{API}/send", {})
    assert started.wait(5)
    veil.backups.close()
    veil.jobs.close()
    assert veil.backups._state()["failures"] == 0


# --- From the service back to Veil ---


@pytest.mark.parametrize("encrypted", [True, False])
def test_a_backup_at_a_service_can_be_loaded_and_restored(
    veil: Application,
    browser: Browser,
    service: str,
    storage: Storage,
    clock: Clock,
    tmp_path: Any,
    encrypted: bool,
) -> None:
    plan(browser, service, encrypted=encrypted, files=["cards/media"])
    name = ring(veil, clock).result["name"]
    assert ("locked" if encrypted else "open") in name and "-files-" in name
    data = browser.get(f"{API}/snapshots/{name}?service={service}")
    (tmp_path / "it").write_bytes(data.body)
    assert data.status == 200 and name in str(data.headers)
    with Archive(tmp_path / "it", PHRASE) as found:
        assert found.about.sealed == encrypted and ("booru" in str(found.secrets())) == encrypted
    reply = browser.post(f"{API}/restore", {"service": service, "name": name, "passphrase": PHRASE})
    job = finish(veil.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded" and browser.get(API).json["restore"]["state"] == "ready"
    assert not list(job.folder.glob("*.veilbackup"))


@pytest.mark.parametrize(
    "name", ["../secret", "holiday.jpg", MARK, "veil-20270310-120000-1.1.0-files-open-x-y.veilbackup"]
)
def test_other_files_cannot_be_reached(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock, name: str
) -> None:
    plan(browser, service)
    ring(veil, clock)
    with pytest.raises(Problem):
        veil.backups.open(service, name)
    assert browser.post(f"{API}/restore", {"service": service, "name": name, "passphrase": ""}).status == 404


def test_a_lost_passphrase_is_reported_calmly(
    veil: Application, browser: Browser, service: str, storage: Storage, clock: Clock
) -> None:
    """After the restore of a backup without secrets, for example."""
    plan(browser, service)
    veil.backups.settings.set("passphrase", "")
    assert ring(veil, clock).state == "failed" and there(storage) == []
    assert "Enter the passphrase" in browser.get(API).json["problem"]


def test_backups_are_only_for_the_owner(veil: Application, server: Browser) -> None:
    for path in ("", "/contents", "/snapshots", "/snapshots/x"):
        assert server.get(f"{API}{path}").status == 401
    for path in ("plan", "make", "send", "file", "restore", "apply", "back", "dismiss"):
        assert server.post(f"{API}/{path}", {}).status in {401, 403}
    assert isinstance(veil.backups, Backups)
