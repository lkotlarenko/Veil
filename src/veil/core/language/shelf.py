# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The language models on this computer: those of the catalogue of Veil, and those that the owner found elsewhere."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veil.core.binaries import Binaries
from veil.core.binary_catalog import CHAT
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.job import DISK_RESERVE, UNFINISHED, Job
from veil.core.jobs import JobEngine
from veil.core.language import gguf, hub
from veil.core.language.work import KIND, OWNER
from veil.security.files import private_folder, write_private
from veil.security.outbound import OutboundClient

LIBRARY = "llama"
MAX_OWN = 50
MAX_ABOUT = 256 * 1024
KEEP_PARTS = 7 * 86400.0
_UNFINISHED = ".veil-"
_USELESS = "no_use"  # To try the same again would not help.
_ABOUT = "model.json"
_ID = re.compile(r"own-[0-9a-f]{16}")
GONE = N("This model is not there any more. Choose another one.")


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    note: str
    size: int
    files: tuple[Path, ...]  # Several only if a large model is cut into parts.
    eye: Path | None  # What looks at pictures.
    licence: str
    home: str
    own: bool  # Whether the owner found it, and not Veil.
    facts: gguf.Facts
    checked: bool = True  # Whether its checksum was known before the download.

    @property
    def sees(self) -> bool:
        return self.eye is not None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "note": self.note, "size": self.size, "sees": self.sees, "licence": self.licence,
            "home": self.home, "own": self.own, "remembers": self.facts.remembers, "checked": self.checked, "layers": self.facts.layers,
        }  # fmt: skip


class Shelf:
    """All methods may be called by any thread."""

    def __init__(self, folder: Path, binaries: Binaries, jobs: JobEngine, outbound: OutboundClient) -> None:
        self._folder = folder
        self._binaries = binaries
        self._jobs = jobs
        self._outbound = outbound
        self._lock = threading.Lock()
        self._facts: dict[tuple[str, int], gguf.Facts] = {}

    # --- What there is ---

    def all(self) -> list[Model]:
        """Every model that can answer now, the ones of Veil first."""
        return [*self._catalogued(), *self._found()]

    def find(self, model_id: str) -> Model:
        model = next((one for one in self.all() if one.id == model_id), None)
        if model is None:
            raise Problem(GONE, status=404, code="no_model")
        return model

    def _catalogued(self) -> list[Model]:
        found = []
        # Models that describe pictures can talk as well.
        for part in [*self._binaries.parts(LIBRARY, CHAT), *self._binaries.parts(LIBRARY)]:
            paths = self._binaries.places(part.id)
            try:
                size = sum(path.stat().st_size for path in paths)
            except OSError:
                continue
            eye = paths[-1] if len(paths) > 1 else None
            found.append(
                Model(part.id, part.name, part.purpose, size, tuple(paths[:1]), eye, part.licence, part.homepage, False, self._facts_of(paths[0]))
            )  # fmt: skip
        return found

    def _facts_of(self, path: Path) -> gguf.Facts:
        try:
            key = str(path), path.stat().st_mtime_ns
            if key not in self._facts:
                self._facts[key] = gguf.read(path)
            return self._facts[key]
        except (OSError, Problem):
            return gguf.Facts()

    def _found(self) -> list[Model]:
        if not self._folder.is_dir():
            return []
        models = (self._read(path) for path in self._folder.iterdir() if _ID.fullmatch(path.name))
        return sorted((model for model in models if model), key=lambda model: model.name.casefold())

    def _read(self, folder: Path) -> Model | None:
        try:
            about = folder / _ABOUT
            if about.stat().st_size > MAX_ABOUT:
                return None
            told = json.loads(about.read_text("utf-8"))
            files = [folder / Path(name).name for name in told["files"]]
            eye = folder / Path(told["eye"]).name if told["eye"] else None
            size = sum(path.stat().st_size for path in [*files, *([eye] if eye else [])])
            if size != told["size"]:
                return None  # Somebody changed it, or the disk has lost something.
            return Model(folder.name, str(told["name"]), str(told["quant"]), size, tuple(files), eye, str(told["licence"]),
                         str(told["home"]), True, self._facts_of(files[0]), bool(told["checked"]))  # fmt: skip
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def ready(self, model: Model) -> Model:
        """Make sure that the files are still the right ones, before a program reads them."""
        if not model.own:
            self._binaries.files(model.id, again=False)
        return model

    # --- Adding and removing. Only the owner does that. ---

    def look(self, address: str) -> hub.Page:
        return hub.look(self._outbound, address)

    def add(self, address: str, name: str, eye: str) -> Job:
        """Download a model in the background. ``eye`` is the part that sees pictures, or empty."""
        hub.understood(address)
        if len(self._found()) >= MAX_OWN:
            raise Problem(t("Veil keeps up to {most} models of your own. Remove one first.", most=MAX_OWN))
        params = {"address": address, "name": name[:200], "eye": eye[:200]}
        with self._lock:
            for job in self._jobs.all():
                if (job.addon, job.kind) == (OWNER, KIND) and job.state in UNFINISHED and job.title.endswith(f"“{name[:200]}”"):  # fmt: skip
                    return job  # A second click changes nothing.
            return self._jobs.submit(OWNER, KIND, params, title=t("Downloading “{name}”", name=name[:200]), total=1)  # fmt: skip

    def remove(self, model_id: str) -> None:
        if _ID.fullmatch(model_id):
            self.find(model_id)
            shutil.rmtree(self._folder / model_id)
        elif any(part.id == model_id for part in self._binaries.parts(LIBRARY, None)):
            self._binaries.remove(model_id)
        else:
            raise Problem(GONE, status=404, code="no_model")

    def clean_up(self) -> None:
        """Remove what was left behind by a download that nobody has tried again for a week."""
        if not self._folder.is_dir():
            return
        for path in self._folder.glob(f"{_UNFINISHED}*"):
            if path.stat().st_mtime < time.time() - KEEP_PARTS:
                shutil.rmtree(path, ignore_errors=True)

    def download(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        from veil.core.fetch import fetch_exactly

        asked = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:32]
        new = private_folder(private_folder(self._folder) / f"{_UNFINISHED}{asked}")
        plan = new / "plan.json"  # After a break or an error, it goes on with exactly the same files.
        try:
            if not plan.is_file():
                write_private(plan, json.dumps(self._plan(params)).encode())
            told = json.loads(plan.read_text("utf-8"))
            pieces = [(f"part-{number}.gguf", piece) for number, piece in enumerate(told["pieces"], 1)]
            eyes = [("eye.gguf", told["sees"])] if told["sees"] else []
            whole = sum(piece["size"] for _, piece in [*pieces, *eyes])
            there = sum(path.stat().st_size for path in new.glob("*.gguf"))
            if shutil.disk_usage(new).free < whole - there + DISK_RESERVE:
                raise Problem("There is not enough free disk space.", status=507)
            received = 0
            for file, piece in [*pieces, *eyes]:
                for count in fetch_exactly(job, self._outbound, piece["url"], new / file, name=told["name"], size=piece["size"],
                                           sha256=piece["sha256"] or None, allow=lambda _url: True, further=True):  # fmt: skip
                    received += count
                    job.progress(part=received / whole * 0.99, current=told["name"])
            self._examine(new, [file for file, _ in pieces], bool(eyes))
            about = {
                "name": told["name"], "quant": told["quant"], "licence": told["licence"], "home": told["home"], "size": whole,
                "files": [file for file, _ in pieces], "eye": "eye.gguf" if eyes else "", "checked": all(piece["sha256"] for _, piece in pieces),
            }  # fmt: skip
            write_private(new / _ABOUT, json.dumps(about).encode())
            plan.unlink()
            model_id = f"own-{secrets.token_hex(8)}"
            new.rename(self._folder / model_id)
            return {"model": model_id}
        except Problem as exc:
            if exc.code == _USELESS:
                shutil.rmtree(new, ignore_errors=True)
            raise
        finally:
            if job.cancelled:
                shutil.rmtree(new, ignore_errors=True)

    def _plan(self, params: dict[str, Any]) -> dict[str, Any]:
        page = self.look(params["address"])
        offers = {(one.name, one.sees): one for one in page.offers}
        chosen, eye = offers.get((params["name"], False)), offers.get((params["eye"], True))
        if chosen is None or (params["eye"] and eye is None):
            raise Problem("The page has changed. Look at it again, and choose a model.", status=409)
        return {
            "name": chosen.name, "quant": chosen.quant, "licence": page.licence, "home": page.home,
            "pieces": [piece.public() for piece in chosen.pieces], "sees": eye.pieces[0].public() if eye else None,
        }  # fmt: skip

    @staticmethod
    def _examine(folder: Path, files: list[str], sees: bool) -> None:
        facts = gguf.read(folder / files[0])
        if facts.sees or not facts.layers:
            raise Problem("This file is only a part of a model. Choose the model itself.", code=_USELESS)
        if facts.parts != len(files):
            raise Problem(
                "This model is cut into several files. Enter the address of its page instead.", code=_USELESS
            )
        if sees and not gguf.read(folder / "eye.gguf").sees:
            raise Problem(
                "The part for pictures does not fit. Choose another one, or go without.", code=_USELESS
            )
