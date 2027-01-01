# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addon Creator: make real addons for Veil by arranging them, or as code, and switch between both at any time.

Nothing of a project ever runs in here. To try one, the workshop of Veil starts it like any addon by somebody else.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath
from typing import Any

from veil.addons.creator.about import AboutCreator
from veil.addons.creator.blueprints import BLUEPRINTS
from veil.addons.creator.design import ACTIONS, SHAPES, check_design, flaws, read_design, texts_of
from veil.addons.creator.starts import STARTS, design_for, icon_of
from veil.addons.creator.store import Files, Projects, check_path
from veil.addons.creator.weaving import (
    BUILDER,
    DESIGN,
    LOOKS,
    described_texts,
    description,
    first_files,
    locale_files,
    needs,
    own_words,
    read_words,
    weave,
    write_description,
    write_words,
)
from veil.core.community.tables import MAX_PACKAGE, MAX_UNPACKED
from veil.core.community.workshop import known_languages
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.manifest import CATEGORIES, FILE, needed_version
from veil.core.media_types import ADDON
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route

ENDINGS = (".js", ".mjs", ".css", ".json", ".sql", ".md", ".txt", ".svg", ".html")
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".svg")
MAX_PICTURE = 5 * 1024**2
# What the page with the description may change. Everything else belongs to the design or to the code.
_FACTS = (
    "name",
    "description",
    "id",
    "version",
    "author",
    "license",
    "homepage",
    "category",
    "icon",
    "short_name",
    "words",
    "tips",
)


class CreatorAddon(AboutCreator, Addon):
    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.projects = Projects(context.database)

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "state", self._state),
            Route("GET", "project", lambda call: self._project(call.text("id", 40))),
            Route("GET", "picture", self._picture),
            Route("POST", "new", self._new),
            Route("POST", "open", self._open),
            Route("POST", "copy", self._copy),
            Route("POST", "remove", self._remove),
            Route("POST", "design", self._design, max_body=MAX_LIST_BODY),
            Route("POST", "about", self._about),
            Route("POST", "words", self._words),
            Route("POST", "file", self._file, max_body=MAX_LIST_BODY),
            Route("POST", "move", self._move),
            Route("POST", "bring", self._bring),
            Route("POST", "check", self._check, max_body=MAX_LIST_BODY),
            Route("POST", "try", self._try),
            Route("POST", "stop", self._stop),
            Route("POST", "package", self._package),
            Route("POST", "entry", self._entry),
        )

    # --- Looking ---

    def _state(self, call: Call) -> Reply:
        return {
            "projects": self.projects.all(), "allowed": self.context.workshop.allowed, "languages": known_languages(),
            "starts": [{"id": name, "icon": icon, "name": t(title), "text": t(text)} for name, icon, title, text in STARTS],
            "blueprints": [{"id": name, "icon": icon, "name": t(title), "text": t(text), "usual": t(usual)} for name, icon, title, text, usual in BLUEPRINTS],
            "shapes": SHAPES, "actions": ACTIONS, "categories": {name: t(text) for name, text in CATEGORIES.items()},
        }  # fmt: skip

    def _project(self, project: str) -> dict[str, Any]:
        files = self.projects.files(project)
        design, problem, line = None, "", 0
        try:
            design = read_design(_text(files, DESIGN)) if DESIGN in files else None
            problem = "" if design else t("This addon was written as code, without the visual builder.")
        except Problem as exc:
            problem, line = str(exc), getattr(exc, "line", 0)
        try:
            about = description(files)
        except Problem:
            about = {}
        return {
            "project": self.projects.about(project), "design": design, "design_problem": problem, "design_line": line, "about": about,
            "files": {path: content if isinstance(content, str) else {"size": len(content)} for path, content in files.items()},
            "locked": self.projects.locked(project), "words": self._all_words(files, design, about),
            "flaws": [vars(flaw) for flaw in flaws(design, files)] if design else [], "needs": needs(design) if design else {},
        }  # fmt: skip

    @staticmethod
    def _all_words(files: Files, design: dict[str, Any] | None, about: dict[str, Any]) -> dict[str, Any]:
        """All texts of the addon with their translations. What the builder says itself is translated already."""
        found: dict[str, Any] = {"languages": {}, "texts": [], "problem": ""}
        try:
            for name in locale_files(files):
                found["languages"][name[8:-5]] = read_words(files, name)
        except Problem as exc:
            found["problem"] = str(exc)
        done = set(next(iter(own_words().values()), {}))
        keys = [("page", text) for text in (texts_of(design) if design else [])]
        keys += [("page", text) for words in found["languages"].values() for text in words["page"]]
        keys += [("program", text) for text in described_texts(about)]
        found["texts"] = [{"part": part, "text": text} for part, text in dict.fromkeys(keys) if part == "program" or text not in done]  # fmt: skip
        return found

    def _picture(self, call: Call) -> Reply:
        """A picture of a project, as text. Only the page can show it, because nobody else should open such a file."""
        import base64

        path = check_path(call.data.get("path"))
        content = self.projects.files(call.text("id", 40)).get(path)
        if content is None or not path.lower().endswith(PICTURES):
            raise Problem("This file is no longer here.", status=404)
        raw = content.encode() if isinstance(content, str) else content
        return {"data": base64.b64encode(raw).decode("ascii")}

    # --- Projects ---

    def _answer(self, project: str) -> Reply:
        self.context.tell_pages({"project": project})
        return self._project(project)

    def _new(self, call: Call) -> Reply:
        name = call.text("name", 40).strip()
        if not name:
            raise Problem("Give your addon a name.")
        start = call.text("start", 20)
        files = first_files(name, call.text("author", 80).strip() or t("Somebody"), design_for(start, name), icon_of(start), known_languages())  # fmt: skip
        return self._answer(self.projects.add(files, []))

    def _open(self, call: Call) -> Reply:
        """Take the files out of a package. What is in it is only read here."""
        file = self.context.inputs.open_all([call.data.get("ref")], (ADDON,))[0]
        if file.size > MAX_PACKAGE:
            raise Problem("This addon is too large.", status=413)
        files: Files = {}
        try:
            with zipfile.ZipFile(file.path) as archive:
                entries = [entry for entry in archive.infolist() if not entry.is_dir()]
                if sum(entry.file_size for entry in entries) > MAX_UNPACKED:
                    raise Problem("This addon is too large.", status=413)
                for entry in entries:
                    with archive.open(entry) as source:
                        raw = source.read(entry.file_size + 1)
                    if len(raw) > entry.file_size:
                        raise Problem("This file is damaged.")
                    files[check_path(entry.filename)] = _decoded(entry.filename, raw)
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError) as exc:
            raise Problem("This file is damaged.") from exc
        if FILE not in files:
            raise Problem("This is no addon for Veil.")
        # Whoever made it may have given it to others, so its tables only get new steps.
        return self._answer(self.projects.add(files, [name for name in files if name.endswith(".sql")]))

    def _copy(self, call: Call) -> Reply:
        files = self.projects.files(call.text("id", 40))
        data = description(files)
        data["name"] = t("{name} (copy)", name=str(data.get("name", ""))[:30])
        data["id"] = f"{str(data.get('id', 'my-addon'))[:25]}-copy"
        write_description(files, data)
        return self._answer(self.projects.add(files, []))

    def _remove(self, call: Call) -> Reply:
        self.projects.remove(call.text("id", 40))
        self.context.tell_pages({"project": ""})
        return self._state(call)

    # --- Changing ---

    def _save(self, call: Call, change: Callable[[Files], Files]) -> Reply:
        project = call.text("id", 40)
        self.projects.save(project, call.number("revision", 0), change)
        return self._answer(project)

    def _design(self, call: Call) -> Reply:
        design = check_design(call.data.get("design"))
        locked = self.projects.locked(call.text("id", 40))
        return self._save(call, lambda files: weave(files, design, locked))

    def _about(self, call: Call) -> Reply:
        facts = call.data.get("facts")
        if not isinstance(facts, dict) or not set(facts) <= {*_FACTS, "permissions", "settings_schema"}:
            raise Problem("Veil could not read this request.")

        def change(files: Files) -> Files:
            data = description(files)
            for name, value in facts.items():
                if value in ("", [], None) and name in {
                    "homepage",
                    "short_name",
                    "words",
                    "tips",
                    "settings_schema",
                }:
                    data.pop(name, None)
                else:
                    data[name] = value
            if type(data.get("sdk_version")) is int and isinstance(data.get("permissions"), dict):
                data["sdk_version"] = max(data["sdk_version"], needed_version(data))
            write_description(files, data)
            return files

        return self._save(call, change)

    def _words(self, call: Call) -> Reply:
        language, part, text, value = (call.data.get(name) for name in ("language", "part", "text", "value"))
        if language not in known_languages() or part not in {"page", "program"} or not isinstance(text, str) or not isinstance(value, str | dict):  # fmt: skip
            raise Problem("Veil could not read this request.")

        def change(files: Files) -> Files:
            name = f"locales/{language}.json"
            words = read_words(files, name)
            if value:
                words[part][text] = value
            else:
                words[part].pop(text, None)
            write_words(files, name, words)
            return files

        return self._save(call, change)

    def _file(self, call: Call) -> Reply:
        """Write a file as text. ``text`` that is null deletes it."""
        path, text = check_path(call.data.get("path")), call.data.get("text")
        if text is not None and (not isinstance(text, str) or not path.endswith(ENDINGS)):
            raise Problem(
                t("Files that you write here end with one of these: {names}", names=", ".join(ENDINGS))
            )
        if text is None and path == FILE:
            raise Problem("An addon always needs its description.")

        def change(files: Files) -> Files:
            if text is None:
                files.pop(path, None)
            else:
                files[path] = text
            return files

        return self._save(call, change)

    def _move(self, call: Call) -> Reply:
        old, new = check_path(call.data.get("path")), check_path(call.data.get("to"))

        def change(files: Files) -> Files:
            if old not in files or old == FILE:
                raise Problem("This file is no longer here.", status=404)
            if new in files:
                raise Problem("There is a file with this name already.")
            files[new] = files.pop(old)
            return files

        return self._save(call, change)

    def _bring(self, call: Call) -> Reply:
        """Put pictures into the project, from a file or another addon."""
        brought: Files = {}
        for file in self.context.inputs.open_all(call.data.get("files"), ("image",)):
            name = re.sub(r"[^A-Za-z0-9_.-]+", "-", file.name).strip("-.") or "picture"
            if PurePosixPath(name).suffix.lower() not in PICTURES:
                raise Problem("Use a picture that browsers can show, such as PNG, JPEG, WebP or SVG.")
            if file.size > MAX_PICTURE:
                raise Problem(
                    t("“{name}” is too large. Use pictures up to 5 MB.", name=file.name), status=413
                )
            brought[f"ui/{name[-80:]}"] = _decoded(name, file.path.read_bytes())
        return self._save(call, lambda files: {**files, **brought})

    # --- Trying and sharing ---

    def _check(self, call: Call) -> Reply:
        project = call.text("id", 40)
        icons = call.data.get("icons")
        files = self.projects.files(project)
        names = [name for name in icons if isinstance(name, str)] if isinstance(icons, list) else []
        whole = self._project(project)
        answer = self.context.workshop.check(files, names, {BUILDER, DESIGN, LOOKS}, whole["needs"])
        if (
            DESIGN in files and whole["design"] is None
        ):  # It still works as code, but nobody can arrange it any more.
            answer["better"] = [hint for hint in answer["better"] if hint["file"] != FILE]
            answer["better"].insert(
                0, {"text": whole["design_problem"], "file": DESIGN, "line": whole["design_line"]}
            )
        answer["flaws"] = whole["flaws"]
        answer["untranslated"] = {
            language: sum(1 for item in whole["words"]["texts"] if not words[item["part"]].get(item["text"]))
            for language, words in whole["words"]["languages"].items()
        }
        return answer

    def _try(self, call: Call) -> Reply:
        files = self.projects.files(call.text("id", 40))
        return {"addon": self.context.workshop.begin(files, call.text("agreed", 64))}

    def _stop(self, call: Call) -> Reply:
        self.context.workshop.end()
        return {}

    def _package(self, call: Call) -> Reply:
        """The finished file. From now on the steps of its database are fixed, because somebody may have them."""
        import base64

        project = call.text("id", 40)
        files = self.projects.files(project)
        answer = self.context.workshop.check(files, ())
        if answer["wrong"]:
            first = answer["wrong"][0]
            raise Problem(t("This addon is not ready yet: {text}", text=first["text"]), code="wrong")
        data = description(files)
        self.projects.lock(project, [name for name in data.get("migrations", []) if isinstance(name, str)])
        return {
            "name": f"{data['id']}-{data['version']}.veiladdon", "facts": answer["addon"],
            "data": base64.b64encode(self.context.workshop.pack(files)).decode("ascii"),
        }  # fmt: skip

    def _entry(self, call: Call) -> Reply:
        return dict(
            self.context.workshop.entry(self.projects.files(call.text("id", 40)), call.data.get("address"))
        )


def _text(files: Files, name: str) -> str:
    text = files.get(name, "")
    return text if isinstance(text, str) else ""


def _decoded(name: str, raw: bytes) -> str | bytes:
    """A text if it can be edited as one."""
    if name.lower().endswith(ENDINGS):
        try:
            return raw.decode()
        except UnicodeDecodeError:
            pass
    return raw
