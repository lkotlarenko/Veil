# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading aloud: voices of this computer, a service of the owner, and what nobody else may find out."""

from __future__ import annotations

import gzip
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import Browser, Reply, finish, wait_for
from tests.household import invite
from tests.local_server import LocalServer
from tests.tools import FOLDER, pretend_voices, use_tools
from veil.app import Application
from veil.core import tts
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED
from veil.core.services.base import ServiceProblem
from veil.core.services.speech import MAX_SOUND, kind_of, voices_in
from veil.core.voice_catalog import PACKAGES, VOICES
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient

needs_voice = pytest.mark.skipif(
    not (Path(FOLDER) / "speech-claude" / "veil.json").is_file(), reason="VEIL_TEST_TOOLS has no voice"
)
SOUND = tts.wave(b"\x01\x00" * 800, 8000)


def say(
    browser: Browser, text: str = "Good morning.", voice: str = "kokoro-af_heart", speed: int = 100
) -> Reply:
    return browser.post("/api/speech", {"voice": voice, "text": text, "speed": speed})


def sound(browser: Browser, job: str) -> Reply:
    return browser.post("/api/speech/sound", {"job": job})


@pytest.fixture
def voices(veil: Application, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    return pretend_voices(veil, monkeypatch)


# --- What everybody may ask ---


def test_a_sentence_is_heard_once_and_leaves_no_trace(
    veil: Application, browser: Browser, voices: SimpleNamespace
) -> None:
    job = say(browser, " Good \n morning. ", speed=130).json["job"]
    done = finish(veil.jobs, job["id"])
    assert done.state == SUCCEEDED and done.result == {} and done.snapshot()["aside"]
    assert voices.said == [("kokoro-af_heart", "Good morning.", 1.3)]
    reply = sound(browser, job["id"])
    assert (
        reply.status == 200
        and reply.headers["Content-Type"] == "audio/wav"
        and reply.body.startswith(b"RIFF")
    )
    assert sound(browser, job["id"]).status == 404
    assert "morning" not in str([tuple(row) for row in veil.database.read("SELECT * FROM jobs")])
    assert not done.folder.exists() or not list(done.folder.iterdir())


def test_an_empty_text_is_a_sample_in_the_language_of_the_voice(
    veil: Application, browser: Browser, voices: SimpleNamespace
) -> None:
    for voice in ("kokoro-pf_dora", "piper-claude", "kokoro-bf_emma"):
        finish(veil.jobs, say(browser, "", voice).json["job"]["id"])
    assert [text for _, text, _ in voices.said] == [tts.SAMPLE_TEXTS[name] for name in ("pt", "es", "en")]
    assert {voice.language[:2] for voice in VOICES} == set(tts.SAMPLE_TEXTS)


@pytest.mark.parametrize(
    ("text", "voice", "speed"),
    [("x" * (tts.MAX_TEXT + 1), "kokoro-af_heart", 100), ("Hi", "../../etc/passwd", 100), ("Hi", "", 100), ("Hi", "kokoro-af_heart", 20), ("Hi", "kokoro-af_heart", 400)],
    ids=["long", "path", "none", "slow", "fast"],
)  # fmt: skip
def test_what_cannot_be_said(
    browser: Browser, voices: SimpleNamespace, text: str, voice: str, speed: int
) -> None:
    assert say(browser, text, voice, speed).status == 400
    assert voices.said == []


def test_it_can_be_stopped_and_has_limits(
    veil: Application, browser: Browser, voices: SimpleNamespace
) -> None:
    voices.go.clear()
    jobs = [say(browser).json["job"]["id"]]
    wait_for(lambda: voices.said)
    jobs += [say(browser).json["job"]["id"] for _ in range(tts.MOST_WAITING)]
    assert say(browser).status == 429
    for job in reversed(jobs):
        assert browser.post("/api/jobs/cancel", {"id": job}).status == 200
    assert {finish(veil.jobs, job).state for job in jobs} == {CANCELLED}
    voices.go.set()
    for _ in range(tts.MOST_SOUNDS + 2):
        last = say(browser)
        assert last.status == 200, "the texts of stopped tasks still take up room"
        finish(veil.jobs, last.json["job"]["id"])
    assert len(veil.own.speech._sounds) == tts.MOST_SOUNDS and not veil.own.speech._wanted


def test_nobody_else_hears_it_or_learns_the_voice(
    veil: Application, browser: Browser, voices: SimpleNamespace
) -> None:
    ben = invite(veil, browser, "Ben")
    job = say(browser).json["job"]["id"]
    finish(veil.jobs, job)
    assert sound(ben.browser, job).status == 404
    assert sound(browser, job).status == 200
    assert browser.post("/api/speech/choice", {"voice": "kokoro-af_heart", "speed": 120}).json == {
        "ok": True,
        "voice": "kokoro-af_heart",
        "speed": 120,
    }
    own, other = browser.get("/api/speech").json, ben.browser.get("/api/speech").json
    assert (own["voice"], own["speed"], other["voice"], other["speed"]) == ("kokoro-af_heart", 120, "", 100)
    assert browser.post("/api/speech/choice", {"voice": "", "speed": 900}).status == 400


def test_without_a_session_nothing_is_said(server: Browser) -> None:
    for path in ("/api/speech", "/api/speech/sound", "/api/speech/choice"):
        assert server.post(path, {"voice": "", "text": "Hi"}).status in {401, 403}


def test_without_the_program_the_page_learns_what_is_missing(veil: Application, browser: Browser) -> None:
    options = browser.get("/api/speech").json
    assert len(options["voices"]) == len(VOICES) and not any(voice["ready"] for voice in options["voices"])
    done = finish(veil.jobs, say(browser).json["job"]["id"])
    assert done.state == FAILED and "not set up" in done.error


def test_each_voice_belongs_to_a_package() -> None:
    packs = {package.id for package in PACKAGES if package.part_of}
    assert {voice.pack for voice in VOICES} == packs and len({voice.id for voice in VOICES}) == len(VOICES)


# --- The helper ---


class Helper:
    """What ``_Helper`` does, without a process."""

    made: list[Helper]

    def __init__(self, key: tuple[str, str], task: dict[str, Any]) -> None:
        self.key, self.rate, self.stopped = key, 24_000, False
        self.answer = b"\x01\x00" * 100
        Helper.made.append(self)

    def say(self, text: str, number: int, speed: float) -> bytes:
        return self.answer

    def stop(self) -> None:
        self.stopped = True


@pytest.fixture
def mouth(veil: Application, monkeypatch: pytest.MonkeyPatch) -> tts.Mouth:
    Helper.made = []
    monkeypatch.setattr(tts, "_Helper", Helper)
    mouth = veil.mouth()
    monkeypatch.setattr(mouth, "voices", lambda: list(VOICES))
    monkeypatch.setattr(mouth, "_task", lambda voice, job: {})
    return mouth


class Task:
    """A task that nobody stops."""

    stopping = False

    def on_stop(self, stop: Any) -> Any:
        return lambda: None

    def check(self) -> None:
        pass

    def progress(self, **_: Any) -> None:
        pass


def speak(mouth: tts.Mouth, voice: str) -> bytes:
    task: Any = Task()
    return mouth.say(task, voice, "Hi", 1.0)


def test_the_helper_stays_for_the_next_sentence_and_then_ends(
    mouth: tts.Mouth, monkeypatch: pytest.MonkeyPatch
) -> None:
    speak(mouth, "kokoro-af_heart")
    speak(mouth, "kokoro-am_adam")
    assert len(Helper.made) == 1, "two voices of one model and language share the helper"
    speak(mouth, "kokoro-pf_dora")
    assert [helper.stopped for helper in Helper.made] == [True, False]
    monkeypatch.setattr(tts, "IDLE", 0.05)
    speak(mouth, "kokoro-pf_dora")
    wait_for(lambda: Helper.made[-1].stopped)
    wait_for(
        lambda: (
            not any(
                isinstance(thread, threading.Timer) and thread.function == mouth.forget
                for thread in threading.enumerate()
            )
        )
    )


def test_a_broken_helper_is_not_kept(mouth: tts.Mouth) -> None:
    speak(mouth, "piper-john")
    Helper.made[0].answer = b""
    with pytest.raises(Problem, match="read aloud"):
        speak(mouth, "piper-john")
    assert Helper.made[0].stopped
    assert speak(mouth, "piper-john").startswith(b"RIFF") and len(Helper.made) == 2


def test_closing_ends_the_helper_for_good(mouth: tts.Mouth) -> None:
    speak(mouth, "piper-john")
    mouth.close()
    assert Helper.made[0].stopped
    with pytest.raises(Problem):
        speak(mouth, "piper-john")


def test_a_voice_does_not_start_without_memory(
    veil: Application, mouth: tts.Mouth, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mouth, "_free", lambda: 100 * 1024**2)
    monkeypatch.setattr(
        veil.binaries, "parts", lambda _: [package for package in PACKAGES if package.part_of]
    )
    with pytest.raises(Problem, match="memory"):
        speak(mouth, "kokoro-af_heart")
    assert Helper.made == []


@needs_voice
def test_a_real_voice_says_something(veil: Application, browser: Browser) -> None:
    use_tools(veil)
    ready = [voice["id"] for voice in browser.get("/api/speech").json["voices"] if voice["ready"]]
    assert "piper-claude" in ready
    lengths = []
    for speed in (100, 160):
        job = say(browser, "Buenos días. ¿Cómo estás hoy?", "piper-claude", speed).json["job"]["id"]
        done = finish(veil.jobs, job, 120)
        assert done.state == SUCCEEDED, done.error
        wav = sound(browser, job).body
        assert wav[:4] == b"RIFF" and max(wav[2000:]) > 20
        lengths.append((len(wav) - 44) / 2 / int.from_bytes(wav[24:28], "little"))
    assert 1 < lengths[0] < 6 and lengths[1] < lengths[0] * 0.85


# --- A service ---


class VoiceServer:
    """A program that speaks the language of OpenAI."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, Any], str]] = []
        self.answer, self.status, self.wait = SOUND, 200, threading.Event()
        self.encoding = "identity"
        self.wait.set()
        around = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                around.asked.append((self.path, body, self.headers.get("Authorization", "")))
                around.wait.wait(10)
                self.send_response(around.status)
                self.send_header("Location", "http://127.0.0.1:1/")
                self.send_header("Content-Encoding", around.encoding)
                self.send_header("Content-Length", str(len(around.answer)))
                self.end_headers()
                self.wfile.write(around.answer)

            def log_message(self, *_: Any) -> None:
                pass

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        self.form = {"url": f"http://localhost:{self.server.server_port}/v1", "here": True, "model": "kokoro", "voices": "anna, bob,anna", "key": "sk-very-secret"}  # fmt: skip

    def close(self) -> None:
        self.wait.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def reader(veil: Application) -> Iterator[VoiceServer]:
    veil.services.client = ServiceClient(OutboundClient(), veil.is_veil)  # Not the web of the tests.
    server = VoiceServer()
    yield server
    server.close()


def test_a_service_reads_aloud(veil: Application, browser: Browser, reader: VoiceServer) -> None:
    service = veil.services.save("speech", "My voices", reader.form)
    options = browser.get("/api/speech")
    assert options.json["services"] == [
        {"id": service, "name": "My voices", "where": "here", "voices": ["anna", "bob"]}
    ]
    assert (
        "sk-very-secret" not in options.body.decode()
        and "sk-very-secret" not in browser.get("/api/services").body.decode()
    )
    job = say(browser, "Good evening.", f"service:{service}:bob", 120).json["job"]["id"]
    assert finish(veil.jobs, job).state == SUCCEEDED
    assert sound(browser, job).body == SOUND
    path, question, key = reader.asked[-1]
    assert (path, key) == ("/v1/audio/speech", "Bearer sk-very-secret")
    assert question == {
        "model": "kokoro",
        "input": "Good evening.",
        "voice": "bob",
        "response_format": "wav",
        "speed": 1.2,
    }
    assert finish(veil.jobs, say(browser, "Hi", f"service:{service}:eve").json["job"]["id"]).state == FAILED


@pytest.mark.parametrize(
    ("status", "answer"), [(200, b"<html><script>1</script>"), (401, b""), (302, b""), (500, b""), (404, b"")]
)
def test_a_service_that_does_not_work_is_not_saved(
    veil: Application, reader: VoiceServer, status: int, answer: bytes
) -> None:
    reader.status, reader.answer = status, answer
    with pytest.raises(ServiceProblem):
        veil.services.save("speech", "Broken", reader.form)
    assert veil.services.public() == [] and len(reader.asked) == 1, "it never follows to another address"


def test_an_error_is_no_sound_and_a_small_answer_cannot_become_huge(
    veil: Application, reader: VoiceServer
) -> None:
    reader.status = 302  # With a sound, as if all were fine.
    with pytest.raises(ServiceProblem, match="another address"):
        veil.services.save("speech", "Elsewhere", reader.form)
    reader.status, reader.encoding = 200, "gzip"
    reader.answer = gzip.compress(SOUND + bytes(MAX_SOUND))
    assert len(reader.answer) < MAX_SOUND / 100
    with pytest.raises(ServiceProblem):
        veil.services.save("speech", "Bomb", reader.form)
    assert veil.services.public() == []


def test_it_only_goes_where_its_owner_allowed(
    veil: Application, browser: Browser, reader: VoiceServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    for more in ({"here": False}, {"here": False, "home": True, "plain": True}, {"url": f"http://localhost:{browser.port}/v1"}, {"url": "http://169.254.169.254/v1", "home": True, "plain": True, "here": False}):  # fmt: skip
        with monkeypatch.context() as context, pytest.raises(Problem):
            context.setattr(
                veil.outbound, "resolve", lambda host: [host if host[0].isdigit() else "127.0.0.1"]
            )
            veil.services.client = ServiceClient(veil.outbound, veil.is_veil)
            veil.services.save("speech", "Trap", {**reader.form, **more})
    assert reader.asked == []


def test_a_member_of_the_household_has_no_services(
    veil: Application, browser: Browser, reader: VoiceServer
) -> None:
    service = veil.services.save("speech", "My voices", reader.form)
    ben = invite(veil, browser, "Ben")
    assert ben.browser.get("/api/speech").json["services"] == []
    job = say(ben.browser, "Hi", f"service:{service}:bob").json["job"]["id"]
    wait_for(
        lambda: (
            sound(ben.browser, job).status == 404
            and not any(
                item["state"] in {"queued", "running"} for item in ben.browser.get("/api/jobs").json["jobs"]
            )
        )
    )
    assert len(reader.asked) == 1 and sound(ben.browser, job).status == 404


def test_nobody_waits_for_a_service_after_stopping(
    veil: Application, browser: Browser, reader: VoiceServer
) -> None:
    service = veil.services.save("speech", "My voices", reader.form)
    reader.wait.clear()
    job = say(browser, "Hi", f"service:{service}:bob").json["job"]["id"]
    wait_for(lambda: len(reader.asked) == 2)
    assert browser.post("/api/jobs/cancel", {"id": job}).status == 200
    assert finish(veil.jobs, job, 3).state == CANCELLED


def test_only_sounds_go_to_a_page() -> None:
    assert [kind_of(data) for data in (b"RIFF", b"ID3\4", b"\xff\xfb\x90", b"OggS", b"<svg>", b"", b"{}")] == ["audio/wav", "audio/mpeg", "audio/mpeg", "audio/ogg", "", "", ""]  # fmt: skip
    assert voices_in(" a,b ,, a,") == ["a", "b"]
