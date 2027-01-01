# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Clouds and devices at home where Veil may keep files, and what they must never reach."""

from __future__ import annotations

import io
import logging
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Browser
from tests.storage_servers import AT_HOME, DAV, PASSWORD, S3, SECRET, Storage
from veil.app import Application
from veil.core.errors import Problem
from veil.core.services import s3
from veil.core.services.base import ServiceProblem, StorageService
from veil.core.services.folder import MARK, ScopedFolder
from veil.core.services.registry import MAX_SERVICES, clean_folder
from veil.core.services.s3 import S3Storage, sign
from veil.core.services.webdav import WebDavStorage
from veil.security.outbound import OutboundClient, OutboundError
from veil.security.service_client import ServiceClient, is_home_address, service_address


@pytest.fixture
def storage() -> Iterator[Storage]:
    server = Storage()
    yield server
    server.close()


def quiet(seconds: float) -> None:
    """Tests do not wait between two tries."""


@pytest.fixture(params=["s3", "webdav"])
def service(request: pytest.FixtureRequest, storage: Storage) -> StorageService:
    if request.param == "s3":
        return S3Storage(storage.client(), S3, pause=quiet)
    return WebDavStorage(storage.client(), DAV, pause=quiet)


# --- Both kinds of services ---


def put(folder: ScopedFolder, name: str, data: bytes) -> int:
    told: list[int] = []
    folder.upload(name, io.BytesIO(data), len(data), told.append)
    return sum(told)


def test_files_go_there_and_come_back(service: StorageService, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(s3, "LARGE", 300_000)
    monkeypatch.setattr(s3, "PART", 200_000)
    service.test_connection()
    folder = ScopedFolder(service, "my veil/a", "veil-drop", "me")
    assert list(folder.list()) == [] and folder.stat("one") is None
    assert storage.files == {}, "only looking leaves nothing behind"
    files = {"empty": b"", "one": b"1", "small": os.urandom(250_000), "large": os.urandom(650_001)}
    for name, data in files.items():
        assert put(folder, name, data) == len(data), "the progress ends where the file ends"
    assert {entry.name: entry.size for entry in folder.list()} == {name: len(data) for name, data in files.items()}  # fmt: skip
    assert folder.usage() == sum(map(len, files.values()))
    assert set(storage.files) == {f"my veil/a/veil-drop/{name}" for name in (*files, MARK)}
    for name, data in files.items():
        with folder.download(name) as download:
            assert b"".join(iter(download.read, b"")) == data and download.total == len(data)
    with folder.download("large", 1000, 3000) as download:
        assert b"".join(iter(download.read, b"")) == files["large"][1000:3000]
        assert (download.size, download.start, download.total) == (2000, 1000, 650_001)
    folder.delete("small")
    folder.delete("small")  # It is gone already.
    assert folder.stat("small") is None and storage.uploads == {}


def test_a_folder_of_somebody_else_stays_untouched(service: StorageService, storage: Storage) -> None:
    storage.folders.add("veil-drop")
    storage.files["veil-drop/photo.jpg"] = b"mine"
    folder = ScopedFolder(service, "", "veil-drop", "me")
    for action in (folder.prepare, lambda: list(folder.list()), lambda: put(folder, "x", b"x"), lambda: folder.delete("photo.jpg"),
                   lambda: folder.download("photo.jpg"), lambda: folder.stat("photo.jpg")):  # fmt: skip
        with pytest.raises(ServiceProblem, match="not from Veil"):
            action()
    assert storage.files == {"veil-drop/photo.jpg": b"mine"}


@pytest.mark.parametrize("mark", [b'{"veil": "veil-backups", "owner": "me"}', b'{"veil": "veil-drop"}', b"[]", b"no", b"", b"x" * 5000, b'{"veil": "veil-drop", "owner": "you"}'])  # fmt: skip
def test_a_wrong_mark_is_refused(service: StorageService, storage: Storage, mark: bytes) -> None:
    storage.folders.add("veil-drop")
    storage.files |= {f"veil-drop/{MARK}": mark, "veil-drop/a": b"1"}
    with pytest.raises(ServiceProblem, match="Choose another folder"):
        ScopedFolder(service, "", "veil-drop", "me").delete("a")
    assert "veil-drop/a" in storage.files


@pytest.mark.parametrize("name", ["../a", "a/b", "..", ".", "", "a..b", "/a", "a\\b", MARK, "a\n", "a?b", "%2e%2e", "é", "a" * 201, ".hidden"])  # fmt: skip
def test_no_name_leaves_the_folder(service: StorageService, storage: Storage, name: str) -> None:
    folder = ScopedFolder(service, "", "veil-drop", "me")
    folder.prepare()
    before, asked = dict(storage.files), len(storage.log)
    for action in (folder.stat, folder.delete, folder.download, lambda name: put(folder, name, b"x")):
        with pytest.raises(ServiceProblem, match="does not belong to Veil"):
            action(name)
    assert storage.files == before and len(storage.log) == asked


def test_foreign_files_next_to_ours_are_not_seen(service: StorageService, storage: Storage) -> None:
    folder = ScopedFolder(service, "", "veil-drop", "me")
    put(folder, "ours", b"1")
    storage.files |= {"other/photo": b"2", "veil-dropped/x": b"3", "veil-drop/with space": b"4", "veil-drop/sub/x": b"5"}  # fmt: skip
    assert [entry.name for entry in folder.list()] == ["ours"]


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_busy_service_is_asked_again(service: StorageService, storage: Storage, status: int) -> None:
    folder = ScopedFolder(service, "", "veil-drop", "me")
    folder.prepare()
    left = [status, status]
    storage.trouble = lambda method, path: left.pop() if method == "PUT" and left else None
    assert put(folder, "a", b"hello") == 5, "failed tries do not count"
    assert left == [] and folder.stat("a") is not None
    storage.trouble = lambda method, path: status
    with pytest.raises(ServiceProblem, match="busy") as caught:
        folder.stat("a")
    assert caught.value.later and "secret details" not in str(caught.value)


def test_a_broken_upload_leaves_nothing(service: StorageService, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(s3, "LARGE", 100_000)
    monkeypatch.setattr(s3, "PART", 100_000)
    folder = ScopedFolder(service, "", "veil-drop", "me")
    folder.prepare()

    class StopNow(Exception):
        pass

    sent = 0

    def tell(count: int) -> None:
        nonlocal sent
        sent += count
        if sent > 150_000:
            raise StopNow

    with pytest.raises(StopNow):
        folder.upload("a", io.BytesIO(bytes(400_000)), 400_000, tell)
    assert set(storage.files) == {f"veil-drop/{MARK}"} and storage.uploads == {}
    with pytest.raises(ServiceProblem, match="shorter"):
        folder.upload("a", io.BytesIO(b"abc"), 5)
    assert set(storage.files) == {f"veil-drop/{MARK}"}


def test_wrong_words_are_explained_and_never_repeated(storage: Storage) -> None:
    client = storage.client()
    cases = [
        (S3Storage(client, {**S3, "secret": "wrong"}), "secret key does not fit"),
        (S3Storage(client, {**S3, "key": "wrong"}), "does not know this key"),
        (S3Storage(client, {**S3, "bucket": "wrong"}), "no bucket with this name"),
        (WebDavStorage(client, {**DAV, "password": "wrong"}), "refused the name or the password"),
        (WebDavStorage(client, {**DAV, "url": "https://nas.local/dav/none"}), "nothing at this address"),
    ]
    for service, words in cases:
        with pytest.raises(ServiceProblem, match=words) as caught:
            service.test_connection()
        assert "wrong" not in str(caught.value) and "secret details" not in str(caught.value)


@pytest.mark.parametrize(("status", "words"), [(301, "address"), (307, "address"), (404, "Check the address"), (418, "error"), (507, "no room")])  # fmt: skip
def test_redirects_are_never_followed(
    service: StorageService, storage: Storage, status: int, words: str
) -> None:
    storage.trouble = lambda method, path: status
    with pytest.raises(ServiceProblem, match=words):
        service.test_connection()
    assert len(storage.log) == 1
    # Whatever the service sends along with such an answer is not the file.
    for start in (0, 5):
        with pytest.raises(ServiceProblem):
            service.download_stream("a", start)


# --- The signature ---


@pytest.mark.parametrize(("query", "signature"), [
    ({"lifecycle": ""}, "fea454ca298b7da1c68078a5d1bdbfbbe0d65c699e0f91ac7a200a0136783543"),
    ({"prefix": "J", "max-keys": "2"}, "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7"),
])  # fmt: skip
def test_requests_are_signed_like_in_the_examples_of_the_standard(
    query: dict[str, str], signature: str
) -> None:
    # These keys are printed in the public description of the signature. They open nothing.
    key, secret = "AKIAIOSFODNN7" + "EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCY" + "EXAMPLEKEY"
    _, headers = sign("GET", "examplebucket.s3.amazonaws.com", "/", query, s3.EMPTY, key=key, secret=secret,
                      region="us-east-1", now=datetime(2013, 5, 24, tzinfo=UTC))  # fmt: skip
    assert headers["Authorization"].endswith(f"Signature={signature}")


# --- Where a service may be ---


@pytest.mark.parametrize("url", [
    "ftp://a.example", "https://", "https://a b.example", "https://me:pass@a.example", "https://a.example/?x=1", "https://a.example/#x",
    "https://a.example:22", "https://a.example:0", "https://a.example:99999", "https://a.example:x", "//a.example", "a.example",
    "https://a.example\\@b.example", "https://a%2eexample/", "https://[fe80::1%25eth0]/", "http://a.example",
])  # fmt: skip
def test_strange_addresses_are_refused(url: str) -> None:
    with pytest.raises(OutboundError):
        service_address(url)


def test_no_encryption_only_at_home() -> None:
    for allowed in ({"home": True}, {"plain": True}, {}):
        with pytest.raises(OutboundError, match="http://"):
            service_address("http://nas.local", **allowed)
    place = service_address("http://nas.local:9000/a/", home=True, plain=True)
    assert (place.url, place.port, place.secure, place.name) == ("http://nas.local:9000/a", 9000, False, "nas.local:9000")  # fmt: skip


ALWAYS_WRONG = ["127.0.0.1", "127.9.9.9", "0.0.0.0", "169.254.169.254", "169.254.1.1", "100.64.0.1", "224.0.0.1", "255.255.255.255", "::1", "fe80::1",
                "fe80::1%eth0", "::ffff:127.0.0.1", "::ffff:169.254.169.254", "::", "ff02::1", "64:ff9b::7f00:1", "2002:7f00:1::", "198.18.0.1", "192.0.2.1", "fd00:ec2::254"]  # fmt: skip


@pytest.mark.parametrize("address", ALWAYS_WRONG)
@pytest.mark.parametrize("home", [False, True])
def test_these_addresses_stay_forbidden_whatever_is_allowed(
    storage: Storage, address: str, home: bool
) -> None:
    storage.address = [address]
    for more in ([], [AT_HOME if home else "93.184.216.34"]):  # One good address does not excuse a bad one.
        storage.address = [*more, address]
        with pytest.raises(ServiceProblem):
            S3Storage(storage.client(), {**S3, "home": home}, pause=quiet).test_connection()
    assert storage.log == []


@pytest.mark.parametrize(
    "address", ["192.168.7.20", "10.1.2.3", "172.16.0.9", "172.31.255.1", "fd12:3456::1"]
)
def test_addresses_at_home_need_the_word_of_the_owner(storage: Storage, address: str) -> None:
    assert is_home_address(address)
    storage.address = [address]
    with pytest.raises(ServiceProblem, match="Allow that"):
        S3Storage(storage.client(), {**S3, "home": False}, pause=quiet).test_connection()
    assert storage.log == []
    S3Storage(storage.client(), S3).test_connection()


def test_a_public_server_never_gets_a_request_without_encryption(storage: Storage) -> None:
    storage.address = ["93.184.216.34"]
    service = S3Storage(storage.client(), {**S3, "url": "http://nas.local:9000", "plain": True}, pause=quiet)
    with pytest.raises(ServiceProblem, match="Without encryption"):
        service.test_connection()
    assert storage.log == []


def test_a_service_is_never_veil_itself(storage: Storage) -> None:
    asked: list[tuple[str, int]] = []

    def own(address: str, port: int) -> bool:
        asked.append((address, port))
        return True

    client = ServiceClient(storage.outbound(), own)
    with pytest.raises(ServiceProblem, match="Veil itself"):
        S3Storage(client, S3, pause=quiet).test_connection()
    assert asked[0] == (AT_HOME, 9000) and storage.log == []


def test_veil_knows_its_own_address(
    veil: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.app.network_addresses", lambda: ["192.168.7.9"])
    assert veil.is_veil("192.168.7.9", browser.port)
    assert not veil.is_veil("192.168.7.9", browser.port + 1) and not veil.is_veil(
        "192.168.7.10", browser.port
    )


@pytest.mark.parametrize("target", ["https://b.example/", "/a b", "/a\r\nX: 1", "/é", ""])
def test_only_clean_requests_leave(storage: Storage, target: str) -> None:
    place = service_address("https://nas.local", home=True)
    with pytest.raises(OutboundError, match="not allowed"):
        storage.client().open(place, "GET", target, headers={}, max_bytes=1, total_timeout=1)
    with pytest.raises(OutboundError, match="not allowed"):
        storage.client().open(place, "CONNECT", "/", headers={}, max_bytes=1, total_timeout=1)


@pytest.mark.parametrize("value", ["../x", "a/../b", "a//b", ".", "..", "a\\b", "a/./b", "x" * 101, "/".join("abcdefghi"), "a%2fb", "é"])  # fmt: skip
def test_the_folder_of_the_owner_cannot_lead_away(value: str) -> None:
    with pytest.raises(Problem, match="Folder"):
        clean_folder(value)


def test_usual_folders_are_fine() -> None:
    assert [clean_folder(value) for value in ("", "/", "home", "/My files/veil 2/")] == ["", "", "home", "My files/veil 2"]  # fmt: skip


# --- The list of services ---


@pytest.fixture
def at_home(veil: Application, storage: Storage) -> Application:
    veil.services.client = storage.client()
    return veil


def save(browser: Browser, kind: str = "s3", values: Any = S3, **more: Any) -> Any:
    return browser.post("/api/services", {"type": kind, "name": "My cloud", "values": values, **more})


def test_passwords_go_in_and_never_out(at_home: Application, browser: Browser, storage: Storage, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:  # fmt: skip
    caplog.set_level(logging.DEBUG)
    assert browser.get("/api/services").json["services"] == []
    replies = [save(browser), save(browser, "webdav", DAV), browser.get("/api/services")]
    assert [item["name"] for item in replies[2].json["services"]] == ["My cloud", "My cloud"]
    replies += [
        save(browser, values={**S3, "secret": SECRET + "x"}),
        save(browser, "webdav", {**DAV, "user": "you"}),
    ]
    assert [reply.status for reply in replies] == [200, 200, 200, 502, 502]
    for secret in (SECRET, PASSWORD):
        assert all(secret.encode() not in reply.body for reply in replies)
        assert secret not in caplog.text
        files = [path for path in at_home.folders.data.rglob("*") if path.is_file()]
        assert files and all(secret.encode() not in path.read_bytes() for path in files)


def test_a_new_address_needs_the_password_again(
    at_home: Application, browser: Browser, storage: Storage
) -> None:
    service = save(browser).json["id"]
    kept = {**S3, "secret": ""}
    assert save(browser, id=service, values={**kept, "folder": "deeper"}).status == 200
    asked = len(storage.log)
    for change in ({"url": "https://evil.example"}, {"plain": True}, {"home": False}):
        for path in ("/api/services", "/api/services/test"):
            reply = browser.post(
                path, {"type": "s3", "name": "x", "id": service, "values": {**kept, **change}}
            )
            assert reply.status == 400 and "again, because the address has changed" in reply.json["error"]
    assert len(storage.log) == asked, "no one was asked with the saved key"
    assert browser.get("/api/services").json["services"][0]["values"]["folder"] == "deeper"


def test_a_service_in_use_stays(at_home: Application, browser: Browser) -> None:
    service = save(browser).json["id"]
    at_home.services.tell_use("test", "Drop", lambda: [service])
    assert browser.get("/api/services").json["services"][0]["used_by"] == ["Drop"]
    reply = browser.post("/api/services/remove", {"id": service})
    assert reply.status == 409 and "Drop still uses" in reply.json["error"]
    at_home.services.forget_use("test")
    assert browser.post("/api/services/remove", {"id": service}).json["services"] == []
    assert at_home.database.read("SELECT * FROM secrets WHERE name LIKE 'service/%'") == []
    with pytest.raises(Problem, match="no longer exists"):
        at_home.services.folder(service, "veil-drop")


@pytest.mark.parametrize("body", [
    {}, {"type": "s3"}, {"type": "ftp", "name": "x", "values": S3}, {"type": "s3", "name": "", "values": S3}, {"type": "s3", "name": "a\nb", "values": S3},
    {"type": "s3", "name": "x", "values": {**S3, "more": 1}}, {"type": "s3", "name": "x", "values": {**S3, "bucket": ""}}, {"type": "s3", "name": "x", "values": {**S3, "home": 1}},
    {"type": "s3", "name": "x", "values": {**S3, "key": "a\r\nHost: b"}}, {"type": "s3", "name": "x", "values": []}, {"type": "s3", "name": "x", "values": {**S3, "url": 5}},
    {"type": "s3", "name": "x", "values": S3, "id": "none"}, {"type": "s3", "name": "x" * 61, "values": S3}, {"type": "s3", "name": "x", "values": {**S3, "key": "x" * 1001}},
])  # fmt: skip
def test_damaged_forms_are_refused(at_home: Application, browser: Browser, storage: Storage, body: dict[str, Any]) -> None:  # fmt: skip
    reply = browser.post("/api/services", body)
    assert reply.status in {400, 404} and "error" in reply.json
    assert browser.get("/api/services").json["services"] == [] and storage.log == []


def test_there_is_an_end_to_services(
    at_home: Application, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.core.services.registry.MAX_SERVICES", 2)
    assert MAX_SERVICES == 20
    assert [save(browser).status for _ in range(3)] == [200, 200, 400]


def test_the_folder_belongs_to_this_installation(
    at_home: Application, browser: Browser, storage: Storage
) -> None:
    service = save(browser, values={**S3, "folder": "home"}).json["id"]
    put(at_home.services.folder(service, "veil-drop"), "a", b"1")
    assert set(storage.files) == {"home/veil-drop/a", f"home/veil-drop/{MARK}"}
    assert at_home.services.installation == at_home.services.installation != ""
    at_home.host_database.write("UPDATE installation SET id = 'another'")
    with pytest.raises(ServiceProblem, match="Another Veil"):
        at_home.services.folder(service, "veil-drop").delete("a")
    assert list(at_home.services.folder(service, "veil-backups", shared=True).list()) == []


def test_real_connections_are_checked_like_all_others() -> None:
    """Without the test server, the usual client with real certificates is used."""
    client = ServiceClient(OutboundClient(lambda host: ["127.0.0.1"]), lambda address, port: False)
    with pytest.raises(OutboundError, match="computer on which Veil runs"):
        client.open(
            service_address("https://a.example", home=True),
            "GET",
            "/",
            headers={},
            max_bytes=1,
            total_timeout=1,
        )
