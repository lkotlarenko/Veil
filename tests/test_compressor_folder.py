# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A whole folder gets smaller. Nothing takes the place of an original before somebody says yes."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.files import noise
from tests.helpers import Browser, Reply, wait_for
from tests.tools import film, needs_tools, use_tools
from veil.addons.compressor import making, whole
from veil.addons.compressor.addon import CompressorAddon
from veil.addons.compressor.runs import Runs
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.media.work import Failed, Made

BASE = "/api/addons/compressor/"
SMALL = {"preset": "small"}


@pytest.fixture
def media(gallery: GalleryAddon) -> Path:
    folder = gallery.context.folders("folders")[0]
    for item in folder.iterdir():
        item.unlink()
    (folder / "trip" / "day 2").mkdir(parents=True)
    noise(folder / "large.png", 700)
    noise(folder / "trip" / "beach.png", 600)
    noise(folder / "trip" / "day 2" / "beach.png", 500)
    (folder / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 3000)
    return folder


def finish(browser: Browser, job: dict[str, Any], state: str = "succeeded") -> dict[str, Any]:
    def now() -> dict[str, Any]:
        found: dict[str, Any] = browser.get(f"/api/jobs/{job['id']}").json["job"]
        return found

    wait_for(lambda: now()["state"] not in {"queued", "running"})
    done = now()
    assert done["state"] == state, done["error"]
    return done


def top(browser: Browser) -> dict[str, Any]:
    found: dict[str, Any] = browser.get(f"{BASE}folders").json["folders"][0]
    return found


def begin(browser: Browser, **options: Any) -> str:
    reply = browser.post(f"{BASE}folder", {"folder": top(browser)["id"], "media": "all", **SMALL, **options})
    assert reply.status == 200, reply.json
    finish(browser, reply.json["job"])
    return str(reply.json["run"])


def rows(browser: Browser, run: str, state: str = "") -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = browser.get(f"{BASE}rows?run={run}&state={state}&limit=100").json["items"]
    return found


def summary(browser: Browser, run: str) -> dict[str, Any]:
    found: dict[str, Any] = browser.get(f"{BASE}rows?run={run}").json["run"]
    return found


def tree(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*")
            if path.is_file() and ".veil-deleted" not in path.parts}  # fmt: skip


def swap(browser: Browser, run: str, **options: Any) -> Reply:
    count = summary(browser, run)["counts"]["done"] - len(options.get("without", ()))
    return browser.post(f"{BASE}replace", {"run": run, "count": count, **options})


def test_the_originals_stay_until_somebody_decides(browser: Browser, media: Path) -> None:
    before = tree(media)
    run = begin(browser)
    assert tree(media) == before
    found = summary(browser, run)
    assert found["counts"] == {"waiting": 0, "done": 3, "kept": 0, "failed": 1, "replaced": 0}
    assert (
        0
        < found["after"]
        < found["before"]
        == sum(len(before[name]) for name in before if name != "broken.png")
    )
    assert {(row["name"], row["inside"]) for row in rows(browser, run, "done")} == {
        ("large.png", ""), ("beach.png", "trip"), ("beach.png", "trip/day 2"),
    }  # fmt: skip
    assert str(media) not in json.dumps(browser.get(f"{BASE}rows?run={run}").json), (
        "pages never learn where files are"
    )
    assert browser.get(f"{BASE}runs").json["runs"][0]["id"] == run


def test_only_this_folder_and_only_these_files(browser: Browser, media: Path) -> None:
    here = top(browser)["id"]
    assert browser.get(f"{BASE}inside?folder={here}&deep=1").json["count"] == 4
    assert browser.get(f"{BASE}inside?folder={here}&deep=0").json["count"] == 2
    assert browser.get(f"{BASE}inside?folder={here}&media=video").json["count"] == 0
    inner = browser.get(f"{BASE}folders?folder={here}").json
    assert [folder["name"] for folder in inner["folders"]] == ["trip"] and inner["change"] is True
    assert len(rows(browser, begin(browser, deep=False))) == 2
    assert browser.post(f"{BASE}folder", {"folder": here, "media": "video", **SMALL}).status == 400
    for wrong in ("", "gallery:9999", "gallery:../..", "nobody:1"):
        assert browser.post(f"{BASE}folder", {"folder": wrong, **SMALL}).status in {400, 404}


def test_the_smaller_files_take_the_places_and_everything_can_come_back(browser: Browser, gallery: GalleryAddon, media: Path) -> None:  # fmt: skip
    before = tree(media)
    run = begin(browser)
    (taken_out,) = [row["number"] for row in rows(browser, run, "done") if row["inside"] == "trip"]
    done = finish(browser, swap(browser, run, without=[taken_out]).json["job"])
    assert (done["result"]["replaced"], done["result"]["failed"]) == (2, 0)
    now = tree(media)
    assert now["trip/beach.png"] == before["trip/beach.png"] and now["broken.png"] == before["broken.png"]
    changed = {row["name"]: row for row in rows(browser, run, "replaced")}
    assert done["result"]["saved"] == sum(row["before"] - row["after"] for row in changed.values()) > 0
    assert sum(map(len, now.values())) == sum(map(len, before.values())) - done["result"]["saved"]
    assert summary(browser, run)["counts"]["done"] == 1
    assert gallery.changes.restore([item["id"] for item in gallery.changes.deleted()]) == 2
    assert before.items() <= tree(media).items()


def test_a_file_that_changed_since_then_is_left_alone(browser: Browser, media: Path) -> None:
    run = begin(browser)
    (media / "large.png").write_bytes(b"new work")
    (media / "trip" / "beach.png").unlink()
    done = finish(browser, swap(browser, run).json["job"])
    assert (done["result"]["replaced"], done["result"]["failed"]) == (1, 2)
    assert (media / "large.png").read_bytes() == b"new work" and not list((media / "trip").glob("beach.*"))
    failed = [row for row in rows(browser, run, "failed") if row["name"] != "broken.png"]
    assert len(failed) == 2 and all(row["note"] and row["fix"] == "again" for row in failed)


def test_somebody_who_may_only_look_changes_nothing(browser: Browser, gallery: GalleryAddon, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    run = begin(browser)
    before = tree(media)
    monkeypatch.setattr(type(gallery.context.rights), "may_change", lambda self, path: False)
    assert summary(browser, run)["change"] is False
    assert swap(browser, run).status == 403
    assert tree(media) == before


def test_another_number_than_the_one_on_the_page_is_refused(browser: Browser, media: Path) -> None:
    run = begin(browser)
    before = tree(media)
    assert browser.post(f"{BASE}replace", {"run": run, "count": 2}).status == 409
    assert browser.post(f"{BASE}replace", {"run": run}).status == 409
    assert tree(media) == before


def test_a_damaged_result_never_takes_a_place(browser: Browser, veil: Application, media: Path) -> None:
    run = begin(browser)
    before = tree(media)
    compressor = veil.addons.addons["compressor"]
    assert isinstance(compressor, CompressorAddon)
    for path in (compressor.context.cache / "runs" / run / "made").iterdir():
        path.write_bytes(path.read_bytes()[:50])
    done = finish(browser, swap(browser, run).json["job"])
    assert done["result"]["replaced"] == 0 and tree(media) == before


def test_what_does_not_get_smaller_is_left_out(browser: Browser, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    def same(self: Any, job: Any, file: Any, folder: Path, *_: Any) -> Made:
        (folder / "result").write_bytes(file.path.read_bytes())
        return Made(folder / "result", ".png")

    monkeypatch.setattr(making.Maker, "make", same)
    run = begin(browser)
    assert summary(browser, run)["counts"]["kept"] == 4
    assert browser.post(f"{BASE}replace", {"run": run, "count": 0}).status == 400


def test_if_nothing_can_work_veil_ends_early_and_goes_on_later(browser: Browser, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    def broken(*_: Any) -> Made:
        raise Failed("This computer cannot write this format.", "encoder", "format", always=True)

    with monkeypatch.context() as patch:
        patch.setattr(making.Maker, "make", broken)
        run = begin(browser)
    found = summary(browser, run)
    assert (found["counts"]["failed"], found["counts"]["waiting"]) == (1, 3)
    assert found["halted"] == "This computer cannot write this format." and found["halted_fix"] == "format"
    for state in ("failed", "waiting"):
        reply = browser.post(f"{BASE}retry", {"run": run, "state": state, "fix": "format"})
        finish(browser, reply.json["job"])
    found = summary(browser, run)
    assert (found["counts"]["done"], found["counts"]["failed"], found["halted"]) == (3, 1, "")


def test_stopping_keeps_what_is_done(browser: Browser, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real, calls = whole.Whole._one, []

    def one(self: Any, job: Any, *rest: Any) -> Any:
        answer = real(self, job, *rest)
        calls.append(job)
        job.engine.cancel(job.id)
        return answer

    monkeypatch.setattr(whole.Whole, "_one", one)
    reply = browser.post(f"{BASE}folder", {"folder": top(browser)["id"], **SMALL}).json
    finish(browser, reply["job"], state="cancelled")
    counts = summary(browser, reply["run"])["counts"]
    assert len(calls) == 1 and counts["waiting"] == 3


def test_copies_keep_their_folders(browser: Browser, media: Path) -> None:
    before = tree(media)
    run = begin(browser)
    done = finish(browser, browser.post(f"{BASE}copies", {"run": run}).json["job"])
    with zipfile.ZipFile(io.BytesIO(browser.get(f"/api/jobs/{done['id']}/file").body)) as archive:
        names = {Path(name).with_suffix("").as_posix() for name in archive.namelist()}
        assert names == {"large", "trip/beach", "trip/day 2/beach"} and archive.testzip() is None
    place = browser.get("/api/shared-folders").json["folders"][0]["id"]
    finish(browser, browser.post(f"{BASE}copies", {"run": run, "folder": place}).json["job"])
    now = tree(media)
    assert before.items() <= now.items()
    assert {Path(name).with_suffix("").as_posix() for name in now.keys() - before.keys()} == {
        "Compressed/large", "Compressed/trip/beach", "Compressed/trip/day 2/beach",
    }  # fmt: skip
    assert summary(browser, run)["counts"]["done"] == 3, "the originals can still be replaced"


def test_a_run_can_be_removed_and_old_ones_go(browser: Browser, veil: Application, media: Path) -> None:
    runs = [begin(browser, deep=False) for _ in range(4)]
    assert [run["id"] for run in browser.get(f"{BASE}runs").json["runs"]] == runs[:0:-1]
    assert browser.post(f"{BASE}discard", {"run": runs[-1]}).status == 200
    assert browser.get(f"{BASE}rows?run={runs[-1]}").status == 404
    compressor = veil.addons.addons["compressor"]
    assert {path.name for path in (compressor.context.cache / "runs").iterdir()} == set(runs[1:3])
    for wrong in ("", "..", "../..", "a" * 32, "." * 32):
        assert browser.get(f"{BASE}rows?run={wrong}").status == 404


def test_a_line_that_was_cut_off_spoils_nothing(browser: Browser, veil: Application, media: Path) -> None:
    run = begin(browser)
    folder = veil.addons.addons["compressor"].context.cache / "runs"
    with (folder / run / "rows").open("a") as lines:
        lines.write('[0, {"ref": "gall')
    again = Runs(folder).find(run)
    assert len(again.rows) == 4
    again.set(1, note="after a restart")
    assert Runs(folder).find(run).rows[1].note == "after a restart"


@needs_tools
def test_films_with_a_part_that_does_not_fit_get_a_fix(
    browser: Browser, veil: Application, media: Path
) -> None:
    use_tools(veil)
    film(media / "clip.mkv", "-c:v", "mpeg4", "-q:v", "1", "-c:a", "pcm_s16le", size="640x480")
    (media / "torn.mkv").write_bytes((media / "clip.mkv").read_bytes()[:20_000])
    run = begin(browser, media="video", deep=False)
    states = {row["name"]: row for row in rows(browser, run)}
    assert states["clip.mkv"]["state"] == "done" and states["clip.mkv"]["ending"] == ".mp4"
    assert states["torn.mkv"]["state"] == "failed"
    done = finish(browser, swap(browser, run).json["job"])
    assert done["result"]["replaced"] == 1
    assert (media / "clip.mp4").exists() and not (media / "clip.mkv").exists()
