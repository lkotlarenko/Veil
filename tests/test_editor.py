# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Editor through its addresses, like the page uses it."""

from __future__ import annotations

import io
import json
import time
import zipfile
from collections import namedtuple
from typing import Any

import pytest
from PIL import ExifTags, Image

from tests.helpers import Browser, finish, wait_for
from tests.test_editor_engine import TEXT, corners, names, save, scene, with_details
from tests.test_media_tools import Desk, desk, digest  # noqa: F401 - a fixture
from veil.addons.editor.presets import BUILT_IN, MAX_PRESETS
from veil.core.job import CANCELLED, FAILED, SUCCEEDED, Job
from veil.core.media import pictures

BASE = "/api/addons/editor"


@pytest.fixture
def table(desk: Desk) -> Desk:  # noqa: F811
    """Three pictures of different kinds."""
    save(corners(), desk.media / "one.jpg", quality=95, exif=with_details().tobytes())
    save(corners((200, 400)), desk.media / "two.png")
    save(corners(), desk.media / "three.webp", quality=95)
    return desk


def export(table: Desk, files: list[str], **options: Any) -> Any:
    own = dict(zip(files, table.refs(*files), strict=True))
    options["own"] = {own[name]: recipe for name, recipe in options.pop("own", {}).items()}
    return table.start("editor", files, **{"format": "same", **options})


def run(table: Desk, files: list[str], **options: Any) -> Job:
    reply = export(table, files, **options)
    assert reply.status == 200, reply.json
    return table.end(reply.json["job"]["id"])


# --- Export ---


def test_many_pictures_share_edits_and_one_differs(table: Desk) -> None:
    before = {path: digest(path) for path in table.media.iterdir()}
    job = run(table, ["one.jpg", "two.png", "three.webp"], shared={"turn": 90, "saturation": -100},
              own={"two.png": {"turn": 180, "saturation": 0, "crop": [0, 0, 0.5, 0.5]}})  # fmt: skip
    assert (job.state, job.error) == (SUCCEEDED, "")
    assert [row["name"] for row in job.result["files"]] == ["one.jpg", "two.png", "three.webp"]
    folder = table.media / "Edited"
    one, two, three = (
        Image.open(io.BytesIO((folder / name).read_bytes())) for name in ("one.jpg", "two.png", "three.webp")
    )
    assert one.size == three.size == (200, 400) and two.size == (100, 200)
    red, green, blue = one.convert("RGB").getpixel((30, 30))  # type: ignore[misc]
    assert max(red, green, blue) - min(red, green, blue) < 6
    assert names(two)[0] == "Y"
    assert {path: digest(path) for path in table.media.iterdir() if path.is_file()} == before
    assert table.gallery.index.count() == 6 and table.leftovers() == []  # The gallery knows the new files.


def test_nothing_is_ever_replaced(table: Desk) -> None:
    for expected in ("one.jpg", "one (2).jpg", "one (3).jpg"):
        assert run(table, ["one.jpg"], shared={"exposure": 10}).result["files"][0]["name"] == expected


@pytest.mark.parametrize("form", ["jpg", "png", "webp", "avif"])
def test_the_place_stays_private_unless_it_is_wanted(table: Desk, form: str) -> None:
    for details in (False, True):
        job = run(table, ["one.jpg"], format=form, details=details)
        data = (table.media / "Edited" / job.result["files"][0]["name"]).read_bytes()
        assert (b"SecretCamera" in data) == details
        assert bool(Image.open(io.BytesIO(data)).getexif().get_ifd(ExifTags.IFD.GPSInfo)) == details


def test_results_can_be_a_download(table: Desk) -> None:
    reply = table.start("editor", ["one.jpg", "two.png"], to_gallery=False, format="jpg", shared={}, own={})
    job = table.end(reply.json["job"]["id"])
    assert job.state == SUCCEEDED and job.file == "Edited.zip"
    assert not (table.media / "Edited").exists()


def test_one_broken_picture_does_not_stop_the_others(table: Desk) -> None:
    (table.media / "broken.jpg").write_bytes(b"\xff\xd8\xff nothing")
    job = run(table, ["one.jpg", "broken.jpg"], shared={"exposure": 10})
    assert job.state == SUCCEEDED
    assert [row["state"] for row in job.result["files"]] == ["done", "failed"]
    assert "damaged" in job.result["files"][1]["note"] and table.leftovers() == []


@pytest.mark.parametrize(
    "wrong",
    [{"format": "exe"}, {"format": ""}, {"shared": {"path": "/etc/passwd"}}, {"shared": []}, {"own": []},
     {"shared": {"mark": {**TEXT, "text": "x" * 500}}}, {"files": ["/etc/passwd"]}, {"files": ["gallery:../x"]},
     {"files": []}, {"files": ["gallery:1"] * 101}, {"folder": "/etc"},
     {"shared": {"mark": {"kind": "picture", "ref": "../../etc/passwd", "name": "", "place": "top-left", "size": 9, "opacity": 9}}}],
)  # fmt: skip
def test_wrong_requests_start_nothing(table: Desk, wrong: dict[str, Any]) -> None:
    data = {
        "files": table.refs("one.jpg"),
        "folder": table.folder,
        "format": "same",
        "shared": {},
        "own": {},
        **wrong,
    }
    reply = table.browser.post(f"{BASE}/start", data)
    assert reply.status in (400, 404) and reply.json["error"] and "/etc" not in reply.json["error"]
    assert table.tasks() == []


def test_a_hundred_pictures_with_own_edits_fit_into_one_request(table: Desk) -> None:
    for number in range(100):
        (table.media / f"n{number}.jpg").write_bytes((table.media / "one.jpg").read_bytes())
    table.gallery.index.scan(lambda: None, lambda seen: None)
    refs = [f"gallery:{row['id']}" for row in table.veil.database.read("SELECT id FROM gallery_media")][:100]
    long = {
        "mark": {**TEXT, "text": "ü" * 80},
        "crop": [0.12345, 0.12345, 0.5, 0.5],
        "exposure": 50,
        "contrast": -50,
    }
    reply = table.browser.post(f"{BASE}/start", {"files": refs, "folder": "", "format": "jpg", "shared": long,
                                                 "own": dict.fromkeys(refs, long)})  # fmt: skip
    assert reply.status == 200, reply.json
    table.veil.jobs.cancel(reply.json["job"]["id"])
    assert table.end(reply.json["job"]["id"]).state == CANCELLED


def test_a_batch_can_be_stopped_in_the_middle_of_a_picture(table: Desk) -> None:
    names_ = [f"large{number}.jpg" for number in range(4)]
    save(scene((9000, 9000)), table.media / names_[0])
    for name in names_[1:]:
        (table.media / name).write_bytes((table.media / names_[0]).read_bytes())
    job_id = export(table, names_, shared={"angle": 20, "sharpen": 100}, format="avif").json["job"]["id"]
    wait_for(lambda: (job := table.veil.jobs.get(job_id)) and job.state == "running", 10)
    time.sleep(0.7)
    started = time.monotonic()
    table.veil.jobs.cancel(job_id)
    assert finish(table.veil.jobs, job_id).state == CANCELLED and time.monotonic() - started < 4
    assert table.leftovers() == [] and not list(table.media.glob("Edited/*"))


def test_a_picture_that_takes_too_long_is_given_up(table: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    save(scene((9000, 9000)), table.media / "large.jpg")
    monkeypatch.setattr(pictures.ask_for_picture, "__defaults__", (None, 0.5, {}))
    started = time.monotonic()
    job = run(table, ["large.jpg"], shared={"angle": 20, "sharpen": 100}, format="avif")
    assert job.state == FAILED and time.monotonic() - started < 10 and table.leftovers() == []


def test_a_full_disk_is_noticed_before_the_work(table: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda path: usage(10**12, 10**12, 10))
    reply = export(table, ["one.jpg"], shared={})
    assert reply.status >= 400 and "disk space" in reply.json["error"] and table.tasks() == []


# --- Preview ---


def test_previews_come_as_pictures_and_are_never_kept(table: Desk) -> None:
    (ref,) = table.refs("one.jpg")
    assert table.browser.post(f"{BASE}/measure", {"file": ref}).json == {
        "ok": True,
        "width": 400,
        "height": 200,
    }
    smaller = {"turn": 90, "crop": [0, 0, 0.5, 1], "size": [0, 100]}
    assert table.browser.post(f"{BASE}/measure", {"file": ref, "recipe": smaller}).json == {
        "ok": True,
        "width": 25,
        "height": 100,
    }
    reply = table.browser.post(f"{BASE}/preview", {"file": ref, "recipe": {"turn": 90}, "edge": 800})
    assert reply.status == 200 and reply.headers["content-type"] == "image/jpeg"
    assert "no-store" in reply.headers["cache-control"]
    assert Image.open(io.BytesIO(reply.body)).size == (200, 400)


@pytest.mark.parametrize(
    "wrong",
    [
        {"file": "/etc/passwd"},
        {"file": ""},
        {"file": ["x"]},
        {"recipe": None},
        {"recipe": {"turn": 7}},
        {"format": "exe"},
    ],
)
def test_wrong_previews_are_refused(table: Desk, wrong: dict[str, Any]) -> None:
    (ref,) = table.refs("one.jpg")
    reply = table.browser.post(f"{BASE}/preview", {"file": ref, "recipe": {}, "edge": 800, **wrong})
    assert reply.status in (400, 404) and reply.json["error"]


def test_strangers_see_nothing(table: Desk) -> None:
    (ref,) = table.refs("one.jpg")
    stranger = Browser(table.browser.port)
    for route in ("preview", "measure", "start", "presets/create", "presets/rename", "presets/remove"):
        assert stranger.post(f"{BASE}/{route}", {"file": ref, "recipe": {}}).status in (401, 403)
    assert stranger.get(f"{BASE}/options").status == 401


# --- Presets ---


def presets(browser: Browser) -> list[dict[str, Any]]:
    return [preset for preset in browser.get(f"{BASE}/options").json["presets"] if preset["own"]]


def test_presets_are_made_renamed_and_deleted(table: Desk) -> None:
    browser = table.browser
    recipe = {"exposure": 20, "turn": 90, "crop": [0, 0, 0.5, 0.5], "contrast": 0, "mark": TEXT}
    made = browser.post(f"{BASE}/presets/create", {"name": "  My\nlook ", "recipe": recipe})
    assert made.status == 200
    (preset,) = presets(browser)
    assert preset["name"] == "My look" and preset["recipe"] == {"exposure": 20, "mark": TEXT}  # Not the crop.
    assert browser.post(f"{BASE}/presets/rename", {"id": preset["id"], "name": "MY LOOK"}).status == 200
    assert presets(browser)[0]["name"] == "MY LOOK"
    assert browser.post(f"{BASE}/presets/remove", {"id": preset["id"]}).json["presets"][-1]["own"] is False
    assert presets(browser) == []


def test_wrong_presets_are_explained(table: Desk) -> None:
    def create(name: Any, recipe: Any) -> str:
        reply = table.browser.post(f"{BASE}/presets/create", {"name": name, "recipe": recipe})
        assert reply.status == 400
        return str(reply.json["error"])

    good = {"exposure": 5}
    assert "name" in create("", good) and "name" in create(" \n", good) and "40" in create("x" * 41, good)
    assert "comes with Veil" in create("vivid", good) and "nothing to save" in create("Mine", {"turn": 90})
    assert "understand" in create("Mine", {"script": "<img>"})
    upload = {
        "kind": "picture",
        "ref": f"upload:{'a' * 32}",
        "name": "x",
        "place": "top-left",
        "size": 10,
        "opacity": 50,
    }
    assert "Gallery" in create("Mine", {"mark": upload})
    assert table.browser.post(f"{BASE}/presets/create", {"name": "Straße", "recipe": good}).status == 200
    assert "already" in create("STRASSE", good)
    for wrong in ("original", "0 OR 1=1", "", "99", "٣"):
        assert table.browser.post(f"{BASE}/presets/rename", {"id": wrong, "name": "New"}).status == 404


def test_there_is_a_limit_for_presets(table: Desk) -> None:
    for number in range(MAX_PRESETS):
        table.veil.database.write(
            "INSERT INTO editor_presets (name, version, recipe) VALUES (?, 1, ?)",
            f"n{number}",
            json.dumps({"fade": 5}),
        )
    reply = table.browser.post(f"{BASE}/presets/create", {"name": "One more", "recipe": {"fade": 5}})
    assert reply.status == 400 and str(MAX_PRESETS) in reply.json["error"]


def test_damaged_presets_do_not_break_the_page(table: Desk) -> None:
    for name, version, recipe in (
        ("a", 1, "nonsense"),
        ("b", 9, "{}"),
        ("c", 1, "[1]"),
        ("d", 1, '{"exposure": "x"}'),
    ):
        table.veil.database.write(
            "INSERT INTO editor_presets (name, version, recipe) VALUES (?, ?, ?)", name, version, recipe
        )
    assert [preset["recipe"] for preset in presets(table.browser)] == [{}] * 4


def test_built_in_presets_are_gentle(table: Desk) -> None:
    (ref,) = table.refs("one.jpg")
    seen = set()
    for preset, _name, recipe in BUILT_IN:
        reply = table.browser.post(f"{BASE}/preview", {"file": ref, "recipe": recipe, "edge": 240})
        assert reply.status == 200, preset
        seen.add(reply.body)
    assert len(seen) == len(BUILT_IN)


# --- Where the results go ---


@pytest.mark.parametrize("download", ["", "zip", "each"])
@pytest.mark.parametrize("files", [["one.jpg"], ["one.jpg", "two.png", "three.webp"]], ids=["one", "many"])
@pytest.mark.parametrize("in_folder", [True, False], ids=["folder", "device"])
def test_results_go_into_a_folder_to_the_device_or_both(table: Desk, in_folder: bool, files: list[str], download: str) -> None:  # fmt: skip
    where = {"folder": table.folder if in_folder else "", "download": download}
    job = run(table, files, shared={"turn": 90}, **where)
    assert (job.state, job.result["download"]) == (SUCCEEDED, download), job.error
    saved = table.media / "Edited"
    assert (sorted(path.name for path in saved.iterdir()) if saved.exists() else []) == (sorted(files) if in_folder else [])  # fmt: skip
    address = f"/api/jobs/{job.id}/file"
    whole = table.browser.get(address)
    if in_folder and not download:
        assert whole.status == 404 and not job.file and job.result["entries"] == []
        return
    assert whole.status == 200
    if len(files) == 1:
        assert job.result["entries"] == [] and table.browser.get(f"{address}/0").status == 404
        assert not in_folder or whole.body == (saved / files[0]).read_bytes()
        return
    assert job.file == "Edited.zip" and job.result["entries"] == files
    with zipfile.ZipFile(io.BytesIO(whole.body)) as archive:
        assert archive.namelist() == files
        for number, name in enumerate(files):
            single = table.browser.get(f"{address}/{number}")
            assert (single.status, single.body) == (200, archive.read(name))
            assert name in single.headers["content-disposition"]
            assert not in_folder or single.body == (saved / name).read_bytes()
    for wrong in ("3", "-1", "99999", "x", "..", "%2e%2e"):
        assert table.browser.get(f"{address}/{wrong}").status == 404, wrong
    assert Browser(table.browser.port).get(f"{address}/0").status == 401
    assert not (job.folder / "ready").exists() and job.size == (job.folder / job.file).stat().st_size


def test_a_download_under_a_new_name_in_the_folder_keeps_both_alike(table: Desk) -> None:
    run(table, ["one.jpg", "two.png"], folder=table.folder)
    job = run(table, ["one.jpg", "two.png"], folder=table.folder, download="zip")
    assert job.result["entries"] == [row["name"] for row in job.result["files"]] != ["one.jpg", "two.png"]
    assert export(table, ["one.jpg"], download="exe").status == 400
