# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Instructions that belong to one chat, and characters: who they are, what a model hears, and cards of strangers."""

from __future__ import annotations

import base64
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

from tests.files import picture
from tests.helpers import Browser, finish
from tests.household import Person, invite
from tests.test_chat import CHAT, Talk, talk, texts  # noqa: F401 - a fixture
from tests.test_inputs import upload
from tests.test_sharing import keep, look, share
from veil.addons.chat import charcards
from veil.addons.chat.addon import ChatAddon
from veil.addons.chat.characters import filled
from veil.addons.chat.schema import MIGRATIONS
from veil.app import Application
from veil.core.database import Database
from veil.core.errors import Problem

MIRA = {
    "name": "Mira", "tagline": "Keeper of a lighthouse", "personality": "{{char}} is calm and likes {{user}}.", "scenario": "A storm.",
    "greetings": ["Hello {{user}}, I am {{char}}.", "Who is there?", "The light is out."], "tags": ["sea", "calm"],
}  # fmt: skip


def make(talk: Talk, **more: Any) -> int:  # noqa: F811
    reply = talk.post("character", **{**MIRA, **more})
    assert reply.status == 200, reply.body
    return int(reply.json["id"])


def told(talk: Talk, number: int = -1) -> list[tuple[str, str]]:  # noqa: F811
    return [(turn["role"], turn["content"]) for turn in talk.mouth.asked[number]["messages"]]


# --- Instructions ---


def test_instructions_belong_to_one_chat(talk: Talk) -> None:  # noqa: F811
    assert talk.post("beginning", prompt="Be kind.", preset="Kind").status == 200
    begins = talk.browser.get(f"{CHAT}overview").json["beginning"]
    assert begins == {"prompt": "Be kind.", "preset": "Kind"}
    first, second = talk.ask("One", **begins), talk.ask("Two", **begins)
    changed = talk.post("change", id=first["id"], prompt="Be short.").json["chat"]
    assert (changed["prompt"], changed["preset"]) == ("Be short.", ""), (
        "they are not the ones of the library any more"
    )
    other = talk.one(second["id"])
    assert (other["prompt"], other["preset"]) == ("Be kind.", "Kind")
    assert talk.browser.get(f"{CHAT}overview").json["beginning"] == begins
    talk.ask("And now?", chat=first["id"])
    assert told(talk)[0] == ("system", "Be short.")
    talk.ask("And now?", chat=second["id"])
    assert told(talk)[0] == ("system", "Be kind.")
    talk.post("beginning", prompt="Be funny.", preset="")
    assert talk.one(second["id"])["prompt"] == "Be kind.", "a new default changes no old chat"


def test_chats_of_the_last_version_keep_their_instructions(tmp_path: Path) -> None:
    database = Database(tmp_path / "old.db")
    database.migrate({"tool/chat": MIGRATIONS[:1]})
    database.write(
        "INSERT INTO chats (title, model, prompt, options, agent, created, changed) VALUES ('Old', 'm', 'Be old.', '{}', '{}', 1, 1)"
    )
    database.migrate({"tool/chat": MIGRATIONS})
    (row,) = database.read("SELECT * FROM chats")
    assert (row["title"], row["prompt"], row["preset"], row["character"]) == ("Old", "Be old.", "", None)
    database.close()


# --- Characters ---


def test_somebody_makes_changes_copies_and_deletes_a_character(talk: Talk) -> None:  # noqa: F811
    number = make(talk, model="", temperature=1.2)
    (shown,) = talk.browser.get(f"{CHAT}characters").json["characters"]
    assert (shown["name"], shown["tags"], shown["pinned"], shown["chats"]) == (
        "Mira",
        ["sea", "calm"],
        False,
        0,
    )
    make(talk, id=number, name="Mira Vale", temperature=None)
    whole = talk.browser.get(f"{CHAT}character?id={number}").json["character"]
    assert (
        whole["name"] == "Mira Vale"
        and whole["temperature"] is None
        and whole["greetings"] == MIRA["greetings"]
    )
    copied = talk.post("character/do", id=number, do="copy").json["id"]
    talk.post("character/do", id=copied, do="pin")
    assert [one["name"] for one in talk.browser.get(f"{CHAT}characters").json["characters"]] == [
        "Mira Vale (copy)",
        "Mira Vale",
    ]
    for one in (number, copied):
        assert talk.post("character/do", id=one, do="remove").json["characters"] is not None
    assert talk.browser.get(f"{CHAT}characters").json["characters"] == []
    assert talk.post("character/do", id=number, do="pin").status == 404


@pytest.mark.parametrize(
    "wrong",
    [{"name": ""}, {"name": 5}, {"greetings": "Hi"}, {"greetings": [5]}, {"tags": ["a"] * 51}, {"temperature": 3}, {"temperature": True},
     {"temperature": "1"}, {"personality": "a" * (charcards.MAX_LONG + 1)}, {"model": 5}, {"id": 99}, {"portrait": "no such picture"}],
)  # fmt: skip
def test_a_wrong_character_is_refused(talk: Talk, wrong: dict[str, Any]) -> None:  # noqa: F811
    assert talk.post("character", **{**MIRA, **wrong}).status in {400, 404, 413}
    assert talk.browser.get(f"{CHAT}characters").json["characters"] == []


def test_a_portrait_is_kept_privately_and_goes_with_its_character(talk: Talk) -> None:  # noqa: F811
    (one,) = talk.attach(("me.png", picture(1))).result["files"]
    number = make(talk, portrait=one["id"])
    (shown,) = talk.browser.get(f"{CHAT}characters").json["characters"]
    found = talk.browser.get(shown["picture"])
    assert found.status == 200 and found.body.startswith(b"\xff\xd8")
    folder = talk.addon.context.storage / "portraits"
    (file,) = folder.iterdir()
    assert file.stat().st_mode & 0o077 == 0 or file.drive, "nobody else on this computer can read it"
    make(talk, id=number, name="Mira")
    assert len(list(folder.iterdir())) == 1, "without a new portrait, the old one stays"
    copied = talk.post("character/do", id=number, do="copy").json["id"]
    assert len(list(folder.iterdir())) == 2
    talk.post("character/do", id=number, do="remove")
    assert len(list(folder.iterdir())) == 1 and talk.browser.get(shown["picture"]).status == 404
    make(talk, id=copied, portrait="")
    assert list(folder.iterdir()) == []


def test_a_backup_without_a_portrait_still_has_the_character(talk: Talk) -> None:  # noqa: F811
    (one,) = talk.attach(("me.png", picture(1))).result["files"]
    make(talk, portrait=one["id"])
    (talk.addon.context.storage / "portraits").joinpath(
        talk.addon.characters.all()[0]["picture"].rpartition("/")[2] + ".jpg"
    ).unlink()
    ChatAddon.restored(talk.veil.database, talk.addon.context.storage)
    assert talk.addon.characters.all()[0]["picture"] == ""


# --- Talking ---


def begin(talk: Talk, number: int) -> dict[str, Any]:  # noqa: F811
    reply = talk.post("character/begin", id=number, model=talk.model)
    assert reply.status == 200, reply.body
    return dict(reply.json["chat"])


def test_a_character_says_the_first_words_and_has_others(talk: Talk) -> None:  # noqa: F811
    chat = begin(talk, make(talk))
    me = talk.addon.characters.personas()[0]["name"]
    assert texts(chat) == [f"Hello {me}, I am Mira."] and chat["character"]["name"] == "Mira"
    (first,) = chat["messages"]
    assert (first["place"], len(first["others"])) == (1, 3)
    chat = talk.post("change", id=chat["id"], leaf=first["others"][2]).json["chat"]
    assert texts(chat) == ["The light is out."]
    chat = talk.ask("I bring a lamp.", chat=chat["id"])
    assert texts(chat) == ["The light is out.", "I bring a lamp.", "Hello there."]
    assert chat["title"] == "Mira: I bring a lamp."
    sent = told(talk)
    assert [role for role, _ in sent] == ["system", "user", "assistant", "user"], (
        "somebody has to speak before the model does"
    )
    assert (
        sent[2][1] == "The light is out."
        and f"Mira is calm and likes {me}." in sent[0][1]
        and "A storm." in sent[0][1]
    )
    assert "{{" not in sent[0][1]


def test_a_greeting_can_be_written_anew(talk: Talk) -> None:  # noqa: F811
    chat = begin(talk, make(talk))
    again = talk.ask(again=chat["messages"][0]["id"])
    assert texts(again) == ["Hello there."] and again["messages"][0]["place"] == 4
    assert [role for role, _ in told(talk)] == ["system", "user"]


def test_a_character_hears_the_instructions_of_its_chat_and_who_somebody_is(talk: Talk) -> None:  # noqa: F811
    number = make(
        talk, prompt="Only {{char}} speaks. {{original}}", reminder="Be short.", examples="{{user}}: Hi"
    )
    assert talk.post("persona", name="Captain Ro", about="{{user}} has a red boat.").status == 200
    people = talk.browser.get(f"{CHAT}characters").json["personas"]
    assert [one["chosen"] for one in people] == [True, False]
    talk.post("persona", do="choose", id=people[1]["id"])
    chat = begin(talk, number)
    assert texts(chat) == ["Hello Captain Ro, I am Mira."]
    talk.post("change", id=chat["id"], prompt="Speak in rhymes, {{char}}.")
    talk.ask("Hi", chat=chat["id"])
    rules = told(talk)[0][1]
    assert rules.startswith("Only Mira speaks. This is a story")
    places = [rules.index(text) for text in ("Mira is calm", "Captain Ro: Hi", "Captain Ro has a red boat.", "Speak in rhymes, Mira.", "Be short.")]  # fmt: skip
    assert places == sorted(places)
    talk.post("persona", do="remove", id=people[1]["id"])
    assert talk.browser.get(f"{CHAT}characters").json["personas"][0]["chosen"]


def test_several_chats_with_one_character_and_what_stays_without_it(talk: Talk) -> None:  # noqa: F811
    number, other = make(talk), make(talk, name="Bo", greetings=[])
    begin(talk, number)
    one = talk.ask("Hi", chat=begin(talk, number)["id"])
    two = begin(talk, number)
    begin(talk, other)
    found = talk.browser.get(f"{CHAT}chats?character={number}").json
    assert {row["id"] for row in found["chats"]} == {one["id"], two["id"]} and found["chats"][0]["character"][
        "name"
    ] == "Mira"
    talk.post("character/do", id=number, do="remove")
    chat = talk.ask("Still there?", chat=one["id"])
    assert chat["character"] is None and len(chat["messages"]) == 5
    assert [role for role, _ in told(talk)] == ["user", "assistant", "user", "assistant", "user"]


def test_a_name_is_never_filled_in_twice() -> None:
    assert filled("{{char}} meets <USER>. {{CHAR}}", "{{user}}", "Ro") == "{{user}} meets Ro. {{user}}"
    assert len(filled("{{char}}" * 50_000, "x" * 80, "y")) == 400_000


# --- Cards ---

CARD: dict[str, Any] = {
    "spec": "chara_card_v2", "spec_version": "2.0",
    "data": {"name": "Kai", "description": "A pilot.", "personality": "brave", "scenario": "Space", "first_mes": "Ready?", "mes_example": "<START>",
             "creator_notes": "For long trips.", "system_prompt": "", "post_history_instructions": "", "alternate_greetings": ["Hm?"],
             "tags": ["space"], "creator": "somebody", "character_version": "1", "extensions": {"own": {"a": 1}}, "character_book": {"entries": []}},
}  # fmt: skip


def chunk(kind: bytes, data: bytes, size: int | None = None) -> bytes:
    return (
        struct.pack(">I", len(data) if size is None else size)
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def card(*texts: tuple[bytes, bytes], end: bytes = b"") -> bytes:
    plain = picture(3)
    at = plain.index(b"IDAT") - 4
    return (
        plain[:at] + b"".join(chunk(b"tEXt", name + b"\0" + text) for name, text in texts) + end + plain[at:]
    )


def packed(value: object) -> bytes:
    return base64.b64encode(json.dumps(value).encode())


def bring(talk: Talk, *files: tuple[str, bytes]) -> Any:  # noqa: F811
    refs = [upload(talk.browser, name, data).json["file"]["ref"] for name, data in files]
    reply = talk.post("character/import", files=refs)
    assert reply.status == 200, reply.body
    return finish(talk.veil.jobs, reply.json["job"]["id"])


def test_cards_come_in_and_go_out_again(talk: Talk) -> None:  # noqa: F811
    newer = {
        "spec": "chara_card_v3",
        "spec_version": "3.0",
        "data": {**CARD["data"], "name": "Kai 3", "nickname": "K"},
    }
    job = bring(talk, ("kai.png", card((b"chara", packed(CARD)), (b"ccv3", packed(newer)))), ("kai.json", json.dumps(CARD).encode()),
                ("old.json", json.dumps({"name": "Old", "description": "x", "first_mes": "Hi"}).encode()), ("wrong.json", b"[]"))  # fmt: skip
    assert (
        job.state == "succeeded" and len(job.result["ids"]) == 3 and "wrong.json" in job.result["problems"][0]
    )
    found = {one["name"]: one for one in talk.addon.characters.all()}
    assert set(found) == {"Kai 3", "Kai", "Old"} and found["Kai 3"]["picture"] and not found["Kai"]["picture"]
    (portrait,) = (talk.addon.context.storage / "portraits").iterdir()
    assert b"chara" not in portrait.read_bytes(), "the picture is drawn anew, without what was hidden in it"
    whole = talk.addon.characters.get(found["Kai 3"]["id"])
    assert (
        whole["personality"] == "A pilot.\n\nbrave"
        and whole["greetings"] == ["Ready?", "Hm?"]
        and whole["tagline"] == "For long trips."
    )

    for form in ("png", "json"):
        reply = talk.post("character/export", id=found["Kai 3"]["id"], format=form)
        job = finish(talk.veil.jobs, reply.json["job"]["id"])
        assert job.state == "succeeded", job.error
        data = talk.browser.get(f"/api/jobs/{job.id}/file").body
        again = charcards.read(data)
        assert again.name == "Kai 3" and again.greetings == ["Ready?", "Hm?"]
        assert again.extra["extensions"] == {"own": {"a": 1}} and again.extra["creator"] == "somebody", (
            "nothing of a stranger's work is lost"
        )
    reply = talk.post("character/export", id=found["Kai"]["id"], format="png")
    assert "portrait" in finish(talk.veil.jobs, reply.json["job"]["id"]).error


DEEP = b'{"name":"a","description":"b","x":' + b"[" * 200_000 + b"]" * 200_000 + b"}"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(card((b"chara", b"%%%not base64%%%")), id="no base64"),
        pytest.param(card((b"chara", packed(CARD)[:-7] + b"\xff\xfe")), id="cut base64"),
        pytest.param(card((b"chara", b"A" * (charcards.MAX_CARD * 4 // 3 + 200))), id="too large a text"),
        pytest.param(card((b"chara", b"")), id="empty"),
        pytest.param(card(), id="only a picture"),
        pytest.param(card(end=chunk(b"tEXt", b"chara\0" + packed(CARD), 0x7FFFFFFF)), id="a chunk longer than the file"),
        pytest.param(card(end=chunk(b"tEXt", b"", 0xFFFFFFFF)), id="the largest size there is"),
        pytest.param(picture(3)[:33] + chunk(b"tEXt", b"chara\0" + packed(CARD), 6 + len(packed(CARD)) + 90)[:-4], id="a file that was cut off"),
        pytest.param(card(end=chunk(b"teSt", b"") * (charcards.MAX_CHUNKS + 1)), id="endless chunks"),
        pytest.param(b"\x89PNG\r\n\x1a\n", id="nothing but a beginning"),
        pytest.param(json.dumps({**CARD, "data": "text"}).encode(), id="data is a text"),
        pytest.param(json.dumps({**CARD, "data": {"name": ["a"], "description": "b"}}).encode(), id="name is a list"),
        pytest.param(json.dumps({**CARD, "data": {"name": "a", "description": {"b": 1}}}).encode(), id="description is an object"),
        pytest.param(json.dumps({**CARD, "data": {"name": "a", "description": "b", "alternate_greetings": "x"}}).encode(), id="greetings are a text"),
        pytest.param(json.dumps({**CARD, "data": {"name": "a", "description": "b", "alternate_greetings": ["x"] * 51}}).encode(), id="too many greetings"),
        pytest.param(json.dumps({**CARD, "data": {"name": "a", "description": "b", "tags": [1]}}).encode(), id="tags are numbers"),
        pytest.param(json.dumps({"name": "a", "description": "b" * (charcards.MAX_LONG + 1)}).encode(), id="too long"),
        pytest.param(b'{"name": NaN, "description": "b"}', id="no number"),
        pytest.param(b'{"name": "\xff", "description": "b"}', id="no text"),
        pytest.param(b" " * (charcards.MAX_CARD + 1) + json.dumps(CARD).encode(), id="too much JSON"),
        pytest.param(b'{"name": "a", "description": "b", "more": NaN}', id="no number in what Veil does not know"),
        pytest.param(DEEP, id="very deep"),
    ],
)  # fmt: skip
def test_hostile_cards_are_refused(data: bytes) -> None:
    with pytest.raises(Problem):
        charcards.read(data)


def test_nothing_in_a_card_is_trusted(talk: Talk) -> None:  # noqa: F811
    nasty = {
        "name": "<img src=x onerror=alert(1)>\u202e\nEvil", "description": "A\u202eB\0C", "first_mes": "![x](https://example.com/a.png)<script>alert(1)</script>",
        "assets": [{"type": "icon", "uri": "https://example.com/me.png"}], "id": 1, "picture": "../../secret", "chosen": 1,
    }  # fmt: skip
    job = bring(talk, ("../../evil.json", json.dumps(nasty).encode()))
    assert job.state == "succeeded", job.error
    found = talk.addon.characters.get(job.result["ids"][0])
    assert found["name"] == "<img src=x onerror=alert(1)> Evil", (
        "one line, and only a text. The page never reads it as HTML"
    )
    assert found["personality"] == "ABC" and found["picture"] == ""
    assert "assets" not in talk.addon.characters.card(found["id"]).extra, (
        "addresses of pictures are neither opened nor given on"
    )


# --- Other people ---


@pytest.fixture
def ben(talk: Talk) -> Person:  # noqa: F811
    return invite(talk.veil, talk.browser, "Ben")


def test_nobody_sees_the_characters_of_somebody_else(talk: Talk, ben: Person) -> None:  # noqa: F811
    (one,) = talk.attach(("me.png", picture(1))).result["files"]
    number = make(talk, portrait=one["id"])
    chat = begin(talk, number)
    shown = talk.browser.get(f"{CHAT}characters").json["characters"][0]
    assert ben.browser.get(f"{CHAT}characters").json["characters"] == []
    for path in (f"{CHAT}character?id={number}", shown["picture"], f"{CHAT}one?id={chat['id']}"):
        assert ben.browser.get(path).status == 404, path
    for name, data in {
        "character": {**MIRA, "id": number}, "character/do": {"id": number, "do": "remove"}, "character/begin": {"id": number}, "character/export": {"id": number},
    }.items():  # fmt: skip
        assert ben.browser.post(f"{CHAT}{name}", data).status == 404, name
    assert talk.browser.get(f"{CHAT}character?id={number}").json["character"]["name"] == "Mira"


def test_a_character_can_be_shared_on_purpose(
    veil: Application,
    talk: Talk,  # noqa: F811
    browser: Browser,
    ben: Person,
) -> None:
    anna = Person(talk.addon.context.seat.id(), browser, "", veil)
    (one,) = talk.attach(("me.png", picture(1))).result["files"]
    number = make(talk, portrait=one["id"])
    given = share(anna, ben, "chat", "character", number, "copy")
    assert look(ben, given)["title"] == "Mira"
    keep(ben, given)
    (copied,) = ben.browser.get(f"{CHAT}characters").json["characters"]
    assert copied["name"] == "Mira" and ben.browser.get(copied["picture"]).status == 200
    talk.post("character/do", id=number, do="remove")
    assert ben.browser.get(copied["picture"]).status == 200, "the copy is Ben's own"
