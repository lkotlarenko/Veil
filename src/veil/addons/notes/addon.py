# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes: texts, pictures and sounds that go from one device to another at once, and notes that stay."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from veil.addons.notes.clips import MAX_CLIP, ClipStore
from veil.addons.notes.dates import written
from veil.addons.notes.given import SharedNotes
from veil.addons.notes.images import Image, ImageStore
from veil.addons.notes.sound_desk import SOUND, SoundDesk
from veil.addons.notes.sounds import SoundStore
from veil.addons.notes.store import MAX_BODY, NoteStore
from veil.addons.notes.texts import decode, line, without_files
from veil.addons.notes.tools import NoteTools
from veil.core.calendar_feeds import MAX_ITEMS, DatedItem
from veil.core.contract import AddonContext
from veil.core.database import Database
from veil.core.errors import Problem
from veil.core.figures import Details, Number
from veil.core.finding import Found, Query, best_first
from veil.core.glances import Glance
from veil.core.i18n import N, number_text, t
from veil.core.inputs import FilePage, OfferedFile
from veil.core.job import JobHandler
from veil.core.measures import by_day
from veil.core.media.animated import AnimatedPictures
from veil.core.media.arriving import Arrivals
from veil.core.media.pictures import picture_workers
from veil.core.media_types import EXTENSIONS
from veil.core.routes import Call, FileReply, Receiver, Reply, Route
from veil.security.files import private_folder, write_private

HOUR = 3600.0
KEEP: dict[str, float | None] = {N("Until I delete them"): None, N("1 hour"): HOUR, N("24 hours"): 24 * HOUR}
MAX_REQUEST = 6 * MAX_BODY + 20_000  # Some characters need six bytes in JSON.
MAX_FILE = 4 * MAX_BODY
MAX_REMOVED = 1000
MEMORY = 2 * 1024**3
MAX_BROUGHT = 20
MAX_SHOWN = 500  # Pictures of one note.
_PICTURE = "image-"  # In front of the ids of pictures that other addons see.
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class NotesAddon(SharedNotes, NoteTools):
    @classmethod
    def restored(cls, database: Database, storage: Path) -> None:
        """A shared picture without its file would show nothing. A note says that its picture is missing."""
        for store, folder in ((ImageStore, "images"), (SoundStore, "sounds")):
            word, files = store.word, store.table
            for row in database.read(f"SELECT id FROM {files}"):  # noqa: S608 - fixed name
                if not (storage / folder / str(row["id"])).is_dir():
                    database.write(f"DELETE FROM {files} WHERE id = ?", row["id"])  # noqa: S608 - fixed name
            for table in ("notes_clips", store.links):
                database.write(
                    f"DELETE FROM {table} WHERE {word} != '' AND {word} NOT IN (SELECT id FROM {files})"  # noqa: S608 - fixed names
                )

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.workers = picture_workers(1, MEMORY)
        self.arrivals = Arrivals(context.cache / "incoming")
        self.animated = AnimatedPictures()
        self.images = ImageStore(context.database, context.storage / "images", self.workers, self.animated)
        self.sounds = SoundStore(context.database, context.storage / "sounds")
        self.notes = NoteStore(context.database, context.tell_pages, (self.images, self.sounds))
        self.clips = ClipStore(
            context.database,
            lambda: KEEP[context.settings.get("keep")],
            context.tell_pages,
            self._released,
            context.wake_at,
        )
        self.sound_desk = SoundDesk(context, self.sounds, self.clips.add_sound, context.tell_pages)
        context.settings.on_change.append(lambda name: self.clips.keep_changed())
        for old in self._offered.iterdir():  # Copies for other addons, from the last time.
            old.unlink(missing_ok=True)

    def _released(self, files: Iterable[str]) -> None:
        """Entries with these pictures and sounds were deleted."""
        files = list(files)
        self.images.released(files)
        self.sounds.released(files)

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return self.sound_desk.job_handlers

    @property
    def _offered(self) -> Path:
        return private_folder(self.context.cache / "offered")

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "list", self.list),
            Route("GET", "note", lambda call: self._opened(self.notes.get(call.number("id", -1)))),
            Route("POST", "save", self.save, max_body=MAX_REQUEST),
            Route("POST", "remove", self.remove),
            Route("POST", "import", self.bring_in),
            Route("GET", "clips", lambda call: self._clips()),
            Route("POST", "share", self.share, max_body=6 * MAX_CLIP + 1000),
            Route("POST", "pin", self.pin),
            Route("POST", "unshare", self.unshare),
            Route("POST", "picture", upload=self.receive),
            Route("POST", "bring-pictures", self.bring_pictures),
            Route("GET", "picture/{id}", self.picture),
            *self.sound_desk.routes,
        )

    def time_has_come(self) -> None:
        self.clips.time_has_come()

    def close(self) -> None:
        self.clips.close()
        self.workers.close()
        self.animated.close()

    def measured(self, measure: str, first: date, last: date) -> Mapping[date, float]:
        column = "created" if measure == "new" else "changed"
        return by_day(self.context.database.read(
            f"SELECT day, COUNT(*) AS n FROM (SELECT date({column}, 'unixepoch', 'localtime') AS day FROM notes_notes) WHERE day BETWEEN ? AND ? GROUP BY day",  # noqa: S608
            first.isoformat(), last.isoformat(),
        ))  # fmt: skip

    def insight(self, first: date, last: date) -> Details:
        found = self.context.database.read(
            "SELECT (SELECT COUNT(*) FROM notes_notes) AS notes, (SELECT COUNT(*) FROM notes_clips) AS clips,"
            " (SELECT COUNT(*) FROM notes_images) AS images, (SELECT COUNT(*) FROM notes_sounds) AS sounds"
        )[0]
        names = (
            (t("Total notes"), "notes"),
            (t("Shared texts"), "clips"),
            (t("Pictures"), "images"),
            (t("Sounds"), "sounds"),
        )
        return Details([Number(label, number_text(found[name])) for label, name in names])

    def glance(self, name: str) -> Glance | None:
        """The newest pinned text or note."""
        clip = self.clips.newest_pinned()
        notes = self.notes.find("", "", "", 0, 1)["notes"]
        note = notes[0] if notes and notes[0]["pinned"] else None
        if note and (clip is None or note["changed"] > clip[1]):
            title = note["title"] or note["excerpt"] or t("A note")
            return Glance(title, note["excerpt"] if note["title"] else "", f"note/{note['id']}")
        return Glance(clip[0], t("Pinned for all your devices")) if clip else None

    def dated_items(self, feed: str, first: date, last: date) -> Sequence[DatedItem]:
        found = []
        for note in self.notes.with_days(first, last):
            for item in written(note["title"], note["body"]):
                if item.task != (feed == "tasks") or not first <= item.day <= last:
                    continue
                title = line(note["title"], 100) or t("Note")
                found.append(DatedItem(item.text or title, item.day, item.time, text=title if item.text and item.text != title else "", path=f"note/{note['id']}",
                                       icon="list-checks" if item.task else "notebook-pen", done=item.done))  # fmt: skip
                if len(found) > MAX_ITEMS:  # There is more, and the calendar says so.
                    return found
        return found

    def find_items(self, query: Query) -> Sequence[Found]:
        """Notes first, and then what is shared with all devices."""
        rows = self.notes.find(" ".join(query.words), "", "", 0, query.limit)["notes"]
        notes = [
            Found(row["title"] or row["excerpt"] or t("Empty note"), f"note/{row['id']}", row["excerpt"] if row["title"] else row["folder"])
            for row in rows
        ]  # fmt: skip
        clips = [
            Found(clip["text"][:400], f"clip/{clip['id']}", t("On all your devices"), "clipboard")
            for clip in self.clips.public()
            if clip["text"] and query.fits(clip["text"])
        ]
        return [*best_first(notes, query), *clips]

    # --- Notes ---

    def list(self, call: Call) -> Reply:
        found = self.notes.find(
            call.text("search", 200), call.text("folder", 100), call.text("tag", 100), call.number("start", 0)
        )
        return {**found, **self.notes.groups()}

    def save(self, call: Call) -> Reply:
        return self._opened(self.notes.save(call.data))

    def _opened(self, note: dict[str, Any]) -> Reply:
        """A note and what its pictures and sounds are called. One that is missing is not on the list."""
        images = [self.images.find(image) for image in sorted(self.images.shown_in(note["body"]))[:MAX_SHOWN]]
        sounds = [self.sounds.find(sound) for sound in sorted(self.sounds.shown_in(note["body"]))[:MAX_SHOWN]]
        about = {
            "pictures": [self._shown(image) for image in images if image],
            "sounds": [self.sound_desk.shown(sound) for sound in sounds if sound],
        }
        return {"note": {**note, **about}}

    def remove(self, call: Call) -> Reply:
        ids = call.data.get("ids")
        if not isinstance(ids, list) or not 0 < len(ids) <= MAX_REMOVED:
            raise Problem("Choose at least one note.")
        self.notes.remove(ids)
        for old in self._offered.iterdir():
            old.unlink(missing_ok=True)
        return {}

    def bring_in(self, call: Call) -> Reply:
        """Make a note from a text file."""
        (file,) = self.context.inputs.open_all([call.text("file", 200)], ("text",))
        return {"note": self._written(file.name, file.path)}

    def _written(self, name: str, path: Path) -> dict[str, Any]:
        if path.stat().st_size > MAX_FILE:
            raise Problem(
                t(
                    "This file is too large. A note can have up to {most} characters.",
                    most=number_text(MAX_BODY),
                ),
                status=413,
            )
        return self.notes.save({"title": Path(name).stem, "body": decode(path.read_bytes())})

    def keep_file(self, name: str, path: Path) -> str:
        """Another addon made a text. It becomes a note."""
        note = self._written(name, path)
        return str(note["title"] or t("Note"))

    # --- Shared texts ---

    def _clips(self) -> dict[str, object]:
        clips = []
        for clip in self.clips.public():
            image = self.images.find(clip["image"]) if clip["image"] else None
            sound = self.sounds.find(clip["sound"]) if clip["sound"] else None
            if (clip["image"] and image is None) or (clip["sound"] and sound is None):
                continue
            about = {"image": image and self._shown(image), "sound": sound and self.sound_desk.shown(sound)}
            clips.append({**clip, **about})
        return {"clips": clips, "keep": self.context.settings.get("keep")}

    def share(self, call: Call) -> Reply:
        text = call.data.get("text")
        if not isinstance(text, str):
            raise Problem("There is no text yet.")
        self.clips.add(text)
        return self._clips()

    def pin(self, call: Call) -> Reply:
        self.clips.pin(call.number("id", -1), call.data.get("pinned") is True)
        return self._clips()

    def unshare(self, call: Call) -> Reply:
        self.clips.remove(None if call.data.get("all") is True else call.number("id", -1))
        return self._clips()

    # --- Pictures ---

    def _shown(self, image: Image) -> dict[str, object]:
        address = f"/api/addons/{self.id}/picture/{image.id}"
        return {
            "id": image.id, "name": image.name, "file": image.file_name, "size": image.size, "width": image.width,
            "height": image.height, "full": address, "small": f"{address}?small=1", "download": f"{address}?download=1", "moving": image.moving,
        }  # fmt: skip

    def _keep(self, name: str, path: Path, share: bool) -> dict[str, object]:
        image = self.images.add(name, path)
        if share:
            self.clips.add_image(image.id)
        return self._shown(image)

    def receive(self, call: Call, length: int) -> Receiver:
        """Take a picture for a note. With ``share``, every device sees it at once."""
        name, share = call.text("name", 200), call.text("share", 1) == "1"
        return self.arrivals.receive(length, lambda path: {"picture": self._keep(name, path, share)})

    def bring_pictures(self, call: Call) -> Reply:
        """Take pictures of other addons."""
        files = self.context.inputs.open_all(call.data.get("files"), ("image",))
        share = call.data.get("share") is True
        if len(files) > MAX_BROUGHT:
            raise Problem(t("Choose up to {most} pictures at once.", most=MAX_BROUGHT))
        for file in files:
            self.arrivals.check_room(file.size)
        return {"pictures": [self._keep(file.name, file.path, share) for file in files]}

    def picture(self, call: Call) -> Reply:
        image = self.images.get(call.params["id"])
        if call.text("small", 1):
            return FileReply(self.images.file(image, small=True), "image/webp", immutable=True)
        name = image.file_name if call.text("download", 1) else ""
        return FileReply(
            self.images.file(image), EXTENSIONS[image.ending], download_name=name, immutable=True
        )

    # --- Other addons ---

    def find_files(self, search: str, kinds: Sequence[str], start: int, limit: int) -> FilePage:
        """Notes first, then the pictures and the sounds."""
        items: list[dict[str, Any]] = []
        total = 0
        if "text" in kinds:
            found = self.notes.find(search, "", "", start, limit)
            total = found["total"]
            items = [
                {"id": str(note["id"]), "name": _file_name(note["title"] or note["excerpt"]), "kind": "text", "size": note["size"], "thumb": ""}
                for note in found["notes"]
            ]  # fmt: skip
        if "image" in kinds:
            images, count = self.images.search(search, max(0, start - total), limit - len(items))
            items += [
                {"id": f"{_PICTURE}{image.id}", "name": image.file_name, "kind": "image", "size": image.size, "thumb": self._shown(image)["small"]}
                for image in images
            ]  # fmt: skip
            total += count
        if "audio" in kinds:
            sounds, count = self.sounds.search(search, max(0, start - total), limit - len(items))
            items += [
                {"id": f"{SOUND}{sound.id}", "name": sound.file_name, "kind": "audio", "size": sound.size, "thumb": ""}
                for sound in sounds
            ]  # fmt: skip
            total += count
        return FilePage(items, total)

    def locate_file(self, item_id: str) -> OfferedFile | None:
        """Write a copy of the note for the other addon. Only the newest one of each note is kept."""
        if item_id.startswith(_PICTURE):
            image = self.images.find(item_id.removeprefix(_PICTURE))
            return OfferedFile(self.images.file(image), image.file_name) if image else None
        if item_id.startswith(SOUND):
            sound = self.sounds.find(item_id.removeprefix(SOUND))
            return OfferedFile(self.sounds.file(sound), sound.file_name) if sound else None
        if not item_id.isascii() or not item_id.isdigit() or len(item_id) > 15:
            return None
        try:
            note = self.notes.get(int(item_id))
        except Problem:
            return None
        path = self._offered / f"{note['id']}-{note['version']}.md"
        if not path.is_file():
            for old in self._offered.glob(f"{note['id']}-*.md"):
                old.unlink(missing_ok=True)
            write_private(path, without_files(note["body"]).encode())
        return OfferedFile(path, _file_name(note["title"] or line(note["body"][:200], 60)))


def _file_name(title: str) -> str:
    return f"{line(_UNSAFE.sub(' ', title), 80).strip(' .') or t('Note')}.md"
