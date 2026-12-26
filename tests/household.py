# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A household for tests: the owner and two members, each with an own browser."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tests.helpers import Browser
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.space import Space


@dataclass
class Person:
    id: str
    browser: Browser
    password: str
    app: Application

    @property
    def space(self) -> Space:
        space = self.app.household.find(self.id)
        assert space is not None
        return space

    @property
    def gallery(self) -> GalleryAddon:
        gallery = self.space.addons.addons["gallery"]
        assert isinstance(gallery, GalleryAddon)
        return gallery

    def login(self) -> Browser:
        """Log in on another device."""
        browser = Browser(self.browser.port)
        reply = browser.post("/api/login", {"profile": self.id, "password": self.password})
        assert reply.status == 200, reply.body
        browser.csrf = reply.json["csrf"]
        return browser


def invite(app: Application, owner: Browser, name: str, colour: str = "blue") -> Person:
    """Do what the owner and a new member do: one makes the profile, the other one chooses a password."""
    reply = owner.post("/api/users/create", {"name": name, "colour": colour})
    assert reply.status == 200, reply.body
    said = reply.json["invitation"]
    person = Person(said["profile"]["id"], Browser(owner.port), f"the password of {name}", app)
    joined = person.browser.post(
        "/api/join", {"profile": person.id, "code": said["code"], "password": person.password}
    )
    assert joined.status == 200, joined.body
    person.browser.csrf = joined.json["csrf"]
    return person


def folder_id(owner: Browser, person: Person, path: Path, addon: str = "gallery") -> str:
    """The id under which the page of the owner knows a folder of an addon."""
    profiles = owner.get("/api/users").json["profiles"]
    folders = next(item for item in profiles if item["id"] == person.id)["folders"]
    return str(next(item["id"] for item in folders if (item["name"], item["addon"]) == (path.name, addon)))


def open_folders(owner: Browser, person: Person, folders: dict[Path, bool], addon: str = "gallery") -> None:
    """Open these folders for a member. The value says whether they may also change something there."""
    given: list[dict[str, Any]] = [
        {"addon": addon, "folder": folder_id(owner, person, path, addon), "change": change}
        for path, change in folders.items()
    ]
    reply = owner.post("/api/users/folders", {"id": person.id, "folders": given})
    assert reply.status == 200, reply.body
