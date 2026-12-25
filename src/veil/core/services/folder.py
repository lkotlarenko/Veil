# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The folder that one part of Veil has at a service. Nobody can leave it.

A small file marks the folder as Veil's own. Without this mark, Veil does not touch a folder that has something in it.
"""

from __future__ import annotations

import io
import json
import re
import threading
from collections.abc import Iterator
from typing import BinaryIO

from veil.core.i18n import t
from veil.core.services.base import Download, Entry, ServiceProblem, StorageService, Tell

MARK = "veil-marker.json"
MAX_MARK = 1000
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")


class ScopedFolder:
    """Files below ``<folder of the owner>/<path>``. Names are letters, numbers, dots, dashes and underscores.

    With ``owner``, the folder belongs to one installation of Veil only. Others are told so.
    """

    def __init__(self, service: StorageService, base: str, path: str, owner: str = "") -> None:
        if not _NAME.fullmatch(path):
            raise ValueError("Not a name for a folder of Veil.")
        self._service = service
        self.path = f"{base}/{path}" if base else path
        self._purpose = path
        self._owner = owner
        self._checked = False
        self._lock = threading.Lock()

    def _key(self, name: str) -> str:
        if not _NAME.fullmatch(name) or name == MARK or ".." in name:
            raise ServiceProblem("This file does not belong to Veil.", status=404)
        return f"{self.path}/{name}"

    def _check_mark(self, create: bool) -> bool:
        """Return whether the folder is there. Refuse one that belongs to somebody else."""
        with self._lock:
            if self._checked:
                return True
            mark = f"{self.path}/{MARK}"
            if (found := self._service.stat(mark)) is not None:
                with self._service.download_stream(mark) as download:
                    data = b""
                    while (piece := download.read(MAX_MARK)) and len(data) <= MAX_MARK:
                        data += piece
                try:
                    said = json.loads(data) if 0 < found.size <= MAX_MARK else None
                except ValueError:
                    said = None
                if not isinstance(said, dict) or said.get("veil") != self._purpose:
                    raise ServiceProblem(t("The folder “{path}” does not belong to Veil. Choose another folder for this service.", path=self.path))  # fmt: skip
                if self._owner and said.get("owner") != self._owner:
                    raise ServiceProblem(t("Another Veil uses the folder “{path}”. Choose another folder for this service.", path=self.path))  # fmt: skip
                self._checked = True
                return True
            if next(self._service.list(self.path, 1), None) is not None:
                raise ServiceProblem(t("The folder “{path}” has files that are not from Veil. Choose another folder for this service.", path=self.path))  # fmt: skip
            if not create:
                return False
            text = json.dumps({"veil": self._purpose, "owner": self._owner, "about": "Veil keeps its files here. Please do not change them."}).encode()  # fmt: skip
            self._service.upload_stream(mark, io.BytesIO(text), len(text), lambda count: None)
            self._checked = True
            return True

    def prepare(self) -> None:
        """Make the folder if needed, and check that Veil may use it."""
        self._check_mark(create=True)

    def list(self) -> Iterator[Entry]:
        if self._check_mark(create=False):
            for entry in self._service.list(self.path):
                if _NAME.fullmatch(entry.name) and entry.name != MARK:
                    yield entry

    def stat(self, name: str) -> Entry | None:
        key = self._key(name)
        return self._service.stat(key) if self._check_mark(create=False) else None

    def upload(self, name: str, source: BinaryIO, size: int, tell: Tell = lambda count: None) -> None:
        """Store a file and look whether all of it is there."""
        key = self._key(name)
        self._check_mark(create=True)
        self._service.upload_stream(key, source, size, tell)
        found = self._service.stat(key)
        if found is None or found.size != size:
            raise ServiceProblem("The file did not arrive completely.", later=True)

    def download(self, name: str, start: int = 0, end: int | None = None) -> Download:
        key = self._key(name)
        if not self._check_mark(create=False):
            raise ServiceProblem("The file is no longer at the service.", status=404, code="missing")
        return self._service.download_stream(key, start, end)

    def delete(self, name: str) -> None:
        key = self._key(name)
        if self._check_mark(create=False):
            self._service.delete(key)

    def usage(self) -> int:
        return sum(entry.size for entry in self.list())
