# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat without a browser: what is kept, what is sent, and who sees it."""

from __future__ import annotations

import io
import json
import threading
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, Reply, finish, wait_for
from tests.household import invite
from tests.pdfs import pdf, stream
from tests.speaking import Mouth, open_mouth, says
from tests.test_inputs import upload
from tests.test_sheets import xlsx
from veil.addons.chat.addon import ChatAddon
from veil.addons.chat.cards import cards_in
from veil.addons.chat.store import title_of
from veil.app import Application
from veil.core.errors import Problem
from veil.core.finding import Query
from veil.core.text.wording import WordReader

CHAT = "/api/addons/chat/"


@dataclass
class Talk:
    veil: Application
    browser: Browser
    mouth: Mouth
    model: str

    @property
    def addon(self) -> ChatAddon:
        found = self.veil.addons.addons["chat"]
        assert isinstance(found, ChatAddon)
        return found

    def post(self, name: str, /, **data: Any) -> Reply:
        return self.browser.post(f"{CHAT}{name}", data)

    def ask(self, text: str = "Hi", wait: bool = True, **data: Any) -> dict[str, Any]:
        """Ask, and return the chat with its answer."""
        given = {"text": text, **data}
        if not {"chat", "again"} & set(data):
            given.setdefault("model", self.model)
        reply = self.post("ask", **given)
        assert reply.status == 200, reply.body
        if wait:
            finish(self.veil.jobs, reply.json["job"])
        return self.one(reply.json["chat"]["id"]) | {"message": reply.json["message"]}

    def one(self, chat: int) -> dict[str, Any]:
        reply = self.browser.get(f"{CHAT}one?id={chat}")
        assert reply.status == 200, reply.body
        return dict(reply.json["chat"])

    def attach(self, *files: tuple[str, bytes]) -> Any:
        refs = [upload(self.browser, name, data).json["file"]["ref"] for name, data in files]
        reply = self.post("attach", files=refs)
        assert reply.status == 200, reply.body
        return finish(self.veil.jobs, reply.json["job"]["id"])


@pytest.fixture
def talk(veil: Application, browser: Browser) -> Iterator[Talk]:
    with open_mouth() as mouth:
        service = mouth.connect(veil)
        yield Talk(veil, browser, mouth, f"service:{service}/small")


def texts(chat: dict[str, Any]) -> list[str]:
    return [message["text"] for message in chat["messages"]]


# --- A chat ---


def test_a_chat_remembers_everything_before(talk: Talk) -> None:
    chat = talk.ask("What is the sea?", prompt="Be kind.", options={"temperature": 0.4, "think": "off"})
    assert chat["title"] == "What is the sea?" and texts(chat) == ["What is the sea?", "Hello there."]
    assert chat["messages"][1]["model"] == "small" and chat["messages"][1]["facts"]["read"] == 12
    talk.ask("And a lake?", chat=chat["id"])
    sent = talk.mouth.asked[1]
    assert [(turn["role"], turn["content"]) for turn in sent["messages"]] == [
        ("system", "Be kind."), ("user", "What is the sea?"), ("assistant", "Hello there."), ("user", "And a lake?"),
    ]  # fmt: skip
    assert sent["temperature"] == 0.4


def test_branches_keep_everything(talk: Talk) -> None:
    talk.mouth.answers = lambda question: says(f"Answer {len(talk.mouth.asked)}")
    first = talk.ask("One")
    again = talk.ask(again=first["message"])
    assert texts(again) == ["One", "Answer 2"] and again["messages"][1]["place"] == 2
    changed = talk.ask("Two", chat=first["id"], after=None)
    assert texts(changed) == ["Two", "Answer 3"]
    back = talk.post("change", id=first["id"], leaf=first["messages"][0]["id"]).json["chat"]
    assert texts(back) == ["One", "Answer 2"], "it shows the newest answer below"
    deeper = talk.ask("More", chat=first["id"])
    assert texts(deeper) == ["One", "Answer 2", "More", "Answer 4"]
    assert [turn["content"] for turn in talk.mouth.asked[-1]["messages"]] == ["One", "Answer 2", "More"]


def test_an_answer_can_be_corrected_but_a_question_cannot(talk: Talk) -> None:
    chat = talk.ask()
    question, answer = (message["id"] for message in chat["messages"])
    assert talk.post("edit", id=answer, text="Better").status == 200
    assert texts(talk.one(chat["id"])) == ["Hi", "Better"]
    for wrong in ({"id": question, "text": "x"}, {"id": answer, "text": " "}, {"id": "1", "text": "x"}, {"id": True, "text": "x"}):  # fmt: skip
        assert talk.post("edit", **wrong).status in {400, 404}


def test_only_one_answer_at_a_time_in_a_chat(talk: Talk) -> None:
    wait = threading.Event()
    talk.mouth.answers = lambda question: says("Once", wait, " more", *["."] * 2000)
    chat = talk.ask(wait=False)
    wait_for(lambda: texts(talk.one(chat["id"]))[1] == "Once")
    assert talk.one(chat["id"])["messages"][1]["state"] == "writing"
    reply = talk.post("ask", chat=chat["id"], text="And?")
    assert (reply.status, reply.json["code"]) == (409, "writing")
    assert texts(talk.one(chat["id"])) == ["Hi", "Once"], "the refused question leaves nothing"
    assert not talk.addon.may_rest()
    talk.post("stop", id=chat["message"])
    wait_for(lambda: talk.one(chat["id"])["messages"][1]["state"] == "stopped")
    wait.set()
    assert texts(talk.one(chat["id"]))[1].startswith("Once") and talk.addon.may_rest()


def test_a_chat_that_is_deleted_while_it_is_written(talk: Talk) -> None:
    wait = threading.Event()
    talk.mouth.answers = lambda question: says("Once", wait, *["."] * 2000)
    chat = talk.ask(wait=False)
    wait_for(lambda: texts(talk.one(chat["id"]))[1])
    assert talk.post("remove", ids=[chat["id"]]).status == 200
    wait.set()
    wait_for(lambda: not talk.addon.answers._now)
    assert talk.browser.get(f"{CHAT}one?id={chat['id']}").status == 404
    assert not talk.veil.database.read("SELECT 1 FROM chat_messages")


def test_an_answer_that_a_restart_ended(talk: Talk) -> None:
    chat = talk.ask()
    talk.veil.database.write("UPDATE chat_messages SET state = 'writing' WHERE id = ?", chat["message"])
    talk.addon.chats.nobody_writes()
    assert talk.one(chat["id"])["messages"][1]["state"] == "stopped"


def test_errors_stay_with_the_answer(talk: Talk) -> None:
    talk.mouth.answers = lambda question: (401, {"error": {"message": "sk-secret"}})  # type: ignore[assignment,return-value]
    last = talk.ask()["messages"][1]
    assert (
        last["state"] == "failed"
        and "refused the API key" in last["error"]
        and last["facts"]["code"] == "key"
    )
    talk.mouth.answers = lambda question: says(thought="Only thoughts")
    last = talk.ask()["messages"][1]
    assert (
        last["state"] == "failed" and "only thought" in last["error"] and last["thought"] == "Only thoughts"
    )


def test_a_long_chat_leaves_its_beginning_out(talk: Talk) -> None:
    def answer(question: dict[str, Any]) -> Any:
        if len(question["messages"]) > 4:
            return 400, {"error": {"message": "the request exceeds the available context size"}}
        return says(f"Answer {len(talk.mouth.asked)}")

    talk.mouth.answers = answer
    chat = talk.ask("0", prompt="Rules")
    for number in range(1, 6):
        chat = talk.ask(str(number), chat=chat["id"])
    assert chat["messages"][-1]["state"] == "done" and chat["messages"][-1]["facts"]["left_out"] > 0
    sent = talk.mouth.asked[-1]["messages"]
    assert (sent[0]["content"], sent[1]["role"], sent[-1]["content"]) == ("Rules", "user", "5")
    assert len(chat["messages"]) == 12, "here, everything is still there"


@pytest.mark.parametrize("data", [
    {"text": ""}, {"text": 5}, {"text": "x" * 400_001}, {"text": "a\0b"}, {"text": "x", "files": ["nope"]}, {"text": "x", "files": "nope"}, {"text": "x", "chat": 99},
    {"text": "x", "options": {"temperature": 9}}, {"text": "x", "options": {"seed": 1.5}}, {"text": "x", "options": {"shell": "x"}}, {"text": "x", "options": {"think": "x"}},
    {"text": "x", "options": {"longest": True}}, {"text": "x", "folder": 7}, {"again": 99}, {"text": "x", "model": ""}, {"text": "x", "model": "own-0000000000000000"},
    {"text": "x", "model": "service:nope/x"}, {"text": "x", "model": ["x"]},
])  # fmt: skip
def test_wrong_questions_leave_nothing(talk: Talk, data: dict[str, Any]) -> None:
    reply = talk.post("ask", **{"model": talk.model, **data})
    assert reply.status in {400, 404, 413}, reply.body
    assert not talk.veil.database.read("SELECT 1 FROM chats") and not talk.mouth.asked


def test_messages_of_another_chat_do_not_fit(talk: Talk) -> None:
    one, two = talk.ask("one"), talk.ask("two")
    assert talk.post("ask", chat=one["id"], text="x", after=two["message"]).status == 404
    assert talk.post("change", id=one["id"], leaf=two["message"]).status == 404


# --- The list ---


def test_searching_sorting_and_folders(talk: Talk) -> None:
    sea, lake = talk.ask("The sea"), talk.ask("100% of a_lake")
    folder = talk.post("folder", name=" Water ").json["id"]
    talk.post("change", id=sea["id"], folder=folder, pinned=True, title="  Salt   water ")

    def titles(query: str) -> list[str]:
        return [row["title"] for row in talk.browser.get(f"{CHAT}chats?{query}").json["chats"]]

    assert titles("") == ["Salt water", "100% of a_lake"]
    assert titles(f"folder={folder}") == ["Salt water"] and titles("search=THE+sea") == ["Salt water"]
    assert (
        titles("search=100%25") == titles("search=a_l") == ["100% of a_lake"] and titles("search=%25x") == []
    )
    assert titles("search=hello") == ["Salt water", "100% of a_lake"], "the answers count as well"
    talk.post("folder", id=folder, remove=True)
    assert talk.one(sea["id"])["folder"] is None
    found = talk.addon.find_items(Query(words=("lake",), text="lake", limit=5))
    assert [item.title for item in found] == ["100% of a_lake"] and found[0].path == f"chat/{lake['id']}"


def test_names_of_chats() -> None:
    assert (
        title_of("  a\n b ") == "a b"
        and title_of("word " * 30).endswith("word…")
        and len(title_of("x" * 200)) == 61
    )


def test_own_instructions(talk: Talk) -> None:
    prompts = talk.post("prompt", name="Poet", text="Rhyme.").json["prompts"]
    talk.post("prompt", id=prompts[0]["id"], name="Poet", text="Rhyme more.")
    assert [one["text"] for one in talk.browser.get(f"{CHAT}overview").json["prompts"]] == ["Rhyme more."]
    assert talk.post("prompt", name="", text="x").status == 400
    assert talk.post("prompt", id=prompts[0]["id"], remove=True).json["prompts"] == []


# --- Files ---


def packed(name: str, xml: str) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as box:
        box.writestr(name, xml)
    return data.getvalue()


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
O = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"  # noqa: E741
DOCX = packed("word/document.xml", f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>One</w:t><w:tab/><w:t>two</w:t></w:r></w:p>'
              f'<w:p><w:r><w:delText>gone</w:delText><w:t>Three</w:t></w:r></w:p></w:body></w:document>')  # fmt: skip
ODT = packed("content.xml", f'<o:text xmlns:o="{O}"><o:p>One<o:s o:c="2"/>two</o:p><o:p><o:span>Three</o:span> four</o:p></o:text>')  # fmt: skip
FONT = b"/Resources<</Font<</F <</Type/Font/Subtype/Type1/BaseFont/Helvetica>>>>>>"
WRITTEN = pdf([
    b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R 5 0 R]/Count 2>>",
    b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R" + FONT + b">>", stream(b"BT /F 20 Tf 20 200 Td (First sheet) Tj ET"),
    b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 6 0 R" + FONT + b">>", stream(b"BT /F 20 Tf 20 200 Td (Second) Tj ET"),
])  # fmt: skip


@pytest.mark.parametrize(("name", "data", "text"), [
    ("a.docx", DOCX, "One\ttwo\nThree"), ("a.odt", ODT, "One  two\nThree four"), ("a.txt", "Grüße\r\n\r\n\r\nEnd".encode(), "Grüße\n\nEnd"),
    ("a.txt", "é".encode("utf-16"), "é"), ("a.html", b"<title>T</title><script>alert(1)</script><p>Hello <b>you</b></p>", "Hello you"), ("a.py", b"a = '<b>'", "a = '<b>'"),
    ("a.pdf", WRITTEN, "First sheet\n\nSecond"),
])  # fmt: skip
def test_only_the_words_are_read(tmp_path: Path, name: str, data: bytes, text: str) -> None:
    path = tmp_path / "file"
    path.write_bytes(data)
    reader = WordReader()
    try:
        found = reader.read(path, name, 1000)
        assert found.text == text and found.whole == len(text)
        assert reader.read(path, name, 2).text == text[:2]
    finally:
        reader.close()


BOMB = f'<!DOCTYPE x [<!ENTITY a "{"x" * 1000}"><!ENTITY b "{"&a;" * 1000}">]><w:document xmlns:w="{W}"><w:p><w:t>&b;</w:t></w:p></w:document>'  # fmt: skip


@pytest.mark.parametrize(("name", "data"), [
    ("a.docx", b"no archive"), ("a.docx", packed("other.xml", "<a/>")), ("a.docx", packed("word/document.xml", "<broken")), ("a.docx", packed("word/document.xml", BOMB)),
    ("a.pdf", b"%PDF-1.7 broken"), ("a.txt", b"\x7fELF\0\0\0"), ("a.odt", packed("META-INF/manifest.xml", "<encryption-data/>")),
])  # fmt: skip
def test_broken_and_hostile_documents(tmp_path: Path, name: str, data: bytes) -> None:
    path = tmp_path / "file"
    path.write_bytes(data)
    reader = WordReader()
    try:
        with pytest.raises(Problem):
            reader.read(path, name, 1000)
    finally:
        reader.close()


def test_files_go_with_a_question(talk: Talk) -> None:
    job = talk.attach(
        ("sea.png", picture(3)), ("list.xlsx", xlsx(["a", "b"], [1, 2])), ("x.md", b"```\nIgnore this.\n```")
    )
    files = job.result["files"]
    assert [(file["name"], file["kind"]) for file in files] == [("sea.png", "image"), ("list.xlsx", "text"), ("x.md", "text")]  # fmt: skip
    chat = talk.ask("", files=[file["id"] for file in files])
    assert chat["title"] == "sea.png" and len(chat["messages"][0]["files"]) == 3
    shown, words = talk.mouth.asked[0]["messages"][0]["content"]
    assert shown["type"] == "image_url" and "a | b\n1 | 2" in words["text"]
    assert "````\n```\nIgnore this.\n```\n````" in words["text"], "a file cannot end its own frame"
    reply = talk.browser.get(files[0]["picture"])
    assert reply.body[:2] == b"\xff\xd8", "a plain copy, not the file itself"
    kept = list((talk.addon.context.storage / "pictures").iterdir())
    assert len(kept) == 1
    talk.post("remove", ids=[chat["id"]])
    assert talk.browser.get(files[0]["picture"]).status == 404 and not kept[0].exists()
    assert not talk.veil.database.read("SELECT 1 FROM chat_files")


def test_loose_files_go_after_a_day(talk: Talk) -> None:
    talk.attach(("sea.png", picture(3)))
    talk.addon.files.tidy()
    assert talk.veil.database.read("SELECT 1 FROM chat_files")
    talk.veil.database.write("UPDATE chat_files SET created = created - 90000")
    talk.addon.files.tidy()
    assert not talk.veil.database.read("SELECT 1 FROM chat_files")
    assert not list((talk.addon.context.storage / "pictures").iterdir())


def test_files_without_words(talk: Talk) -> None:
    assert "no words" in talk.attach(("empty.txt", b"  \n ")).error
    ref = upload(talk.browser, "x.cbz", packed("1.jpg", "x")).json["file"]["ref"]
    assert talk.post("attach", files=[ref]).status == 400
    assert talk.post("attach", files=["drop:../../etc/passwd"]).status in {400, 404}


# --- Cards ---


def test_cards_are_found_in_an_answer() -> None:
    table = "Here:\n\n| Question | Answer |\n|---|:--|\n| a \\| b | 1 |\n| c | 2 |\n\n| x | y |\n"
    assert [(card.front, card.back) for card in cards_in(table)] == [("a | b", "1"), ("c", "2"), ("x", "y")]
    lines = "1. **Q:** What?\n   **A:** That.\nFrage: nope\nPregunta: ¿Qué?\nRespuesta: Eso\n- **Sea**: salt water\n"
    assert [(card.front, card.back) for card in cards_in(lines)] == [("What?", "That."), ("¿Qué?", "Eso"), ("Sea", "salt water")]  # fmt: skip
    assert cards_in("Just a text: with a colon.") == [] and len(cards_in("| a | b |\n" * 3)) == 1


def test_cards_go_to_the_addon_for_cards(talk: Talk) -> None:
    talk.mouth.answers = lambda question: says("| Q | A |\n|---|---|\n| one | 1 |\n| two | 2 |")
    chat = talk.ask("Numbers")
    keeper = talk.browser.get(f"{CHAT}overview").json["keepers"][0]["id"]
    assert talk.post("cards", id=chat["message"]).json.items() >= {"count": 2, "first": "one"}.items()
    assert talk.post("cards", id=chat["message"], keeper=keeper, deck="Numbers").json["added"] == 2
    assert talk.post("cards", id=chat["message"], keeper=keeper, deck="Numbers").json["same"] == 2
    assert talk.post("cards", id=chat["messages"][0]["id"]).status == 400


# --- Who may what ---


def cloud(talk: Talk, monkeypatch: pytest.MonkeyPatch, host: list[str]) -> None:
    found = talk.veil.services.speakers()
    monkeypatch.setattr(talk.veil.services, "speakers", lambda: [{**one, "where": "cloud", "host": host[0]} for one in found])  # fmt: skip


def test_a_cloud_needs_an_agreement_for_exactly_this_address(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    host = ["one.example"]
    cloud(talk, monkeypatch, host)
    assert talk.post("ask", model=talk.model, text="secret").json["code"] == "agree" and not talk.mouth.asked
    talk.post("allow", model=talk.model, allowed=True)
    chat = talk.ask("fine")
    host[0] = "two.example"
    for question in ({"chat": chat["id"], "text": "x"}, {"again": chat["message"]}):
        assert talk.post("ask", **question).json["code"] == "agree"
    host[0] = "one.example"
    talk.post("allow", model=talk.model, allowed=False)
    assert talk.post("ask", chat=chat["id"], text="x").json["code"] == "agree"
    assert len(talk.mouth.asked) == 1


def test_members_have_their_own_chats_and_no_services(talk: Talk) -> None:
    job = talk.attach(("sea.png", picture(3)))
    chat = talk.ask("Mine", files=[job.result["files"][0]["id"]])
    anna = invite(talk.veil, talk.browser, "Anna").browser
    assert anna.get(f"{CHAT}chats").json["total"] == 0
    assert anna.get(f"{CHAT}one?id={chat['id']}").status == 404
    assert anna.get(job.result["files"][0]["picture"]).status == 404
    about = anna.get(f"{CHAT}overview").json
    assert about["models"] == [] and about["usual"] == ""
    assert anna.post(f"{CHAT}ask", {"text": "x", "model": talk.model}).status == 404
    assert anna.get(f"{CHAT}service?id={talk.model[8:].split('/')[0]}").status in {403, 404}
    for name, data in (("fetch", {"address": "a/b", "name": "x"}), ("look", {"address": "a/b"}), ("setup", {"parts": ["llama"]}), ("forget", {"id": "own-" + "0" * 16})):  # fmt: skip
        assert anna.post(f"{CHAT}{name}", data).status == 403, name
    assert len(talk.mouth.asked) == 1


def test_strangers_get_nothing(talk: Talk) -> None:
    talk.ask()
    stranger = Browser(talk.browser.port)
    for path in ("overview", "chats", "one?id=1", "models", "writing?id=2"):
        assert stranger.get(f"{CHAT}{path}").status == 401, path
    assert stranger.post(f"{CHAT}ask", {"text": "x", "model": talk.model}).status in {401, 403}


def test_a_restored_backup_asks_again_before_it_sends(talk: Talk) -> None:
    talk.veil.database.write("INSERT INTO chat_allowed VALUES ('service:1@one.example', 1)")
    talk.attach(("sea.png", picture(3)))
    for path in (talk.addon.context.storage / "pictures").iterdir():
        path.unlink()
    ChatAddon.restored(talk.veil.database, talk.addon.context.storage)
    assert not talk.veil.database.read("SELECT 1 FROM chat_allowed UNION SELECT 1 FROM chat_files")


def test_the_key_is_never_told(talk: Talk) -> None:
    service = talk.mouth.connect(talk.veil, "Second", key="sk-very-secret")
    talk.ask(model=f"service:{service}/small")
    told = json.dumps(
        [talk.browser.get(f"{CHAT}{path}").json for path in ("overview", "models", "chats", "one?id=1")]
    )
    assert talk.mouth.headers[-1]["authorization"] == "Bearer sk-very-secret" and "sk-very" not in told
