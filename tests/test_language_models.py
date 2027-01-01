# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Language models on this computer: their files, where they come from, and the program that runs them."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from tests import models
from tests.helpers import Answer, FakeWeb, Seen, finish, wait_for
from tests.models import Task
from veil.app import Application
from veil.core.errors import Problem
from veil.core.job import FAILED, SUCCEEDED, Job, Stopped
from veil.core.language import gguf, hub, runner
from veil.core.language.graphics import BOTH, CARD, MEMORY, NOWHERE, Card, Space, cards_in
from veil.core.language.runner import Runner, Setup
from veil.core.language.shelf import Model
from veil.core.language.speaking import Answer as Said
from veil.core.language.speaking import Turn, Wish

GIGA = 1024**3
COMMIT = "a" * 40


# --- Files ---


def read(tmp_path: Path, data: bytes) -> gguf.Facts:
    path = tmp_path / "model.gguf"
    path.write_bytes(data)
    return gguf.read(path)


def test_a_model_says_what_it_is(tmp_path: Path) -> None:
    template = models.words("tokenizer.chat_template") + struct.pack("<I", models.TEXT) + models.words("{{ messages }}")  # fmt: skip
    tokens = models.words("tokenizer.ggml.tokens") + struct.pack("<IIQ", models.LIST, models.TEXT, 2) + models.words("a") + models.words("b")  # fmt: skip
    facts = read(tmp_path, models.model(template, tokens, general__size_label="4B", general__license="mit"))
    assert (facts.kind, facts.name, facts.size, facts.licence) == ("qwen3", "Tiny", "4B", "mit")
    assert (facts.remembers, facts.layers, facts.chats, facts.sees, facts.parts) == (40960, 2, True, False, 1)
    assert facts.each == 2 * 4 * 16 * 4
    assert read(tmp_path, models.eye()).sees


@pytest.mark.parametrize("data", [
    b"", b"GGUF", b"PK\x03\x04" + b"x" * 100, gguf.MAGIC + struct.pack("<IQQ", 99, 0, 0),
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 2**60),  # So many facts.
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 1) + struct.pack("<Q", 2**62),  # So long a name.
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 1) + models.words("a") + struct.pack("<I", 77),
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 1) + models.words("a") + struct.pack("<IIQ", models.LIST, models.TEXT, 2**40),
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 1) + models.words("a") + struct.pack("<IIQ", models.LIST, 12, 4_000_000) * 3,
    gguf.MAGIC + struct.pack("<IQQ", 3, 0, 1) + models.words("a") + struct.pack("<IIQ", models.LIST, models.LIST, 1) * 50,
], ids=["empty", "short", "zip", "version", "facts", "name", "kind", "list", "far", "deep"])  # fmt: skip
def test_hostile_files_are_no_models(tmp_path: Path, data: bytes) -> None:
    started = time.monotonic()
    with pytest.raises(Problem, match="not a model"):
        read(tmp_path, data)
    assert time.monotonic() - started < 2


def test_strange_facts_are_not_believed(tmp_path: Path) -> None:
    facts = read(tmp_path, models.model(general__name="a\u202eb\x00\x1b[31m" + "c" * 500, qwen3__context_length=2**32 - 1, qwen3__attention__head_count=0))  # fmt: skip
    assert facts.name.isprintable() and len(facts.name) <= 100 and "\u202e" not in facts.name
    assert facts.remembers == 0 and facts.each == 0


# --- Hugging Face ---


@dataclass
class Hub:
    """A page with models, as Hugging Face describes it."""

    web: FakeWeb
    files: dict[str, bytes]
    about: dict[str, Any]
    broken: int = 0  # So many downloads end in the middle.

    def __post_init__(self) -> None:
        self.web.pages["huggingface.co"] = self.answer

    def answer(self, seen: Seen) -> Answer:
        path = seen.path.partition("?")[0]
        if path == "/api/models/maker/model-GGUF":
            return Answer(200, {"Content-Type": "application/json"}, json.dumps(self.about).encode())
        if path == f"/api/models/maker/model-GGUF/tree/{COMMIT}":
            listed = [{"path": name, "size": len(data), "lfs": {"oid": hashlib.sha256(data).hexdigest()}} for name, data in self.files.items()]  # fmt: skip
            return Answer(200, {"Content-Type": "application/json"}, json.dumps([*listed, {"path": "README.md", "size": 5}]).encode())  # fmt: skip
        data = self.files.get(path.removeprefix(f"/maker/model-GGUF/resolve/{COMMIT}/"))
        if data is None:
            return Answer(404)
        return Answer(200, {"Content-Type": "application/octet-stream"}, data)


@pytest.fixture
def page(web: FakeWeb) -> Hub:
    big = models.model(split__count=2)
    return Hub(web, {
        "model-Q4_K_M.gguf": models.model(), "model-Q8_0.gguf": models.model(general__size_label="8B"), "mmproj-model-f16.gguf": models.eye(),
        "big/model-F16-00001-of-00002.gguf": big, "big/model-F16-00002-of-00002.gguf": big + b"2", "model-Q2_K-00001-of-00003.gguf": big,
    }, {"sha": COMMIT, "cardData": {"license": "apache-2.0"}})  # fmt: skip


def test_a_page_shows_its_models(page: Hub) -> None:
    found = hub.look(page.web.client(), "maker/model-GGUF")
    assert (found.title, found.licence) == ("maker/model-GGUF", "apache-2.0")
    assert {(one.quant, len(one.pieces), one.sees) for one in found.offers} == {("Q4_K_M", 1, False), ("Q8_0", 1, False), ("F16", 2, False), ("F16", 1, True)}  # fmt: skip
    assert all(COMMIT in piece.url and piece.sha256 for one in found.offers for piece in one.pieces)
    one = hub.look(page.web.client(), "https://huggingface.co/maker/model-GGUF/blob/main/model-Q8_0.gguf?download=true")  # fmt: skip
    assert [(offer.quant, offer.sees) for offer in one.offers] == [("Q8_0", False), ("F16", True)]


@pytest.mark.parametrize("address", ["", "model", "http://huggingface.co/a/b", "file:///etc/passwd", "https://huggingface.co/a", "https://x.example/model.zip",
                                     "a/b/c", "../..", "https://[", "a/b\n", "x" * 3000])  # fmt: skip
def test_addresses_that_are_none(web: FakeWeb, address: str) -> None:
    with pytest.raises(Problem, match="Enter a name"):
        hub.look(web.client(), address.replace("\n", "\nc"))
    assert not web.requests


def test_pages_that_give_nothing(page: Hub) -> None:
    page.about["gated"] = "manual"
    with pytest.raises(Problem, match="agreed to their rules"):
        hub.look(page.web.client(), "maker/model-GGUF")
    page.about = {"sha": "main"}
    with pytest.raises(Problem, match="cannot be reached"):
        hub.look(page.web.client(), "maker/model-GGUF")
    page.about, page.files = {"sha": COMMIT}, {"model.safetensors": b"x"}
    with pytest.raises(Problem, match="no model for Veil"):
        hub.look(page.web.client(), "maker/model-GGUF")
    with pytest.raises(Problem, match="does not exist"):
        hub.look(page.web.client(), "maker/other")


def test_a_file_somewhere_else(web: FakeWeb) -> None:
    web.pages["files.example/tiny-Q5_K_M.gguf"] = Answer(200, {"Content-Length": "1000"})
    found = hub.look(web.client(), "https://files.example/tiny-Q5_K_M.gguf")
    assert [(one.name, one.quant, one.size, one.pieces[0].sha256) for one in found.offers] == [("tiny-Q5_K_M", "Q5_K_M", 1000, "")]  # fmt: skip
    web.addresses["home.example"] = [["192.168.1.5"]]
    with pytest.raises(Problem, match="cannot be reached"):
        hub.look(web.client(), "https://home.example/a.gguf")


# --- Adding and removing ---


def add(veil: Application, name: str, eye: str = "", state: str = SUCCEEDED) -> Job:
    job = finish(veil.jobs, veil.local_models().shelf.add("maker/model-GGUF", name, eye).id)
    assert job.state == state, job.error
    return job


def test_a_model_is_downloaded_and_removed(veil: Application, page: Hub) -> None:
    shelf = veil.local_models().shelf
    add(veil, "model-Q4_K_M", "mmproj-model-f16")
    add(veil, "model-F16")
    found = {one.name: one for one in shelf.all()}
    seeing, big = found["model-Q4_K_M"], found["model-F16"]
    assert seeing.sees and seeing.checked and seeing.own and seeing.licence == "apache-2.0" and seeing.facts.layers == 2  # fmt: skip
    assert len(big.files) == 2 and not big.sees and big.size == sum(path.stat().st_size for path in big.files)
    assert not list(veil.folders.models.glob(".veil-*"))
    shelf.remove(seeing.id)
    assert [one.name for one in shelf.all()] == ["model-F16"] and not seeing.files[0].exists()
    for wrong in (seeing.id, "own-../../x", "..", "", "own-" + "0" * 16):
        with pytest.raises(Problem, match="not there any more"):
            shelf.remove(wrong)
    assert big.files[0].exists()


def test_what_is_no_model_is_not_kept(veil: Application, page: Hub) -> None:
    page.files = {"trap-Q4_K_M.gguf": b"#!/bin/sh\n" * 100, "part-Q8_0.gguf": models.model(split__count=3), "adapter-Q2_K.gguf": models.eye()}  # fmt: skip
    for name, words in (("trap-Q4_K_M", "not a model"), ("part-Q8_0", "cut into several"), ("adapter-Q2_K", "only a part")):  # fmt: skip
        assert words in add(veil, name, state=FAILED).error
    assert not veil.local_models().shelf.all()


def test_a_file_with_another_content_is_refused(veil: Application, page: Hub, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    honest = page.answer

    def swapped(seen: Seen) -> Answer:
        answer = honest(seen)
        return replace(answer, body=answer.body[:-1] + b"?") if "/resolve/" in seen.path else answer

    page.web.pages["huggingface.co"] = swapped
    add(veil, "model-Q4_K_M", state=FAILED)
    assert not veil.local_models().shelf.all()


def test_changed_files_are_no_models_any_more(veil: Application) -> None:
    shelf, folder = veil.local_models().shelf, veil.folders.models
    good = models.put(folder, 1)
    models.put(folder, 2, size=5)
    models.put(folder, 3, files=["../own-0000000000000001/part-1.gguf/../../x"])
    (folder / models.put(folder, 4) / "model.json").write_text("[1")
    assert [one.id for one in shelf.all()] == [good]


# --- Where it fits ---


def test_cards_are_read_from_the_answer() -> None:
    answer = b"Available devices:\n  Vulkan0: AMD Radeon RX 7800 XT (RADV NAVI32) (16368 MiB, 15000 MiB free)\n  CUDA1: NVIDIA \x1b[1mX (8192 MiB, 100 MiB free)\nnonsense (1 MiB)\n"  # fmt: skip
    found = cards_in(answer)
    assert [(card.id, card.size // 1024**2, card.free // 1024**2) for card in found] == [("Vulkan0", 16368, 15000), ("CUDA1", 8192, 100)]  # fmt: skip
    assert found[0].name == "AMD Radeon RX 7800 XT" and all(card.name.isprintable() for card in found)


def test_where_a_model_fits() -> None:
    both = Space(16 * GIGA, 8 * GIGA)
    assert [both.place(size * GIGA) for size in (4, 12, 20, 40)] == [CARD, BOTH, BOTH, NOWHERE]
    assert [Space(8 * GIGA).place(size * GIGA) for size in (4, 8)] == [MEMORY, NOWHERE]
    assert Space(None).place(100 * GIGA) == MEMORY, "nobody knows, so nobody is refused"
    assert (
        both.length(4 * GIGA, 64 * 1024, 100_000) == 32768 and both.length(4 * GIGA, 64 * 1024, 9000) == 8192
    )
    assert Space(5 * GIGA).length(4 * GIGA, 1024**2, 0) == 4096


# --- The program ---


@dataclass
class Talk:
    """A runner whose program is the one of ``tests.models``."""

    veil: Application
    runner: Runner
    patience: list[float]

    def ask(self, text: str = "Hello", *, number: int = 1, setup: Setup | None = None, task: Task | None = None, heard: list[Any] | None = None) -> dict[str, Any]:  # fmt: skip
        found = self.model(number)
        notes = heard if heard is not None else []
        said: Said = self.runner.speak(cast(Job, task or Task()), Path(sys.executable), found, setup or Setup(4096), [Turn("user", text)], Wish(), lambda kind, value: notes.append((kind, value)))  # fmt: skip
        return dict(json.loads(said.text))

    def model(self, number: int) -> Model:
        return self.veil.local_models().shelf.find(f"own-{number:016x}")


@pytest.fixture
def talk(veil: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Talk]:
    script = tmp_path / "server.py"
    script.write_text(models.SERVER)
    options = Runner._options
    monkeypatch.setattr(Runner, "_options", lambda self, model, setup: [str(script), *options(self, model, setup)])  # fmt: skip
    models.put(veil.folders.models, 1)
    models.put(veil.folders.models, 2, sees=True)
    models.put(veil.folders.models, 3, models.model(general__name="does not start"))
    patience = [60.0]
    from veil.security.outbound import OutboundClient
    from veil.security.service_client import ServiceClient

    found = Runner(ServiceClient(OutboundClient(), veil.is_veil), veil.governor, tmp_path / "home", lambda: patience[0])  # fmt: skip
    yield Talk(veil, found, patience)
    found.close()


def test_a_model_stays_ready_and_is_loaded_once(talk: Talk) -> None:
    heard: list[Any] = []
    first = talk.ask(heard=heard)
    assert ("loading", 0.0) in heard and ("loading", 0.75) in heard
    assert talk.runner.loaded == talk.model(1).id and talk.runner.length_of(talk.model(1).id) == 4096
    assert talk.ask()["pid"] == first["pid"]
    other = talk.ask(setup=Setup(8192))
    assert other["pid"] != first["pid"], "another length needs another start"
    assert talk.ask(number=2)["pid"] != other["pid"] and talk.runner.loaded == talk.model(2).id


def test_only_veil_can_reach_the_program(talk: Talk) -> None:
    told = talk.ask(number=2, setup=Setup(4096))
    options = told["options"]
    assert options[options.index("--host") + 1] == "127.0.0.1" and options[options.index("--port") + 1] == "0"
    assert (
        "--offline" in options and "--no-ui" in options and "--no-slots" in options and "--mmproj" in options
    )
    assert options[options.index("--device") + 1] == "none"
    assert not any("KEY" in word.upper() for word in options), "other programs could read the key there"
    assert Path(told["home"]).name == "home", "it does not get the folder of the person"
    card = Card("Vulkan0", "Card", 8 * GIGA, 8 * GIGA)
    options = talk.ask(setup=Setup(4096, (card,), None, 7))["options"]
    assert options[options.index("--device") + 1] == "Vulkan0" and options[options.index("-ngl") + 1] == "7"


def test_it_rests_after_a_while_or_at_once(talk: Talk) -> None:
    talk.patience[0] = 0.3
    talk.ask()
    assert talk.runner.loaded
    wait_for(lambda: not talk.runner.loaded)
    wait_for(lambda: not any(thread.name == "language" for thread in threading.enumerate()))
    talk.patience[0] = 0
    talk.ask()
    assert not talk.runner.loaded


def test_a_model_that_does_not_start(talk: Talk) -> None:
    with pytest.raises(Problem, match="could not be started"):
        talk.ask(number=3)
    assert not talk.runner.loaded
    assert talk.ask()["pid"], "the next one works"


def test_a_program_that_ends_while_it_writes(talk: Talk) -> None:
    with pytest.raises(Problem, match="stopped while it was writing"):
        talk.ask("end now")
    assert not talk.runner.loaded
    assert talk.ask()["pid"]


def test_waiting_for_the_turn_can_be_stopped(talk: Talk) -> None:
    assert talk.runner._turns.take_now()
    task, errors = Task(), []

    def ask() -> None:
        try:
            talk.ask(task=task)
        except Stopped as exc:
            errors.append(exc)

    thread = threading.Thread(target=ask)
    thread.start()
    wait_for(lambda: task.told)
    assert task.told == [{"current": runner.WAITING}] and not talk.runner.end_if_free()
    task.stop()
    thread.join(20)
    talk.runner._turns.give()
    assert errors and not talk.runner.loaded


def test_nothing_starts_after_the_end(talk: Talk) -> None:
    talk.runner.close()
    with pytest.raises(Problem, match="closing"):
        talk.ask()


def test_a_broken_download_goes_on_at_the_next_try(veil: Application, page: Hub, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    page.files["model-Q4_K_M.gguf"] = data = models.model() + b"n" * 300_000
    whole, ranges = page.answer, []

    def breaks(seen: Seen) -> Answer:
        if "/resolve/" not in seen.path:
            return whole(seen)
        ranges.append(seen.headers.get("Range"))
        if seen.headers.get("Range"):
            start = int(seen.headers["Range"][6:-1])
            return Answer(206, {"Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}"}, data[start:])
        return Answer(200, {"Content-Length": str(len(data))}, data[:100_000])

    monkeypatch.setattr("veil.core.fetch.PAUSES", ())
    page.web.pages["huggingface.co"] = breaks
    assert "interrupted" in add(veil, "model-Q4_K_M", state=FAILED).error
    assert not veil.local_models().shelf.all() and len(list(veil.folders.models.glob(".veil-*"))) == 1
    add(veil, "model-Q4_K_M")
    assert ranges[0] is None and ranges[1] is not None and int(ranges[1][6:-1]) > 0
    assert veil.local_models().shelf.all()[0].files[0].read_bytes() == data
