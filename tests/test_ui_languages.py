# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every page in another language. Its texts are the English ones, but longer than most translations and with a mark that nobody sees.

What has no mark is written into the code without a translation, and what no longer fits would not fit in Portuguese either.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import i18n_check
import pytest

from tests.browser import CHECK_DESIGN, OpenPage
from tests.conftest import Serve
from tests.helpers import Browser
from tests.languages import spanish
from veil.app import ADDONS, Application
from veil.core.folders import Folders
from veil.core.versions import State, Versions

MARK = "\u2060"
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
# Names, units, dates of the browser, and what people wrote themselves.
FREE = re.compile(
    r"[\W\d_]*|Veil|FFmpeg|Deno|Tesseract|yt-dlp|whisper\.cpp|llama\.cpp|sherpa-onnx|Xbox|Nintendo|PlayStation|[LR][123]"
    r"|English|Español|Português \(Brasil\)|Owner|Gallery|Open API|Keyed API|picture \d+\.png"
    r"|(Apache-2\.0|Apache-2\.0, GPL-3\.0-or-later|GPL-3\.0-or-later|MIT|Unlicense) ·|https://|[\d.,\s]*[kKMGT]?B|[\d.,]+ ml|[a-zA-Z]"
    r"|(lun|mar|mié|jue|vie|sáb|dom)|(\w+, \d+ de )?\w*(bre|ero|rzo|ril|ayo|nio|lio|sto)( de \d+)?"
    r"|\d+ \w{3} \d{4} · [\d.,]+ [kMG]?B"  # A day in Spanish, and a size.
    r"|of|and a"  # Between two other parts of one marked sentence.
)
LOOK = r"""() => {
  const found = new Set();
  const scope = [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
  const own = e => e.closest('[translate=no], .any-name, code, pre, kbd, script, style, noscript, [lang]:not(html, option)');
  const add = text => { if (text && text.trim()) found.add(text.trim()); };
  const walk = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const e = walk.currentNode.parentElement; if (e.checkVisibility() && !own(e)) add(walk.currentNode.data); }
  for (const e of scope.querySelectorAll('[aria-label], [placeholder], [title], [alt]')) if (e.checkVisibility() && !own(e)) for (const name of ['aria-label', 'placeholder', 'title', 'alt']) add(e.getAttribute(name));
  return [...found];
}"""


def _longer(text: str) -> str:
    """At least as long as a translation usually is. Short texts grow most."""
    if len(text) < 12:
        return f"{MARK}{text}{'na' * max(1, len(text) // 4)}{MARK}"
    return f"{MARK}{text}{' nana' * round(len(text) * 0.3 / 5 + 0.5)}{MARK}"


@pytest.fixture(scope="module")
def words(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    catalogs: dict[str, dict[str, dict[str, Any]]] = {}
    for part in i18n_check.collect():
        if part.folder.is_relative_to(i18n_check.VEIL):
            owner = part.folder.parent.name if part.folder.parent != i18n_check.VEIL else "veil"
            catalogs.setdefault(owner, {})[part.name] = {
                text: {"one": _longer(text), "other": _longer(text)} if text in part.many else _longer(text) for text in part.texts
            }  # fmt: skip
    with spanish(tmp_path_factory.mktemp("words") / "veil", catalogs.pop("veil"), **catalogs):
        yield


@pytest.fixture
def spoken(words: None, filled: Application, browser: Browser) -> Browser:
    browser.post("/api/language", {"language": "es"})
    return browser


def _start(open_page: OpenPage, place: str, **options: Any) -> Any:
    page = open_page(place, locale="es-ES", **options)
    page.locator("main h1, main .addon, dialog[open]").first.wait_for()
    page.wait_for_load_state("networkidle")
    return page


def _unmarked(page: Any, known: str = "") -> list[str]:
    return [text for text in page.evaluate(LOOK) if MARK not in text and not FREE.fullmatch(text) and not re.fullmatch(known or r"\Z.", text)]  # fmt: skip


SETTINGS = [
    "general",
    "navigation",
    "addons",
    "notifications",
    "statistics",
    "users",
    "services",
    "backup",
    "gamepad",
    "security",
    "advanced",
    "credits",
]
PLACES = ["", *(f"#/{addon.id}" for addon in ADDONS), "#/shared", "#/welcome", "#/settings", *(f"#/settings/{name}" for name in SETTINGS)]  # fmt: skip


@pytest.mark.parametrize("place", PLACES)
def test_every_tool_speaks_the_language(spoken: Browser, open_page: OpenPage, place: str) -> None:
    page = _start(open_page, place)
    left = _unmarked(page)
    assert not left, "\n".join(left)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("large", [False, True])
def test_every_tool_has_room_for_longer_texts(spoken: Browser, open_page: OpenPage, place: str, large: bool) -> None:  # fmt: skip
    page = _start(open_page, place, **PHONE)
    if large:
        page.evaluate("import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: 150 }))")
    wrong = page.evaluate(CHECK_DESIGN)
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize("size", [100, 150])
@pytest.mark.parametrize("screen", [PHONE, {}], ids=["phone", "desktop"])
def test_a_theme_is_made_in_every_language(spoken: Browser, open_page: OpenPage, screen: dict[str, Any], size: int) -> None:  # fmt: skip
    page = _start(open_page, "#/settings/appearance", **screen)
    page.evaluate(
        "size => import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: size }))", size
    )
    page.get_by_role("button", name="Make your own theme").click()
    page.locator(".fine-tune > summary").click()
    page.locator(".fine-tune .colour > summary").first.click()
    left = _unmarked(page)
    assert not left, "\n".join(left)
    wrong = page.evaluate(CHECK_DESIGN)
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize("size", [100, 150])
@pytest.mark.parametrize("screen", [PHONE, {}], ids=["phone", "desktop"])
def test_the_first_start_speaks_the_language(
    words: None, chromium: Any, folders: Folders, serve: Serve, screen: dict[str, Any], size: int
) -> None:
    opened: list[str] = []
    app = Application(folders, open_browser=opened.append)
    context = chromium.new_context(locale="es-ES", reduced_motion="reduce", **screen)
    try:
        serve(app)
        app.open_setup()
        page = context.new_page()
        page.goto(opened[-1])
        larger = "size => import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: size }))"
        for step in ("Next", ""):
            page.get_by_role("button", name=step or "Finish").wait_for()
            page.evaluate(larger, size)
            assert not (left := _unmarked(page)), "\n".join(left)
            assert not (wrong := page.evaluate(CHECK_DESIGN)), "\n".join(wrong)
            if step:
                page.get_by_role("button", name=step).click()
    finally:
        context.close()
        app.close()


@pytest.mark.parametrize("size", [100, 150])
def test_the_removal_speaks_the_language(
    spoken: Browser, open_page: OpenPage, filled: Application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int
) -> None:  # fmt: skip
    versions = Versions(filled.folders.data / "app", tmp_path / "installed")
    versions.save(State(current="0.16.0"))
    monkeypatch.setattr(filled.updates, "_versions", versions)
    page = _start(open_page, "#/settings/uninstall", **PHONE)
    page.evaluate(
        "size => import('/kit/prefs.js').then(({ setPrefs }) => setPrefs({ textSize: size }))", size
    )
    for name in ("Make a backup first", "Back", "Remove everything"):
        dialog = page.get_by_role("dialog").last
        button = dialog.get_by_role("button", name=name).last  # Not "Make a backup".
        button.wait_for()
        assert not (left := _unmarked(page)), "\n".join(left)
        assert not (wrong := page.evaluate(CHECK_DESIGN)), "\n".join(wrong)
        button.click()
    page.get_by_role("button", name="Yes, remove everything").wait_for()
    assert not (left := _unmarked(page)), "\n".join(left)
    assert not (wrong := page.evaluate(CHECK_DESIGN)), "\n".join(wrong)
