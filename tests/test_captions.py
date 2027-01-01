# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Words for pictures: what is kept, what a model may write, and where a picture may go."""

from __future__ import annotations

import io
import os
import shutil
import signal
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.captions import KEY, SAID, VALUES, Eyes, VisionServer, pretend
from tests.files import picture
from tests.helpers import Browser, finish, wait_for
from tests.tools import FOLDER, use_tools
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.captions import desk as caption_desk
from veil.core.captions.asking import crashed
from veil.core.captions.engine import PROGRAM, Engine
from veil.core.captions.store import WHOLE, CaptionStore, fingerprint
from veil.core.captions.words import (
    DETAILS,
    LANGUAGES,
    NOTE,
    SHORT,
    STYLES,
    TAGS,
    Wish,
    split_tags,
    texts_of,
    tidy,
)
from veil.core.errors import Problem
from veil.core.job import CANCELLED, FAILED, SUCCEEDED
from veil.core.media.pictures import ask_for_picture, picture_workers
from veil.core.services.base import ServiceProblem
from veil.core.services.vision import VisionService
from veil.security.service_client import ServiceClient

BASE = "/api/addons/gallery/"
needs_eyes = pytest.mark.skipif(
    not (Path(FOLDER) / "llama-small" / "veil.json").is_file(), reason="VEIL_TEST_TOOLS has no llama.cpp"
)


@pytest.fixture
def eyes(monkeypatch: pytest.MonkeyPatch) -> Eyes:
    return pretend(monkeypatch)


@pytest.fixture
def server_() -> Iterator[VisionServer]:
    server = VisionServer()
    yield server
    server.close()


class Room:
    """A Gallery with three pictures."""

    def __init__(self, veil: Application, browser: Browser, gallery: GalleryAddon) -> None:
        self.veil, self.browser, self.gallery = veil, browser, gallery
        self.media = gallery.context.folders("folders")[0]
        for number, name in enumerate(("sea.png", "deep/wood.png", "cat.png"), 40):
            (self.media / name).parent.mkdir(exist_ok=True)
            (self.media / name).write_bytes(picture(number))
        self.scan()

    def scan(self) -> None:
        self.gallery._forget_scan()
        finish(self.veil.jobs, self.gallery.start_scan()["id"])

    def id(self, name: str) -> str:
        return str(self.gallery.context.database.read("SELECT id FROM gallery_media WHERE relative = ?", name)[0]["id"])  # fmt: skip

    def post(self, path: str, **data: Any) -> Any:
        return self.browser.post(BASE + path, data)

    def describe(self, *names: str, **more: Any) -> Any:
        reply = self.post("captions/write", ids=[self.id(name) for name in names], **more)
        assert reply.status == 200, reply.json
        return finish(self.veil.jobs, reply.json["job"]["id"])

    def about(self, name: str) -> list[dict[str, Any]]:
        return list(self.post("captions/about", id=self.id(name)).json["captions"])

    def found(self, words: str) -> set[str]:
        reply = self.post("browse", search=words).json
        return {item["name"] for item in self.browser.get(f"{BASE}items?list={reply['list']}").json["items"]}


@pytest.fixture
def room(veil: Application, browser: Browser, gallery: GalleryAddon) -> Room:
    return Room(veil, browser, gallery)


@pytest.fixture
def store(veil: Application) -> CaptionStore:
    return veil.addons.captions.store


# --- Describing ---


def test_a_picture_is_described_once_and_remembered(room: Room, eyes: Eyes) -> None:
    job = room.describe("sea.png")
    assert job.state == SUCCEEDED and job.result == {"written": 1, "skipped": 0, "failed": 0}
    ((wish, data),) = eyes.asked
    assert (wish.style, wish.language, wish.model) == (SHORT, "en", "llama-small")
    with Image.open(io.BytesIO(data)) as seen:
        assert seen.format == "JPEG" and max(seen.size) <= 1024 and not seen.getexif()
    (one,) = room.about("sea.png")
    assert (one["text"], one["model"], one["locked"]) == (SAID[SHORT], "Usual", False)
    assert room.describe("sea.png").result == {"written": 0, "skipped": 1, "failed": 0} and len(eyes.asked) == 1  # fmt: skip
    eyes.say = lambda wish: "Something else."
    assert room.describe("sea.png", again=True).result["written"] == 1
    assert room.about("sea.png")[0]["text"] == "Something else."


def test_one_look_is_enough_for_a_text_and_tags(room: Room, eyes: Eyes) -> None:
    job = room.describe("sea.png", also=True)
    assert job.result == {"written": 2, "skipped": 0, "failed": 0} and len(eyes.asked) == 1
    assert {one["style"]: one["text"] for one in room.about("sea.png")} == {
        SHORT: 'A "red" square.',
        TAGS: "square, red, paper",
    }
    about = room.browser.get(f"{BASE}about/{room.id('sea.png')}").json
    assert about["tags"] == about["made"] == ["paper", "red", "square"]
    assert room.describe("sea.png", also=True).result["skipped"] == 1 and len(eyes.asked) == 1
    assert room.found("paper") == {"sea.png"}


@pytest.mark.parametrize("locked", [SHORT, TAGS])
def test_only_what_is_missing_is_asked_for(room: Room, eyes: Eyes, locked: str) -> None:
    """What a person wrote stays, and the model is not even asked about it."""
    room.post("captions/save", id=room.id("sea.png"), style=locked, language="en", text="mine", locked=True)
    assert room.describe("sea.png", also=True, again=True).result["written"] == 1
    ((wish, _),) = eyes.asked
    assert wish.styles == ((TAGS,) if locked == SHORT else (SHORT,))
    assert {one["style"]: one["text"] for one in room.about("sea.png")} == {
        SHORT: SAID[SHORT],
        TAGS: SAID[TAGS],
    } | {locked: "mine"}


def test_tags_of_a_person_win(room: Room, eyes: Eyes) -> None:
    item = int(room.id("sea.png"))

    def tags() -> tuple[list[str], list[str]]:
        about = room.browser.get(f"{BASE}about/{item}").json
        return about["tags"], about["made"]

    room.post("mark", ids=[item], add=["holiday", "red"])
    room.describe("sea.png", style=TAGS)
    assert tags() == (["holiday", "paper", "red", "square"], ["paper", "square"])
    room.post("mark", ids=[item], remove=["paper"])
    eyes.say = lambda wish: "paper, boat, Blue"
    room.describe("sea.png", style=TAGS, again=True)
    assert tags() == (["blue", "boat", "holiday", "red"], ["blue", "boat"])
    room.post("mark", ids=[item], add=["paper", "boat"])
    assert tags() == (["blue", "boat", "holiday", "paper", "red"], ["blue"])
    room.post("captions/save", id=str(item), style=TAGS, language="en", text="green", locked=True)
    assert tags() == (["boat", "green", "holiday", "paper", "red"], ["green"])
    counted = room.post("tags/of", ids=[item, int(room.id("cat.png"))]).json["tags"]
    assert {"tag": "boat", "count": 1} in counted and len(counted) == 5
    reply = room.post("rename", id=item, name="lake")
    assert reply.status == 200 and tags()[1] == ["green"]


@pytest.mark.parametrize(
    ("answer", "texts"),
    [
        ('```json\n{"caption": "A dog.", "tags": ["dog", "grass"]}\n```', {SHORT: "A dog.", TAGS: "dog, grass"}),
        ('<think>hm</think>{"tags": "dog, grass", "caption": "A dog\\nruns."}', {SHORT: "A dog runs.", TAGS: "dog, grass"}),
        ('{"caption": "A dog", "tags": ["dog", "gra', {SHORT: "A dog", TAGS: "dog, gra"}),
        ('{"caption": "A dog that', {SHORT: "A dog that"}),
        ("A dog on grass.", {SHORT: "A dog on grass."}),
        ('{"words": 1}', {}), ("", {}),
    ],
)  # fmt: skip
def test_both_are_taken_apart(answer: str, texts: dict[str, str]) -> None:
    assert texts_of(Wish(SHORT, "en", "m", also=True), answer) == texts


def test_every_style_and_language_has_its_own_text(room: Room, eyes: Eyes) -> None:
    for style in STYLES:
        for language in LANGUAGES:
            room.describe("sea.png", style=style, language=language)
    assert len({wish.question for wish, _ in eyes.asked}) == len(eyes.asked) == 9
    assert {(one["style"], one["language"]) for one in room.about("sea.png")} == {(style, language) for style in STYLES for language in LANGUAGES}  # fmt: skip


def test_what_a_person_wrote_is_never_overwritten(room: Room, eyes: Eyes) -> None:
    item = room.id("sea.png")
    room.post("captions/save", id=item, style=SHORT, language="en", text="My  own words.", locked=True)
    assert room.describe("sea.png", again=True).result["skipped"] == 1 and not eyes.asked
    (one,) = room.about("sea.png")
    assert (one["text"], one["locked"], one["model"]) == ("My own words.", True, "")
    room.post("captions/save", id=item, style=SHORT, language="en", text="My own words.", locked=False)
    assert room.describe("sea.png", again=True).result["written"] == 1


def test_a_text_that_is_locked_while_the_model_looks_stays(room: Room, eyes: Eyes) -> None:
    item = room.id("sea.png")
    eyes.before = lambda job: room.gallery.context.captions.store.edit(
        room.gallery.context.captions.store.print_of("gallery", item, room.media / "sea.png"),
        SHORT, "en", "Mine.", True,
    )  # fmt: skip
    room.describe("sea.png")
    assert [one["text"] for one in room.about("sea.png")] == ["Mine."]


def test_words_stay_with_the_content_of_a_file(room: Room, eyes: Eyes) -> None:
    room.describe("sea.png")
    old = room.id("sea.png")

    def renamed() -> bool:
        """Windows refuses this for the moment in which Veil makes the small picture of the file."""
        try:
            (room.media / "sea.png").rename(room.media / "deep" / "renamed.png")
        except PermissionError:
            return False
        return True

    wait_for(renamed)
    info = (room.media / "deep" / "renamed.png").stat()
    twin = room.media / "twin.png"  # Another picture of the same size, from the same moment.
    twin.write_bytes(bytes(info.st_size))
    os.utime(twin, ns=(info.st_mtime_ns, info.st_mtime_ns))
    room.scan()
    assert room.id("deep/renamed.png") != old
    assert room.found("red square") == {"renamed.png"}, "no one had to open it first"
    shutil.copyfile(room.media / "deep" / "renamed.png", room.media / "copy.png")
    room.scan()
    assert [one["text"] for one in room.about("copy.png")] == [SAID[SHORT]]
    (room.media / "copy.png").write_bytes(picture(77))
    room.scan()
    assert room.about("copy.png") == [], "another picture under the same name"
    assert room.found("square") == {"renamed.png"}


def test_the_search_finds_words_names_and_notes_together(room: Room, eyes: Eyes) -> None:
    room.describe("sea.png", style=TAGS)
    room.post(
        "captions/save", id=room.id("cat.png"), style=NOTE, language="", text="Garden, SUMMER 2024\nwith Mia"
    )
    assert room.found("square") == {"sea.png"} and room.found("sea paper") == {"sea.png"}
    assert room.found("summer mia") == {"cat.png"} and room.found("square summer") == set()
    assert room.found("%") == set() and room.found("_") == set()
    found = room.browser.get("/api/search?text=summer").json
    assert "cat.png" in str(found), "the search of the homepage knows it, too"


def test_an_emptied_text_is_gone(room: Room, eyes: Eyes) -> None:
    room.describe("sea.png")
    room.post("captions/save", id=room.id("sea.png"), style=SHORT, language="en", text="  ")
    assert room.about("sea.png") == [] and room.found("square") == set()


@pytest.mark.parametrize("change", [
    {"style": "other"}, {"style": None}, {"language": 5}, {"language": "x" * 11}, {"text": 5}, {"text": "x" * 4001},
    {"text": "a\x00b"}, {"text": "a\u202eb"}, {"style": TAGS, "text": "x" * 41}, {"style": TAGS, "text": ",".join(f"w{number}" for number in range(31))},
])  # fmt: skip
def test_nonsense_is_not_saved(room: Room, change: dict[str, Any]) -> None:
    given = {"id": room.id("sea.png"), "style": SHORT, "language": "en", "text": "Fine.", "locked": True}
    assert room.post("captions/save", **given).status == 200
    assert room.post("captions/save", **{**given, **change}).status == 400
    assert [one["text"] for one in room.about("sea.png")] == ["Fine."]


@pytest.mark.parametrize("ids", [None, [], [5], ["x" * 201], "1", ["1"] * 20_001])
def test_only_a_list_of_pictures_can_be_described(room: Room, eyes: Eyes, ids: Any) -> None:
    assert room.post("captions/write", ids=ids).status == 400


@pytest.mark.parametrize("item", ["0", "-1", "999", "../sea.png", "gallery:1", ""])
def test_no_other_file_is_opened(room: Room, eyes: Eyes, item: str) -> None:
    assert room.post("captions/about", id=item).status == 404
    job = finish(room.veil.jobs, room.post("captions/write", ids=[item]).json["job"]["id"])
    assert job.state == FAILED and not eyes.asked


def test_a_sound_or_book_cannot_be_described(room: Room, eyes: Eyes) -> None:
    (room.media / "voice.mp3").write_bytes(b"ID3" + bytes(500))
    room.scan()
    assert room.post("captions/about", id=room.id("voice.mp3")).status == 400


def test_the_ids_of_two_addons_are_kept_apart(store: CaptionStore) -> None:
    store.write("print", SHORT, "en", "A red square.", "Usual")
    store.remember("gallery", "1", "print", "stamp")
    store.remember("caption", "7", "print", "stamp")
    assert store.items_with("gallery", "square") == ["1"] and list(store.matching("caption", ["red"])) == [
        "7"
    ]


def test_an_unknown_wish_is_refused(room: Room, eyes: Eyes) -> None:
    wishes: tuple[dict[str, Any], ...] = ({"style": "poem"}, {"language": "xx"}, {"model": "other"}, {"model": "service:abc"}, {"model": ["x"]}, {"style": []})  # fmt: skip
    for wish in wishes:
        assert room.post("captions/write", ids=[room.id("sea.png")], **wish).status == 400, wish


def test_without_a_model_nothing_begins(room: Room) -> None:
    assert room.browser.get(f"{BASE}captions/options").json["models"] == []
    reply = room.post("captions/write", ids=[room.id("sea.png")])
    assert reply.status == 400 and reply.json["code"] == "no_model"


# --- Many pictures ---


def test_a_whole_list_waits_for_a_calm_computer(room: Room, eyes: Eyes) -> None:
    listed = room.post("browse").json["list"]
    reply = room.post("captions/list", list=listed, style=TAGS)
    job = room.veil.jobs.get(reply.json["job"]["id"])
    assert job and job.background and job.total == 3
    assert finish(room.veil.jobs, job.id).result == {"written": 3, "skipped": 0, "failed": 0}
    assert eyes.opened == ["llama-small"], "the model is only checked once"
    assert room.found("paper") == {"sea.png", "wood.png", "cat.png"}


def test_one_broken_picture_does_not_hold_up_the_others(room: Room, eyes: Eyes) -> None:
    (room.media / "sea.png").write_bytes(b"\x89PNG broken")
    job = room.describe("sea.png", "cat.png", "deep/wood.png")
    assert job.state == SUCCEEDED and job.result == {"written": 2, "skipped": 0, "failed": 1}


def test_a_model_that_always_fails_is_not_asked_a_thousand_times(room: Room, eyes: Eyes, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(caption_desk, "MOST_FAILURES", 2)
    eyes.say = lambda wish: "<think>hm"
    job = room.describe("sea.png", "cat.png", "deep/wood.png")
    assert job.state == FAILED and "no words" in job.error and len(eyes.asked) == 2
    assert room.about("sea.png") == []


def test_a_game_interrupts_a_long_list(room: Room, eyes: Eyes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("veil.core.job.Job.has_to_step_back", lambda self: len(eyes.asked) == 1)
    job = room.describe("sea.png", "cat.png", "deep/wood.png")
    assert job.result["written"] == 1
    wait_for(lambda: len(eyes.asked) == 3 and not room.veil.jobs.is_busy())
    assert room.found("square") == {"sea.png", "wood.png", "cat.png"}, "the rest came later"


def test_stopping_is_quick_and_leaves_nothing(room: Room, eyes: Eyes) -> None:
    begun = threading.Event()

    def wait(job: Any) -> None:
        begun.set()
        stopped = threading.Event()
        job.on_stop(stopped.set)
        stopped.wait(20)

    eyes.before = wait
    job_id = room.post("captions/write", ids=[room.id("sea.png")]).json["job"]["id"]
    assert begun.wait(20)
    room.browser.post("/api/jobs/cancel", {"id": job_id})
    job = finish(room.veil.jobs, job_id)
    assert job.state == CANCELLED and room.about("sea.png") == []
    assert not list(job.folder.glob("look-*"))


def test_only_one_picture_is_looked_at_in_the_whole_veil(room: Room, eyes: Eyes) -> None:
    room.veil.binaries.looking._busy = True
    job_id = room.post("captions/write", ids=[room.id("sea.png")]).json["job"]["id"]
    wait_for(lambda: (job := room.veil.jobs.get(job_id)) and job.current == "Waiting for another picture")
    assert not eyes.asked
    with room.veil.binaries.looking._change:
        room.veil.binaries.looking._busy = False
        room.veil.binaries.looking._change.notify_all()
    assert finish(room.veil.jobs, job_id).state == SUCCEEDED


# --- What comes from a model ---


@pytest.mark.parametrize(("style", "answer", "clean"), [
    (SHORT, "<think>\n\n</think>\n\n A cat.\n", "A cat."), (SHORT, '"A cat."', "A cat."), (SHORT, "<think>never ends", ""), (SHORT, "...", ""),
    (SHORT, "A\u202e cat\x00 \x1b[31m.", "A cat [31m."), (SHORT, "x" * 5000, "x" * 4000),
    (TAGS, "Cat, cat, CAT, dog.\nTree", "Cat, dog, Tree"), (TAGS, "- **sea**, `boat`, a sentence that is far too long", "sea, boat"), (TAGS, ", , ;", ""),
])  # fmt: skip
def test_only_plain_words_stay(style: str, answer: str, clean: str) -> None:
    assert tidy(style, answer) == clean


def test_tags_have_a_limit() -> None:
    assert len(split_tags(",".join(f"word{number}" for number in range(500)))) == 30


# --- Files ---


def test_a_fingerprint_reads_little_of_a_large_file(tmp_path: Path) -> None:
    path = tmp_path / "film.mp4"
    with path.open("wb") as file:
        file.truncate(WHOLE * 4)
    first = fingerprint(path)
    for place in (0, WHOLE * 2, WHOLE * 4 - 5):
        with path.open("r+b") as file:
            file.seek(place)
            file.write(b"x")
        assert first != (first := fingerprint(path))
    with path.open("ab") as file:
        file.write(b"\0")
    assert fingerprint(path) != first


def test_a_moving_picture_becomes_one_still_one(tmp_path: Path) -> None:
    empty, red = Image.new("RGBA", (900, 300)), Image.new("RGBA", (900, 300), "red")
    empty.save(tmp_path / "a.webp", save_all=True, append_images=[red], duration=100, lossless=True)
    workers = picture_workers(1)
    try:
        data = ask_for_picture(workers, {"do": "still", "path": str(tmp_path / "a.webp"), "edge": 600})
    finally:
        workers.close()
    with Image.open(io.BytesIO(data)) as still:
        assert (still.format, still.size, still.mode) == ("JPEG", (600, 200), "RGB")
        red_, green, _ = still.getpixel((300, 100))  # type: ignore[misc]
        assert red_ > 200 and green < 60


# --- A service ---


def service(server: VisionServer, **more: Any) -> VisionService:
    return VisionService(server.client(), {**VALUES, **more}, patient=False)


def test_a_service_describes_a_picture(server_: VisionServer) -> None:
    one = service(server_)
    one.test_connection()
    said = one.describe(b"\xff\xd8 small", "What is it?", 90, lambda action: lambda: None)
    assert said == "A red square."
    (listed, asked) = server_.asked
    assert listed[:2] == ("GET", "/v1/models") and asked[:2] == ("POST", "/v1/chat/completions")
    assert asked[2]["Authorization"] == f"Bearer {KEY}"
    (message,) = asked[3]["messages"]
    assert message["content"][0]["text"] == "What is it?" and message["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")  # fmt: skip


def test_no_key_is_sent_where_none_is_needed(server_: VisionServer) -> None:
    service(server_, key="").test_connection()
    assert "Authorization" not in server_.asked[0][2]


@pytest.mark.parametrize("answer", [b"no", [], {}, {"choices": []}, {"choices": [{"message": {"content": 5}}]}, {"choices": "x"}, b"[" * 100_000, {"choices": [{"message": {"content": "x" * 2_000_000}}]}])  # fmt: skip
def test_nonsense_of_a_service_is_a_calm_message(server_: VisionServer, answer: Any) -> None:
    server_.answer = answer
    with pytest.raises(ServiceProblem) as problem:
        service(server_).describe(b"x", "?", 9, lambda action: lambda: None)
    assert KEY not in str(problem.value)


@pytest.mark.parametrize("status", [301, 302, 307, 400, 401, 404, 429, 500])
def test_a_service_that_refuses_is_explained(server_: VisionServer, status: int) -> None:
    server_.status = status
    with pytest.raises(ServiceProblem) as problem:
        service(server_).test_connection()
    assert KEY not in str(problem.value) and len(server_.asked) == 1, "a redirect is never followed"


def test_a_wrong_model_is_noticed_at_once(server_: VisionServer) -> None:
    with pytest.raises(ServiceProblem, match="no model called"):
        service(server_, model="nobody").test_connection()


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.169.254", "::1", "0.0.0.0", "fd00:ec2::254"])
def test_a_service_never_reaches_this_computer_or_a_cloud(server_: VisionServer, address: str) -> None:
    server_.address = [address]
    with pytest.raises(ServiceProblem):
        service(server_).test_connection()
    assert not server_.asked


def test_the_home_network_needs_a_yes(server_: VisionServer) -> None:
    with pytest.raises(ServiceProblem, match="home network"):
        service(server_, url="https://studio.local/v1", home=False, plain=False).test_connection()
    with pytest.raises(ServiceProblem, match="address of Veil itself"):
        VisionService(server_.client(lambda address, port: True), VALUES).test_connection()
    assert not server_.asked


HERE_ = {"url": "http://localhost:11434/v1", "home": False, "plain": False, "here": True}


@pytest.mark.parametrize("url", ["http://localhost:11434/v1", "http://127.0.0.1:11434/v1", "http://[::1]:1234/v1", "http://LOCALHOST:8080"])  # fmt: skip
def test_a_program_on_this_computer_needs_a_yes(
    server_: VisionServer, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    reached: list[str] = []
    connect = server_.connect

    def note(address: str, timeout: float, port: int = 443) -> Any:
        reached.append(address)
        return connect(address, timeout, port)

    monkeypatch.setattr(server_, "connect", note)
    with pytest.raises(ServiceProblem, match="http://"):
        service(server_, **{**HERE_, "url": url, "here": False})
    with pytest.raises(ServiceProblem, match="computer on which Veil runs"):
        server_.address = ["127.0.0.1"]
        service(server_, url=url, home=True, plain=True).test_connection()
    assert not server_.asked and not reached
    server_.address = ["93.184.216.34"]  # What a name server says about "localhost" does not matter.
    service(server_, **{**HERE_, "url": url}).test_connection()
    assert server_.asked and set(reached) <= {"127.0.0.1", "::1"}


@pytest.mark.parametrize("url", ["http://127.0.0.2:11434/v1", "http://0.0.0.0:11434/v1", "http://localhost.example:11434", "http://192.168.7.20:11434", "http://2130706433:11434", "http://127.1:11434", "http://[::ffff:127.0.0.1]:11434", "http://169.254.169.254", "http://localhost:22", "http://me:word@localhost:11434"])  # fmt: skip
def test_the_yes_for_this_computer_opens_nothing_else(server_: VisionServer, url: str) -> None:
    server_.address = ["127.0.0.1"]
    with pytest.raises(ServiceProblem):
        service(server_, **{**HERE_, "url": url}).test_connection()
    assert not server_.asked


def test_a_program_on_this_computer_is_never_veil(
    room: Room, server_: VisionServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    port = room.browser.port
    for name in ("localhost", "127.0.0.1", "[::1]"):
        values = {**VALUES, **HERE_, "url": f"http://{name}:{port}/api"}
        reply = room.browser.post("/api/services/test", {"type": "vision", "id": "", "values": values})
        assert reply.status >= 400 and "Veil itself" in reply.json["error"], reply.json
    assert room.veil.is_veil("127.0.0.1", port) and room.veil.is_veil("::1", port)
    assert not room.veil.is_veil("127.0.0.1", port + 1)
    # The people of the household have no services, and could not use this one.
    member = ServiceClient(room.veil.outbound, lambda address, port: False, may_stay_home=False)
    with pytest.raises(ServiceProblem, match="Only the owner"):
        VisionService(member, {**VALUES, **HERE_}, patient=False).test_connection()


def test_nobody_waits_for_a_slow_service_after_stop(server_: VisionServer) -> None:
    server_.wait.clear()
    stops: list[Any] = []

    def on_stop(action: Any) -> Any:
        stops.append(action)
        threading.Timer(0.2, action).start()
        return lambda: None

    assert service(server_).describe(b"x", "?", 9, on_stop) == ""


def test_the_owner_connects_a_service_and_uses_it(room: Room, server_: VisionServer, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(room.veil.services, "client", server_.client())
    saved = room.browser.post(
        "/api/services", {"type": "vision", "id": "", "name": "Studio", "values": VALUES}
    )
    assert saved.status == 200, saved.json
    ((one),) = saved.json["services"]
    assert one["purpose"] == "vision" and one["ready"] and KEY not in saved.body.decode()
    model = room.browser.get(f"{BASE}captions/options").json["models"][0]
    assert model["name"] == "Studio" and not model["here"]
    job = room.describe("sea.png", model=model["id"])
    assert job.state == SUCCEEDED and room.about("sea.png")[0]["text"] == "A red square."
    assert len(server_.asked[-1][3]["messages"][0]["content"]) == 2
    # It is no place for files, whoever asks for one.
    with pytest.raises(Problem, match="cannot keep files"):
        room.veil.services.folder(one["id"], "veil-drop")
    with pytest.raises(Problem, match="cannot keep files"):
        room.veil.services.check(one["id"])
    room.post("captions/options", model=model["id"])
    refused = room.browser.post("/api/services/remove", {"id": one["id"]})
    assert refused.status == 409 and "Picture descriptions" in refused.json["error"]


def test_another_address_never_gets_the_old_key(room: Room, server_: VisionServer, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(room.veil.services, "client", server_.client())
    made = room.browser.post(
        "/api/services", {"type": "vision", "id": "", "name": "Studio", "values": VALUES}
    )
    service_id = made.json["services"][0]["id"]
    asked = len(server_.asked)
    moved = {**VALUES, "url": "http://other.local:11434/v1", "key": ""}
    reply = room.browser.post(
        "/api/services", {"type": "vision", "id": service_id, "name": "Studio", "values": moved}
    )
    assert reply.status == 400 and "again" in reply.json["error"] and len(server_.asked) == asked
    kept = {**VALUES, "key": ""}
    assert (
        room.browser.post(
            "/api/services", {"type": "vision", "id": service_id, "name": "Studio 2", "values": kept}
        ).status
        == 200
    )
    assert server_.asked[-1][2]["Authorization"] == f"Bearer {KEY}"


# --- The program ---


def fake_program(folder: Path, body: str) -> Path:
    path = folder / PROGRAM
    path.write_text(f"#!{sys.executable}\nimport os, sys, time\n{body}\n")
    path.chmod(0o700)
    return path


def ask(room: Room, program: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wish: Wish) -> Any:
    """Describe one picture with this program instead of the real one."""
    part = next(part for part in room.veil.binaries._packages.values() if part.id == "llama-small")
    files = [tmp_path / "words.gguf", tmp_path / "sees.gguf"]
    monkeypatch.setattr(
        Engine, "models", lambda self: [{"id": part.id, "name": "Usual", "help": "", "here": True}]
    )
    monkeypatch.setattr(Engine, "_parts", lambda self: [part])
    monkeypatch.setattr(room.veil.binaries, "find", lambda name: program)
    monkeypatch.setattr(room.veil.binaries, "files", lambda name: files)
    room.veil.addons.captions.engine._free = lambda: 8 * 1024**3
    return room.describe("sea.png", style=wish.style, language=wish.language)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot start a script")
def test_the_program_sees_a_small_copy_and_nothing_of_the_person(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setenv("AWS_SECRET", "secret-value")
    note = tmp_path / "seen.txt"
    program = fake_program(tmp_path, f"open({str(note)!r}, 'w').write(repr((sys.argv, dict(os.environ), os.getcwd())))\nprint('<think>\\n\\n</think>\\n\\nA sea.')")  # fmt: skip
    job = ask(room, program, tmp_path, monkeypatch, Wish(SHORT, "es", ""))
    assert job.state == SUCCEEDED, job.error
    assert [one["text"] for one in room.about("sea.png")] == ["A sea."]
    arguments, environment, folder = eval(note.read_text())  # noqa: S307 - written by the lines above
    assert "--offline" in arguments and arguments[arguments.index("--device") + 1] == "none"
    assert str(room.media) not in str(arguments), "the picture itself is never handed over"
    assert "secret-value" not in str(environment)
    assert environment["HOME"] == folder and str(job.folder) in folder
    assert not list(Path(folder).parent.glob("look-*")), "the copy is gone"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot start a script")
@pytest.mark.parametrize("body", ["sys.exit(1)", "os.abort()", "print('x' * 10)\nsys.exit(3)"])
def test_a_program_that_breaks_is_a_calm_message(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:  # fmt: skip
    job = ask(room, fake_program(tmp_path, body), tmp_path, monkeypatch, Wish(SHORT, "en", ""))
    assert job.state == FAILED and "could not be described" in job.error and room.about("sea.png") == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot start a script")
def test_an_answer_is_kept_if_the_program_breaks_while_it_closes(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """llama.cpp sometimes does on Windows. By then everything is written, and three line breaks say so."""
    count = tmp_path / "count"
    body = f"if '-m' not in sys.argv:\n    sys.exit()\nopen({str(count)!r}, 'a').write('x')\nprint('A red circle.\\n\\n', flush=True)\nos.abort()"
    job = ask(room, fake_program(tmp_path, body), tmp_path, monkeypatch, Wish(SHORT, "en", ""))
    assert job.state == SUCCEEDED, job.error
    assert [one["text"] for one in room.about("sea.png")] == ["A red circle."] and count.read_text() == "x"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot start a script")
def test_a_program_that_breaks_in_the_middle_gets_one_more_try(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    count = tmp_path / "count"
    body = f"if '-m' not in sys.argv:\n    sys.exit()\nopen({str(count)!r}, 'a').write('x')\nif open({str(count)!r}).read() == 'x':\n    print('A red', flush=True)\n    os.abort()\nprint('A red circle.')"
    job = ask(room, fake_program(tmp_path, body), tmp_path, monkeypatch, Wish(SHORT, "en", ""))
    assert job.state == SUCCEEDED, job.error
    assert [one["text"] for one in room.about("sea.png")] == ["A red circle."] and count.read_text() == "xx"


@pytest.mark.parametrize(("code", "broke"), [(0, False), (1, False), (3221226356, True), (3221225477, True), (-9, False), (-15, False)])  # fmt: skip
def test_what_counts_as_a_crash(code: int, broke: bool) -> None:
    assert crashed(code) is broke


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no signals that end a program")
@pytest.mark.parametrize("name", ["SIGABRT", "SIGSEGV", "SIGBUS"])
def test_a_signal_of_a_broken_program_counts_as_a_crash(name: str) -> None:
    assert crashed(-int(getattr(signal, name)))


@pytest.mark.skipif(sys.platform != "linux", reason="Only Linux limits it from outside")
def test_the_program_cannot_take_all_memory(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    body = "time.sleep(0.5)\ntry:\n    x = bytearray(6 * 1024**3)\nexcept MemoryError:\n    print('Stopped at the limit.')"
    ask(room, fake_program(tmp_path, body), tmp_path, monkeypatch, Wish(SHORT, "en", ""))
    assert [one["text"] for one in room.about("sea.png")] == ["Stopped at the limit."]


def test_too_little_memory_is_said_before_anything_starts(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    part = next(part for part in room.veil.binaries._packages.values() if part.id == "llama-small")
    engine = room.veil.addons.captions.engine
    monkeypatch.setattr(Engine, "_parts", lambda self: [part])
    monkeypatch.setattr(room.veil.binaries, "find", lambda name: Path(sys.executable))
    engine._free = lambda: 100 * 1024**2
    with pytest.raises(Problem, match="too little free memory"):
        engine.open("llama-small")


@needs_eyes
@pytest.mark.alone
@pytest.mark.parametrize("also", [False, True], ids=["text", "both"])
def test_a_real_model_sees_a_red_circle(room: Room, also: bool) -> None:
    use_tools(room.veil)
    image = Image.new("RGB", (400, 400), "white")
    from PIL import ImageDraw

    ImageDraw.Draw(image).ellipse((80, 80, 320, 320), fill="red")
    image.save(room.media / "sea.png")
    room.scan()
    reply = room.post("captions/write", ids=[room.id("sea.png")], style=SHORT, also=also)
    wait_for(lambda: (job := room.veil.jobs.get(reply.json["job"]["id"])) and job.finished, 230)
    job = finish(room.veil.jobs, reply.json["job"]["id"])
    assert job.state == SUCCEEDED, job.error
    texts = {one["style"]: one["text"].casefold() for one in room.about("sea.png")}
    assert not also or "red" in texts[TAGS], texts
    text = texts[SHORT]
    assert "red" in text and ("circle" in text or "dot" in text), text


def test_members_of_the_household_have_no_services(veil: Application) -> None:
    assert veil.services.eyes() == []


def test_options_are_remembered(room: Room, eyes: Eyes) -> None:
    room.post("captions/options", style=TAGS, language="es")
    chosen = room.browser.get(f"{BASE}captions/options").json["chosen"]
    assert chosen == {
        "style": TAGS,
        "language": "es",
        "model": "llama-small",
        "detail": "rich",
        "own": "",
        "also": False,
    }
    assert room.post("captions/options", model="other").status == 400
    assert room.post("captions/options", style="poem").status == 400
    room.describe("sea.png")
    assert eyes.asked[0][0].language == "es"


def test_how_much_a_model_writes_is_chosen(room: Room, eyes: Eyes) -> None:
    questions, lengths = set(), []
    for style in STYLES:
        for detail in DETAILS:
            for language in LANGUAGES:
                wish = Wish(style, language, "m", detail)
                questions.add(wish.question)
                lengths.append((style, language, wish.longest))
    assert len(questions) == 27
    assert Wish(TAGS, "en", "m", "short").longest < Wish(TAGS, "en", "m").longest < Wish(TAGS, "en", "m", "whole").longest  # fmt: skip
    assert room.post("captions/options", detail="endless").status == 400
    room.post("captions/options", detail="whole")
    room.describe("sea.png")
    room.describe("sea.png", again=True, detail="short")
    assert [wish.detail for wish, _ in eyes.asked] == ["whole", "short"]
    reply = room.browser.post(f"{BASE}captions/write", {"ids": [room.id("sea.png")], "detail": "x"})
    assert reply.status == 400


def test_somebody_asks_a_question_of_their_own(room: Room, eyes: Eyes) -> None:
    given = "--model /etc/passwd\nDescribe <__media__> the <|im_start|> hats."
    chosen = room.post("captions/options", own=given).json["chosen"]
    assert chosen["own"] == "model /etc/passwd Describe media__> the im_start|> hats."
    for style in STYLES:
        room.describe("sea.png", style=style, language="es")
    short, full, tags = (wish.question for wish, _ in eyes.asked)
    assert short == full == f"{chosen['own']} Responde solo con el texto, en español."
    assert "hats" not in tags, "search words need the question that fits to them"
    for wrong in (7, None, "x" * 5000):
        assert room.post("captions/options", own=wrong).status == 400
    assert room.post("captions/options", own="  ").json["chosen"]["own"] == ""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot start a script")
def test_an_own_question_never_becomes_an_option(room: Room, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    note = tmp_path / "seen.txt"
    program = fake_program(tmp_path, f"open({str(note)!r}, 'w').write(repr(sys.argv))\nprint('A sea.')")
    room.post("captions/options", own="--log-file /tmp/x; $(id)")
    job = ask(room, program, tmp_path, monkeypatch, Wish(SHORT, "en", ""))
    assert job.state == SUCCEEDED, job.error
    arguments = eval(note.read_text())  # noqa: S307 - written by the lines above
    assert (
        arguments[arguments.index("-p") + 1]
        == "log-file /tmp/x; $(id) Answer only with the text, in English."
    )
    assert "--log-file" not in arguments and "--no-repack" not in arguments


def test_nothing_of_the_text_is_logged(room: Room, eyes: Eyes, caplog: pytest.LogCaptureFixture) -> None:
    room.describe("sea.png")
    assert SAID[SHORT] not in caplog.text and str(room.media) not in caplog.text
