# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The addresses and jobs for sounds in Notes: taking them, playing them, and writing down what is said."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from veil.addons.notes.sounds import MAX_SOUND, Sound, SoundStore
from veil.core.contract import AddonContext
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.job import UNFINISHED, Job, JobHandler
from veil.core.media.arriving import Arrivals
from veil.core.media.listening import Listening
from veil.core.media_types import AUDIO
from veil.core.routes import Call, FileReply, Receiver, Reply, Route
from veil.core.transcription import TIMEOUT
from veil.security.files import private_folder

MAX_BROUGHT = 20
KEEP_TIMEOUT = 1800.0
SOUND = "sound-"  # In front of the ids of sounds that other addons see.


class SoundDesk:
    """``share`` puts a sound among the shared texts, and ``changed`` tells the pages about something new."""

    def __init__(self, context: AddonContext, sounds: SoundStore, share: Callable[[str], None],
                 changed: Callable[[], None]) -> None:  # fmt: skip
        self.context, self.sounds = context, sounds
        self._share, self._changed = share, changed
        self.ffmpeg = Listening(context)
        self.arrivals = Arrivals(context.cache / "incoming-sounds", 2, most=MAX_SOUND)
        self._waiting = private_folder(context.cache / "waiting-sounds")
        for old in self._waiting.iterdir():
            old.unlink(missing_ok=True)
        self._lock = threading.Lock()
        self._owners: dict[str, str] = {}  # The job of each file that waits.
        self._writing: dict[str, str] = {}  # The job that writes down each sound.

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("POST", "sound", upload=self.receive),
            Route("POST", "bring-sounds", self.bring),
            Route("GET", "sound/{id}", self.sound),
            Route("GET", "speech", lambda call: self.context.transcriber.options()),
            Route("POST", "transcribe", self.transcribe),
            Route("GET", "heard", self.heard),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "sound": JobHandler(
                run=self._run_keep, timeout=KEEP_TIMEOUT, keep=600.0, max_bytes=4 * MAX_SOUND
            ),
            "transcribe": JobHandler(run=self._run_transcribe, timeout=TIMEOUT, keep=3600.0),
        }

    def shown(self, sound: Sound) -> dict[str, object]:
        address = f"/api/addons/notes/sound/{sound.id}"
        return {
            "id": sound.id, "name": sound.name, "file": sound.file_name, "size": sound.size, "seconds": sound.seconds,
            "heard": sound.heard, "full": address, "download": f"{address}?download=1", "job": self._job_of(sound.id),
        }  # fmt: skip

    def _job_of(self, sound_id: str) -> dict[str, Any] | None:
        """The unfinished job that writes down a sound, so that every device can follow it."""
        with self._lock:
            job_id = self._writing.get(sound_id)
        job = self.context.job(job_id) if job_id else None
        if job is None or job.state not in UNFINISHED:
            with self._lock:
                self._writing.pop(sound_id, None)
            return None
        return job.snapshot()

    # --- Taking sounds ---

    def _need_ffmpeg(self) -> None:
        if not self.ffmpeg.ready:
            raise Problem("Sounds in Notes need FFmpeg. Set it up first.", code="setup")

    def receive(self, call: Call, length: int) -> Receiver:
        """Take a recording or a file. A job makes a new version of it. With ``share``, every device sees it at once."""
        self._need_ffmpeg()
        self.sounds.check_room(length)
        name, share = call.text("name", 200), call.text("share", 1) == "1"
        return self.arrivals.receive(length, lambda path: self._wait(name, path, share))

    def _wait(self, name: str, path: Path, share: bool) -> dict[str, Any]:
        """Let the file wait for its job. A file whose job was stopped before it began is removed here, too."""
        with self._lock:
            for old, job_id in list(self._owners.items()):
                job = self.context.job(job_id)
                if job is None or job.state not in UNFINISHED:
                    (self._waiting / old).unlink(missing_ok=True)
                    del self._owners[old]
            token = secrets.token_hex(16)
            path.replace(self._waiting / token)
            try:
                job = self._submit({"file": token, "name": name, "share": share}, name)
            except BaseException:
                (self._waiting / token).unlink(missing_ok=True)
                raise
            self._owners[token] = job.id
        return {"job": job.snapshot()}

    def _submit(self, params: dict[str, Any], name: str) -> Job:
        return self.context.submit(
            "sound", params, title=t("Adding “{name}”", name=name[:60] or "Sound"), total=1
        )

    def bring(self, call: Call) -> Reply:
        """Take sounds of other addons."""
        self._need_ffmpeg()
        files = self.context.inputs.open_all(call.data.get("files"), ("audio",))
        if len(files) > MAX_BROUGHT:
            raise Problem(t("Choose up to {most} sounds at once.", most=MAX_BROUGHT))
        for file in files:
            if file.size > MAX_SOUND:
                raise Problem(
                    t("“{name}” is larger than {most} MB.", name=file.name, most=MAX_SOUND // 1000**2),
                    status=413,
                )
        self.sounds.check_room(sum(file.size for file in files))
        share = call.data.get("share") is True
        return {"jobs": [self._submit({"ref": file.ref, "name": file.name, "share": share}, file.name).snapshot() for file in files]}  # fmt: skip

    def _run_keep(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        waiting = self._waiting / params["file"] if "file" in params else None
        try:
            if waiting is not None:
                path = waiting
            else:
                (file,) = self.context.inputs.open_all([params["ref"]], ("audio",))
                path = file.path
            if not path.is_file():
                raise Problem("This sound is no longer available. Please send it again.")
            sound = self.sounds.add(
                job, self.ffmpeg, params["name"], path, lambda part: job.progress(part=part)
            )
        finally:
            if waiting is not None:
                waiting.unlink(missing_ok=True)
        if params["share"]:
            self._share(sound.id)
        return {"sound": self.shown(sound)}

    # --- Playing ---

    def sound(self, call: Call) -> Reply:
        sound = self.sounds.get(call.params["id"])
        name = sound.file_name if call.text("download", 1) else ""
        return FileReply(self.sounds.file(sound), AUDIO[sound.ending], download_name=name, immutable=True)

    # --- Writing down what is said ---

    def transcribe(self, call: Call) -> Reply:
        """Start it. A second click follows the first job."""
        sound = self.sounds.get(call.text("sound", 32))
        self.sounds.file(sound)
        self._need_ffmpeg()
        model, language = self.context.transcriber.check(call.data.get("model"), call.data.get("language"))
        if running := self._job_of(sound.id):
            return {"job": running}
        params = {"sound": sound.id, "model": model, "language": language}
        job = self.context.submit(
            "transcribe", params, title=t("Transcribing “{name}”", name=sound.name), total=1
        )
        with self._lock:
            self._writing[sound.id] = job.id
        self._changed()  # Other devices show how far it is.
        return {"job": job.snapshot()}

    def _run_transcribe(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        job.result = {"sound": params["sound"]}
        path = self.sounds.file(self.sounds.get(params["sound"]))
        found = self.ffmpeg.write_down(job, path, params["model"], params["language"])
        self.sounds.set_text(params["sound"], found.text)
        self._changed()
        return {"sound": params["sound"], "language": found.language}

    def heard(self, call: Call) -> Reply:
        """The text of a sound. It is only sent when somebody wants it."""
        return {"text": self.sounds.text(call.text("id", 32))}
