# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Characters: what the page asks for, taking over and giving away cards, and sharing them inside the household."""

from __future__ import annotations

import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from veil.addons.chat import charcards
from veil.addons.chat.about import AboutChat
from veil.addons.chat.characters import Characters
from veil.addons.chat.files import KINDS, MEMORY, ChatFiles, Readers
from veil.addons.chat.store import ChatStore
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import many, t
from veil.core.inputs import OfferedFile
from veil.core.job import Job, JobHandler
from veil.core.language.center import Language
from veil.core.media.pictures import PictureOptions, picture_workers, write_picture
from veil.core.routes import Call, FileReply, Reply, Route
from veil.core.sharing import Parcel, SharedFile, SharedItem
from veil.core.zipping import safe_name

MAX_BODY = 2 * 1024**2
PORTRAIT, CARD = "portrait", "card"


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else 0


class WithCharacters(AboutChat, Addon):
    characters: Characters
    chats: ChatStore
    files: ChatFiles

    @property
    def language(self) -> Language:
        return self.context.language

    def _told(self, chat: object = None) -> dict[str, Any]:
        raise NotImplementedError

    @property
    def character_routes(self) -> Sequence[Route]:
        return (
            Route("GET", "characters", lambda call: self._everybody()),
            Route("GET", "character", lambda call: {"character": self.characters.get(call.number("id", 0))}),
            Route("POST", "character", self.save_character, MAX_BODY),
            Route("POST", "character/do", self.change_character),
            Route("POST", "character/begin", self.begin),
            Route("POST", "character/import", self.import_cards),
            Route("POST", "character/export", self.export_card),
            Route("POST", "persona", self.persona, MAX_BODY),
            Route("GET", "portrait/{id}", self.portrait),
        )

    @property
    def character_jobs(self) -> dict[str, JobHandler]:
        return {
            "import": JobHandler(self._run_import, timeout=1800.0, keep=600.0, aside=True),
            "export": JobHandler(self._run_export, timeout=300.0, keep=3600.0, aside=True),
        }

    def _everybody(self) -> dict[str, Any]:
        return {"characters": self.characters.all(), "personas": self.characters.personas()}

    def _tell(self) -> dict[str, Any]:
        self.context.tell_pages({"chats": True, "characters": True})
        return self._everybody()

    def save_character(self, call: Call) -> Reply:
        """``portrait`` is a picture that was attached before. Empty takes the old one away, and without it, nothing changes."""
        picture: bytes | None = None
        if "portrait" in call.data:
            chosen = call.data["portrait"]
            picture = self.files.path(chosen).read_bytes() if chosen else b""
        number = self.characters.save(call.data, picture)
        return {**self._tell(), "id": number}

    def change_character(self, call: Call) -> Reply:
        character, does = call.data.get("id"), call.data.get("do")
        if does == "copy":
            character = self.characters.copy(character)
        elif does in ("pin", "unpin"):
            self.characters.pin(character, does == "pin")
        elif does == "remove":
            self.characters.remove(character)
        else:
            raise Problem("Veil could not read this choice.")
        return {**self._tell(), "id": character}

    def begin(self, call: Call) -> Reply:
        """Open a new chat with a character. It says the first words."""
        found, greetings = self.characters.begins(call.data.get("id"))
        known = {one["id"] for one in self.language.models() if not one["id"].endswith("/")}
        usual = call.text("model", 300) or self.chats.usual_model()
        model = found["model"] if found["model"] in known or "/" in found["model"] else usual
        return self._told(self.chats.begin(found, greetings, model, time.time()))

    def persona(self, call: Call) -> Reply:
        does = call.data.get("do")
        if does == "choose":
            self.characters.choose_persona(call.data.get("id"))
        elif does == "remove":
            self.characters.remove_persona(call.data.get("id"))
        else:
            self.characters.save_persona(call.data)
        return self._everybody()

    def portrait(self, call: Call) -> Reply:
        return FileReply(self.characters.portrait(call.params["id"]), "image/jpeg", immutable=True)

    # --- Cards ---

    def import_cards(self, call: Call) -> Reply:
        files = self.context.inputs.open_all(call.data.get("files"), KINDS)
        job = self.context.submit("import", {"refs": [file.ref for file in files]}, title=t("Adding characters"), total=len(files))  # fmt: skip
        return {"job": job.snapshot()}

    def _run_import(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        made: list[int] = []
        problems: list[str] = []
        with Readers() as readers:
            for number, ref in enumerate(params["refs"]):
                file = self.context.inputs.open(ref)
                job.check()
                job.progress(done=number, current=file.name)
                try:
                    if file.size > charcards.MAX_FILE:
                        raise Problem(charcards.LARGE, status=413)
                    data = file.path.read_bytes()
                    card = charcards.read(data)
                    picture = readers.read(job, file)[2] if charcards.is_picture(data) else None
                    made.append(self.characters.save({name: getattr(card, name) for name in card.__dataclass_fields__}, picture))  # fmt: skip
                except Problem as problem:
                    problems.append(f"{file.name}: {t(str(problem))}")
        job.progress(done=len(params["refs"]))
        if not made:
            raise Problem(problems[0])
        self._tell()
        return {"ids": made, "problems": problems[:20], "text": many(len(made), "{n} character is ready.", "{n} characters are ready.")}  # fmt: skip

    def export_card(self, call: Call) -> Reply:
        character = self.characters.get(call.data.get("id"))
        params = {"id": character["id"], "json": call.data.get("format") == "json"}
        return {"job": self.context.submit("export", params, title=t("Card of {name}", name=character["name"])).snapshot()}  # fmt: skip

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        data = self._card_of(job, params["id"], params["json"])
        name = f"{safe_name(self.characters.card(params['id']).name, CARD)}.{'json' if params['json'] else 'png'}"
        job.check(len(data))
        (job.folder / name).write_bytes(data)
        job.file = name
        return {}

    def _card_of(self, job: Job, character: int, plain: bool) -> bytes:
        card = self.characters.card(character)
        if plain:
            return charcards.to_json(card)
        picture = self.characters.picture_of(character)
        if picture is None:
            raise Problem("A card as a picture needs a portrait. Add one, or choose the card as text.")
        workers = picture_workers(1, MEMORY)
        try:
            return charcards.to_png(card, write_picture(workers, picture, PictureOptions("png", 90, keep_details=False), job))  # fmt: skip
        finally:
            workers.close()

    # --- Sharing ---

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        try:
            found = self.characters.get(_number(item))
        except Problem:
            return None
        picture = self.characters.picture_of(found["id"])
        files = [SharedFile(PORTRAIT, f"{safe_name(found['name'], PORTRAIT)}.jpg", "image", picture.stat().st_size, small=True)] if picture else []  # fmt: skip
        return SharedItem(found["name"], mark=self.characters.mark(found["id"]), detail=found["tagline"], text=found["personality"], files=files)  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        picture = self.characters.picture_of(_number(item))
        return OfferedFile(picture, "portrait.jpg") if picture and file_id == PORTRAIT else None  # fmt: skip

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        path = job.folder / "card.json"
        path.write_bytes(self._card_of(job, _number(item), True))
        files = {CARD: path}
        if picture := self.characters.picture_of(_number(item)):
            files[PORTRAIT] = Path(shutil.copyfile(picture, job.folder / "portrait.jpg"))
        return Parcel(files=files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        card = charcards.read(parcel.files[CARD].read_bytes())
        picture = parcel.files[PORTRAIT].read_bytes() if PORTRAIT in parcel.files else None
        number = self.characters.save({name: getattr(card, name) for name in card.__dataclass_fields__}, picture)  # fmt: skip
        self._tell()
        return f"characters/{number}"
