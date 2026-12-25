# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes that people share with each other. What the giver sorts them by, such as folders and tags, stays with the giver."""

from __future__ import annotations

import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from veil.addons.notes.about import AboutNotes
from veil.addons.notes.images import ImageStore
from veil.addons.notes.sounds import SoundStore
from veil.addons.notes.store import MAX_BODY, MAX_TITLE, NoteStore
from veil.core.contract import Addon
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.inputs import OfferedFile
from veil.core.jobs import Job
from veil.core.sharing import MAX_LISTED, Parcel, SharedField, SharedFile, SharedItem

_OWN = re.compile(r"\]\((image|sound):([0-9a-f]{32})\)")


def _number(item: str) -> int:
    return int(item) if item.isascii() and item.isdigit() and len(item) < 16 else -1


class SharedNotes(AboutNotes, Addon):
    notes: NoteStore
    images: ImageStore
    sounds: SoundStore

    def shared_item(self, kind: str, item: str) -> SharedItem | None:
        try:
            note = self.notes.get(_number(item))
        except Problem:
            return None
        images = [
            self.images.find(image) for image in sorted(self.images.shown_in(note["body"]))[:MAX_LISTED]
        ]
        sounds = [
            self.sounds.find(sound) for sound in sorted(self.sounds.shown_in(note["body"]))[:MAX_LISTED]
        ]
        files = [SharedFile(image.id, image.file_name, "image", image.size, small=True, inside=True) for image in images if image]  # fmt: skip
        files += [SharedFile(sound.id, sound.file_name, "audio", sound.size, inside=True) for sound in sounds if sound]  # fmt: skip
        return SharedItem(
            note["title"] or t("Note"), mark=str(note["created"]), text=note["body"], files=files, version=str(note["version"]),
            fields=(SharedField("title", t("Title"), note["title"], most=MAX_TITLE), SharedField("body", t("Text"), note["body"], "long", MAX_BODY)),
        )  # fmt: skip

    def shared_file(self, kind: str, item: str, file_id: str, *, small: bool) -> OfferedFile | None:
        if image := self.images.find(file_id):
            return OfferedFile(self.images.file(image, small), "small.webp" if small else image.file_name)
        sound = self.sounds.find(file_id)
        return OfferedFile(self.sounds.file(sound), sound.file_name) if sound else None

    def change_shared(self, kind: str, item: str, values: Mapping[str, Any], version: str) -> None:
        self.notes.save({"id": _number(item), "version": _number(version), **values})

    def pack_shared(self, job: Job, kind: str, item: str) -> Parcel:
        note = self.notes.get(_number(item))
        files: dict[str, Path] = {}
        sounds: dict[str, Any] = {}

        def pack(name: str, source: Path) -> None:
            job.check(source.stat().st_size)
            files[name] = Path(shutil.copyfile(source, job.folder / f"{name}{source.suffix}"))

        for image in filter(None, map(self.images.find, sorted(self.images.shown_in(note["body"])))):
            pack(image.id, self.images.file(image))
        for sound in filter(None, map(self.sounds.find, sorted(self.sounds.shown_in(note["body"])))):
            pack(sound.id, self.sounds.file(sound))
            sounds[sound.id] = {"name": sound.name, "seconds": sound.seconds, "text": self.sounds.text(sound.id) if sound.heard else None}  # fmt: skip
        return Parcel({"title": note["title"], "body": note["body"], "sounds": sounds}, files)

    def unpack_shared(self, job: Job, parcel: Parcel) -> str:
        """The pictures and sounds get new names, because those of the giver mean nothing here."""
        new: dict[str, str] = {}
        for old, path in parcel.files.items():
            job.check()
            if sound := parcel.data["sounds"].get(old):
                kept = self.sounds.keep(job, sound["name"], path, path.suffix, sound["seconds"])
                if sound["text"] is not None:
                    self.sounds.set_text(kept.id, sound["text"])
                new[old] = kept.id
            else:
                new[old] = self.images.add(_name_in(parcel.data["body"], old), path).id
        body = _OWN.sub(lambda found: f"]({found[1]}:{new.get(found[2], found[2])})", parcel.data["body"])
        return f"note/{self.notes.save({'title': parcel.data['title'], 'body': body})['id']}"


def _name_in(body: str, image: str) -> str:
    """How a picture is called in the text that shows it."""
    found = re.search(rf"!\[([^\]\n]{{0,200}})\]\(image:{image}\)", body)
    return found[1] if found and found[1] else "Picture"
