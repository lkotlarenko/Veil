# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures in Notes in a real browser: pasted, dropped, looked at, copied and handed to other tools."""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import pytest

from tests.browser import CHECK_DESIGN, FAKE_PAD, OpenPage, Pad, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser, finish, wait_for
from tests.test_notes_pictures import picture
from veil.app import Application

expect = playwright.expect
DESKTOP = {"viewport": {"width": 1280, "height": 800}}
PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True, "is_mobile": True}
SMALL_PHONE = {"viewport": {"width": 320, "height": 640}, "has_touch": True, "is_mobile": True}
RIGHTS = ["clipboard-read", "clipboard-write"]
API = "/api/addons/notes/"
GIVE = """(element, [kind, name, text, data]) => {
    const files = new DataTransfer();
    if (name) files.items.add(new File([Uint8Array.from(atob(data), sign => sign.charCodeAt(0))], name, { type: name.endsWith('.png') ? 'image/png' : 'application/zip' }));
    if (text) files.setData('text/plain', text);
    const event = kind === 'paste' ? new ClipboardEvent('paste', { clipboardData: files, bubbles: true, cancelable: true }) : new DragEvent('drop', { dataTransfer: files, bubbles: true, cancelable: true });
    return element.dispatchEvent(event);
}"""


def give(place: Any, kind: str, name: str = "Shot.png", text: str = "") -> bool:
    """Paste or drop a picture. The answer tells whether the browser does its usual work with it."""
    return bool(place.evaluate(GIVE, [kind, name, text, base64.b64encode(picture(size=(640, 400))).decode()]))


def send(browser: Browser, name: str, share: bool = True) -> str:
    reply = browser.send("POST", f"{API}picture?name={name}{'&share=1' if share else ''}", picture(size=(640, 400)), {"Content-Type": "application/octet-stream"})  # fmt: skip
    return str(reply.json["picture"]["id"])


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_screenshot_appears_at_once_on_the_other_device(open_page: OpenPage, theme: str) -> None:
    computer = open_page("#/notes", color_scheme=theme, permissions=RIGHTS, **DESKTOP)
    phone = open_page("#/notes", color_scheme=theme, permissions=RIGHTS, **SMALL_PHONE)
    field = computer.get_by_role("textbox", name="A text, a link or some code")
    assert give(field, "paste") is False
    image = phone.get_by_role("button", name="Show Shot in full size")
    expect(image).to_be_visible()
    wait_for(lambda: phone.evaluate("() => document.querySelector('.notes-picture img').naturalWidth > 0"))
    expect(phone.locator(".notes-clip")).to_contain_text("Picture, 640 × 400")
    assert phone.evaluate(CHECK_DESIGN) == computer.evaluate(CHECK_DESIGN) == []
    phone.get_by_role("button", name="Copy: Shot").click()
    expect(phone.get_by_text("Copied.")).to_be_visible()
    assert phone.evaluate("async () => (await navigator.clipboard.read())[0].types") == ["image/png"]
    with phone.expect_download() as download:
        phone.get_by_role("link", name="Download: Shot").click()
    assert download.value.suggested_filename == "Shot.png"
    image.click()
    viewer = phone.get_by_role("dialog", name="Viewer")
    expect(viewer).to_be_visible()
    assert (
        viewer.locator("img")
        .get_attribute("src")
        .endswith(image.locator("img").get_attribute("src").split("?")[0])
    )
    assert phone.evaluate(CHECK_DESIGN) == []
    phone.keyboard.press("Escape")
    expect(viewer).to_be_hidden()
    # What the browser copied can be pasted on the same page.
    phone.get_by_role("button", name="Paste and share").click()
    expect(computer.locator(".notes-clip")).to_have_count(2)


def test_text_with_a_picture_of_it_stays_text(open_page: OpenPage) -> None:
    page = open_page("#/notes", **DESKTOP)
    field = page.get_by_role("textbox", name="A text, a link or some code")
    assert give(field, "paste", text="A cell of a table") is True
    assert give(field, "drop", name="Letter.zip") is False
    expect(page.get_by_text("Use Drop for other files.")).to_be_visible()
    assert give(page.get_by_role("heading", name="On all your devices"), "drop") is False
    expect(page.locator(".notes-clip")).to_have_count(1)


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_note_with_pictures(open_page: OpenPage, browser: Browser, size: dict[str, Any], theme: str, tmp_path: Path) -> None:  # fmt: skip
    page = open_page("#/notes/note/new", color_scheme=theme, **size)
    page.get_by_role("textbox", name="Title").fill("Kitchen")
    area = page.get_by_role("textbox", name="Text", exact=True)
    area.fill("Before")
    assert give(area, "paste", name="Wall.png") is False
    expect(area).to_have_value(re.compile(r"^Before\n!\[Wall\]\(image:[0-9a-f]{32}\)\n$"))
    (tmp_path / "Floor [1].png").write_bytes(picture())
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Picture", exact=True).click()
    chooser.value.set_files(tmp_path / "Floor [1].png")
    expect(area).to_have_value(re.compile(r"Floor 1\]\(image:"))
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Done").click()
    expect(page.locator(".notes-page img")).to_have_count(2)
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []
    page.get_by_role("button", name="Show Wall in full size").click()
    viewer = page.get_by_role("dialog", name="Viewer")
    expect(viewer.get_by_text("1 of 2")).to_be_visible()
    page.keyboard.press("ArrowRight")
    expect(viewer.get_by_text("Floor 1", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    page.reload()
    expect(page.locator(".notes-page img")).to_have_count(2)
    page.get_by_role("button", name="All notes").click()
    expect(page.get_by_role("link", name="Kitchen")).to_contain_text("Before Wall Floor 1")


def test_a_missing_picture_is_explained(open_page: OpenPage, browser: Browser) -> None:
    note = browser.post(f"{API}save", {"body": f"![Wall](image:{'0' * 32})"}).json["note"]["id"]
    page = open_page(f"#/notes/note/{note}", **SMALL_PHONE)
    expect(page.get_by_text("Wall: this picture is missing.")).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


def test_a_picture_goes_to_a_folder_to_drop_and_to_a_tool(
    open_page: OpenPage, browser: Browser, filled: Application, tmp_path: Path
) -> None:
    send(browser, "Shot.png")
    page = open_page("#/notes", **DESKTOP)
    use = page.get_by_role("button", name="Use in another tool: Shot")
    dialog = page.get_by_role("dialog", name="What would you like to do?")
    use.click()
    assert page.evaluate(CHECK_DESIGN) == []
    dialog.get_by_role("button", name="Save to a folder").click()
    expect(page.get_by_text("Saved as “Shot.png” in “media”.")).to_be_visible()
    assert (tmp_path / "media" / "Notes" / "Shot.png").is_file()
    use.click()
    dialog.get_by_role("button", name="Save in Drop").click()
    expect(page.get_by_text("Saved in Drop.")).to_be_visible()
    assert [file["name"] for file in browser.get("/api/addons/drop/files").json["files"]] == ["Shot.png"]
    use.click()
    dialog.get_by_role("button", name="Change the format").click()
    expect(page.get_by_role("heading", name="Converter")).to_be_visible()
    expect(page.locator("main").get_by_text("Shot.png", exact=True)).to_be_visible()


def test_a_picture_goes_on_a_flashcard(open_page: OpenPage, browser: Browser) -> None:
    send(browser, "Shot.png")
    page = open_page("#/notes", **PHONE)
    page.get_by_role("button", name="Use in another tool: Shot").click()
    page.get_by_role("dialog", name="What would you like to do?").get_by_role(
        "button", name="Put on a card"
    ).click()
    expect(page.get_by_role("heading", name="New card")).to_be_visible()
    front = page.get_by_role("textbox", name="Front")
    expect(front).to_have_value(re.compile(r"^!\[\]\(.+\.png\)$"))
    expect(page.locator(".cd-card img").first).to_be_visible()
    assert page.evaluate(CHECK_DESIGN) == []


@pytest.mark.parametrize("where", ["On all your devices", "In a new note"])
def test_a_picture_of_the_gallery_comes_to_notes(open_page: OpenPage, browser: Browser, filled: Application, where: str) -> None:  # fmt: skip
    page = open_page("#/gallery", **DESKTOP)
    page.get_by_role("button", name="picture 001.png").click()
    page.get_by_role("button", name="Use in another tool").click()
    page.get_by_role("dialog", name="What would you like to do?").get_by_role(
        "button", name="Send to Notes"
    ).click()
    page.get_by_role("dialog", name="Where should the picture go?").get_by_role("button", name=where).click()
    if where == "In a new note":
        expect(page.locator(".notes-page img")).to_have_count(1)
    else:
        expect(page.locator(".notes-clip img")).to_have_count(1)


def test_the_result_of_a_tool_goes_on_to_notes(
    open_page: OpenPage, browser: Browser, filled: Application
) -> None:
    """Whoever changes a picture in the Editor or Converter does not have to save it first."""
    ref = f"notes:image-{send(browser, 'Shot.png')}"
    job = browser.post(
        "/api/addons/converter/start", {"files": [ref], "formats": {"image": "webp"}, "folder": ""}
    ).json["job"]
    assert finish(filled.jobs, job["id"]).state == "succeeded"
    reply = browser.post(f"{API}bring-pictures", {"files": [f"job:{job['id']}"], "share": True})
    assert reply.status == 200, reply.json
    assert reply.json["pictures"][0]["file"] == "Shot.webp"
    for wrong in ("job:", "job:x", "job:../../a", f"job:{'0' * 32}"):
        assert browser.post(f"{API}bring-pictures", {"files": [wrong]}).status == 400


def test_pictures_work_with_a_gamepad(open_page: OpenPage, browser: Browser) -> None:
    send(browser, "Shot.png")
    page = open_page("#/notes", **DESKTOP)
    page.context.add_init_script(FAKE_PAD)
    page.reload()
    expect(page.locator(".notes-clip")).to_have_count(1)
    pad = Pad(page)
    pad.walk_to("Show Shot in full size")
    pad.press("A")
    expect(page.get_by_role("dialog", name="Viewer")).to_be_visible()
    pad.press("B")
    expect(page.get_by_role("dialog", name="Viewer")).to_be_hidden()
    pad.walk_to("Use in another tool: Shot")
    pad.press("A")
    expect(page.get_by_role("dialog", name="What would you like to do?")).to_be_visible()
