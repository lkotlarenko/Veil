# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps the chats of one person, with their folders and all branches."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from typing import Any

from veil.addons.chat.characters import Characters
from veil.addons.chat.files import ChatFiles
from veil.addons.chat.looking import MODES
from veil.addons.chat.steps import Steps, agent_of, checked_agent
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.language.speaking import MODEL, PERSON

WRITING, DONE, STOPPED, FAILED = "writing", "done", "stopped", "failed"
WAITING = "waiting"  # An agent needs to know whether it may do something.
PAGE = 50
MAX_CHATS, MAX_FOLDERS, MAX_PROMPTS = 20_000, 200, 200
MAX_MESSAGES = 5000  # In one chat, with all branches.
MAX_TEXT, MAX_PROMPT, MAX_TITLE, MAX_NAME = 400_000, 50_000, 120, 60
MAX_MODEL = 300
# What somebody can choose for a chat: the least, the most, and whether it is a whole number.
OPTIONS: dict[str, tuple[float, float, bool]] = {
    "temperature": (0, 2, False), "top_p": (0, 1, False), "longest": (1, 1_000_000, True), "length": (1024, 1_048_576, True),
    "layers": (0, 10_000, True), "seed": (0, 2**31 - 1, True),
}  # fmt: skip
CHOICES = {"think": ("on", "off"), "web": MODES}  # Without "web", nothing is looked up.
PANELS = ("side", "panel", "focus")  # The list of chats, the settings of a chat, and only the chat itself.


def checked_options(given: object) -> dict[str, Any]:
    """What is missing is left to Veil and the model."""
    if not isinstance(given, dict) or set(given) - set(OPTIONS) - set(CHOICES):
        raise Problem("Veil could not read this choice.")
    found: dict[str, Any] = {}
    for name, value in given.items():
        if value is None or value == "":
            continue
        if name in CHOICES:
            if value not in CHOICES[name]:
                raise Problem("Veil could not read this choice.")
            found[name] = value
            continue
        least, most, whole = OPTIONS[name]
        if isinstance(value, bool) or not isinstance(value, int if whole else int | float) or not least <= value <= most:  # fmt: skip
            raise Problem(t("Choose a number between {least} and {most}.", least=f"{least:g}", most=f"{int(most)}"))  # fmt: skip
        found[name] = value
    return found


def title_of(text: str) -> str:
    """The first words of a question are the name of a chat, until somebody gives it another one."""
    first = " ".join(text.split())
    return first if len(first) <= 60 else f"{first[:60].rpartition(' ')[0] or first[:60]}…"


def _text(value: object, most: int) -> str:
    if not isinstance(value, str) or len(value) > most or "\0" in value:
        raise Problem(t("Use up to {most} characters.", most=f"{most:,}"), status=413)
    return value.strip()


class ChatStore:
    """All methods may be called by any thread."""

    def __init__(self, database: Database, files: ChatFiles, characters: Characters) -> None:
        self._database = database
        self._files = files
        self._characters = characters
        self.steps = Steps(database)

    def nobody_writes(self) -> None:
        """Veil was started again. Answers that were being written stay as far as they came."""
        for row in self._database.read("SELECT id FROM chat_messages WHERE state = ?", WRITING):
            self.give_up(row["id"])

    def give_up(self, message_id: int) -> None:
        """An agent does not go on with this. What it wanted to do can never be allowed any more."""
        self.steps.end_all(message_id)
        self._database.write("UPDATE chat_messages SET state = ? WHERE id = ?", STOPPED, message_id)

    def go_on(self, message_id: object) -> None:
        """Somebody decided about everything that an agent asked."""
        self._database.write("UPDATE chat_messages SET state = ? WHERE id = ? AND state = ?", WRITING, message_id, WAITING)  # fmt: skip

    def _insert(self, sql: str, *values: Any) -> int:
        return int(self._database.read(f"{sql} RETURNING id", *values)[0]["id"])

    # --- Chats ---

    def _chat(self, chat: object) -> Any:
        rows = self._database.read("SELECT * FROM chats WHERE id = ?", chat) if type(chat) is int and 0 < chat < 2**53 else []  # fmt: skip
        if not rows:
            raise Problem("This chat is not there any more.", status=404, code="gone")
        return rows[0]

    def message(self, message: object) -> Any:
        rows = self._database.read("SELECT * FROM chat_messages WHERE id = ?", message) if type(message) is int and 0 < message < 2**53 else []  # fmt: skip
        if not rows:
            raise Problem("This message is not there any more.", status=404, code="gone")
        return rows[0]

    def page(
        self, words: Sequence[str], folder: int | None, start: int, character: int = 0
    ) -> dict[str, Any]:
        where: list[str] = ["1"]
        values: list[Any] = []
        if folder:
            where.append("folder = ?")
            values.append(folder)
        if character:
            where.append("character = ?")
            values.append(character)
        for word in words:
            like = f"%{word.replace('~', '~~').replace('%', '~%').replace('_', '~_')}%"
            where.append("(title LIKE ? ESCAPE '~' OR EXISTS (SELECT 1 FROM chat_messages WHERE chat = chats.id AND text LIKE ? ESCAPE '~'))")  # fmt: skip
            values += [like, like]
        fits = " AND ".join(where)
        total = self._database.read(f"SELECT COUNT(*) AS n FROM chats WHERE {fits}", *values)[0]["n"]  # noqa: S608 - fixed texts
        state = "EXISTS (SELECT 1 FROM chat_messages WHERE chat = chats.id AND state = ?)"
        rows = self._database.read(
            f"SELECT id, title, folder, pinned, changed, character, {state} AS writing, {state} AS waiting FROM chats WHERE {fits} ORDER BY pinned DESC, changed DESC, id DESC LIMIT ? OFFSET ?",  # noqa: S608 - fixed texts
            WRITING, WAITING, *values, PAGE, start,
        )  # fmt: skip
        people = {number: self._characters.shown(number) for number in {row["character"] for row in rows}}
        return {"total": total, "chats": [
            {"id": row["id"], "title": row["title"], "folder": row["folder"], "pinned": bool(row["pinned"]), "changed": int(row["changed"]),
             "character": people.get(row["character"]), "writing": bool(row["writing"]), "waiting": bool(row["waiting"])} for row in rows
        ]}  # fmt: skip

    def usual_model(self) -> str:
        """The model of the chat that was used last, for a new one."""
        rows = self._database.read("SELECT model FROM chats WHERE model != '' ORDER BY changed DESC LIMIT 1")
        return str(rows[0]["model"]) if rows else ""

    def get(self, chat_id: object) -> dict[str, Any]:
        """A chat with the branch that is shown. Each message knows how many others there are in its place."""
        chat = self._chat(chat_id)
        rows = {row["id"]: row for row in self._database.read("SELECT * FROM chat_messages WHERE chat = ? ORDER BY id", chat["id"])}  # fmt: skip
        beside: dict[int | None, list[int]] = {}
        for row in rows.values():
            beside.setdefault(row["parent"], []).append(row["id"])
        files: dict[int, list[Any]] = {}
        for row in self._database.read(
            "SELECT chat_attached.message, chat_files.* FROM chat_attached JOIN chat_files ON chat_files.id = chat_attached.file"
            " JOIN chat_messages ON chat_messages.id = chat_attached.message WHERE chat_messages.chat = ? ORDER BY place", chat["id"],
        ):  # fmt: skip
            files.setdefault(row["message"], []).append(ChatFiles.shown(row))
        steps = self.steps.shown(chat["id"])
        branch, at = [], chat["leaf"]
        while at is not None and at in rows:
            row = rows[at]
            others = beside[row["parent"]]
            branch.append(
                {"id": row["id"], "role": row["role"], "text": row["text"], "thought": row["thought"], "state": row["state"], "error": row["error"],
                 "model": row["model"], "facts": json.loads(row["facts"]), "created": int(row["created"]), "files": files.get(row["id"], []),
                 "place": others.index(at) + 1, "others": others if len(others) > 1 else [], "steps": steps.get(row["id"], [])}
            )  # fmt: skip
            at = row["parent"]
        return {"id": chat["id"], "title": chat["title"], "folder": chat["folder"], "pinned": bool(chat["pinned"]), "model": chat["model"],
                "prompt": chat["prompt"], "preset": chat["preset"], "character": self._characters.shown(chat["character"]), "options": json.loads(chat["options"]), "agent": agent_of(chat["agent"]), "messages": branch[::-1]}  # fmt: skip

    def branch(self, message_id: int) -> list[Any]:
        """All messages from the first one to this one."""
        found = self._database.read(
            "WITH RECURSIVE up (id, depth) AS (SELECT ?, 0 UNION ALL SELECT chat_messages.parent, depth + 1 FROM chat_messages JOIN up ON"
            " chat_messages.id = up.id WHERE chat_messages.parent IS NOT NULL AND depth < ?)"
            " SELECT chat_messages.* FROM up JOIN chat_messages ON chat_messages.id = up.id ORDER BY depth DESC", message_id, MAX_MESSAGES,
        )  # fmt: skip
        return list(found)

    def files_of(self, message_id: int) -> list[Any]:
        return list(self._database.read(
            "SELECT chat_files.* FROM chat_attached JOIN chat_files ON chat_files.id = chat_attached.file WHERE message = ? ORDER BY place", message_id
        ))  # fmt: skip

    def change(self, chat_id: object, values: Mapping[str, Any]) -> None:
        chat = self._chat(chat_id)
        known: dict[str, Any] = {}
        if "title" in values:
            title = " ".join(_text(values["title"], MAX_TITLE).split())
            if not title:
                raise Problem("Give the chat a name.")
            known["title"] = title
        if "folder" in values:
            known["folder"] = self._folder(values["folder"]) if values["folder"] else None
        if "pinned" in values:
            known["pinned"] = int(values["pinned"] is True)
        if "model" in values:
            known["model"] = _text(values["model"], MAX_MODEL)
        if "prompt" in values:
            known["prompt"] = _text(values["prompt"], MAX_PROMPT)
            # Whoever changes the words does not use the ones of the library any more.
            known["preset"] = self._preset(
                values.get("preset", chat["preset"] if known["prompt"] == chat["prompt"] else "")
            )
        if "options" in values:
            known["options"] = json.dumps(checked_options(values["options"]))
        if "agent" in values:
            known["agent"] = json.dumps(checked_agent(values["agent"]))
        if "leaf" in values:
            known["leaf"] = self._newest_below(chat["id"], self._of(chat["id"], values["leaf"])["id"])
        if not known or set(values) - set(known):
            raise Problem("Veil could not read this choice.")
        for name, value in known.items():
            self._database.write(f"UPDATE chats SET {name} = ? WHERE id = ?", value, chat["id"])  # noqa: S608 - names from above

    @staticmethod
    def _preset(name: object) -> str:
        return " ".join(_text(name, MAX_NAME * 2).split())

    def _of(self, chat: int, message_id: object) -> Any:
        row = self.message(message_id)
        if row["chat"] != chat:
            raise Problem("This message is not there any more.", status=404, code="gone")
        return row

    def _newest_below(self, chat: int, message_id: int) -> int:
        """Go down from a message, always to the newest one, so that a branch is shown to its end."""
        for _ in range(MAX_MESSAGES):
            rows = self._database.read("SELECT MAX(id) AS id FROM chat_messages WHERE chat = ? AND parent = ?", chat, message_id)  # fmt: skip
            if rows[0]["id"] is None:
                break
            message_id = rows[0]["id"]
        return message_id

    def remove(self, ids: object) -> None:
        if not isinstance(ids, list) or not 0 < len(ids) <= 1000 or any(type(one) is not int for one in ids):
            raise Problem("Choose at least one chat.")
        files: set[str] = set()
        with self._database.transaction():
            for one in ids:
                files |= {row["file"] for row in self._database.read(
                    "SELECT file FROM chat_attached JOIN chat_messages ON chat_messages.id = message WHERE chat = ?", one
                )}  # fmt: skip
                self._database.write("DELETE FROM chats WHERE id = ?", one)
        self._files.released(files)

    # --- Messages ---

    def ask(self, data: Mapping[str, Any], now: float) -> tuple[int, int]:
        """Keep a question, and make room for the answer. Return the chat and the message for the answer.

        ``chat`` is missing for a new one. ``after`` is the message before the question: the last one, or an earlier one if
        somebody changed a question. ``again`` is an answer that somebody wants anew, without a new question.
        """
        with self._database.transaction():
            if data.get("again"):
                old = self.message(data["again"])
                if old["role"] != MODEL:
                    raise Problem("Only an answer can be written again.")
                chat, question = self._chat(old["chat"]), old["parent"]
            else:
                text, files = _text(data.get("text", ""), MAX_TEXT), self._files.get(data.get("files", []))
                if not text and not files:
                    raise Problem("Write a question first.")
                chat = self._chat(data["chat"]) if data.get("chat") else self._new(data, text or files[0]["name"], now)  # fmt: skip
                after = self._of(chat["id"], data["after"])["id"] if data.get("after") else None
                if after is None and data.get("chat") and "after" not in data:
                    after = chat["leaf"]
                question = self._add(chat["id"], after, PERSON, text, DONE, "", now)
                person = self._characters.shown(chat["character"])
                if (
                    person and chat["title"] == person["name"] and text
                ):  # Several chats with somebody need several names.
                    self._database.write("UPDATE chats SET title = ? WHERE id = ?", title_of(f"{person['name']}: {text}"), chat["id"])  # fmt: skip
                for place, file in enumerate(files):
                    self._database.write("INSERT INTO chat_attached VALUES (?, ?, ?)", question, file["id"], place)  # fmt: skip
            if self._database.read("SELECT 1 FROM chat_messages WHERE chat = ? AND state = ?", chat["id"], WRITING):  # fmt: skip
                raise Problem("Wait for the answer, or stop it first.", status=409, code="writing")
            # Whoever asks something new does not want an answer to the old question any more.
            for row in self._database.read("SELECT id FROM chat_messages WHERE chat = ? AND state = ?", chat["id"], WAITING):  # fmt: skip
                self.give_up(row["id"])
            if self._database.read("SELECT COUNT(*) AS n FROM chat_messages WHERE chat = ?", chat["id"])[0]["n"] >= MAX_MESSAGES:  # fmt: skip
                raise Problem("This chat has become very long. Start a new one.")
            answer = self._add(chat["id"], question, MODEL, "", WRITING, "", now)
            self._database.write("UPDATE chats SET leaf = ?, changed = ? WHERE id = ?", answer, now, chat["id"])  # fmt: skip
        return chat["id"], answer

    def _new(self, data: Mapping[str, Any], text: str, now: float) -> Any:
        if self._database.read("SELECT COUNT(*) AS n FROM chats")[0]["n"] >= MAX_CHATS:
            raise Problem("There are very many chats. Delete some first.")
        folder = self._folder(data["folder"]) if data.get("folder") else None
        number = self._insert(
            "INSERT INTO chats (title, folder, model, prompt, preset, options, agent, created, changed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            title_of(text), folder, _text(data.get("model", ""), MAX_MODEL), _text(data.get("prompt", ""), MAX_PROMPT), self._preset(data.get("preset", "")),
            json.dumps(checked_options(data.get("options", {}))), json.dumps(checked_agent(data.get("agent", {}))), now, now,
        )  # fmt: skip
        return self._chat(number)

    def begin(self, character: Mapping[str, Any], greetings: Sequence[str], model: str, now: float) -> int:
        """Start a chat with a character. Each of its greetings is a branch, so that somebody can choose one."""
        options = {} if character["temperature"] is None else {"temperature": character["temperature"]}
        with self._database.transaction():
            # Whoever only looks at a character, and says nothing, leaves no chats behind.
            self._database.write(
                "DELETE FROM chats WHERE character = ? AND prompt = '' AND pinned = 0 AND folder IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM chat_messages WHERE chat = chats.id AND (role = ? OR state = ?))", character["id"], PERSON, WRITING,
            )  # fmt: skip
            chat = int(self._new({"model": model, "options": options}, character["name"], now)["id"])
            made = [self._add(chat, None, MODEL, text, DONE, character["name"], now) for text in greetings]
            self._database.write("UPDATE chats SET title = ?, character = ?, leaf = ? WHERE id = ?", character["name"], character["id"], made[0] if made else None, chat)  # fmt: skip
        return chat

    def beginning(self) -> dict[str, str]:
        """The instructions that every new chat starts with. Each chat then has its own copy."""
        rows = self._database.read("SELECT prompt, preset FROM chat_beginning")
        return dict(rows[0]) if rows else {"prompt": "", "preset": ""}

    def set_beginning(self, prompt: object, preset: object) -> None:
        self._database.write("INSERT OR REPLACE INTO chat_beginning VALUES (1, ?, ?)", _text(prompt, MAX_PROMPT), self._preset(preset))  # fmt: skip

    def _add(self, chat: int, parent: int | None, role: str, text: str, state: str, model: str, now: float) -> int:  # fmt: skip
        return self._insert(
            "INSERT INTO chat_messages (chat, parent, role, text, state, model, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
            chat, parent, role, text, state, model, now,
        )  # fmt: skip

    def write(self, message_id: int, text: str, thought: str, state: str, *, model: str = "", error: str = "",
              facts: Mapping[str, Any] | None = None) -> bool:  # fmt: skip
        """Keep an answer, or what there is of it. Return whether the message is still there."""
        return bool(self._database.write(
            "UPDATE chat_messages SET text = ?, thought = ?, state = ?, model = ?, error = ?, facts = ? WHERE id = ?",
            text, thought, state, model, error, json.dumps(dict(facts or {})), message_id,
        ))  # fmt: skip

    def edit(self, message_id: object, text: object) -> None:
        """Change the words of an answer by hand. A question that changes becomes a new branch instead."""
        row = self.message(message_id)
        words = _text(text, MAX_TEXT)
        if row["role"] != MODEL or row["state"] in {WRITING, WAITING} or not words:
            raise Problem("This cannot be changed now.")
        self._database.write("UPDATE chat_messages SET text = ? WHERE id = ?", words, row["id"])

    # --- Folders and instructions ---

    def _folder(self, folder: object) -> int:
        rows = self._database.read("SELECT id FROM chat_folders WHERE id = ?", folder) if type(folder) is int else []  # fmt: skip
        if not rows:
            raise Problem("This folder is not there any more.", status=404)
        return int(rows[0]["id"])

    def folders(self) -> list[dict[str, Any]]:
        return [{"id": row["id"], "name": row["name"], "count": row["n"]} for row in self._database.read(
            "SELECT id, name, (SELECT COUNT(*) FROM chats WHERE folder = chat_folders.id) AS n FROM chat_folders ORDER BY name COLLATE NOCASE"
        )]  # fmt: skip

    def save_folder(self, folder: object, name: object) -> int:
        named = " ".join(_text(name, MAX_NAME).split())
        if not named:
            raise Problem("Give the folder a name.")
        if folder:
            number = self._folder(folder)
            self._database.write("UPDATE chat_folders SET name = ? WHERE id = ?", named, number)
            return number
        if len(self.folders()) >= MAX_FOLDERS:
            raise Problem("There are very many folders. Delete one first.")
        return self._insert("INSERT INTO chat_folders (name) VALUES (?)", named)

    def remove_folder(self, folder: object) -> None:
        """The chats in it stay."""
        self._database.write("DELETE FROM chat_folders WHERE id = ?", self._folder(folder))

    def prompts(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._database.read("SELECT * FROM chat_prompts ORDER BY name COLLATE NOCASE")]  # fmt: skip

    def save_prompt(self, prompt: object, name: object, text: object) -> None:
        named, words = " ".join(_text(name, MAX_NAME).split()), _text(text, MAX_PROMPT)
        if not named or not words:
            raise Problem("Give the instructions a name and a text.")
        if prompt:
            self._database.write(
                "UPDATE chat_prompts SET name = ?, text = ? WHERE id = ?", named, words, prompt
            )
        elif len(self.prompts()) >= MAX_PROMPTS:
            raise Problem("There are very many instructions. Delete some first.")
        else:
            self._database.write("INSERT INTO chat_prompts (name, text) VALUES (?, ?)", named, words)

    def remove_prompt(self, prompt: object) -> None:
        self._database.write("DELETE FROM chat_prompts WHERE id = ?", prompt if type(prompt) is int else 0)

    # --- Panels ---

    def view(self) -> dict[str, bool]:
        """Nothing is open until somebody wants that."""
        known = {row["name"]: bool(row["shown"]) for row in self._database.read("SELECT * FROM chat_view")}
        return {name: known.get(name, False) for name in PANELS}

    def set_view(self, given: object) -> None:
        if not isinstance(given, dict) or set(given) - set(PANELS) or any(type(shown) is not bool for shown in given.values()):  # fmt: skip
            raise Problem("Veil could not read this choice.")
        for name, shown in given.items():
            self._database.write("INSERT OR REPLACE INTO chat_view VALUES (?, ?)", name, int(shown))

    # --- Clouds ---

    def may_use(self, service: str) -> bool:
        return bool(self._database.read("SELECT 1 FROM chat_allowed WHERE service = ?", service))

    def allow(self, service: str, allowed: bool) -> None:
        if allowed:
            self._database.write(
                "INSERT OR REPLACE INTO chat_allowed VALUES (?, ?)", service[:200], time.time()
            )
        else:
            self._database.write("DELETE FROM chat_allowed WHERE service = ?", service)
