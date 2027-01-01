#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds the website: ``build_site.py FOLDER [--release FILE]``.

It has the real pages of Veil as a demo without a server, and a page with the downloads. ``FILE`` is what
GitHub says about the newest release: ``gh api repos/lkotlarenko/Veil/releases/latest``. Without it, the
downloads lead to the page of the releases. The website works in any folder of a web server.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import string
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from i18n_tokens import script_texts  # noqa: E402 - needs the path above

from veil import __version__  # noqa: E402 - needs the path above
from veil.addons.books.formats.common import prepared  # noqa: E402
from veil.addons.books.formats.texts import read_text  # noqa: E402
from veil.addons.cards.starters import starters  # noqa: E402
from veil.addons.feeds.reading import read_article  # noqa: E402
from veil.addons.feeds.store import excerpt_of  # noqa: E402
from veil.addons.finances.checked import CURRENCIES, digits  # noqa: E402
from veil.addons.finances.ledger import FIRST, ICONS  # noqa: E402
from veil.addons.kana.conjugation import public as kana_conjugation  # noqa: E402
from veil.addons.kana.content import public as kana_content  # noqa: E402
from veil.addons.kana.grammar import public as kana_grammar  # noqa: E402
from veil.addons.kana.material import public as kana_material  # noqa: E402
from veil.addons.kana.path import public as kana_path  # noqa: E402
from veil.addons.kana.vocabulary import public as kana_vocabulary  # noqa: E402
from veil.app import ADDONS  # noqa: E402
from veil.core.home import USUAL  # noqa: E402
from veil.core.i18n import (  # noqa: E402  # fmt: skip
    ENGLISH,
    N,
    languages,
    page_words,
    program_words,
    read_catalog,
    speaking,
    spoken,
    words_script,
)
from veil.core.i18n import language as reading  # noqa: E402
from veil.core.manifest import CATEGORIES  # noqa: E402
from veil.core.text.blocks import length  # noqa: E402

REPOSITORY = "https://github.com/lkotlarenko/Veil"
ADDRESS = "https://lkotlarenko.github.io/Veil/"
SITE = ROOT / "docs" / "site"
STATIC = ROOT / "src" / "veil" / "web" / "static"
SHARED = ("components", "input", "kit", "shell", "studio", "base.css", "tokens.css", "favicon.svg", "tab.svg")
KANA = (kana_content, kana_material, kana_vocabulary, kana_grammar, kana_conjugation, kana_path)
LIVE = (
    "notes",
    "scan",
    "books",
    "docs",
    "feeds",
    "meds",
    "finances",
    "health",
    "calendar",
    "text",
    "cards",
    "kana",
    "math",
    "guide",
)  # They work without the program, see docs/site/demo.
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src blob:; "
    "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'"
)
SYSTEMS = (
    ("windows", "Windows", N("Windows 10 and 11"), "windows-x64-setup.exe"),
    ("mac", "Mac", N("Mac with Apple silicon, macOS 11 or newer"), "macos-arm64.dmg"),
    ("mac", "Mac (Intel)", N("Mac with an Intel processor, macOS 15 or newer"), "macos-x64.dmg"),
    ("linux", "Linux", N("Ubuntu, Debian and Mint"), "linux-x64.deb"),
    ("linux", "Linux (AppImage)", N("Other Linux systems"), "linux-x64.AppImage"),
)
# What other sites show for a link to the website.
CARD = (
    '<meta property="og:type" content="website">\n<meta property="og:site_name" content="Veil">\n'
    '<meta property="og:title" content="Veil: your private toolbox, on every device at home">\n'
    '<meta property="og:description" content="Photos, music, books, documents, notes. Free, on your own computer, without a cloud.">\n'
    f'<meta property="og:image" content="{ADDRESS}images/social-preview.png">\n<meta name="twitter:card" content="summary_large_image">'
)
SHOTS = (
    ("gallery", N("The Gallery shows your own folders")),
    ("math", N("Math explains every step")),
    ("kana", N("Kana teaches Japanese, step by step")),
    ("cards", N("Cards come back right before you forget them")),
    ("own-home", N("The homepage looks the way you like it")),
    ("creator", N("Veil helps you to build a tool of your own")),
    ("statistics", N("Statistics show how you use Veil, only to you")),
    ("health", N("The owner sees how the computer is doing")),
)


def read_release(data: Any) -> tuple[str, dict[str, int]]:
    """Return the version and its files with their sizes. Nothing else of the answer is used."""
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or not re.fullmatch(r"v\d{1,4}\.\d{1,4}\.\d{1,4}", tag):
        raise SystemExit("This is not a release of Veil.")
    files = {str(item["name"]): int(item["size"]) for item in data["assets"]}
    version = tag.removeprefix("v")
    if missing := [end for *_, end in SYSTEMS if f"Veil-{version}-{end}" not in files]:
        raise SystemExit(f"The release {tag} has no {', '.join(missing)}.")
    return version, files


def demo_addons() -> dict[str, Any]:
    """Describe the addons like the program does. Those that need it are off."""
    described = [
        {"id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon, "category": addon.category,
         "enabled": addon.id in LIVE, "by_others": False, "tips": list(addon.tips)}
        for addon in ADDONS
    ]  # fmt: skip
    live: list[dict[str, Any]] = [
        {"id": addon.id, "name": addon.name, "description": addon.description, "icon": addon.icon, "category": addon.category,
         "has_page": True, "has_style": (addon.ui() / "style.css").is_file(), "frame": None, "accepts": None, "links": None, "programs": [],
         "shortcuts": [asdict(shortcut) for shortcut in addon.shortcuts],
         "settings": [], "values": {}}
        for addon in ADDONS if addon.id in LIVE
    ]  # fmt: skip
    feeds = [
        {"source": addon.id, "feed": feed.id, "name": addon.name, "icon": addon.icon, "label": feed.label, "help": feed.help}
        for addon in ADDONS if addon.id in {"meds", "finances", "health", "notes"} for feed in addon.calendar_feeds
    ]  # fmt: skip
    download = "download/" if reading() == ENGLISH else f"download/{reading()}/"
    return {"version": __version__, "feeds": feeds, "categories": CATEGORIES, "addons": live, "all": described, "demo": {"href": download},
            "bar": {"mode": "fixed", "order": [item["id"] for item in described], "hidden": [], "pinned": []},
            "home": {**USUAL, "order": [item["id"] for item in described]}}  # fmt: skip


def money_basics() -> dict[str, Any]:
    """What never changes in Finances."""
    first = [
        {"name": name, "kind": kind, "icon": icon, "colour": colour} for name, kind, icon, colour in FIRST
    ]
    return {"currencies": {name: digits(name) for name in CURRENCIES}, "icons": ICONS, "first": first}


def example_books(folder: Path) -> list[dict[str, Any]]:
    """The books of the demo, as the program would prepare them."""
    found = []
    for file in sorted(folder.glob("*.md")):
        with file.open("rb") as text:
            book = prepared(read_text(text, "md", file.name))
        sections = [[length(blocks), blocks] for blocks in book["sections"]]
        found.append({"file": file.name, "title": book["about"]["title"], "author": book["about"]["author"], "size": file.stat().st_size,
                      "letters": sum(size for size, _ in sections), "contents": book["contents"], "sections": sections})  # fmt: skip
    return found


def example_feeds(file: Path) -> list[dict[str, Any]]:
    """The feeds of the demo, with articles as the program would keep them."""
    found = json.loads(file.read_text(encoding="utf-8"))
    for feed in found:
        for story in feed["articles"]:
            article = read_article(story.pop("html"), "https://example.org/")
            story |= {"content": article.blocks, "words": article.words, "excerpt": excerpt_of(article, story["title"])}  # fmt: skip
    return cast("list[dict[str, Any]]", found)


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def write_words(folder: Path, language: str) -> None:
    """The translations for the pages. The demo says much that the program would say, so it borrows its words."""
    folder.mkdir(parents=True)
    for part in ("home", "shell", *LIVE):
        (folder / f"{part}.js").write_bytes(page_words(language, part) or words_script({}))
    said = {
        text
        for file in (SITE / "demo").glob("*.js")
        for text, _, _ in script_texts(file.read_text(encoding="utf-8"))
    }
    own = SITE / "demo" / "locales" / f"{language}.json"
    known = {**program_words(language), **(read_catalog(own)["page"] if own.is_file() else {})}
    (folder / "demo.js").write_bytes(
        words_script({text: known[text] for text in sorted(said) if text in known})
    )


def demo_page() -> str:
    """The start page of Veil, for any folder and with answers from the browser."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    changes = {
        '<meta charset="utf-8">': f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{POLICY}">',
        'src="/shell/main.js"': 'src="demo/start.js"',
        "__VEIL_ABOUT__": "Try Veil, a free toolbox for your own computer, right in your browser.",
        "<title>Veil</title>": f"<title>Veil – Demo</title>\n{CARD}",
        "__VEIL_VERSION__": __version__,
        "__VEIL_LANGUAGE__": "en",
        "__VEIL_NEEDS_SCRIPTS__": "Veil needs JavaScript. Please allow it for this page.",
        'href="/': 'href="',
    }
    for before, after in changes.items():
        if before not in page:
            raise SystemExit(f"index.html has no {before} any more.")
        page = page.replace(before, after)
    return page


def said_in(page: str, say: Callable[[str], str]) -> str:
    """Put the words of a language into a page. Inside a tag, no sign may end the tag."""
    page = re.sub(r'="\[\[(.+?)\]\]"', lambda found: f'="{html.escape(say(found[1]))}"', page)
    return re.sub(r"\[\[(.+?)\]\]", lambda found: say(found[1]), page)


def site_words(language: str) -> Callable[[str], str]:
    """The translations for the page with the downloads. Without one, a text stays English."""
    if language == ENGLISH:
        return lambda text: text
    own = SITE / "download" / "locales" / f"{language}.json"
    first = read_catalog(ROOT / "src" / "veil" / "locales" / f"{language}.json")["home"]
    known = {**first, **program_words(language), **(read_catalog(own)["page"] if own.is_file() else {})}

    def say(text: str) -> str:
        words = known.get(text)
        return words if isinstance(words, str) and words else text

    return say


def news_of(version: str, language: str, say: Callable[[str], str]) -> str:
    """What the newest version brings, in the words that Veil shows after an update."""
    news = json.loads((ROOT / "src" / "veil" / "whats_new.json").read_text(encoding="utf-8"))
    if version not in ("", news["version"]):
        return ""
    title = say(N("New in Veil {version}")).replace("{version}", news["version"])
    items = "\n".join(f'<li class="card">{html.escape(note)}</li>' for note in news["notes"][language])
    more = f'<p><a href="{REPOSITORY}/blob/main/CHANGELOG.md">{say(N("Everything that changed"))}</a></p>'
    return f'<section aria-labelledby="news"><h2 id="news">{title}</h2>\n<ul class="points">\n{items}\n</ul>\n{more}</section>\n'


def download_page(release: tuple[str, dict[str, int]] | None, language: str = ENGLISH) -> str:
    say, root = site_words(language), "../" if language == ENGLISH else "../../"
    here = "" if language == ENGLISH else "../"
    latest = f"{REPOSITORY}/releases/latest"
    version, files = release or ("", {})
    items = []
    for system, name, text, end in SYSTEMS:
        file = f"Veil-{version}-{end}"
        address = f"{REPOSITORY}/releases/download/v{version}/{file}" if files else latest
        size = f"{file} · {files[file] / 1_000_000:.0f} MB" if files else f"…-{end}"
        items.append(
            f'<li><a href="{address}" data-system="{system}" data-name="{name}"><strong>{say(text)}</strong><span class="soft small">{size}</span></a></li>'
        )
    tools = [
        f'<li><h3>{html.escape(say(addon.name))}</h3><p class="soft">{html.escape(say(addon.description))}</p>'
        + (f'<p><a href="{root}#/{addon.id}">{say(N("Try it here"))}</a></p></li>' if addon.id in LIVE else f'<p class="place">{say(N("Desktop app"))}</p></li>')
        for addon in ADDONS
    ]  # fmt: skip
    shots = [
        f'<figure><picture><source media="(prefers-color-scheme: dark)" srcset="{root}images/{name}-dark.png">'
        f'<img class="shot" src="{root}images/{name}-light.png" alt="" width="1280" height="800" loading="lazy"></picture>'
        f"<figcaption>{html.escape(say(text))}</figcaption></figure>"
        for name, text in SHOTS
    ]
    if lost := [
        name
        for name, _ in SHOTS
        for look in ("light", "dark")
        if not (ROOT / "docs" / "images" / f"{name}-{look}.png").is_file()
    ]:
        raise SystemExit("These pictures are missing in docs/images: " + ", ".join(sorted(set(lost))))
    places = {code: "download/" if code == ENGLISH else f"download/{code}/" for code in languages()}
    tongues = [
        f'<a class="button quiet" lang="{code}" hreflang="{code}" href="{root}{places[code]}"'
        + (' aria-current="page">' if code == language else ">")
        + f"{name}</a>"
        for code, name in languages().items()
    ]
    shown = version or "0.0.0"
    newest = say(N("The newest version is {version}.")).replace("{version}", version) if version else ""
    values = {
        "policy": POLICY, "card": CARD, "repository": REPOSITORY, "latest": latest, "downloads": "\n".join(items),
        "tools": "\n".join(tools), "shots": "\n".join(shots), "version": newest, "news": news_of(version, language, say),
        "sums": f"{REPOSITORY}/releases/download/v{version}/SHA256SUMS.txt" if version else latest,
        "windows": f"Veil-{shown}-{SYSTEMS[0][3]}", "linux": f"Veil-{shown}-{SYSTEMS[3][3]}",
        "lang": language, "root": root, "here": here, "tongues": " ".join(tongues),
        "alternates": "\n".join(f'<link rel="alternate" hreflang="{code}" href="{ADDRESS}{place}">' for code, place in places.items()),
    }  # fmt: skip
    page = (SITE / "download" / "index.html").read_text(encoding="utf-8")
    return string.Template(said_in(page, say)).substitute(values)


def build(folder: Path, release: tuple[str, dict[str, int]] | None = None) -> None:
    folder.mkdir(parents=True)
    for name in SHARED:
        source = STATIC / name
        if source.is_dir():
            shutil.copytree(source, folder / name)
        else:
            shutil.copy2(source, folder / name)
    for addon in ADDONS:
        if addon.id in LIVE:
            shutil.copytree(addon.ui(), folder / "addons" / addon.id)
    shutil.copytree(SITE / "demo", folder / "demo", ignore=shutil.ignore_patterns("locales", "feeds"))
    shutil.copytree(SITE / "download", folder / "download", ignore=shutil.ignore_patterns("locales"))
    shutil.copytree(ROOT / "docs" / "images", folder / "images")
    shutil.copy2(ROOT / "docs" / "assets" / "social-preview.png", folder / "images")
    shutil.copy2(SITE / "404.html", folder / "404.html")
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    icons = [{**icon, "src": icon["src"].removeprefix("/")} for icon in manifest["icons"]]
    write_json(folder / "manifest.webmanifest", {**manifest, "name": "Veil – Demo", "start_url": ".", "icons": icons})  # fmt: skip
    for language in languages():
        with speaking(language):
            write_json(folder / "demo" / f"addons.{language}.json", spoken(demo_addons()))
            write_json(
                folder / "demo" / f"books.{language}.json", example_books(SITE / "demo" / "books" / language)
            )
            write_json(folder / "demo" / f"feeds.{language}.json", example_feeds(SITE / "demo" / "feeds" / f"{language}.json"))  # fmt: skip
            write_json(folder / "demo" / f"finances.{language}.json", spoken(money_basics()))
            ready = [
                {**{key: getattr(one, key) for key in ("id", "name", "text", "icon")}, "cards": [[card.front, card.back] for card in one.cards()]}
                for one in starters()
            ]  # fmt: skip
            write_json(folder / "demo" / f"starters.{language}.json", ready)
            write_json(
                folder / "demo" / f"kana.{language}.json",
                spoken({name: value for part in KANA for name, value in part().items()}),
            )
        if language != ENGLISH:
            write_words(folder / "words" / language, language)
    names = json.dumps(dict(languages()), ensure_ascii=False)
    (folder / "demo" / "languages.js").write_text(f"export default {names};\n", encoding="utf-8")
    (folder / "index.html").write_text(demo_page(), encoding="utf-8")
    for language in languages():
        place = folder / "download" / ("" if language == ENGLISH else language)
        place.mkdir(exist_ok=True)
        (place / "index.html").write_text(download_page(release, language), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Builds the website.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--release", type=Path, help="what GitHub says about the newest release")
    args = parser.parse_args()
    release = read_release(json.loads(args.release.read_text(encoding="utf-8"))) if args.release else None
    build(args.folder, release)
    print(f"The website is in {args.folder}.")


if __name__ == "__main__":
    main()
