# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Example addons by other people, and a repository that offers them. Nothing here comes from the internet."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Mapping
from typing import Any

from tests.helpers import Answer, Browser, FakeWeb, finish
from veil.app import Application

SITE = "addons.example"
INDEX = f"https://{SITE}/addons.json"
PAGE = """export default host => ({ show(path) {
  host.fill(host.root, host.h('h1', { tabIndex: -1 }, 'Hello from outside'), host.h('p', { id: 'path' }, path)); } });"""


def manifest(**changes: Any) -> dict[str, Any]:
    return {
        "sdk_version": 1, "id": "hello", "name": "Hello", "version": "1.0.0", "author": "Somebody", "license": "MIT",
        "description": "Says hello.", "icon": "star", "category": "more", "permissions": {}, **changes,
    }  # fmt: skip


def package(
    about: Mapping[str, Any], files: Mapping[str, str | bytes] | None = None, page: str = PAGE
) -> bytes:
    """Pack an addon. ``files`` come on top of its page and its description."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in {
            "veil-addon.json": json.dumps(about), "ui/index.js": page, **(files or {})
        }.items():  # fmt: skip
            archive.writestr(name, content)
    return data.getvalue()


def entry(about: Mapping[str, Any], data: bytes, **changes: Any) -> dict[str, Any]:
    address = f"{about['id']}-{about['version']}.veiladdon"
    return {**about, "package": address, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), **changes}  # fmt: skip


class Repository:
    """A website with addons."""

    def __init__(self, web: FakeWeb) -> None:
        self.web = web
        self.entries: dict[str, dict[str, Any]] = {}

    def offer(
        self, about: dict[str, Any], files: Mapping[str, str | bytes] | None = None, *, page: str = PAGE,
        data: bytes | None = None, **changes: Any,
    ) -> None:  # fmt: skip
        """Offer an addon, or a new version of one. ``changes`` make its entry in the list wrong."""
        data = package(about, files, page) if data is None else data
        self.entries[about["id"]] = entry(about, data, **changes)
        self.web.pages[f"{SITE}/{about['id']}-{about['version']}.veiladdon"] = Answer(body=data)
        self.publish()

    def publish(self) -> None:
        index = {"veil_addons": 1, "name": "Example addons", "addons": list(self.entries.values())}
        self.web.pages[f"{SITE}/addons.json"] = Answer(body=json.dumps(index).encode())


def allow(veil: Application) -> None:
    veil.community.allow(True)


def install(veil: Application, addon_id: str = "hello") -> str:
    """Do what a click on the button does. Return the id of the addon in Veil, or fail with the reason."""
    if INDEX not in [item["url"] for item in veil.community.repositories()]:
        veil.community.add_repository(INDEX)
    offers = veil.community.offers(fresh=True)["offers"]
    offer = next(item for item in offers if item["id"] == f"x-{addon_id}")
    job = finish(veil.jobs, veil.community.install(INDEX, offer["id"], offer["sha256"]).id)
    assert job.state == "succeeded", job.error
    return str(job.result["addon"])


def ask(browser: Browser, addon_id: str, path: str, **data: Any) -> dict[str, Any]:
    """Do what the page around the frame does."""
    return browser.post(f"/api/addons/{addon_id}/{path}", data).json
