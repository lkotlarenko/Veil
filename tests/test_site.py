# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files of the website: a strict policy, nothing inside of the pages that runs, and only expected releases."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import build_site
import pytest

from veil.app import ADDONS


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
    assert [path.relative_to(site).as_posix() for path in pages] == ["404.html", "download/index.html", "index.html"]  # fmt: skip
    for path in pages:
        page = Page()
        page.feed(path.read_text(encoding="utf-8"))
        rules = dict(rule.strip().split(" ", 1) for rule in page.policy.split(";"))
        assert rules["default-src"] == "'none'", path
        assert rules.get("script-src", "'none'") in {"'self'", "'none'"} and rules["style-src"] == "'self'"
        assert "unsafe" not in page.policy and "*" not in page.policy and "http" not in page.policy
        assert page.inline == [], path


def test_the_pages_work_in_any_folder_and_name_no_other_site(site: Path) -> None:
    for name in ("index.html", "download/index.html"):
        page = Page()
        page.feed((site / name).read_text(encoding="utf-8"))
        for address in page.addresses:
            assert address.startswith(build_site.REPOSITORY) or not re.match(r"/|[a-z]+:", address), address


def test_only_the_parts_of_the_demo_are_published(site: Path) -> None:
    assert {path.name for path in (site / "addons").iterdir()} == set(build_site.LIVE)
    assert {path.suffix for path in site.rglob("*") if path.is_file()} <= {".html", ".css", ".js", ".json", ".png", ".svg", ".webmanifest"}  # fmt: skip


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


def test_links_to_the_website_show_a_picture(site: Path) -> None:
    for name in ("index.html", "download/index.html"):
        text = (site / name).read_text(encoding="utf-8")
        address = re.findall(r'<meta property="og:image" content="([^"]+)">', text)
        assert address == [f"{build_site.ADDRESS}images/social-preview.png"], name
    assert (site / "images" / "social-preview.png").is_file()
