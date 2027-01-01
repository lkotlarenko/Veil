#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks the translations: ``python scripts/i18n_check.py``. See docs/TRANSLATING.md.

It collects every text that is marked in the code, in the pages and in the descriptions of the addons, and compares them with the
catalogs in ``locales``. ``--write`` brings the catalogs up to date: new texts are added with an empty translation, and those that
nobody uses any more are taken out. ``--missing es`` prints what still has to be translated.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from i18n_tokens import loaded_first, script_texts, tokens

ROOT = Path(__file__).resolve().parents[1]
VEIL = ROOT / "src" / "veil"
STATIC = VEIL / "web" / "static"
DEMO = ROOT / "docs" / "site" / "demo"
HUB = ROOT / "docs" / "site" / "download"
_MARKED = re.compile(r"\[\[(.+?)\]\]")  # In the page with the downloads.
ENGLISH = "en"
LEFT_OUT = ("starter", "sandbox", "host")
# A text for one and a text for many need every form that the language has.
FORMS = {"en": ("one", "other"), "es": ("one", "other"), "pt": ("one", "other")}
# How much longer than the English text a short one may be before it no longer fits on a button.
SHORT, MOST_LONGER = 14, 2.6
_PLACE = re.compile(r"\{\w+\}")

Words = str | dict[str, str]


@dataclass
class Part:
    """The texts that belong into one part of one catalog. ``many`` are those about a number."""

    folder: Path
    name: str
    texts: dict[str, str] = field(default_factory=dict)  # The text, and where it stands for the first time.
    many: set[str] = field(default_factory=set)

    def add(self, text: str, place: str, many: bool = False) -> None:
        self.texts.setdefault(text, place)
        if many:
            self.many.add(text)


# --- JavaScript ---


# --- Python ---

# The first argument of these is a text for people, also without a mark. It is translated when it leaves Veil.
SAYS_FIRST = {"stop", "Stopped"}
# Other errors whose text reaches people, mostly as a part of a longer one.
SAYS_WHY = {"Problem", "OutboundError", "ProcessError", "PlanError", "DatabaseError"}
SAYS_NAMED = {("submit", "title"), ("progress", "current"), ("update", "message"), ("_submit", "title")}


def _problems(trees: Iterable[ast.Module]) -> set[str]:
    """Return the names of all errors that are written for people."""
    known = set(SAYS_WHY)
    bases = [
        (node.name, {base.id for base in node.bases if isinstance(base, ast.Name)})
        for tree in trees for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    ]  # fmt: skip
    while more := {name for name, names in bases if names & known} - known:
        known |= more
    return known


def _literals(node: ast.expr | None) -> Iterator[ast.Constant]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value:
        yield node
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)
    elif isinstance(node, ast.BoolOp):
        for value in node.values:
            yield from _literals(value)


def program_texts(tree: ast.Module, problems: set[str]) -> Iterator[tuple[str, int, bool]]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else node.func.attr
            if isinstance(node.func, ast.Attribute)
            else ""
        )
        first = node.args[0] if node.args else None
        if name in {"t", "N"} or name in problems or name in SAYS_FIRST:
            for text in _literals(first):
                yield text.value, text.lineno, False  # type: ignore[misc]
        elif name == "many" and len(node.args) > 2:
            for text in _literals(node.args[2]):
                yield text.value, text.lineno, True  # type: ignore[misc]
        elif name == "glossary":
            for text in _literals(first):
                for pair in str(text.value).replace("\n", "|").split("|"):
                    if pair:
                        yield pair.partition(" ")[2], text.lineno, False
        for keyword in node.keywords:
            if (name, keyword.arg) in SAYS_NAMED:
                for text in _literals(keyword.value):
                    yield text.value, text.lineno, False  # type: ignore[misc]


def forgotten_sentences(tree: ast.Module, problems: set[str]) -> Iterator[tuple[str, int]]:
    """Return what looks like a sentence for people in a program, but is not marked. Errors for programmers are no such thing."""
    fine: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            fine.add(id(node.value))
        elif isinstance(node, ast.JoinedStr):
            fine |= {id(value) for value in node.values}
        elif isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            said = {"t", "N", "many", *SAYS_FIRST, *problems}
            named = [word.value for word in node.keywords if (name, word.arg) in SAYS_NAMED]
            plain = name.endswith(("Error", "Exit")) or ast.unparse(node.func).startswith("log.")
            fine |= {id(text) for value in [*(node.args if name in said or plain else ()), *named] for text in _literals(value)}  # fmt: skip
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in fine and _SENTENCE.match(node.value):  # fmt: skip
            yield node.value, node.lineno


def described_texts(manifest: dict[str, Any]) -> Iterator[str]:
    """Return what an addon says about itself in ``veil-addon.json``."""
    yield from (manifest.get(name, "") for name in ("name", "short_name", "description"))
    yield from manifest.get("tips", ())
    yield manifest.get("words", "")
    for name in ("accepts", "accepts_links"):
        accepts = manifest.get(name, {})
        yield accepts.get("action", "")
        yield from accepts.get("actions", {}).values()
    for setting in manifest.get("settings_schema", ()):
        yield from (setting.get("label", ""), setting.get("help", ""), *setting.get("choices", ()))
        if not (unit := setting.get("unit", "")).isupper():  # Such as GB.
            yield unit
    for widget in manifest.get("widgets", ()):
        yield widget.get("name", "")
    for shortcut in manifest.get("shortcuts", ()):
        yield from (shortcut.get("title", ""), shortcut.get("text", ""), shortcut.get("words", ""))


# --- Everything together ---


def _shown(file: Path) -> str:
    return file.relative_to(ROOT).as_posix()


_LETTERS = r"(?:[^\W\d_]|[’'“”{},/-])"
_SENTENCE = re.compile(rf"(?:^|\. )[A-Z][a-z’']*(?: {_LETTERS}+){{2,}}[.!?](?= |$)")  # Drawings have numbers.


def forgotten_texts(source: str) -> Iterator[tuple[str, int]]:
    """Return what looks like a sentence for people, but is not marked."""
    found, _ = tokens(source)
    depth, many = 0, 0  # How deep the script is, and how deep in the texts about a number.
    for index, token in enumerate(found):
        before = found[index - 1].value if index else ""
        if token.kind == "sign" and token.value in {"(", ")"}:
            depth += 1 if token.value == "(" else -1
            many = depth if before == "many" and not many else 0 if depth < many else many
        if token.kind not in {"text", "template"} or before == "t" or many:
            continue
        if before == "(" and index > 1 and found[index - 2].value == "t":
            continue
        text = token.value if token.kind == "text" else "{}".join(token.value)
        if _SENTENCE.search(text) or "{n} " in text:  # Only the words for a number have such a place.
            yield text, token.line


def collect() -> list[Part]:
    """Return every text of Veil, in the part of the catalog it belongs to."""
    home, shell, program = (Part(VEIL / "locales", name) for name in ("home", "shell", "program"))
    addons = sorted(path.parent for path in (VEIL / "addons").glob("*/addon.py"))
    pages = {folder: Part(folder / "locales", "page") for folder in addons}
    programs = {folder: Part(folder / "locales", "program") for folder in addons}
    first = loaded_first()

    def owner(file: Path) -> Path | None:
        return next((folder for folder in addons if file.is_relative_to(folder)), None)

    for file in sorted(VEIL.rglob("*.js")):
        if set(file.relative_to(VEIL).parts) & set(LEFT_OUT) or "words" in file.parts:
            continue
        folder = owner(file)
        part = pages[folder] if folder else home if file.resolve() in first else shell
        for text, line, many in script_texts(file.read_text("utf-8")):
            part.add(text, f"{_shown(file)}:{line}", many)
    trees = {
        file: ast.parse(file.read_text("utf-8"))
        for file in sorted(VEIL.rglob("*.py")) if "starter" not in file.parts
    }  # fmt: skip
    problems = _problems(trees.values())
    for file, tree in trees.items():
        folder = owner(file)
        for text, line, many in program_texts(tree, problems):
            (programs[folder] if folder else program).add(text, f"{_shown(file)}:{line}", many)
    for folder in addons:
        if (file := folder / "veil-addon.json").is_file():
            for text in described_texts(json.loads(file.read_text("utf-8"))):
                if text:
                    programs[folder].add(text, _shown(file))
    demo = Part(DEMO / "locales", "page")
    for file in sorted(DEMO.glob("*.js")):
        for text, line, many in script_texts(file.read_text("utf-8")):
            demo.add(text, f"{_shown(file)}:{line}", many)
    hub = Part(HUB / "locales", "page")
    page = (HUB / "index.html").read_text("utf-8")
    for found in _MARKED.finditer(page):
        hub.add(found[1], f"{_shown(HUB / 'index.html')}:{page.count(chr(10), 0, found.start()) + 1}")
    builder = ROOT / "scripts" / "build_site.py"
    for text, line, many in program_texts(ast.parse(builder.read_text("utf-8")), set()):
        hub.add(text, f"{_shown(builder)}:{line}", many)
    # A text belongs to one part only. What is there already does not have to be loaded again.
    _without(shell, home)
    for part in pages.values():
        _without(part, home, shell)
    for part in programs.values():
        _without(part, program)
    # The demo says much that the program says otherwise, and the builder of the website finds these words.
    for part in (demo, hub):
        _without(part, home, program, *programs.values())
    return [
        part for part in (home, shell, program, *pages.values(), *programs.values(), demo, hub) if part.texts
    ]


def _without(part: Part, *others: Part) -> None:
    for other in others:
        for text in part.texts.keys() & other.texts.keys():
            del part.texts[text]
            other.many |= part.many & {text}


def languages() -> list[str]:
    names: dict[str, str] = json.loads((VEIL / "locales" / "languages.json").read_text("utf-8"))
    return [name for name in names if name != ENGLISH]


def read(file: Path) -> dict[str, dict[str, Words]]:
    found: dict[str, dict[str, Words]] = json.loads(file.read_text("utf-8")) if file.is_file() else {}
    return found


def _files(parts: Iterable[Part]) -> dict[Path, list[Part]]:
    files: dict[Path, list[Part]] = {}
    for part in parts:
        files.setdefault(part.folder, []).append(part)
    return files


def write(parts: list[Part]) -> None:
    """Bring all catalogs up to date without losing a translation."""
    for language in languages():
        known = known_words(language)
        for folder, inside in _files(parts).items():
            file = folder / f"{language}.json"
            fresh = {part.name: {text: known.get(text, "") for text in part.texts} for part in inside}
            folder.mkdir(exist_ok=True)
            file.write_text(json.dumps(fresh, ensure_ascii=False, indent=1) + "\n", "utf-8")


def known_words(language: str) -> dict[str, Words]:
    """Return all translations into one language, wherever they stand."""
    files = [
        VEIL / "locales" / f"{language}.json",
        *sorted((VEIL / "addons").glob(f"*/locales/{language}.json")),
        DEMO / "locales" / f"{language}.json",
        HUB / "locales" / f"{language}.json",
    ]
    return {
        text: words for file in files for part in read(file).values() for text, words in part.items() if words
    }


def _faults(text: str, words: Words, language: str, many: bool) -> Iterator[str]:
    forms = FORMS.get(language.split("-")[0], ("other",))
    if isinstance(words, dict):
        if not many:
            yield "is not about a number, so it needs one text"
        if set(words) - {"zero", "one", "two", "few", "many", "other"} or set(forms) - set(words):
            yield f"needs the forms {', '.join(forms)}"
    elif many and len(forms) > 1 and "{n}" in text:
        yield f"is about a number, so it needs the forms {', '.join(forms)}"
    places = sorted(_PLACE.findall(text))
    for form, said in words.items() if isinstance(words, dict) else [("", words)]:
        has = sorted(_PLACE.findall(said))
        if has != places and not (
            form in {"zero", "one", "two"} and has == [place for place in places if place != "{n}"]
        ):
            yield f"has other places for values: {', '.join(has) or 'none'} instead of {', '.join(places) or 'none'}"
        if said != said.strip() and text == text.strip():
            yield "begins or ends with a space"
        if len(text) <= SHORT and len(said) > max(SHORT, len(text) * MOST_LONGER) + 4:
            yield "is much longer than the English text, which is often on a button"


def check(parts: list[Part]) -> list[str]:
    """Return everything that is wrong, in words."""
    found = []
    for text, place in ((text, place) for part in parts for text, place in part.texts.items()):
        if text != text.strip():
            found.append(f"{place}: “{text}” begins or ends with a space. Mark the whole sentence instead.")
    for language in languages():
        said: dict[str, Words] = {}
        for folder, inside in _files(parts).items():
            file = folder / f"{language}.json"
            catalog = read(file)
            for name in catalog.keys() - {part.name for part in inside}:
                found.append(f"{_shown(file)}: no one uses the part “{name}”.")
            for part in inside:
                words = catalog.get(part.name, {})
                for text in words.keys() - part.texts.keys():
                    found.append(f"{_shown(file)}: no one uses “{text}”. Run this script with --write.")
                for text, place in part.texts.items():
                    translation = words.get(text)
                    if not translation:
                        found.append(f"{_shown(file)}: “{text}” from {place} is not translated.")
                        continue
                    found += [
                        f"{_shown(file)}: “{text}” {fault}."
                        for fault in _faults(text, translation, language, text in part.many)
                    ]
                    if said.setdefault(text, translation) != translation:
                        found.append(f"{_shown(file)}: “{text}” is translated in another way somewhere else.")
        for file in (VEIL / "addons").glob(f"*/locales/{language}.json"):
            if file.parent not in _files(parts):
                found.append(f"{_shown(file)}: no one uses this file.")
    return found


def forgotten() -> list[str]:
    """Return the sentences of the pages and addons that nobody marked. What only developers read stays English."""
    trees = {file: ast.parse(file.read_text("utf-8")) for file in sorted(VEIL.rglob("*.py"))}
    problems = _problems(trees.values())
    found = [
        (file, text, line)
        for file in sorted(VEIL.rglob("*.js"))
        if not set(file.relative_to(VEIL).parts) & {*LEFT_OUT, "words", "guest", "studio", "community"}
        for text, line in forgotten_texts(file.read_text("utf-8"))
    ]
    for file, tree in trees.items():
        # What an addon tells a language model about its tools is English for every model. The titles for people are marked.
        if file.is_relative_to(VEIL / "addons") and file.name != "tools.py":
            found += [(file, text, line) for text, line in forgotten_sentences(tree, problems)]
    return [
        f"{_shown(file)}:{line}: “{text}” is not marked, so no one can translate it."
        for file, text, line in found
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--write", action="store_true", help="bring the catalogs up to date")
    parser.add_argument("--missing", metavar="LANGUAGE", help="print the texts that have no translation yet")
    chosen = parser.parse_args()
    parts = collect()
    if chosen.write:
        write(parts)
    if chosen.missing:
        known = known_words(chosen.missing)
        missing = {text: "" for part in parts for text in part.texts if text not in known}
        print(json.dumps(missing, ensure_ascii=False, indent=1))
        return
    found = check(parts) + forgotten()
    print("\n".join(found[:200]))
    texts = sum(len(part.texts) for part in parts)
    print(f"{texts} texts, {len(languages())} other languages, {len(found)} problems.")
    if found:
        sys.exit(1)


if __name__ == "__main__":
    main()
