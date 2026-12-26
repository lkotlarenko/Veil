# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""After a crash: what is written down, when Veil starts carefully, and that a bug report never says anything private."""

from __future__ import annotations

import ast
import faulthandler
import getpass
import json
import logging
import re
import signal
import socket
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.community import Repository, allow, install, manifest
from tests.helpers import Browser, FakeWeb
from tests.household import invite
from veil.app import Application
from veil.core.diagnostics import report
from veil.core.diagnostics.crash import (
    ERROR,
    FAULT,
    GIVE_UP_AFTER,
    KEPT,
    KILLED,
    LOOP,
    POWER,
    SAFE_AFTER,
    UNKNOWN,
    CrashBook,
    Watch,
)  # fmt: skip
from veil.core.diagnostics.frames import addon_in, module_of, of_error, of_fault
from veil.core.diagnostics.trail import LARGEST, Trail
from veil.core.folders import Folders

ANNA = "/".join(
    ("", "home", "anna")
)  # Not written as one text, so that the search for private paths stays quiet.
SOURCE = Path(__file__).resolve().parents[1] / "src" / "veil"
# Things that must never get out, and that look like nothing special to a program.
SECRETS = (
    "tangerina voa alto", "holiday-in-rome.jpg", f"{ANNA}/Pictures/holiday-in-rome.jpg", "C:\\Users\\Anna\\Desktop\\x.pdf",
    "sk-live-4242424242", "anna@example.org", "192.168.1.77", "https://cloud.example.org/dav?token=abc", "Blood pressure pills",
)  # fmt: skip


class Time:
    def __init__(self) -> None:
        self.now, self.ticks = 1_800_000_000.0, 5000.0

    def go(self, seconds: float) -> None:
        self.now += seconds
        self.ticks += seconds


@pytest.fixture
def time() -> Time:
    return Time()


@pytest.fixture
def book(tmp_path: Path, time: Time) -> CrashBook:
    return CrashBook(tmp_path / "logs", lambda: time.now, lambda: time.ticks)


def raised(work: Callable[[], object]) -> BaseException:
    try:
        work()
    except BaseException as exc:
        return exc
    raise AssertionError("nothing was raised")


# --- What a trace says ---


def test_a_trace_has_places_and_kinds_but_no_words() -> None:
    def broken() -> None:
        try:
            (Path(f"{ANNA}/Pictures") / SECRETS[1]).read_bytes()
        except OSError as exc:
            raise ValueError(*SECRETS) from exc

    lines = of_error(raised(broken))
    text = "\n".join(lines)
    assert "FileNotFoundError 2" in lines and lines[-1] == "ValueError"
    assert "in broken" in text or "broken" in text
    assert not [secret for secret in SECRETS if secret in text]


@pytest.mark.parametrize(
    ("path", "module"),
    [
        (f"{ANNA}/Secret Folder/src/veil/core/jobs.py", "veil.core.jobs"),
        ("veil/core/jobs.py", "veil.core.jobs"),
        ("C:\\Users\\Anna\\Veil\\veil\\web\\__init__.py", "veil.web"),
        ("/usr/lib/python3.14/threading.py", "threading"),
        (f"{ANNA}/veil/diary/lover.py", "veil"),
        (f"{ANNA}/diary.py", "unknown"),
        (f"{ANNA}/json/diary.py", "json"),
    ],
)
def test_only_public_names_of_modules_are_given_out(path: str, module: str) -> None:
    assert module_of(path) == module


def test_what_python_writes_during_a_crash_is_read_strictly() -> None:
    text = (
        f'Fatal Python error: Segmentation fault {ANNA}\n\nCurrent thread 0x00007f (most recent call first):\n'
        f'  File "{ANNA}/x/veil/addons/gallery/scan.py", line 12 in look\n  File "{ANNA}/diary.py", line 3 in run\n'
        "Extension modules: anna._secret (total: 1)\nholiday-in-rome.jpg\n"
    )  # fmt: skip
    lines = of_fault(text)
    assert lines[0] == "Fatal: Segmentation fault"
    assert (
        "anna" not in " ".join(lines) and "holiday" not in " ".join(lines) and "diary" not in " ".join(lines)
    )
    assert addon_in(["veil.addons.gallery.scan:12 in look", "json:3 in run"]) == "gallery"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
def test_a_real_crash_of_the_whole_program_is_understood(tmp_path: Path) -> None:
    code = "import sys, faulthandler, os, signal, json; faulthandler.enable(open(sys.argv[1], 'w')); json.loads('1', object_hook=0) if 0 else os.kill(os.getpid(), signal.SIGSEGV)"
    subprocess.run([sys.executable, "-c", code, str(tmp_path / "fault.txt")], check=False)
    assert of_fault((tmp_path / "fault.txt").read_text())[0] == "Fatal: Segmentation fault"


# --- The book ---


def test_a_run_that_ends_well_leaves_nothing(book: CrashBook) -> None:
    book.begin()
    book.end()
    assert book.conclude() is None and book.all() == []


def test_an_end_without_a_word_is_noticed_at_the_next_start(book: CrashBook, time: Time) -> None:
    book.begin()
    time.go(90)
    crash = book.conclude()
    assert crash is not None and (crash.kind, crash.lasted) == (UNKNOWN, 90.0)
    assert book.conclude() is None, "only once"
    book.begin()
    assert (again := book.conclude(-9)) is not None and again.kind == KILLED


def test_a_power_cut_is_not_the_fault_of_veil(
    book: CrashBook, time: Time, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("veil.core.diagnostics.crash._boot", lambda: "")
    for _ in range(SAFE_AFTER + 1):
        book.begin()
        time.now, time.ticks = time.now + 60, 20.0
        assert (crash := book.conclude()) is not None and crash.kind == POWER
        time.ticks = 5000.0
    assert not book.takes_care()


def test_several_crashes_in_a_row_lead_to_a_careful_start(book: CrashBook, time: Time) -> None:
    def crash() -> None:
        book.begin()
        time.go(5)
        book.fail(ValueError(SECRETS[0]))

    for _ in range(SAFE_AFTER - 1):
        crash()
        assert not book.takes_care()
    crash()
    assert book.takes_care()
    assert book.all()[0].kind == ERROR and SECRETS[0] not in json.dumps(book.all()[0].trace)
    book.next_start(safe=False)
    assert not book.takes_care(), "the owner wants a normal start"
    book.next_start(safe=True)
    assert book.takes_care() and not book.takes_care(), "a wish counts once"
    crash()
    time.go(LOOP + 1)
    assert book.in_a_row() == 0, "old crashes do not count"


def test_there_is_a_limit_for_reports(book: CrashBook, time: Time) -> None:
    for _ in range(KEPT + 5):
        book.begin()
        time.go(1)
        book.conclude(1)
    assert len(book.all()) == KEPT and SAFE_AFTER < GIVE_UP_AFTER <= KEPT
    book.clear()
    assert book.all() == []


def test_the_watch_catches_what_ends_the_program(tmp_path: Path) -> None:
    book, was_on = CrashBook(tmp_path), faulthandler.is_enabled()
    watch = Watch(book, Trail(tmp_path / "trail.jsonl").add)
    assert watch.begin() is False
    watch.fail(RuntimeError(SECRETS[1]))
    assert [crash.kind for crash in book.all()] == [ERROR]
    watch.begin()
    (tmp_path / "fault.txt").write_text("Fatal Python error: Aborted\n")
    watch._let_go()
    assert Watch(book, lambda *_: None).begin() is False
    assert book.all()[0].kind == FAULT
    if was_on:
        faulthandler.enable()


# --- The trail ---


def test_the_trail_keeps_the_text_of_the_program_and_nothing_else(tmp_path: Path) -> None:
    trail = Trail(tmp_path / "trail.jsonl")
    log = logging.getLogger("veil.test_trail")
    log.addHandler(trail)
    try:
        log.warning("Could not read %s of %s", SECRETS[1], SECRETS[5])
        log.info("Not important")
        try:
            raise ValueError(SECRETS[0])
        except ValueError:
            log.exception("A job failed")
    finally:
        log.removeHandler(trail)
    first, second = trail.read()
    assert first["text"] == "Could not read %s of %s" and second["trace"][-1] == "ValueError"
    assert not [secret for secret in SECRETS if secret in trail.file.read_text()]
    for _ in range(3000):
        trail.add("warning", "x" * 300, [])
    assert trail.file.stat().st_size <= LARGEST


def test_texts_of_the_log_never_contain_values() -> None:
    """The trail relies on this: values are given to the log separately, and are not part of the text."""
    found, seen = [], 0
    for file in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if (
                isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                and node.func.value.id in {"log", "logger", "logging"} and node.func.attr in {"warning", "error", "exception", "critical"}
            ):  # fmt: skip
                seen += 1
                if not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                    found.append(f"{file.name}:{node.lineno}")
    assert found == [] and seen > 30


# --- The report ---


def test_a_bug_report_holds_nothing_private(veil: Application, browser: Browser, tmp_path: Path) -> None:
    invite(veil, browser, "Annabella")
    book, trail = veil.crashes, Trail(veil.folders.logs / "trail.jsonl")
    book.begin()

    def broken() -> None:
        raise OSError(13, SECRETS[1], SECRETS[2])

    book.fail(raised(broken))
    # Even if a mistake in Veil lets something into the trail, the second lock finds it.
    trail.add("warning", f"Oops {veil.folders.data} {getpass.getuser()} {socket.gethostname()} Annabella", [])
    trail.add("warning", f"Oops {SECRETS[2]} {SECRETS[3]} {SECRETS[5]} {SECRETS[6]} {SECRETS[7]} api_key={SECRETS[4]}", [])  # fmt: skip
    reply = browser.post("/api/diagnostics/report", {"note": "I opened the gallery."})
    assert reply.status == 200
    text, link = reply.json["report"], reply.json["link"]
    assert "I opened the gallery." in text and "PermissionError 13" in text and "gallery" in text
    cookie = browser.cookie if hasattr(browser, "cookie") else ""
    private = [
        *SECRETS, str(veil.folders.data), str(Path.home()), str(tmp_path), "Annabella", browser.csrf, *filter(None, [cookie]),
        *(name for name in (getpass.getuser(), socket.gethostname()) if len(name) > 2 and name not in report._HARMLESS),
    ]  # fmt: skip
    for secret in private:
        assert not re.search(rf"(?<!\w){re.escape(secret)}(?!\w)", text, re.I), secret
        assert secret not in link
    assert link.startswith("https://github.com/lkotlarenko/Veil/issues/new?template=bug.yml") and len(link) < 500  # fmt: skip


@pytest.mark.parametrize(
    "private",
    [
        f"/{'home'}/ada/My files/tax return.pdf", "C:\\Users\\Ada Example\\My Documents\\tax 25.txt", "D:/photos of us/tax", "file:///srv/tax",
        "/run/media/ada/USB STICK/tax", "\\\\nas\\tax\\a b\\c", "~/tax files/x", "ada.b+tax@mail.example.co.uk", "tax@example.org", f"https://{'a:tax'}@dav.example.org/x?y=tax",
        "192.168.0.17", "[fe80::1c2:3ff:fe4d:5e6f%eth0]", "2001:db8::42", "::1", "aa:bb:cc:dd:ee:ff", "Authorization: Bearer abc.tax", "Bearer tax-0123456",
        "veil_session=tax", "session_token: 'tax'", "AKIA" + "1BCDEFGHIJKLMNOP", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIi.tax-xyz", "Tax's", "TAX",
    ],
)  # fmt: skip
def test_the_second_lock_finds_what_somebody_writes(private: str) -> None:
    """The owner writes a note in their own words, and copies a path or an address into it."""
    said = report.clean(f"It stopped with {private} at 12:30:05, core/job.py:12", ["tax"])
    assert said.startswith("It stopped with "), said
    left = said.removeprefix("It stopped with ").removesuffix(" at 12:30:05, core/job.py:12")
    for part in re.findall(r"\w{3,}", private):
        assert (
            part in {"file", "https", "Authorization", "Bearer", "veil_session", "session_token"}
            or part not in left
        ), said


def test_the_second_lock_leaves_the_rest() -> None:
    text = (
        "Veil 2.0.0 on Linux, Debian (x86_64), Python 3.14.1, 2026-12-26 10:15 UTC, ran for 12:30:05, 46.4 MB of 1.5 GB.\n"
        "core/community/runner.py:412 in _start_program_again\nPermissionError 13\nBrowser: Firefox 140, code 134, x::y and/or"
    )
    assert report.clean(text, ["ada"]) == text


def test_a_report_only_counts_the_addons_by_others(veil: Application, browser: Browser, web: FakeWeb) -> None:
    allow(veil)
    Repository(web).offer(manifest())
    install(veil)
    text = browser.post("/api/diagnostics/report", {}).json["report"]
    assert "x-hello" not in text and "by others: 1" in text


def test_only_the_owner_sees_what_went_wrong(veil: Application, browser: Browser) -> None:
    anna = invite(veil, browser, "Anna")
    for method, path in (
        ("get", ""),
        ("post", "/seen"),
        ("post", "/clear"),
        ("post", "/start"),
        ("post", "/report"),
    ):
        assert getattr(anna.browser, method)(f"/api/diagnostics{path}").status == 403
    assert Browser(browser.port).get("/api/diagnostics").status == 401


def test_news_are_told_until_the_owner_has_read_them(veil: Application, browser: Browser) -> None:
    assert browser.get("/api/diagnostics").json == {"ok": True, "safe": False, "crashes": [], "news": None}
    veil.crashes.begin()
    veil.crashes.conclude(-int(signal.SIGTERM))
    assert browser.get("/api/diagnostics").json["news"] is None, (
        "nobody has to worry about a single end from outside"
    )
    veil.crashes.begin()
    veil.crashes.conclude(-9)
    assert browser.get("/api/diagnostics").json["news"]["kind"] == KILLED
    assert browser.post("/api/diagnostics/seen").json["news"] is None
    assert browser.post("/api/diagnostics/clear").json["crashes"] == []


def test_in_safe_mode_nothing_starts_by_itself(veil: Application, folders: Folders, web: FakeWeb) -> None:  # fmt: skip
    def running(app: Application) -> bool:
        return "x-hello" in app.addons.stands

    allow(veil)
    Repository(web).offer(manifest())
    install(veil)
    assert running(veil)
    veil.close()
    careful = Application(folders, outbound=web.client(), announce=lambda code: None, careful=True)
    try:
        careful.start()
        assert not running(careful) and "gallery" in careful.addons.stands
        assert [item["id"] for item in careful.community.public()["installed"]] == ["x-hello"], (
            "it is still there"
        )
        assert not careful.lifecycle.waits
        careful.server = SimpleNamespace(stop=lambda: None)  # type: ignore[assignment]
        careful.start_differently(careful=False)
        assert careful.restarting and not careful.crashes.takes_care()
    finally:
        careful.close()
    again = Application(folders, outbound=web.client(), announce=lambda code: None)
    assert running(again)
    again.close()
