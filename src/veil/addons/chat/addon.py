# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat: ask a language model on this computer, or at a service of the owner."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from veil.addons.chat.agent import Agent
from veil.addons.chat.answers import Answers, parameters
from veil.addons.chat.cards import cards_in
from veil.addons.chat.characters import Characters
from veil.addons.chat.files import KINDS, MAX_IN_MESSAGE, ChatFiles
from veil.addons.chat.people import WithCharacters
from veil.addons.chat.store import WAITING, ChatStore
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import t
from veil.core.job import Job, JobHandler
from veil.core.language.center import CLOUD, SERVICE
from veil.core.language.speaking import PATIENCE
from veil.core.measures import by_day
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.text.anything import has_words

MAX_WORDS = 8
MAX_BODY = 2 * 1024**2


class ChatAddon(WithCharacters):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        for row in database.read("SELECT id FROM chat_files WHERE kind = 'image'"):
            if not (storage / "pictures" / f"{row['id']}.jpg").is_file():
                database.write("DELETE FROM chat_files WHERE id = ?", row["id"])
        for row in database.read("SELECT id, picture FROM chat_characters WHERE picture <> ''"):
            if not (storage / "portraits" / f"{row['picture']}.jpg").is_file():
                database.write("UPDATE chat_characters SET picture = '' WHERE id = ?", row["id"])
        for table in (
            "chat_allowed",
            "chat_sites",
            "chat_ways",
        ):  # The services of another Veil may have the same names.
            database.write(f"DELETE FROM {table}")  # noqa: S608 - names from above
        # What an agent wanted to do belongs to another time.
        database.write(
            "UPDATE chat_steps SET state = 'denied', by_person = 0 WHERE state IN ('', 'asked', 'allowed')"
        )
        database.write("UPDATE chat_messages SET state = 'stopped' WHERE state IN ('waiting', 'writing')")

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.files = ChatFiles(context.database, context.storage / "pictures")
        self.characters = Characters(
            context.database, context.storage / "portraits", lambda: context.seat.name_of(context.seat.id())
        )
        self.chats = ChatStore(context.database, self.files, self.characters)
        self.chats.nobody_writes()
        self.agent = Agent(self.chats, lambda: context.tools, lambda: self.language)
        self.answers = Answers(
            self.chats,
            self.files,
            self.characters,
            lambda: self.language,
            self.agent,
            context.tell_pages,
            lambda: context.web,
        )

    @property
    def routes(self) -> Sequence[Route]:
        return (
            *self.character_routes,
            Route("GET", "overview", self.overview),
            Route("GET", "chats", self.list),
            Route("GET", "one", lambda call: {"chat": self._shown(call.number("id", 0))}),
            Route("POST", "change", self.change, MAX_BODY),
            Route("POST", "remove", self.remove),
            Route("POST", "ask", self.ask, MAX_BODY),
            Route("GET", "writing", self.writing),
            Route("POST", "stop", self.stop),
            Route("POST", "edit", self.edit, MAX_BODY),
            Route("POST", "attach", self.attach),
            Route("GET", "tools", lambda call: {"sources": self.agent.sources()}),
            Route("GET", "server", lambda call: {"tools": self.agent.tools_of(call.text("id", 100))}),
            Route("GET", "steps", self.steps),
            Route(
                "GET", "step", lambda call: {"answer": self.chats.steps.whole_answer(call.number("id", 0))}
            ),
            Route("POST", "decide", self.decide, MAX_BODY),
            Route("POST", "sites", self.forget_sites),
            Route("GET", "picture/{id}", self.picture),
            Route("POST", "cards", self.cards),
            Route("POST", "folder", self.folder),
            Route("POST", "prompt", self.prompt, MAX_BODY),
            Route("POST", "beginning", self.set_beginning, MAX_BODY),
            Route("POST", "view", self.set_view),
            Route("GET", "models", lambda call: self._models()),
            Route("GET", "service", self.service),
            Route("POST", "allow", self.allow),
            Route("POST", "look", lambda call: {"page": self.language.look(call.text("address", 2000))}),
            Route("POST", "fetch", self.fetch),
            Route("POST", "setup", self.set_up),
            Route("POST", "forget", self.forget),
            Route("POST", "rest", self.rest),
            Route("POST", "power", self.power),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            # A cloud and this computer can write at the same time. Two chats with this computer take turns.
            "answer": JobHandler(self.answers.run, parallel=3, timeout=PATIENCE, keep=60.0, aside=True),
            "attach": JobHandler(self._run_attach, timeout=600.0, keep=600.0, aside=True),
            **self.character_jobs,
        }

    def may_rest(self) -> bool:
        return not self.context.database.read("SELECT 1 FROM chat_messages WHERE state = 'writing' LIMIT 1")

    # --- The list, and one chat ---

    def overview(self, call: Call) -> Reply:
        return {"folders": self.chats.folders(), "prompts": self.chats.prompts(), "models": self.language.models(),
                "usual": self.chats.usual_model(), "most_files": MAX_IN_MESSAGE, "keepers": self.context.card_keepers(), "view": self.chats.view(), "ready": self.language.ready, "web": self.context.web.is_ready(), "beginning": self.chats.beginning()}  # fmt: skip

    def list(self, call: Call) -> Reply:
        words = call.text("search").casefold().split()[:MAX_WORDS]
        return self.chats.page(
            words,
            call.number("folder", 0) or None,
            max(0, call.number("from", 0)),
            call.number("character", 0),
        )

    def _shown(self, chat: object) -> dict[str, Any]:
        """A chat, with what is already there of an answer that is being written."""
        found = self.chats.get(chat)
        for message in found["messages"][-1:]:
            if now := self.answers.state(message["id"]):
                message |= {"text": now["text"], "thought": now["thought"], "stage": now["stage"], "share": now["share"]}  # fmt: skip
        return found

    def _told(self, chat: object = None) -> dict[str, Any]:
        self.context.tell_pages({"chats": True})
        return {"chat": self._shown(chat)} if chat else {}

    def change(self, call: Call) -> Reply:
        chat = call.data.get("id")
        self.chats.change(chat, {name: value for name, value in call.data.items() if name != "id"})
        return self._told(chat)

    def remove(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        for one in ids if isinstance(ids, list) else ():
            if type(one) is int:
                self._stop_all(one)
        self.chats.remove(ids)
        return self._told()

    def _stop_all(self, chat: int) -> None:
        for row in self.context.database.read("SELECT id FROM chat_messages WHERE chat = ? AND state IN ('writing', 'waiting')", chat):  # fmt: skip
            self._stop(row["id"])

    def edit(self, call: Call) -> Reply:
        self.chats.edit(call.data.get("id"), call.data.get("text"))
        return self._told(self.chats.message(call.data.get("id"))["chat"])

    # --- Asking ---

    def ask(self, call: Call) -> Reply:
        """Keep the question, and begin with the answer. Nothing goes to a cloud before this person agreed to that."""
        data = call.data
        if data.get("again"):
            model = self.chats.get(self.chats.message(data["again"])["chat"])["model"]
        else:
            model = self.chats.get(data["chat"])["model"] if data.get("chat") else data.get("model")
        if not isinstance(model, str) or not model:
            raise Problem("Choose a model first.", code="no_model")
        name, sees = self._check(model)
        chat, message = self.chats.ask(data, time.time())
        job = self._begin(chat, message, name, sees, data.get("live") is True)
        return {**self._told(chat), "job": job, "message": message}

    def _begin(self, chat: int, message: int, name: str, sees: bool, live: bool = False) -> str:
        shown = self.chats.get(chat)
        try:
            return self.context.submit("answer", parameters(shown, message, name, sees, live=live, aloud=live and bool(self.context.settings.get("live_brief"))), title=t("Answer in “{title}”", title=shown["title"])).id  # fmt: skip
        except Problem as problem:
            self.chats.give_up(message)
            self.chats.write(message, "", "", "failed", model=name, error=str(problem))
            raise

    def _check(self, model: str) -> tuple[str, bool]:
        """What the model is called, and whether it can see pictures."""
        way = self.language.where(model)
        if way.where == CLOUD and not self.chats.may_use(way.goal):
            raise Problem(t("Everything in this chat would be sent to “{name}”. Agree to that first.", name=way.name), status=409, code="agree")  # fmt: skip
        if model.startswith(SERVICE):
            return model.partition("/")[2] or way.name, True
        found = next((one for one in self.language.models() if one["id"] == model), None)
        if found is None:
            raise Problem(
                "This model is not there any more. Choose another one.", status=404, code="no_model"
            )
        return found["name"], found["sees"]

    def writing(self, call: Call) -> Reply:
        """All of an answer that is being written, for a page that has missed something."""
        return {"now": self.answers.state(call.number("id", 0))}

    def steps(self, call: Call) -> Reply:
        number = call.number("id", 0)
        return {"steps": self.chats.steps.of(number), "now": self.answers.state(number)}

    def decide(self, call: Call) -> Reply:
        """Allow or refuse what an agent wants to do. It goes on as soon as nothing waits any more."""
        message = call.data.get("id")
        with self.context.database.transaction():
            chat, ready = self.agent.decide(message, call.data.get("steps"))
            if ready:
                name, sees = self._check(self.chats.get(chat)["model"])
                self.chats.go_on(message)
        if ready:
            self._begin(chat, self.chats.message(message)["id"], name, sees)
        return self._told(chat)

    def forget_sites(self, call: Call) -> Reply:
        """Ask again about every website in this chat."""
        self.chats.steps.forget_sites(self.chats.get(call.data.get("id"))["id"])
        return {}

    def _stop(self, message: int) -> None:
        if job := self.answers.stop(message):
            self.context.stop_job(job)
        elif self.chats.message(message)["state"] == WAITING:
            self.chats.give_up(message)
            self.context.tell_pages({"message": message, "stage": "end"})

    def stop(self, call: Call) -> Reply:
        self._stop(call.number("id", 0))
        return {}

    # --- Files ---

    def attach(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        if any(file.kind != "image" and not has_words(file.name, file.kind) for file in files):
            raise Problem("Comics have no words that a model could read.")
        if len(files) > MAX_IN_MESSAGE:
            raise Problem(t("Attach up to {most} files to one question.", most=MAX_IN_MESSAGE))
        job = self.context.submit("attach", {"refs": [file.ref for file in files]}, title=t("Reading the files"), total=len(files))  # fmt: skip
        return {"job": job.snapshot()}

    def _run_attach(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        made = self.files.read(job, [self.context.inputs.open(ref) for ref in params["refs"]])
        return {"files": [ChatFiles.shown(row) for row in self.files.get(made)]}

    def picture(self, call: Call) -> Reply:
        return FileReply(self.files.path(call.params["id"]), "image/jpeg", immutable=True)

    def cards(self, call: Call) -> Reply:
        """Make cards of the questions and answers in a message. Without ``keeper``, only say how many there are."""
        row = self.chats.message(call.data.get("id"))
        cards = cards_in(row["text"])
        if not cards:
            raise Problem("There is nothing here that could become cards. Ask for a table with two columns: the question and the answer.")  # fmt: skip
        keeper = call.text("keeper", 40)
        if not keeper:
            return {"count": len(cards), "first": cards[0].front[:200]}
        kept = self.context.keep_cards(keeper, call.text("deck", 60).strip() or self.chats.get(row["chat"])["title"], cards)  # fmt: skip
        return {"added": kept.added, "changed": kept.changed, "same": kept.same + kept.own}

    # --- Folders and instructions ---

    def folder(self, call: Call) -> Reply:
        folder = call.data.get("id")
        if call.data.get("remove") is True:
            self.chats.remove_folder(folder)
        else:
            folder = self.chats.save_folder(folder, call.data.get("name"))
        return {**self._told(), "id": folder, "folders": self.chats.folders()}

    def prompt(self, call: Call) -> Reply:
        if call.data.get("remove") is True:
            self.chats.remove_prompt(call.data.get("id"))
        else:
            self.chats.save_prompt(call.data.get("id"), call.data.get("name"), call.data.get("text"))
        return {**self._told(), "prompts": self.chats.prompts()}

    def set_beginning(self, call: Call) -> Reply:
        """What every new chat begins with. The chats that exist already stay as they are."""
        self.chats.set_beginning(call.data.get("prompt"), call.data.get("preset", ""))
        return {"beginning": self.chats.beginning()}

    def set_view(self, call: Call) -> Reply:
        self.chats.set_view(call.data.get("view"))
        return {}

    # --- Models ---

    def _models(self) -> Reply:
        allowed = [one for one in self.language.models() if one["where"] == CLOUD]
        return {
            **self.language.state(), "offered": self.language.offered(),
            "services": [{"id": one["service"], "name": one["note"], "where": one["where"], "model": one["name"] if one["id"].partition("/")[2] else "",
                          "allowed": one["where"] != CLOUD or self.chats.may_use(self.language.where(one["id"]).goal)} for one in self.language.models() if one.get("service")],
            "clouds": len(allowed),
        }  # fmt: skip

    def service(self, call: Call) -> Reply:
        """The models of a service. This asks the service."""
        return {"models": self.language.of_service(call.text("id", 40))}

    def allow(self, call: Call) -> Reply:
        model = call.text("model", 300)
        self.chats.allow(self.language.where(model).goal, call.data.get("allowed") is True)
        return {}

    def fetch(self, call: Call) -> Reply:
        job = self.language.add(call.text("address", 2000), call.text("name", 200), call.text("eye", 200))
        return {"job": job.snapshot()}

    def set_up(self, call: Call) -> Reply:
        parts = call.data.get("parts")
        if not isinstance(parts, list) or any(not isinstance(one, str) for one in parts):
            raise Problem("Unknown program.")
        return {"job": self.language.set_up(parts).snapshot()}

    def forget(self, call: Call) -> Reply:
        self.language.remove(call.text("id", 100))
        return self._told()

    def rest(self, call: Call) -> Reply:
        """Free the memory of the computer and of the card, such as before a game."""
        if not self.language.end():
            raise Problem("A model is writing an answer at the moment. Stop it first.", status=409)
        self.context.tell_pages({"model": ""})
        return {}

    def power(self, call: Call) -> Reply:
        self.language.choose_power(call.data.get("mode"), call.data.get("share"), call.data.get("card"))
        return self._models()

    # --- For the rest of Veil ---

    def find_items(self, query: Query) -> Sequence[Found]:
        found = self.chats.page(query.words, None, 0)["chats"][: query.limit]
        people = [Found(one["name"], f"characters/{one['id']}", t("Character"), "drama") for one in self.characters.all() if query.fits(one["name"])]  # fmt: skip
        return best_first([*people, *(Found(row["title"], f"chat/{row['id']}", "", "message-circle") for row in found)], query)  # fmt: skip

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        begins = datetime.combine(first, datetime.min.time()).timestamp()
        ends = datetime.combine(last + timedelta(days=1), datetime.min.time()).timestamp()
        rows = self.context.database.read(
            "SELECT created FROM chat_messages WHERE role = 'assistant' AND state = 'done' AND created >= ? AND created < ?", begins, ends
        )  # fmt: skip
        return by_day(row["created"] for row in rows)
