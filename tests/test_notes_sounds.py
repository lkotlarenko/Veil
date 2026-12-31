# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sounds in Notes: what goes in, who hears it, what is written down, and when it disappears."""

from __future__ import annotations

import stat
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from tests.helpers import Browser, finish, wait_for
from tests.test_backup import Again, again, make, prepare
from tests.tools import film, needs_tools, needs_whisper, program, spoken, use_tools
from veil.addons.notes import attached, sounds
from veil.addons.notes.addon import NotesAddon
from veil.app import Application
from veil.core import transcription
from veil.core.contract import Addon
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media.listening import Listening
from veil.core.subtitles import Cue
from veil.core.transcription import Transcriber, Transcript

API = "/api/addons/notes/"
HEADERS: dict[str, str | None] = {"Content-Type": "application/octet-stream"}

__all__ = ["again"]  # A fixture.


def tone(*options: str, seconds: float = 2, source: str = "") -> bytes:
    """A sound as it comes out of a browser: written without going back, so it does not say how long it is."""
    command = [program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", source or f"sine=frequency=440:duration={seconds}"]  # fmt: skip
    done = subprocess.run([*command, *options, "pipe:1"], check=True, timeout=60, capture_output=True)
    return done.stdout


def memo(seconds: float = 2) -> bytes:
    return tone("-c:a", "libopus", "-f", "webm", seconds=seconds)


class Desk:
    def __init__(self, veil: Application, browser: Browser) -> None:
        addon: Addon = veil.addons.addons["notes"]
        assert isinstance(addon, NotesAddon)
        self.veil, self.browser, self.addon = veil, browser, addon
        self.folder = addon.sounds._folder

    def send(self, data: bytes, query: str = "name=Memo.webm", browser: Browser | None = None) -> Any:
        return (browser or self.browser).send("POST", f"{API}sound?{query}", data, HEADERS)

    def job(self, data: bytes, query: str = "name=Memo.webm") -> Job:
        reply = self.send(data, query)
        assert reply.status == 200, reply.json
        job = finish(self.veil.jobs, reply.json["job"]["id"])
        assert not list(self.addon.sound_desk._waiting.iterdir()), "the file of the browser is still there"
        return job

    def add(self, data: bytes | None = None, query: str = "name=Memo.webm") -> dict[str, Any]:
        job = self.job(memo() if data is None else data, query)
        assert (job.state, job.error) == (SUCCEEDED, "")
        return dict(job.result["sound"])

    def note(self, body: str, **data: Any) -> dict[str, Any]:
        reply = self.browser.post(f"{API}save", {"body": body, **data})
        assert reply.status == 200, reply.json
        return dict(reply.json["note"])

    def clips(self) -> list[dict[str, Any]]:
        return list(self.browser.get(f"{API}clips").json["clips"])

    def there(self) -> set[str]:
        """Sounds on the disk. They have to be the same as in the database."""
        found = {entry.name for entry in self.folder.iterdir()}
        assert found == {row["id"] for row in self.veil.database.read("SELECT id FROM notes_sounds")}
        return found

    def later(self, seconds: float) -> None:
        self.veil.database.write("UPDATE notes_sounds SET loose = loose - ?", seconds)
        self.addon.sounds.tidy()


@pytest.fixture
def desk(veil: Application, browser: Browser) -> Desk:
    use_tools(veil)
    return Desk(veil, browser)


def shown(sound: dict[str, Any]) -> str:
    return f"![{sound['name']}](sound:{sound['id']})"


pytestmark = needs_tools


# --- What goes in ---


@pytest.mark.parametrize(("options", "ending", "kind"), [
    (("-c:a", "libopus", "-f", "webm"), ".m4a", "audio/mp4"), (("-c:a", "libopus", "-f", "ogg"), ".m4a", "audio/mp4"), (("-c:a", "aac", "-f", "adts"), ".m4a", "audio/mp4"),
    (("-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4"), ".m4a", "audio/mp4"), (("-c:a", "libmp3lame", "-f", "mp3"), ".mp3", "audio/mpeg"),
    (("-c:a", "flac", "-f", "flac"), ".flac", "audio/flac"), (("-c:a", "pcm_s16le", "-f", "wav"), ".m4a", "audio/mp4"),
])  # fmt: skip
def test_a_sound_becomes_one_that_every_browser_plays(desk: Desk, options: tuple[str, ...], ending: str, kind: str) -> None:  # fmt: skip
    data = tone("-metadata", "title=Secret title", "-metadata", "comment=Secret place", *options)
    sound = desk.add(data, "name=My%20memo.webm")
    assert (sound["name"], sound["file"], sound["heard"], sound["job"]) == ("My memo", f"My memo{ending}", False, None)  # fmt: skip
    assert sound["seconds"] == pytest.approx(2, abs=0.15)
    reply = desk.browser.get(sound["full"])
    assert reply.headers["Content-Type"] == kind and reply.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in reply.headers["Content-Security-Policy"]
    assert len(reply.body) == sound["size"] and b"Secret" not in reply.body
    part = desk.browser.get(sound["full"], Range="bytes=10-19")
    assert part.status == 206 and part.body == reply.body[10:20]
    assert "attachment" in desk.browser.get(sound["download"]).headers["Content-Disposition"]


def test_only_the_sound_of_a_video_is_kept(desk: Desk, tmp_path: Path) -> None:
    path = film(tmp_path / "a.mkv", "-c:v", "libx264", "-c:a", "aac")
    sound = desk.add(path.read_bytes())
    kept = desk.addon.sound_desk.ffmpeg.look_at(desk.folder / sound["id"] / "sound.m4a")
    assert kept.picture is None and kept.sound == "aac"


@pytest.mark.parametrize("data", [
    b"x", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"<!doctype html><script>alert(1)</script>", b"MZ" + bytes(500),
    b"\x1aE\xdf\xa3" + bytes(5000), b"OggS" + b"\xff" * 3000, b"RIFF\xff\xff\xff\xffWAVEfmt " + b"\xff" * 400, b"ID3" + b"\x7f" * 2000,
    b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n", b"ffconcat version 1.0\nfile '/etc/passwd'\n", b"\0\0\0\x20ftypM4A " + b"\xff" * 4000,
])  # fmt: skip
def test_what_is_no_sound_is_refused(desk: Desk, data: bytes) -> None:
    job = desk.job(data, "name=a.mp3&share=1")
    assert job.state == FAILED and any(text in job.error for text in ("could not be read", "no sound", "nothing to hear"))  # fmt: skip
    assert desk.there() == set() and desk.clips() == []


def test_pictures_and_silent_videos_are_no_sound(desk: Desk, tmp_path: Path) -> None:
    path = film(tmp_path / "a.mkv", "-c:v", "libx264", sound=False)
    assert desk.job(path.read_bytes()).error == "There is no sound in this file."


def test_a_damaged_recording_is_kept_as_far_as_it_can_be_read_or_refused(desk: Desk) -> None:
    whole = memo(6)
    noise = bytearray(whole)
    noise[2000:9000] = bytes(7000)
    for data in (whole[: len(whole) // 2], bytes(noise)):
        assert desk.job(data).state in {SUCCEEDED, FAILED}
    desk.there()


def test_a_file_that_ends_too_early_is_explained(desk: Desk, tmp_path: Path) -> None:
    path = tmp_path / "whole.m4a"
    path.write_bytes(tone("-c:a", "pcm_s16le", "-f", "wav", seconds=20))
    whole = tmp_path / "start.m4a"
    command = [program("ffmpeg"), "-v", "error", "-i", str(path), "-c:a", "aac", "-movflags", "+faststart", str(whole)]  # fmt: skip
    subprocess.run(command, check=True, timeout=60)
    data = whole.read_bytes()
    assert (
        desk.job(data[: len(data) // 2]).error == "Only a part of this file could be read. It may be damaged."
    )
    assert desk.there() == set()


def test_names_of_chapters_are_left_out(desk: Desk, tmp_path: Path) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=900\ntitle=Secret chapter\n")
    data = tone("-f", "ffmetadata", "-i", str(notes), "-map", "0:a", "-map_chapters", "1", "-c:a", "aac", "-f", "matroska")  # fmt: skip
    assert b"Secret chapter" in data
    assert b"Secret" not in desk.browser.get(desk.add(data)["full"]).body


def test_limits(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(sounds, "LONGEST", 1)
        assert "longer than" in desk.job(memo(4)).error, "a recording does not say how long it is"
        with patch.context() as less:
            less.setattr(Listening, "write", lambda *all, **more: pytest.fail("it is known before any work"))
            assert "longer than" in desk.job(tone("-c:a", "pcm_s16le", "-f", "wav", seconds=4)).error
    with monkeypatch.context() as patch:
        patch.setattr(sounds, "MAX_SOUND", 5000)
        assert "larger than" in desk.job(tone("-c:a", "flac", "-f", "flac", source="anoisesrc=d=4")).error
    assert desk.addon.sound_desk.arrivals.most == sounds.MAX_SOUND
    with monkeypatch.context() as patch:
        patch.setattr(desk.addon.sound_desk.arrivals, "most", 100)
        refused = desk.send(memo())
        assert refused.status == 413 and "is larger than" in refused.json["error"]
    assert desk.there() == set()
    desk.add()
    with monkeypatch.context() as patch:
        patch.setattr(sounds, "MAX_SOUNDS", 1)
        assert desk.send(memo()).status == 507
    with monkeypatch.context() as patch:
        patch.setattr(sounds, "MAX_ALL", 10)
        assert desk.send(memo()).status == 507
    assert len(desk.there()) == 1


def test_a_note_has_a_limit_for_sounds(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sounds.SoundStore, "most_in_note", 2)
    text = " ".join(f"![x](sound:{number:032x})" for number in range(3))
    refused = desk.browser.post(f"{API}save", {"body": text})
    assert refused.status == 413 and "up to 2 sounds" in refused.json["error"]
    desk.note(" ".join(f"![x](sound:{number:032x})" for number in range(2)))


def test_a_full_disk_leaves_nothing_behind(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sounds, "has_room", lambda folder, needed: False)
    assert desk.job(memo()).error == "There is not enough free disk space."
    monkeypatch.undo()
    monkeypatch.setattr(
        "veil.addons.notes.sounds.os.fsync", lambda number: (_ for _ in ()).throw(OSError(28, "full"))
    )
    assert desk.job(memo()).state == FAILED
    assert desk.there() == set()


@pytest.mark.parametrize(
    "name",
    ["../../evil.webm", "a](javascript:alert(1)).mp3", "C:\\x\\y.wav", "\x00.ogg", "", ".mp3", "x" * 500],
)
def test_a_name_is_only_a_name(desk: Desk, name: str) -> None:
    sound = desk.add(query=f"name={quote(name)}")
    assert not set(sound["name"]) & set("[]()/\\:`!\0") and 0 < len(sound["name"]) <= 80
    assert [entry.name for entry in (desk.folder / sound["id"]).iterdir()] == ["sound.m4a"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other rights")
def test_only_the_owner_can_read_the_files(desk: Desk) -> None:
    folder = desk.folder / desk.add()["id"]
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert {stat.S_IMODE(path.stat().st_mode) for path in folder.iterdir()} == {0o600}


def test_nobody_hears_a_sound_without_a_login(desk: Desk, server: Browser) -> None:
    sound = desk.add()
    stranger = Browser(server.port)
    for path in (sound["full"], sound["download"], f"{API}heard?id={sound['id']}", f"{API}speech"):
        assert stranger.get(path).status == 401
    assert desk.send(memo(), browser=stranger).status in {401, 403}
    assert stranger.post(f"{API}transcribe", {"sound": sound["id"]}).status in {401, 403}


@pytest.mark.parametrize(
    "sound_id", ["..", "%2e%2e", "0" * 32, "a", "A" * 32, "..%2f..%2fveil.db", "0" * 5000]
)
def test_only_own_sounds_can_be_asked_for(desk: Desk, sound_id: str) -> None:
    desk.add()
    assert desk.browser.get(f"{API}sound/{sound_id}").status in {400, 404, 414}
    assert desk.browser.get(f"{API}heard?id={sound_id}").status in {400, 404, 414}
    assert desk.addon.locate_file(f"sound-{sound_id}") is None


def test_without_ffmpeg_nothing_is_taken(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desk.veil.binaries, "find", lambda name: None)
    refused = desk.send(memo())
    assert refused.status == 400 and "need FFmpeg" in refused.json["error"]
    assert not list(desk.addon.sound_desk.arrivals.folder.iterdir())


def test_a_sound_can_be_stopped_before_and_while_it_is_read(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    busy = threading.Event()
    look = Listening.look_at

    def slow(self: Listening, path: Path, job: Job | None = None) -> Any:
        busy.set()
        if job:
            job.pause(30)
        return look(self, path, job)

    monkeypatch.setattr(Listening, "look_at", slow)
    running, waiting = (desk.send(memo()).json["job"]["id"] for _ in range(2))
    assert busy.wait(10)
    for job_id in (waiting, running):
        desk.veil.jobs.cancel(job_id)
        assert finish(desk.veil.jobs, job_id).state == CANCELLED
    monkeypatch.undo()
    desk.add()  # This also removes what the one that never began left behind.
    assert len(desk.there()) == 1


# --- Shared sounds and sounds in notes ---


def test_a_shared_sound_is_there_for_every_device(desk: Desk) -> None:
    sound = desk.add(query="name=a.webm&share=1")
    (clip,) = desk.clips()
    assert (clip["text"], clip["image"], clip["sound"]) == ("", None, sound)
    desk.browser.post(f"{API}unshare", {"id": clip["id"]})
    assert desk.clips() == [] and desk.there() == set()


def test_a_sound_stays_while_something_plays_it(desk: Desk) -> None:
    sound = desk.add(query="name=a.webm&share=1")
    note = desk.note(shown(sound))
    assert [item["id"] for item in note["sounds"]] == [sound["id"]] and note["pictures"] == []
    desk.browser.post(f"{API}unshare", {"all": True})
    assert desk.there() == {sound["id"]}
    second = desk.note(f"Again {shown(sound)}")
    desk.browser.post(f"{API}remove", {"ids": [note["id"]]})
    assert desk.there() == {sound["id"]}
    desk.browser.post(f"{API}remove", {"ids": [second["id"]]})
    assert desk.there() == set()


def test_a_sound_that_was_taken_out_waits_a_day(desk: Desk) -> None:
    sound = desk.add()
    note = desk.note(f"Listen: {shown(sound)}")
    note = desk.note("Listen:", id=note["id"], version=note["version"])
    desk.later(attached.GRACE - 60)
    assert desk.there() == {sound["id"]}
    note = desk.note(shown(sound), id=note["id"], version=note["version"])
    desk.later(attached.GRACE + 60)
    assert desk.there() == {sound["id"]}, "it is played again"
    desk.note("", id=note["id"], version=note["version"])
    desk.later(attached.GRACE + 60)
    assert desk.there() == set()


def test_the_id_of_a_sound_is_never_text(desk: Desk) -> None:
    sound = desk.add(query="name=Kitchen.webm")
    note = desk.note(f"Before {shown(sound)} after")
    (row,) = desk.browser.get(f"{API}list?search=kitchen").json["notes"]
    assert row["excerpt"] == "Before Kitchen after"
    assert desk.browser.get(f"{API}list?search={sound['id'][:12]}").json["notes"] == []
    found = desk.addon.locate_file(str(note["id"]))
    assert found and found.path.read_text() == "Before Kitchen after"


def test_a_picture_and_a_sound_never_mix(desk: Desk) -> None:
    sound = desk.add()
    note = desk.note(f"![x](image:{sound['id']})")
    assert (
        note["pictures"] == note["sounds"] == []
        and desk.browser.get(f"{API}picture/{sound['id']}").status == 404
    )


# --- Other addons, a restart and a backup ---


def test_other_addons_find_sounds_behind_the_notes(desk: Desk) -> None:
    desk.note("Note")
    ids = [desk.add(query=f"name=s{number}.webm&share=1")["id"] for number in range(2)]
    desk.add(query="name=loose.webm")
    names: list[str] = []
    for start in range(3):
        page = desk.addon.find_files("", ("text", "image", "audio"), start, 1)
        assert page.total == 3
        names += [item["name"] for item in page.items]
    assert names == ["Note.md", "s1.m4a", "s0.m4a"]
    (item,) = desk.addon.find_files("S1", ("audio",), 0, 10).items
    assert (item["id"], item["kind"]) == (f"sound-{ids[1]}", "audio")
    found = desk.addon.locate_file(item["id"])
    assert found and found.name == "s1.m4a" and found.path.is_file()


def test_sounds_come_from_other_addons(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    sound = desk.add(query="name=First.webm&share=1")
    ref = f"notes:sound-{sound['id']}"
    reply = desk.browser.post(f"{API}bring-sounds", {"files": [ref], "share": True})
    assert reply.status == 200, reply.json
    job = finish(desk.veil.jobs, reply.json["jobs"][0]["id"])
    assert job.result["sound"]["name"] == "First" and len(desk.clips()) == 2
    for wrong in ([], ["notes:1"], ["x"], "a", ["notes:sound-0"]):
        assert desk.browser.post(f"{API}bring-sounds", {"files": wrong}).status == 400
    with monkeypatch.context() as patch:
        patch.setattr("veil.addons.notes.sound_desk.MAX_BROUGHT", 0)
        reply = desk.browser.post(f"{API}bring-sounds", {"files": [ref]})
        assert reply.status == 400 and "at once" in reply.json["error"]
    monkeypatch.setattr("veil.addons.notes.sound_desk.MAX_SOUND", 10)
    assert desk.browser.post(f"{API}bring-sounds", {"files": [ref]}).status == 413


def test_leftovers_are_removed_at_the_start(desk: Desk) -> None:
    sound = desk.add(query="name=a.webm&share=1")
    (desk.folder / ("b" * 32)).mkdir()
    (desk.folder / "Holiday").mkdir()
    sounds.SoundStore(desk.veil.database, desk.folder)
    assert {entry.name for entry in desk.folder.iterdir()} == {sound["id"], "Holiday"}


def test_a_restored_note_says_that_its_sound_is_missing(desk: Desk, tmp_path: Path) -> None:
    kept, lost = (desk.add(query=f"name={name}.webm&share=1") for name in "ab")
    desk.note(f"{shown(kept)} {shown(lost)}")
    (tmp_path / "sounds" / kept["id"]).mkdir(parents=True)
    NotesAddon.restored(desk.veil.database, tmp_path)
    assert [clip["sound"]["id"] for clip in desk.clips()] == [kept["id"]]
    note = desk.browser.get(f"{API}note?id=1").json["note"]
    assert [item["id"] for item in note["sounds"]] == [kept["id"]] and lost["id"] in note["body"]


@pytest.mark.parametrize("files", [["notes/sounds"], []], ids=["with sounds", "without"])
def test_sounds_and_their_text_come_back_from_a_backup(desk: Desk, tmp_path: Path, again: Again, files: list[str]) -> None:  # fmt: skip
    sound = desk.add()
    note = desk.note(shown(sound))
    desk.addon.sounds.set_text(sound["id"], "What was said.")
    data = desk.browser.get(sound["full"]).body
    path = make(desk.browser, desk.veil, tmp_path / "a.veil", files=files)
    desk.browser.post(f"{API}remove", {"ids": [note["id"]]})
    assert desk.there() == set()
    assert prepare(desk.browser, desk.veil, path).state == SUCCEEDED
    desk.veil.backups.apply()
    new = again(desk.veil)
    addon = new.addons.addons["notes"]
    assert isinstance(addon, NotesAddon)
    found = addon.sounds.find(sound["id"])
    if not files:
        assert found is None and addon.notes.get(note["id"])["body"] == shown(sound)
        return
    assert found and addon.sounds.file(found).read_bytes() == data
    assert addon.sounds.text(sound["id"]) == "What was said."


# --- Writing down what is said ---


@pytest.fixture
def listens(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Pretend that a model is set up, and that every sound says the same."""
    asked: list[Any] = []

    def write_down(
        self: Transcriber,
        job: Job,
        sound: Path,
        model: str,
        language: str,
        tell: Any,
        *,
        english: bool = False,
    ) -> Transcript:
        asked.append((sound.stat().st_size, model, language))
        tell(0.5)
        return Transcript((Cue(0, 900, "Hello <b>you</b>."), Cue(3500, 4000, "Bye.")), "en")

    monkeypatch.setattr(Transcriber, "check", lambda self, model, language: (str(model), str(language)))
    monkeypatch.setattr(Transcriber, "write_down", write_down)
    return asked


def test_a_sound_is_written_down(desk: Desk, listens: list[Any]) -> None:
    sound = desk.add()
    note = desk.note(shown(sound))
    assert desk.browser.get(f"{API}heard?id={sound['id']}").json["text"] == ""
    reply = desk.browser.post(f"{API}transcribe", {"sound": sound["id"], "model": "whisper-tiny", "language": "pt"})  # fmt: skip
    job = finish(desk.veil.jobs, reply.json["job"]["id"])
    assert (job.state, job.result) == (SUCCEEDED, {"sound": sound["id"], "language": "en"})
    (size, model, language) = listens[0]
    assert (model, language) == ("whisper-tiny", "pt") and size == pytest.approx(64_000, rel=0.1)
    assert desk.browser.get(f"{API}heard?id={sound['id']}").json["text"] == "Hello <b>you</b>.\n\nBye."
    now = desk.browser.get(f"{API}note?id={note['id']}").json["note"]
    assert now["body"] == note["body"], "nothing gets into a note by itself"
    assert now["sounds"][0]["heard"] and now["sounds"][0]["job"] is None


def test_a_second_click_follows_the_first_one(desk: Desk, listens: list[Any]) -> None:
    sound = desk.add()
    question = {"sound": sound["id"], "model": "whisper-tiny", "language": "auto"}
    turn = desk.veil.addons.transcriber
    turn._turns._busy = True  # Somebody else is writing something down.
    first, second = (desk.browser.post(f"{API}transcribe", question).json["job"]["id"] for _ in range(2))
    assert first == second
    (item,) = desk.note(shown(sound))["sounds"]
    assert item["job"]["id"] == first
    wait_for(lambda: (job := desk.veil.jobs.get(first)) and job.current == "Waiting for another recording")
    desk.browser.post("/api/jobs/cancel", {"id": first})
    assert finish(desk.veil.jobs, first).state == CANCELLED
    turn._turns._busy = False
    assert desk.browser.post(f"{API}transcribe", question).json["job"]["id"] != first


def test_only_what_is_there_can_be_written_down(desk: Desk) -> None:
    sound = desk.add()
    assert desk.browser.post(f"{API}transcribe", {"sound": "0" * 32}).status == 404
    assert desk.browser.post(f"{API}transcribe", {"sound": sound["id"], "model": 5, "language": "en"}).status == 400  # fmt: skip


def test_a_sound_that_was_deleted_meanwhile_does_no_harm(desk: Desk, listens: list[Any]) -> None:
    sound = desk.add(query="name=a.webm&share=1")
    turn = desk.veil.addons.transcriber
    turn._turns._busy = True
    question = {"sound": sound["id"], "model": "whisper-tiny", "language": "auto"}
    job_id = desk.browser.post(f"{API}transcribe", question).json["job"]["id"]
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) and job.current)
    desk.browser.post(f"{API}unshare", {"all": True})
    with turn._turns._change:
        turn._turns._busy = False
        turn._turns._change.notify_all()
    job = finish(desk.veil.jobs, job_id)
    assert job.state in {FAILED, SUCCEEDED} and desk.there() == set()


@needs_whisper
def test_a_real_memo_becomes_text(desk: Desk, tmp_path: Path) -> None:
    path = spoken(tmp_path / "a.ogg", "Front_Left", "Front_Right")
    sound = desk.add(path.read_bytes())
    options = desk.browser.get(f"{API}speech").json
    assert [model["id"] for model in options["models"]] == ["whisper-tiny"]
    question = {"sound": sound["id"], "model": "whisper-tiny", "language": "auto"}
    job_id = desk.browser.post(f"{API}transcribe", question).json["job"]["id"]
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) and job.finished, 60)
    assert finish(desk.veil.jobs, job_id).state == SUCCEEDED
    text = desk.browser.get(f"{API}heard?id={sound['id']}").json["text"].lower()
    assert "front" in text and "left" in text and "right" in text


def test_the_limit_for_sounds_is_one_that_can_be_written_down() -> None:
    assert transcription.LONGEST >= sounds.LONGEST
