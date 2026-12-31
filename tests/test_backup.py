# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Backups and the way back: nothing is lost, nothing secret gets out, and nothing strange gets in."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import warnings
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.community import manifest
from tests.files import picture
from tests.helpers import PASSWORD, Browser, FakeWeb, finish
from veil.app import Application
from veil.core.backup import archive, rebuild
from veil.core.backup import swap as swap_module
from veil.core.backup.archive import Archive, Belongings, Damaged
from veil.core.backup.swap import DONE, FAILED, READY, TRYING, UNDONE, Swap
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.security import files as files_module
from veil.security import sealed
from veil.security.sealed import SealedReader, SealedWriter, WrongPassphrase

PHRASE = "seven quiet lanterns"
API = "/api/backup"


@pytest.fixture(autouse=True)
def quick_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sealed, "_N", 2**10)


def cards_of(app: Application) -> Any:
    return app.addons.addons["cards"]


def add_media(app: Application, tmp_path: Path, name: str, data: bytes = b"") -> str:
    """Keep a picture for a card, as an import does."""
    path = tmp_path / f"in-{name}"
    path.write_bytes(data or picture(3))
    store = cards_of(app)._parts().media
    kept, _ = store.add(path, name)
    media = str(app.database.read("SELECT id FROM cards_media WHERE name = ?", kept)[0]["id"])
    app.database.write("INSERT INTO cards_uses VALUES (?, ?)", 1, media)
    return media


@pytest.fixture
def full(veil: Application, tmp_path: Path) -> Application:
    """A Veil with something of everything."""
    veil.owner.set(PASSWORD)
    veil.home.change({"greeting": "own", "title": "Hello, sofa", "pinned": ["notes"]})
    veil.themes.save({"name": "Sea", "accent": "#0088aa", "surface": "#ffffff", "raised": "#eeeeee", "text": "#111111",
                      "roundness": 100, "density": "comfortable", "contrast": "normal"})  # fmt: skip
    veil.addons.addons["notes"].context.database.write(
        "INSERT INTO notes_notes (title, body, folder, tags, pinned, created, changed, version, words)"
        " VALUES ('Shopping', 'bread', '', '[]', 0, 1, 1, 1, '')"
    )
    add_media(veil, tmp_path, "sun.png")
    veil.database.write(
        "INSERT INTO gallery_places (id, folder, directory, parent) VALUES (77, 5, 'Trips', '')"
    )
    return veil


def make(browser: Browser, veil: Application, target: Path, *, phrase: str = PHRASE, files: list[str] | None = None) -> Path:  # fmt: skip
    chosen = ["cards/media", "scan/pages"] if files is None else files
    reply = browser.post(f"{API}/make", {"files": chosen, "encrypted": bool(phrase), "passphrase": phrase})
    assert reply.status == 200, reply.json
    job = finish(veil.jobs, reply.json["job"]["id"])
    assert job.state == "succeeded", job.error
    target.write_bytes(browser.get(f"/api/jobs/{job.id}/file").body)
    return target


def upload(browser: Browser, data: bytes) -> int:
    headers: dict[str, str | None] = {
        "Content-Type": "application/octet-stream",
        "Content-Length": str(len(data)),
    }
    return browser.send("POST", f"{API}/file", data, headers).status


def prepare(browser: Browser, veil: Application, path: Path, phrase: str = PHRASE) -> Any:
    assert upload(browser, path.read_bytes()) == 200
    reply = browser.post(f"{API}/restore", {"passphrase": phrase})
    assert reply.status == 200, reply.json
    return finish(veil.jobs, reply.json["job"]["id"])


Again = Callable[[Application], Application]


@pytest.fixture
def again(web: FakeWeb) -> Iterator[Again]:
    """Start Veil again with the same folders, as after a restart."""
    started: list[Application] = []

    def start(app: Application) -> Application:
        app.close()
        started.append(Application.open(app.folders, outbound=web.client(), announce=lambda code: None))
        started[-1].start()
        return started[-1]

    yield start
    for app in started:
        app.close()


def titles(app: Application) -> list[str]:
    return [row["title"] for row in app.database.read("SELECT title FROM notes_notes ORDER BY id")]


# --- The whole way ---


@pytest.mark.parametrize("phrase", [PHRASE, ""], ids=["encrypted", "open"])
def test_everything_comes_back(
    full: Application, browser: Browser, tmp_path: Path, again: Again, phrase: str
) -> None:
    path = make(browser, full, tmp_path / "one", phrase=phrase)
    (media,) = [row["id"] for row in full.database.read("SELECT id FROM cards_media")]
    sun = (full.folders.files / "cards" / media).read_bytes()
    full.database.write("UPDATE notes_notes SET title = 'Changed'")
    full.themes.remove(full.themes.all()[0]["id"])
    full.home.reset()
    later = add_media(full, tmp_path, "moon.png", picture(9))
    (full.folders.files / "cards" / media).unlink()
    full.database.write("DELETE FROM gallery_places")

    job = prepare(browser, full, path, phrase)
    assert job.state == "succeeded", job.error
    assert job.result["encrypted"] == bool(phrase) and job.result["brought"] == ["cards/media"]
    assert titles(full) == ["Changed"]  # Nothing changes before the owner says so.
    assert browser.get(API).json["restore"]["state"] == READY
    assert browser.post(f"{API}/apply", {}).status == 200 and full.restarting

    new = again(full)
    assert new.swap.state == TRYING and titles(new) == ["Shopping"]
    assert [entry["theme"]["name"] for entry in new.themes.all()] == ["Sea"]
    assert (new.home.public()["title"], new.home.public()["pinned"]) == ("Hello, sofa", ["notes"])
    assert (new.folders.files / "cards" / media).read_bytes() == sun
    assert not (new.folders.files / "cards" / later).exists()
    assert new.owner.verify(PASSWORD)  # The password of this computer stays.
    # The folders of the Gallery keep their numbers, so addresses still lead to the same place.
    assert [row["id"] for row in new.database.read("SELECT id FROM gallery_places")] == [77]
    booru = new.addons.addons["booru"].context
    assert bool(booru.get_secret("keyed/api_key")) == bool(phrase)
    new.check_restored(lambda: True)
    assert new.swap.state == DONE

    new.backups.go_back()
    old = again(new)
    assert old.swap.state == UNDONE and titles(old) == ["Changed"]
    assert (old.folders.files / "cards" / later).is_file() and old.themes.all() == []
    assert not (old.folders.files / "cards" / media).exists()


def test_files_that_a_backup_did_not_bring_stay(
    full: Application, browser: Browser, tmp_path: Path, again: Again
) -> None:
    path = make(browser, full, tmp_path / "one", files=[])
    later = add_media(full, tmp_path, "moon.png", picture(9))
    assert prepare(browser, full, path).result["brought"] == []
    full.backups.apply()
    new = again(full)
    assert (new.folders.files / "cards" / later).is_file()
    # The addon no longer knows it and deletes it one day. The way back brings it again.
    new.check_restored(lambda: True)
    (new.folders.files / "cards" / later).unlink()
    new.backups.go_back()
    old = again(new)
    assert (old.folders.files / "cards" / later).is_file()
    assert [row["id"] for row in old.database.read("SELECT id FROM cards_media WHERE id = ?", later)] == [
        later
    ]


def test_a_backup_from_another_computer(
    full: Application, browser: Browser, tmp_path: Path, web: FakeWeb, serve: Any
) -> None:
    """The new computer keeps its own certificates, network switch and password, and learns the rest."""
    full.settings.set("network", True)
    full.host_secrets.set("tls/authority", "private key of the old computer")
    path = make(browser, full, tmp_path / "one")
    base = tmp_path / "second"
    new = Application(Folders(base / "d", base / "c", base / "l", base / "d"), outbound=web.client(), announce=lambda code: None)  # fmt: skip
    try:
        new.start()
        new.host_secrets.set("tls/authority", "private key of the new computer")
        new.owner.set("another password")
        there = serve(new)
        there.login("another password")
        assert prepare(there, new, path).state == "succeeded"
        new.backups.apply()
    finally:
        new.server.stop()
        new.close()
    last = Application.open(new.folders, outbound=web.client(), announce=lambda code: None)
    try:
        assert titles(last) == ["Shopping"] and last.settings.get("network") is False
        assert last.host_secrets.get("tls/authority") == "private key of the new computer"
        assert last.addons.addons["booru"].context.get_secret("keyed/api_key")
        assert last.owner.verify("another password") and not last.owner.verify(PASSWORD)
        assert last.services.installation != full.services.installation
    finally:
        last.close()


# --- Nothing secret gets out ---


def secrets_of(app: Application) -> list[str]:
    app.secrets.set("tls/authority", "-----THE PRIVATE KEY OF THE CERTIFICATE-----")
    app.secrets.set("service/abc/secret_key", "wJalrXUtnFEMI-the-key-of-a-service")
    app.secrets.set(
        "tool/folio/ext-1234", json.dumps({"session": {"cookies": "cf_clearance=the-check-of-a-browser"}})
    )
    app.secrets.set("setting/backup/passphrase", "the passphrase of the plan")
    return [value for name in app.secrets.names() if (value := app.secrets.get(name))]


def everything_in(path: Path, tmp_path: Path) -> bytes:
    """Unpack a backup without any help of Veil."""
    found = path.read_bytes()
    with zipfile.ZipFile(path) as file:
        for name in file.namelist():
            found += file.read(name)
        (tmp_path / "look.db").write_bytes(file.read("veil.db"))
    database = sqlite3.connect(tmp_path / "look.db")
    found += "\n".join(database.iterdump()).encode()
    for table in ("secrets", "vault", "jobs", "community_addons", "drop_files", "installation"):
        assert database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table  # noqa: S608
    database.close()
    return found


def test_an_open_backup_has_no_secrets(full: Application, browser: Browser, tmp_path: Path) -> None:
    known = secrets_of(full)
    sealed_rows = [bytes(row["sealed"]) for row in full.database.read("SELECT sealed FROM secrets")]
    path = make(browser, full, tmp_path / "one", phrase="")
    found = everything_in(path, tmp_path)
    assert len(known) >= 5 and b"Shopping" in found
    for value in known:
        assert value.encode() not in found and value.encode().hex().encode() not in found.lower()
    assert not any(row in found for row in sealed_rows)  # Not even encrypted.
    for private in (
        full.folders.data / "vault.key",
        *full.folders.data.glob("*password*"),
        *full.folders.data.glob("auth*"),
    ):
        if private.is_file():
            assert private.read_bytes().strip() not in found
    assert not any(name.startswith("secrets") for name in zipfile.ZipFile(path).namelist())


def test_an_encrypted_backup_shows_nothing_and_never_has_private_keys(
    full: Application, browser: Browser, tmp_path: Path
) -> None:
    known = secrets_of(full)
    path = make(browser, full, tmp_path / "one")
    data = path.read_bytes()
    assert b"Shopping" not in data and b"PK\x03\x04" not in data and b"veil.db" not in data
    with Archive(path, PHRASE) as found:
        inside = found.secrets()
    assert "service/abc/secret_key" in inside and not any(name.startswith("tls/") for name in inside)
    assert "PRIVATE KEY" not in "".join(inside.values()) and known


def test_secrets_never_go_into_an_open_file(tmp_path: Path) -> None:
    (tmp_path / "db").write_bytes(b"x")
    with pytest.raises(ValueError, match="not encrypted"):
        archive.write(
            tmp_path / "out",
            Belongings(tmp_path / "db", (), {"a": "b"}),
            passphrase="",
            check=lambda count: None,
        )
    assert not (tmp_path / "out").exists()


def test_the_passphrase_is_not_written_down(full: Application, browser: Browser, tmp_path: Path) -> None:
    path = make(browser, full, tmp_path / "one")
    prepare(browser, full, path)
    full.database.write("PRAGMA wal_checkpoint(TRUNCATE)")
    for file in full.folders.data.rglob("*"):
        if file.is_file():
            assert PHRASE.encode() not in file.read_bytes(), file.name
    assert PHRASE not in json.dumps([job.snapshot() for job in full.jobs.all()])


# --- Encrypted files ---


def sealed_file(path: Path, data: bytes, phrase: str = PHRASE) -> Path:
    with path.open("wb") as raw:
        out = SealedWriter(raw, phrase)
        out.write(data)
        out.finish()
    return path


@pytest.mark.parametrize("size", [0, 1, sealed.PIECE - 1, sealed.PIECE, sealed.PIECE + 1, 3 * sealed.PIECE])
def test_encrypted_files_of_every_size(tmp_path: Path, size: int) -> None:
    data = os.urandom(size)
    with SealedReader(sealed_file(tmp_path / "x", data), PHRASE) as file:
        assert file.read() == data and file.seek(0, 2) == size
        file.seek(max(0, size - 5))
        assert file.read(100) == data[max(0, size - 5) :]


def test_the_key_costs_real_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert sealed._N * sealed._R * 128 >= 128 * 1024**2
    with SealedReader(sealed_file(tmp_path / "x", b"hello"), PHRASE) as file:
        assert file.read() == b"hello"
    with pytest.raises(WrongPassphrase):
        SealedReader(tmp_path / "x", f"{PHRASE}!")


def test_every_file_has_a_key_of_its_own(tmp_path: Path) -> None:
    one, two = (sealed_file(tmp_path / name, b"same").read_bytes() for name in "ab")
    assert one != two and one[sealed.HEADER :] != two[sealed.HEADER :]


def _swapped(data: bytes) -> bytes:
    head, step = sealed.HEADER, sealed.PIECE + sealed.TAG
    pieces = [data[start : start + step] for start in range(head, len(data), step)]
    return data[:head] + pieces[1] + pieces[0] + b"".join(pieces[2:])


STEP = sealed.PIECE + sealed.TAG
DAMAGE: dict[str, Callable[[bytes], bytes]] = {
    "one bit": lambda data: data[:5000] + bytes([data[5000] ^ 1]) + data[5001:],
    "the salt": lambda data: data[:20] + bytes([data[20] ^ 1]) + data[21:],
    "swapped pieces": _swapped,
    "a missing end": lambda data: data[: sealed.HEADER + 2 * STEP],
    "a missing piece": lambda data: data[: sealed.HEADER + STEP] + data[sealed.HEADER + 2 * STEP :],
    "half a piece": lambda data: data[:-30],
    "something more": lambda data: data + b"x" * 40,
    "only the header": lambda data: data[: sealed.HEADER],
    "nothing": lambda data: data[: sealed.HEADER + 3],
}


@pytest.mark.parametrize("name", DAMAGE)
def test_a_changed_encrypted_file_is_refused(tmp_path: Path, name: str) -> None:
    path = sealed_file(tmp_path / "x", os.urandom(3 * sealed.PIECE + 100))
    path.write_bytes(DAMAGE[name](path.read_bytes()))
    with pytest.raises(WrongPassphrase), SealedReader(path, PHRASE) as file:
        file.read()


def test_a_wrong_passphrase_changes_nothing(
    full: Application, browser: Browser, tmp_path: Path, again: Again
) -> None:
    path = make(browser, full, tmp_path / "one")
    job = prepare(browser, full, path, "eight quiet lanterns")
    assert job.state == "failed" and job.error == "The passphrase does not fit, or the file is damaged."
    assert browser.get(API).json["restore"]["state"] == "" and not full.swap.folder.exists()
    assert browser.post(f"{API}/apply", {}).status == 409 and not full.restarting
    # The file is still here, so the owner only has to enter the right passphrase.
    reply = browser.post(f"{API}/restore", {"passphrase": PHRASE})
    assert finish(full.jobs, reply.json["job"]["id"]).state == "succeeded"
    job = prepare(browser, full, path, "")
    assert job.state == "failed" and "Enter its passphrase" in job.error


@pytest.mark.parametrize("phrase", ["", "short", " " * 20, "x" * 1001])
def test_weak_passphrases_are_refused(veil: Application, browser: Browser, phrase: str) -> None:
    reply = browser.post(f"{API}/make", {"files": [], "encrypted": True, "passphrase": phrase})
    assert reply.status == 400 and "passphrase" in reply.json["error"]


# --- Strange archives ---


def rewrite(path: Path, target: Path, change: Callable[[dict[str, bytes]], None]) -> Path:
    """Copy an open backup and change its files. The manifest fits again, unless ``change`` wrote its own."""
    with zipfile.ZipFile(path) as file:
        files = {name: file.read(name) for name in file.namelist()}
    about = json.loads(files.pop("manifest.json"))
    change(files)
    if "manifest.json" not in files:
        listed = {name: [len(data), hashlib.sha256(data).hexdigest()] for name, data in files.items()}
        files["manifest.json"] = json.dumps({**about, "files": listed}).encode()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in files.items():
            out.writestr(name, data)
    return target


@pytest.fixture
def plain(full: Application, browser: Browser, tmp_path: Path) -> Path:
    return make(browser, full, tmp_path / "plain", phrase="")


NAMES = (
    "../evil", "files/cards/media/../../../../evil", "/etc/evil", "C:/evil", "files/cards/media/..\\evil",
    "files/cards/media/a/../b", "files/../cards/media/a", "files/cards/media/.hidden", "files/cards/media/con:x",
    "files/cards/media/a..b", "files/cards/media/", "files/cards/media/a//b", "evil.txt", "files/CARDS/media/a", "files/cards/media/a\0b",
)  # fmt: skip


@pytest.mark.parametrize("name", NAMES)
def test_no_name_leads_out_of_the_folder(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, name: str
) -> None:
    before = {path for path in tmp_path.rglob("*") if "cache" not in path.parts}
    bad = rewrite(plain, tmp_path / "bad", lambda files: files.update({name: b"evil"}))
    job = prepare(browser, full, bad, "")
    assert job.state == "failed" and "Nothing was changed" in job.error
    after = {path for path in tmp_path.rglob("*") if "cache" not in path.parts}
    assert after - before <= {tmp_path / "bad"}


def test_a_damaged_backup_is_called_damaged_wherever_the_damage_is(plain: Path, tmp_path: Path) -> None:
    small = rewrite(plain, tmp_path / "small", lambda files: files.update({"veil.db": b"tea and milk" * 40}))
    data, refused = small.read_bytes(), 0
    for at in range(0, len(data), 3):
        broken = bytearray(data)
        broken[at] ^= 0xFF
        small.write_bytes(broken)
        try:
            opened = Archive(small)
            try:
                for number, name in enumerate(opened.about.files):
                    opened.unpack(name, tmp_path / f"{at}-{number}", lambda _size: None)
            finally:
                opened.close()
        except Damaged:
            refused += 1
    assert refused > len(data) // 6


def _db(change: str) -> Callable[[dict[str, bytes]], None]:
    """Change the database of a backup with SQL."""

    def apply(files: dict[str, bytes]) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "x.db")
            path.write_bytes(files["veil.db"])
            database = sqlite3.connect(path, isolation_level=None)
            database.executescript(change)
            database.close()
            files["veil.db"] = path.read_bytes()

    return apply


def _manifest(**values: Any) -> Callable[[dict[str, bytes]], None]:
    def apply(files: dict[str, bytes]) -> None:
        listed = {name: [len(data), hashlib.sha256(data).hexdigest()] for name, data in files.items()}
        said = {"veil_backup": 1, "version": "1.1.0", "created": 5.0, "files": listed, **values}
        files["manifest.json"] = json.dumps(said).encode()

    return apply


STRANGE: dict[str, Callable[[dict[str, bytes]], None]] = {
    "no database": lambda files: files.__delitem__("veil.db"),
    "not a database": lambda files: files.update({"veil.db": b"hello" * 1000}),
    "half a database": lambda files: files.update({"veil.db": files["veil.db"][: len(files["veil.db"]) // 2]}),
    "a damaged database": lambda files: files.update({"veil.db": files["veil.db"][:9000] + b"\xff" * 9000 + files["veil.db"][18000:]}),
    "a virtual table": _db("DROP TABLE settings; CREATE VIRTUAL TABLE settings USING rtree(owner, name, value);"),
    "a view as a table": _db("DROP TABLE notes_notes; CREATE VIEW notes_notes AS SELECT * FROM settings;"),
    "another table": _db("DROP TABLE notes_notes; CREATE TABLE notes_notes (evil TEXT);"),
    "a computed column": _db("DROP TABLE math_names; CREATE TABLE math_names (name TEXT, value TEXT AS (upper(name)));"),
    "no migrations": _db("DELETE FROM migrations;"),
    "a negative migration": _db("UPDATE migrations SET number = -1 WHERE component = 'settings';"),
    "a manifest of another program": _manifest(veil_backup="1"),
    "a manifest with a wrong version": _manifest(version="1.1.0; rm"),
    "a manifest with a wrong time": _manifest(created="now"),
    "a manifest without files": _manifest(files={}),
    "a manifest with wrong sums": _manifest(files={"veil.db": [1, "00"]}),
    "a right size with a wrong sum": lambda files: _manifest(files={
        name: [len(data), "00" * 32 if name == "veil.db" else hashlib.sha256(data).hexdigest()] for name, data in files.items()
    })(files),
    "a manifest that is no JSON": lambda files: files.update({"manifest.json": b"{"}),
    "a manifest that is very deep": lambda files: files.update({"manifest.json": b"[" * 200_000}),
}  # fmt: skip


@pytest.mark.parametrize("name", STRANGE)
def test_a_strange_backup_changes_nothing(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, name: str
) -> None:
    job = prepare(browser, full, rewrite(plain, tmp_path / "bad", STRANGE[name]), "")
    assert job.state == "failed", job.result
    assert "Nothing was changed" in job.error or "not a backup" in job.error, job.error
    assert not full.swap.folder.exists() and titles(full) == ["Shopping"]


def test_a_newer_backup_is_refused(full: Application, browser: Browser, plain: Path, tmp_path: Path) -> None:
    for number, change in enumerate(
        (_manifest(veil_backup=3), _db("UPDATE migrations SET number = 99 WHERE component = 'settings';"))
    ):
        job = prepare(browser, full, rewrite(plain, tmp_path / f"new{number}", change), "")
        assert job.state == "failed" and "newer version of Veil" in job.error


def test_an_open_backup_cannot_bring_secrets_or_programs(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again
) -> None:
    """Somebody else could have changed a file that is not encrypted."""
    full.services.client = None  # type: ignore[assignment]
    addon = json.dumps(manifest())  # A good one, or Veil would forget it anyway.
    change = _db(
        "INSERT INTO secrets VALUES ('tls/authority', x'00'); INSERT INTO vault VALUES ('evil', 'file', x'00');"  # noqa: S608 - fixed texts
        f"INSERT INTO community_addons VALUES ('x-hello', '', '', 'evil', '{addon}', '{{}}', 'off', 1);"
        "INSERT INTO settings VALUES ('community', 'allowed', 'true');"
        "INSERT OR REPLACE INTO settings VALUES ('veil', 'network', 'true');"
        "INSERT INTO settings VALUES ('notes', 'x', 'no json');"
        "INSERT INTO themes VALUES ('evil', '{\"name\": \"url(evil)\"}', 1);"
        "INSERT INTO services VALUES ('evil', 's3', 'x', '[]', 1);"
        "CREATE TRIGGER evil AFTER INSERT ON settings BEGIN DELETE FROM notes_notes; END;"
        "CREATE VIEW evil_view AS SELECT 1; CREATE TABLE evil_table (x);"
    )

    def both(files: dict[str, bytes]) -> None:
        change(files)
        files["secrets.json"] = json.dumps({"service/x/secret_key": "evil"}).encode()

    vault = [dict(row) for row in full.database.read("SELECT * FROM vault")]
    assert prepare(browser, full, rewrite(plain, tmp_path / "evil", both), "").state == "succeeded"
    full.backups.apply()
    new = again(full)
    assert [dict(row) for row in new.database.read("SELECT * FROM vault")] == vault
    assert not any(name.startswith(("service/", "tool/")) for name in new.secrets.names())
    assert new.database.read("SELECT * FROM community_addons") == [] and not new.community.allowed
    assert new.settings.get("network") is False
    assert not new.database.read("SELECT * FROM sqlite_master WHERE name LIKE 'evil%'")
    assert titles(new) == ["Shopping"] and len(new.themes.all()) == 1 and new.services.public() == []


def test_a_private_key_never_comes_from_a_backup(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again
) -> None:
    """Veil never puts one in, not even encrypted. So one that is there comes from somebody else."""
    with zipfile.ZipFile(plain) as file:
        database = Path(file.extract("veil.db", tmp_path / "opened"))
    values = {"tls/authority": "evil", "tool/good": "kept"}
    archive.write(
        tmp_path / "keys", Belongings(database, (), values), passphrase=PHRASE, check=lambda count: None
    )
    before = full.secrets.get("tls/authority")
    assert prepare(browser, full, tmp_path / "keys").state == "succeeded"
    full.backups.apply()
    new = again(full)
    assert new.secrets.get("tool/good") == "kept" and new.secrets.get("tls/authority") == before != "evil"


def test_files_that_no_addon_expects_stay_out(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again
) -> None:
    def deeper(files: dict[str, bytes]) -> None:
        files["files/cards/media/folder/a.png"] = b"abc"

    def unknown(files: dict[str, bytes]) -> None:
        files["files/evil/media/a.png"] = files["files/cards/other/a.png"] = b"abc"

    job = prepare(browser, full, rewrite(plain, tmp_path / "deeper", deeper), "")
    assert job.state == "failed" and "Nothing was changed" in job.error
    job = prepare(browser, full, rewrite(plain, tmp_path / "unknown", unknown), "")
    assert job.state == "succeeded" and job.result["brought"] == ["cards/media"]
    assert not [path for path in full.swap.new.rglob("*") if path.is_file() and path.read_bytes() == b"abc"]


def test_rows_that_lost_what_they_belong_to_stay_out(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again
) -> None:
    change = _db("INSERT INTO cards_received (note, text, home) VALUES (77, 'a', 1);")
    assert prepare(browser, full, rewrite(plain, tmp_path / "lost", change), "").state == "succeeded"
    full.backups.apply()
    new = again(full)
    assert new.database.read("SELECT * FROM cards_received") == []


def test_a_file_that_unpacks_to_more_than_it_says(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive, "MAX_DATABASE", 1000)
    assert prepare(browser, full, plain, "").state == "failed"
    monkeypatch.undo()
    monkeypatch.setattr(archive, "MAX_LIST", 10)
    with pytest.raises(Damaged):
        Archive(plain)


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "twice",
        "only another case",
        "a link",
        "locked",
        "another kind",
        "another size",
        "not on the list",
    ],
)
def test_a_strange_table_of_contents_is_refused(plain: Path, tmp_path: Path, fault: str) -> None:
    """The list in the backup fits its files each time, so only the check of the ZIP file itself can notice."""
    path, name = tmp_path / "strange", "files/cards/media/a.png"
    with zipfile.ZipFile(plain) as old, zipfile.ZipFile(path, "w") as new:
        about = json.loads(old.read("manifest.json"))
        new.writestr("veil.db", old.read("veil.db"))
        entries = [zipfile.ZipInfo(name)]
        if fault == "twice":
            entries.append(zipfile.ZipInfo(name))
        elif fault == "only another case":
            entries.insert(0, zipfile.ZipInfo(name.replace("a.png", "A.png")))
        elif fault == "a link":
            entries[0].external_attr = 0o120777 << 16
        elif fault == "another kind":
            entries[0].compress_type = zipfile.ZIP_BZIP2
        about["files"] = {"veil.db": about["files"]["veil.db"]}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # Python itself finds two equal names strange.
            for entry in entries:
                new.writestr(entry, b"abc")
                about["files"][entry.filename] = [
                    4 if fault == "another size" else 3,
                    hashlib.sha256(b"abc").hexdigest(),
                ]
        if fault == "not on the list":
            del about["files"][name]
        new.writestr("manifest.json", json.dumps(about))
    if fault == "locked":
        data = bytearray(path.read_bytes())
        data[data.rindex(name.encode()) - 46 + 8] |= 1  # The flags in the table of contents.
        path.write_bytes(data)
    if fault == "none":
        with Archive(path) as found:
            assert [(entry.name, entry.files) for entry in found.media()] == [(name, "cards/media")]
        return
    with pytest.raises(Damaged):
        Archive(path)


def test_many_names_are_refused_before_they_are_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "many"
    with zipfile.ZipFile(path, "w") as file:
        for number in range(200):
            file.writestr(f"files/cards/media/a{number}", b"")
    monkeypatch.setattr(archive, "MAX_FILES", 60)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *_: pytest.fail("It was opened."))
    with pytest.raises(Damaged):
        Archive(path)


def test_there_must_be_room(
    full: Application, browser: Browser, plain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for part in ("arriving", "packing"):
        monkeypatch.setattr(f"veil.core.backup.{part}.has_room", lambda folder, needed=0: False)
    assert upload(browser, plain.read_bytes()) == 507
    reply = browser.post(f"{API}/make", {"files": [], "encrypted": False, "passphrase": ""})
    job = finish(full.jobs, reply.json["job"]["id"])
    assert job.state == "failed" and "disk space" in job.error


def test_an_unfinished_upload_is_no_backup(full: Application, browser: Browser) -> None:
    with pytest.raises(Problem):
        full.backups.receive(0)
    receiver = full.backups.receive(10)
    receiver.write(b"12345")
    with pytest.raises(Problem, match="completely"):
        receiver.finish()
    receiver.close()
    receiver = full.backups.receive(3)
    with pytest.raises(Problem, match="larger"):
        receiver.write(b"12345")
    receiver.close()
    assert browser.post(f"{API}/restore", {"passphrase": ""}).status == 400


# --- Older versions ---


def test_a_backup_of_an_older_version(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again
) -> None:
    """Before 1.1.0, there were no notes, no services and fewer columns in Drop."""
    steps = dict(full.own.steps)
    old = Database(tmp_path / "old" / "veil.db")
    old.migrate({
        name: found[:1] for name, found in steps.items()
        if name not in {"backup", "services", "navigation", "home", "tool/notes", "tool/scan"}
    })  # fmt: skip
    old.write("INSERT INTO math_names VALUES ('tax', '19')")
    old.write("PRAGMA journal_mode = DELETE")
    old.close()

    def replace(files: dict[str, bytes]) -> None:
        files["veil.db"] = (tmp_path / "old" / "veil.db").read_bytes()

    job = prepare(browser, full, rewrite(plain, tmp_path / "before", replace), "")
    assert job.state == "succeeded", job.error
    full.backups.apply()
    new = again(full)
    assert new.database.read("SELECT value FROM math_names")[0]["value"] == "19"
    assert titles(new) == [] and new.database.read("PRAGMA foreign_key_check") == []
    assert new.database.read("SELECT COUNT(*) AS n FROM drop_files")[0]["n"] == 0


# --- Power cuts and failures ---


GROUPS = (
    swap_module.Group("a/flat", "backups/files/a", True),
    swap_module.Group("b/deep", "backups/files/b/pages", False),
    swap_module.Group("c/kept", "backups/files/c", True, kept=True),
)


def tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): path.read_text()
        for path in root.rglob("*") if path.is_file() and "restore" not in path.parts
    }  # fmt: skip


def lay(root: Path, word: str) -> None:
    names = ["veil.db", "backups/files/a/1", f"backups/files/a/{word}", "backups/files/b/pages/7/x.jpg"]
    if word == "old":
        names += ["veil.db-wal", "backups/files/a/extensions/code", "backups/files/c/9", "settings.json"]
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(word)


class PowerCut(BaseException):
    pass


@pytest.fixture
def swap(tmp_path: Path) -> Swap:
    lay(tmp_path / "data", "old")
    found = Swap(tmp_path / "data")
    lay(found.begin(), "new")
    found.ready(GROUPS, {})
    return found


OLD = {
    "veil.db": "old", "veil.db-wal": "old", "backups/files/a/1": "old", "backups/files/a/old": "old",
    "backups/files/a/extensions/code": "old", "backups/files/b/pages/7/x.jpg": "old", "backups/files/c/9": "old",
    "settings.json": "old",
}  # fmt: skip
NEW = {
    "veil.db": "new", "backups/files/a/1": "new", "backups/files/a/new": "new",
    "backups/files/a/extensions/code": "old", "backups/files/b/pages/7/x.jpg": "new", "backups/files/c/9": "old",
    "settings.json": "old",
}  # fmt: skip


def test_the_places_change_and_change_back(swap: Swap, tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert tree(data) == OLD and swap.go() and swap.apply() == TRYING and tree(data) == NEW
    swap.confirm()
    assert swap.state == DONE and swap.apply() == DONE and tree(data) == NEW and swap.size() > 0
    (data / "backups/files/c/9").unlink()
    assert swap.go_back() and swap.apply() == UNDONE and tree(data) == OLD


def test_without_a_decision_nothing_happens(swap: Swap, tmp_path: Path) -> None:
    assert swap.apply() == "" and tree(tmp_path / "data") == OLD and not swap.folder.exists()
    assert not swap.go() and not swap.go_back() and not swap.take_back()


def _cut_after(monkeypatch: pytest.MonkeyPatch, count: int) -> None:
    """End the program at the ``count``-th change of a file."""
    left = [count]
    for name in ("replace", "write_private"):
        original = getattr(swap_module, name)

        def cut(*args: Any, original: Any = original) -> None:
            if left[0] == 0:
                raise PowerCut
            left[0] -= 1
            original(*args)

        monkeypatch.setattr(swap_module, name, cut)


def test_a_power_cut_at_any_moment_loses_nothing(tmp_path: Path) -> None:
    """Whenever it happens, the next start ends with all of the old data or all of the new."""
    ends = set()
    for back in (False, True):
        for count in range(30):
            base = tmp_path / f"{back}-{count}"
            lay(base, "old")
            swap = Swap(base)
            lay(swap.begin(), "new")
            swap.ready(GROUPS, {})
            swap.go()
            if back:
                swap.apply()
                swap.confirm()
                swap.go_back()
            with pytest.MonkeyPatch.context() as patch:
                _cut_after(patch, count)
                try:
                    swap.apply()
                except PowerCut:
                    pass
            state = swap.apply()
            assert tree(base) == (NEW if state == TRYING else OLD), (back, count, state)
            assert state in ({UNDONE} if back else {TRYING, FAILED})
            ends.add(state)
    assert ends == {TRYING, FAILED, UNDONE}


def test_a_disk_that_refuses_brings_everything_back(
    swap: Swap, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original, calls = files_module.replace, [0]

    def refuse(source: Path, target: Path) -> None:
        calls[0] += 1
        if calls[0] == 6:
            raise PermissionError
        original(source, target)

    swap.go()
    monkeypatch.setattr(swap_module, "replace", refuse)
    assert swap.apply() == FAILED and tree(tmp_path / "data") == OLD


def test_veil_goes_back_if_it_does_not_start(
    full: Application, browser: Browser, plain: Path, again: Again, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(browser, full, plain, "")
    full.database.write("UPDATE notes_notes SET title = 'Changed'")
    full.backups.apply()

    def broken(*_: Any) -> None:
        raise RuntimeError("This addon cannot live with the data.")

    monkeypatch.setattr("veil.addons.scan.addon.ScanAddon.restored", broken)
    new = again(full)
    assert titles(new) == ["Changed"] and new.backups.public()["restore"]["state"] == FAILED
    new.backups.dismiss()
    assert new.backups.public()["restore"]["state"] == ""


def test_veil_goes_back_if_it_does_not_answer(
    full: Application,
    browser: Browser,
    plain: Path,
    again: Again,
    monkeypatch: pytest.MonkeyPatch,
    serve: Any,
) -> None:
    prepare(browser, full, plain, "")
    full.database.write("UPDATE notes_notes SET title = 'Changed'")
    full.backups.apply()
    new = again(full)
    serve(new)
    monkeypatch.setattr("veil.app.RESTORE_PATIENCE", 0.3)
    new.check_restored(lambda: False)
    assert new.restarting and titles(new) == ["Shopping"]
    assert titles(again(new)) == ["Changed"]


def test_a_failed_backup_keeps_the_way_back(
    full: Application, browser: Browser, plain: Path, tmp_path: Path, again: Again, serve: Any
) -> None:
    prepare(browser, full, plain, "")
    full.backups.apply()
    new = again(full)
    new.check_restored(lambda: True)
    page = serve(new)
    page.login()
    (tmp_path / "bad").write_bytes(b"no backup")
    assert prepare(page, new, tmp_path / "bad", "").state == "failed"
    assert new.swap.state == DONE and new.swap.size() > 0


def test_the_copy_needs_only_known_columns(full: Application, tmp_path: Path) -> None:
    path = tmp_path / "copy.db"
    path.touch()
    full.database.copy_to(path)
    rebuild.strip(path, ["notes_notes"])
    assert b"Shopping" not in path.read_bytes()
