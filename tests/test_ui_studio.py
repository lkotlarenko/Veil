# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The studio for people who write addons, in a real browser: the map, a plan, the first files and the look."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.community import allow, manifest, package
from tests.helpers import wait_for
from tests.test_studio import RIGHTS, plans
from tests.test_ui_community import frame_of, look
from tests.test_ui_folio import DARK, PHONE
from tests.tools import needs_tools, use_tools
from veil.app import Application
from veil.core.community.starter import pack, starter
from veil.core.manifest import check_manifest

expect = playwright.expect
STUDIO = "#/settings/studio"
SMALL = {**PHONE, "viewport": {"width": 320, "height": 640}}
ZOOMED = {"viewport": {"width": 640, "height": 400}, "device_scale_factor": 2}  # A small window with 200 %.


def install_file(page: Any, file: Path) -> None:
    """Install a package like people do. The page is somewhere in the settings."""
    page.goto(page.url.split("#")[0] + "#/settings/addons")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Install from a file").click()
    chooser.value.set_files([str(file)])
    page.get_by_role("dialog").get_by_role("button", name="Install").click()
    expect(page.get_by_text("is ready.")).to_be_visible()


def test_the_way_to_the_studio_and_back(open_page: OpenPage) -> None:
    page = open_page("#/settings/advanced")
    loaded: list[str] = []
    page.on("request", lambda request: loaded.append(request.url) if "/studio/" in request.url else None)
    expect(page.get_by_role("link", name="Open the studio")).to_be_visible()
    assert not loaded  # Nothing of it costs anything before.
    page.get_by_role("link", name="Open the studio").click()
    expect(page.get_by_role("heading", name="Build an addon")).to_be_visible()
    assert loaded
    parts = page.get_by_role("group", name="How an addon plugs into Veil")
    for name, text in (("Your program", "Deno"), ("The gate", "permissions"), ("What Veil lends you", "SQLite"), ("The world outside", "public addresses"), ("The bridge", "messages")):  # fmt: skip
        parts.get_by_role("button", name=name).click()
        expect(page.locator(".studio .card h2")).to_have_text(name)
        expect(page.locator(".studio .card")).to_contain_text(text)
    expect(parts.get_by_role("button", name="The bridge")).to_have_attribute("aria-pressed", "true")
    assert page.locator(".studio-lines path.on").count() == 3
    page.get_by_role("link", name="Plan yours").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="How addons are made")).to_be_visible()
    assert page.evaluate("location.hash") == "#/settings/advanced"


def test_from_a_plan_to_an_addon_that_works(open_page: OpenPage, veil: Application, tmp_path: Path) -> None:
    allow(veil)
    page = open_page(f"{STUDIO}/build")
    load, preview = page.get_by_role("button", name="Download the first files"), page.locator(".studio-preview")  # fmt: skip
    expect(preview.get_by_role("status")).to_contain_text("Write your name")
    expect(load).to_be_disabled()
    page.get_by_label("Your name").fill("Ada")
    page.get_by_label("Name", exact=True).fill("Gallery")
    expect(preview.get_by_role("status")).to_contain_text("like a part of Veil")
    page.get_by_label("Name", exact=True).fill("Tee & Törtchen")
    page.get_by_label("What it does").fill("Keeps <b>recipes</b>.")
    page.get_by_role("button", name="Choose an icon").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Search for an icon").fill("leaf")
    dialog.get_by_role("button", name="leaf", exact=True).click()
    page.get_by_role("switch", name="Offer files to other tools").click()
    expect(page.get_by_role("switch", name="Keep files of its own")).to_be_checked()
    page.get_by_role("switch", name="Keep a list of its own").click()
    page.get_by_role("switch", name="Use the internet").click()
    expect(preview.get_by_role("status")).to_contain_text("at least one server")
    page.get_by_label("Servers that it may ask").fill("api.example.org")
    page.get_by_label("Servers that it may ask").press("Enter")
    # A setting with its own dialog.
    page.get_by_role("button", name="Add a setting").click()
    dialog.get_by_label("Name").fill("Cups")
    dialog.get_by_role("button", name="Number").click()
    dialog.get_by_label("Largest").fill("5")
    dialog.get_by_label("At the beginning").fill("9")
    dialog.get_by_role("button", name="Add", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("between the smallest and the largest")
    dialog.get_by_label("At the beginning").fill("2")
    dialog.get_by_role("button", name="Add", exact=True).click()
    page.get_by_label("Short texts for the homepage").fill("Cups today")
    page.get_by_label("Short texts for the homepage").press("Enter")
    page.locator("summary", has_text="Buttons of a gamepad").click()
    page.get_by_label("X, or the left one").fill("Brew")
    expect(preview.locator("[data-file='veil-addon.json'] pre")).to_contain_text("Brew")
    expect(preview.get_by_role("status")).to_contain_text("Everything fits")
    plan = json.loads(preview.locator("[data-file='veil-addon.json'] pre").inner_text())
    assert (
        plan["id"] == "tee-tortchen" and plan["icon"] == "leaf" and plan["migrations"] == ["database/1.sql"]
    )
    assert plan["permissions"] == {"database": True, "library": True, "offer_files": ["text"], "network": ["api.example.org"]}  # fmt: skip
    assert plan["settings_schema"] == [{"name": "cups", "kind": "number", "label": "Cups", "minimum": 0, "maximum": 5, "default": 2}]  # fmt: skip
    assert plan["gamepad_actions"] == [{"name": "brew", "label": "Brew", "button": "west"}]
    # The same question that others will get.
    page.get_by_role("button", name="See the question").click()
    for text in ("Tee & Törtchen", "Ada", "not part of Veil", "api.example.org", "Offer files to other tools", "Some risk"):  # fmt: skip
        expect(dialog).to_contain_text(text)
    look(page, "studio-question")
    dialog.get_by_role("button", name="Install").click()
    expect(page.get_by_text("This was only a preview.")).to_be_visible()
    assert veil.community.public()["installed"] == []
    # The plan is still there after another part of the studio.
    page.get_by_role("link", name="Look", exact=True).click()
    page.get_by_role("link", name="Plan yours").click()
    expect(page.get_by_label("Name", exact=True)).to_have_value("Tee & Törtchen")
    expect(load).to_be_enabled()
    with page.expect_download() as download:
        load.click()
    assert download.value.suggested_filename == "tee-tortchen.zip"
    with zipfile.ZipFile(io.BytesIO(Path(download.value.path()).read_bytes())) as archive:
        archive.extractall(tmp_path)
    # Packed like the README says, it can be installed and works.
    folder, package = tmp_path / "tee-tortchen", tmp_path / "tea.veiladdon"
    with zipfile.ZipFile(package, "w") as archive:
        for path in folder.rglob("*"):
            archive.write(path, path.relative_to(folder).as_posix())
    install_file(page, package)
    page.goto(page.url.split("#")[0] + "#/x-tee-tortchen")
    frame = frame_of(page)
    expect(frame.get_by_text("Keeps <b>recipes</b>.")).to_be_visible()
    frame.get_by_label("New entry").fill("Green tea")
    frame.get_by_role("button", name="Add", exact=True).click()
    expect(frame.get_by_role("list", name="Entries")).to_contain_text("Green tea")
    frame.get_by_role("button", name="Make a file").click()
    expect(frame.get_by_role("list", name="Files")).to_contain_text("hello.txt")


@pytest.mark.parametrize("options", [{}, DARK, PHONE])
def test_the_studio_helps_with_a_proposal(
    open_page: OpenPage, tmp_path: Path, options: dict[str, Any]
) -> None:
    page = open_page(f"{STUDIO}/share", expect="400", **options)
    make = page.get_by_role("button", name="Make the file for the list")
    expect(make).to_be_disabled()
    look(page, f"studio-share-{len(options)}")
    file = tmp_path / "hello.veiladdon"
    file.write_bytes(package(manifest(homepage="https://github.com/ada/hello")))
    page.get_by_label("Addon file").set_input_files(file)
    page.get_by_label("Public address of this file").fill(
        "https://github.com/ada/hello/raw/main/hello-1.0.0.veiladdon"
    )
    with page.expect_download() as download:
        make.click()
    assert download.value.suggested_filename == "hello.json"
    assert json.loads(Path(download.value.path()).read_text(encoding="utf-8"))["id"] == "hello"
    page.get_by_label("Public address of this file").fill("http://example.org/hello.veiladdon")
    make.click()
    expect(page.locator("form .problem")).to_contain_text("public address")


@needs_tools
@pytest.mark.parametrize("name", ["nothing", "everything", "input_files"])
def test_the_first_files_run(name: str, open_page: OpenPage, veil: Application, tmp_path: Path) -> None:
    use_tools(veil)
    allow(veil)
    page = open_page("#/settings/addons")
    (tmp_path / "a.veiladdon").write_bytes(pack(starter(check_manifest(plans()[name]))))
    install_file(page, tmp_path / "a.veiladdon")
    page.goto(page.url.split("#")[0] + "#/x-my-tool")
    frame = frame_of(page)
    if name != "everything":
        frame.get_by_role("button", name="Say hello").click()
        expect(frame.locator(".answer")).to_have_text("Hello!")
        return
    frame.get_by_label("Your name").fill("Ada")
    frame.get_by_role("button", name="Say hello").click()
    expect(frame.locator(".answer")).to_have_text("Hello Ada!", timeout=20_000)
    frame.get_by_role("button", name="Count", exact=True).click()
    expect(frame.locator(".answer")).to_contain_text("Pressed 1 times")
    frame.get_by_role("button", name="Make a card").click()
    expect(frame.locator(".answer")).to_have_text("The card is ready.")
    frame.get_by_role("button", name="Show something").click()
    expect(frame.locator(".answer")).to_have_text("Look at the homepage.")
    for label, answer in (("Put today into the calendar", "Your calendar can show it now."), ("Count this press", "It is in your statistics."),
                          ("Let the search find something", "Look for “hello”"), ("Do not rest", "ready for ten minutes"), ("Remind me in a minute", "in a minute")):  # fmt: skip
        frame.get_by_role("button", name=label).click()
        expect(frame.locator(".answer")).to_contain_text(answer)
    frame.get_by_role("button", name="Share a greeting").click()
    expect(page.get_by_role("dialog")).to_contain_text("Share “A greeting”")
    page.keyboard.press("Escape")
    wait_for(lambda: any(addon.id == "x-my-tool" for addon in veil.addons.addons.values()))
    look(page, "studio-everything")


def test_the_author_script_agrees_with_the_starter(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    """What the studio hands out has none of the mistakes that the script warns about."""
    import addon as author

    for name, plan in plans().items():
        folder = tmp_path / name.replace(" ", "-")
        for path, text in starter(check_manifest(plan)).items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        assert author.main(["check", str(folder)]) == 0
        said = capsys.readouterr().out
        assert "Look at this" not in said, (name, said)


def test_the_look_can_be_copied(open_page: OpenPage) -> None:
    page = open_page(f"{STUDIO}/look")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    for button, text in (("Copy var(--accent)", "var(--accent)"), ("Copy: Buttons", "button({ label: 'Save', icon: 'save', kind: 'primary', onClick })")):  # fmt: skip
        page.get_by_role("button", name=button, exact=True).click()
        wait_for(lambda: page.evaluate("navigator.clipboard.readText()") == text)  # noqa: B023 - it is asked at once
    page.get_by_label("Search for an icon").fill("arrow left")
    found = page.locator(".studio-icon:visible").all_inner_texts()
    assert "arrow-left" in found and all("arrow" in name and "left" in name for name in found), found
    page.get_by_role("button", name="arrow-left", exact=True).click()
    wait_for(lambda: page.evaluate("navigator.clipboard.readText()") == "arrow-left")
    page.get_by_label("Search for an icon").fill("nothing like it")
    expect(page.get_by_text("No icon has this name.")).to_be_visible()


@pytest.mark.parametrize("options", [{}, DARK, PHONE, SMALL, ZOOMED], ids=["light", "dark", "phone", "small", "zoomed"])  # fmt: skip
def test_the_studio_fits_everywhere(open_page: OpenPage, options: dict[str, Any], request: pytest.FixtureRequest) -> None:  # fmt: skip
    name = request.node.callspec.id
    page = open_page(STUDIO, **options)
    expect(page.locator(".studio-lines path")).to_have_count(5)
    look(page, f"studio-map-{name}")
    page.evaluate(f"sessionStorage.setItem('veil.studio', {json.dumps(json.dumps({'author': 'Ada', 'rights': list(RIGHTS), 'program': True, 'hosts': ['very-long-name-of-a-server.somewhere.example.org'], 'widgets': ['One', 'Two'], 'fields': [{'kind': 'choice', 'label': 'A name that is much longer than others', 'help': '', 'usual': 'a', 'least': '0', 'most': '1', 'choices': ['a', 'b']}]}))})")  # fmt: skip
    page.get_by_role("link", name="Plan yours").click()
    expect(page.locator(".studio-preview").get_by_role("status")).to_contain_text("Everything fits")
    look(page, f"studio-build-{name}")
    page.get_by_role("button", name="Add a setting").click()
    for kind in ("Number", "Text", "Choice", "Secret"):
        page.get_by_role("dialog").get_by_role("button", name=kind, exact=True).click()
        assert page.evaluate(CHECK_DESIGN) == []
    look(page, f"studio-setting-{name}")
    page.keyboard.press("Escape")
    page.get_by_role("link", name="Look", exact=True).click()
    expect(page.locator(".studio-icon").first).to_be_visible()
    look(page, f"studio-look-{name}")


def test_the_studio_works_with_a_gamepad(open_page: OpenPage) -> None:
    page = open_page(STUDIO)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".studio-place").first).to_be_visible()
    pad = Pad(page)
    pad.go_to("The gate", ways=("RIGHT",))
    pad.press("A")
    expect(page.locator(".studio .card h2")).to_have_text("The gate")
    pad.walk_to("Plan yours")
    pad.press("A")
    expect(page.get_by_label("Your name")).to_be_visible()
    pad.press("B")
    wait_for(lambda: page.evaluate("location.hash") == "#/settings/advanced")


def test_a_late_answer_never_replaces_a_newer_one(open_page: OpenPage) -> None:
    page = open_page(f"{STUDIO}/build")
    shown = page.locator(".studio-preview")
    page.get_by_label("Your name").fill("Ada")
    page.get_by_label("Name", exact=True).fill("First")
    expect(shown).to_contain_text('"First"')
    waiting: list[Any] = []

    def hold(route: Any) -> None:
        if "Second" in route.request.post_data and not waiting:
            waiting.append(route)
        else:
            route.continue_()

    page.route("**/api/studio/check", hold)
    page.get_by_label("Name", exact=True).fill("Second")
    wait_for(lambda: page.evaluate("true") and waiting)
    page.get_by_label("Name", exact=True).fill("Third")
    expect(shown).to_contain_text('"Third"')
    with page.expect_response("**/api/studio/check"):
        waiting[0].continue_()
    page.evaluate("() => new Promise(done => setTimeout(done, 100))")
    expect(shown).to_contain_text('"Third"')
