# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files of the website: a strict policy, nothing inside of the pages that runs, and only expected releases."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import build_site
import pytest

from veil.app import ADDONS
from veil.core.i18n import languages

ROOT = build_site.ROOT
LANGUAGES = languages()
PAGES = ["index.html", "download/es/index.html", "download/index.html", "download/pt-BR/index.html"]


def files(version: str) -> list[dict[str, Any]]:
    return [{"name": f"Veil-{version}-{end}", "size": 1} for *_, end in build_site.SYSTEMS]


FILES = files("1.2.3")


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.policy = ""
        self.inline: list[str] = []
        self.addresses: list[str] = []
        self._script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("http-equiv") == "Content-Security-Policy":
            self.policy = values["content"] or ""
        self.inline += [name for name in values if name == "style" or name.startswith("on")]
        self.addresses += [values[name] or "" for name in ("src", "href", "srcset") if name in values]
        self._script = tag in {"script", "style"}

    def handle_data(self, data: str) -> None:
        if self._script and data.strip():
            self.inline.append(data)

    def handle_endtag(self, tag: str) -> None:
        self._script = False


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("built") / "site"
    build_site.build(folder, build_site.read_release({"tag_name": "v1.2.3", "assets": FILES}))
    return folder


def test_every_page_has_a_strict_policy_and_runs_nothing_of_its_own(site: Path) -> None:
    pages = sorted(site.rglob("*.html"))
    assert [path.relative_to(site).as_posix() for path in pages] == ["404.html", *PAGES[1:], "index.html"]  # fmt: skip
    for path in pages:
        page = Page()
        page.feed(path.read_text(encoding="utf-8"))
        rules = dict(rule.strip().split(" ", 1) for rule in page.policy.split(";"))
        assert rules["default-src"] == "'none'", path
        assert rules.get("script-src", "'none'") in {"'self'", "'none'"} and rules["style-src"] == "'self'"
        assert "unsafe" not in page.policy and "*" not in page.policy and "http" not in page.policy
        assert page.inline == [], path


def test_the_pages_work_in_any_folder_and_name_no_other_site(site: Path) -> None:
    for name in PAGES:
        page = Page()
        page.feed((site / name).read_text(encoding="utf-8"))
        for address in page.addresses:
            assert address.startswith((build_site.REPOSITORY, build_site.ADDRESS)) or not re.match(
                r"/|[a-z]+:", address
            ), address


def test_the_downloads_speak_every_language(site: Path) -> None:
    template = (build_site.SITE / "download" / "index.html").read_text(encoding="utf-8")
    texts = [text for text in re.findall(r"\[\[(.+?)\]\]", template) if len(text) > 25]
    for name in PAGES[1:]:
        page = html.unescape((site / name).read_text(encoding="utf-8"))
        assert "[[" not in page and "{version}" not in page and "$" not in page, name
        english = [text for text in texts if html.unescape(text) in page]
        assert english == (texts if name == "download/index.html" else []), name
        assert page.count("hreflang=") == 2 * len(LANGUAGES) and 'aria-current="page"' in page


def test_every_word_of_the_builder_is_translated(site: Path) -> None:
    page = html.unescape((site / "download" / "es" / "index.html").read_text(encoding="utf-8"))
    for text in ("Desktop app", "Try it here", *(item[2] for item in build_site.SYSTEMS), *(text for _, text in build_site.SHOTS)):  # fmt: skip
        assert text not in page, text


def test_the_news_belong_to_the_version(monkeypatch: pytest.MonkeyPatch) -> None:
    version = json.loads((ROOT / "src" / "veil" / "whats_new.json").read_text(encoding="utf-8"))["version"]
    assert version in build_site.news_of(version, "es", str) and build_site.news_of("0.1.0", "es", str) == ""


def test_a_translation_cannot_end_a_tag() -> None:
    assert build_site.said_in('<p data-a="[[one]]">[[two]]</p>', lambda text: f'{text}"') == '<p data-a="one&quot;">two"</p>'  # fmt: skip


def test_only_the_parts_of_the_demo_are_published(site: Path) -> None:
    assert {path.name for path in (site / "addons").iterdir()} == set(build_site.LIVE)
    books = site / "demo" / "books"
    assert {path.suffix for path in books.rglob("*") if path.is_file()} == {".md"}
    assert {path.suffix for path in site.rglob("*") if path.is_file() and not path.is_relative_to(books)} <= {".html", ".css", ".js", ".json", ".png", ".svg", ".webmanifest"}  # fmt: skip


def test_the_demo_describes_every_addon_like_the_program() -> None:
    described = {item["id"]: item for item in build_site.demo_addons()["all"]}
    for addon in ADDONS:
        item = described[addon.id]
        assert (item["name"], item["description"]) == (addon.name, addon.description)
        assert item["enabled"] is (addon.id in build_site.LIVE)


@pytest.mark.parametrize(
    "answer",
    [
        {"tag_name": 'v1.2.3"><script>', "assets": files('1.2.3"><script>')},
        {"tag_name": "v1.2.3\n", "assets": files("1.2.3\n")},
        {"tag_name": "ytdlp-1", "assets": FILES},
        {"tag_name": "v1.2.3", "assets": FILES[1:]},
        {"tag_name": "v1.2.4", "assets": FILES},
        {},
        None,
    ],
)
def test_a_strange_or_incomplete_release_is_refused(answer: Any) -> None:
    with pytest.raises(SystemExit):
        build_site.read_release(answer)


def test_a_missing_picture_stops_the_build(monkeypatch: pytest.MonkeyPatch) -> None:
    build_site.download_page(None)
    monkeypatch.setattr(build_site, "SHOTS", (("gallery", "Gallery"), ("nowhere", "Nowhere")))
    with pytest.raises(SystemExit, match=r"docs/images: nowhere$"):
        build_site.download_page(None)


def test_links_to_the_website_show_a_picture(site: Path) -> None:
    for name in PAGES:
        text = (site / name).read_text(encoding="utf-8")
        address = re.findall(r'<meta property="og:image" content="([^"]+)">', text)
        assert address == [f"{build_site.ADDRESS}images/social-preview.png"], name
    assert (site / "images" / "social-preview.png").is_file()
