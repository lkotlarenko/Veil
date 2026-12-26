# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Proposals for the community list: what the studio writes, and what the check on GitHub refuses."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

import community as script
import pytest
from addon import files_of

from tests.community import manifest, package
from tests.helpers import Browser
from tests.test_inputs import upload
from veil.app import Application
from veil.core.community.catalog import check_all, check_entry, entry_of, entry_text, is_open, read_entries
from veil.core.errors import Problem

ROOT = Path(__file__).resolve().parents[1]
ADDRESS = "https://github.com/somebody/hello/raw/main/hello-1.0.0.veiladdon"
OPEN = {"homepage": "https://github.com/somebody/hello"}


class Proposal:
    """A folder with entries, the one before it, and the packages at their addresses."""

    def __init__(self, folder: Path) -> None:
        self.new, self.old, self.place = folder / "new", folder / "old", folder / "place"
        for part in (self.new, self.old, self.place):
            part.mkdir()
        self.packages: dict[str, bytes] = {}
        self.count = 0

    def make(self, about: dict[str, Any], address: str = ADDRESS, files: dict[str, str | bytes] | None = None) -> dict[str, Any]:  # fmt: skip
        self.count += 1
        self.packages[address] = data = package(about, files)
        file = self.place / f"made-{self.count}"
        file.write_bytes(data)
        return entry_of(file, self.place / f"folder-{self.count}", address, script.TAKEN)

    def write(self, entry: Any, folder: Path | None = None, name: str = "hello.json") -> None:
        ((folder or self.new) / name).write_text(entry_text(entry), encoding="utf-8")

    def _load(self, address: str, file: Path) -> None:
        file.write_bytes(self.packages[address])

    def check(self) -> tuple[list[str], list[str]]:
        self.count += 1
        place = self.place / f"check-{self.count}"
        place.mkdir()
        return check_all(self.new, self.old, self._load, place, script.TAKEN)  # fmt: skip


@pytest.fixture
def proposal(tmp_path: Path) -> Proposal:
    return Proposal(tmp_path)


def test_a_good_proposal(proposal: Proposal) -> None:
    proposal.write(proposal.make(manifest(**OPEN)))
    good, wrong = proposal.check()
    assert not wrong and good == ["hello.json: Hello 1.0.0 by Somebody, MIT"]
    proposal.write(read_entries(proposal.new)["hello.json"], proposal.old)
    assert proposal.check() == ([], [])  # Nothing is different, so nothing is loaded.
    proposal.write(proposal.make(manifest(**OPEN, version="1.1.0"), ADDRESS.replace("1.0.0", "1.1.0")))
    assert proposal.check()[0] == ["hello.json: Hello 1.1.0 by Somebody, MIT"]


@pytest.mark.parametrize(("change", "reason"), [
    ({"sha256": "0" * 64}, "not what the entry says"), ({"size": 5}, "not what the entry says"), ({"name": "Bye"}, "not what the entry says"),
    ({"permissions": {"storage": True}}, "not what the entry says"), ({"license": "All rights reserved"}, "open licences"),
    ({"homepage": ""}, "address of the source"), ({"homepage": "http://example.org/"}, "homepage"), ({"id": "other"}, "named other.json"),
    ({"name": "Gallery"}, "like a part of Veil"), ({"package": "hello.veiladdon"}, "public address"), ({"checked": True}, "does not exist"),
    ({"package": "http://github.com/a/b/c.veiladdon"}, "public address"), ({"package": "https://127.0.0.1/a/c.veiladdon"}, "public address|private"),
    ({"package": "https://github.com/a/b/c.veiladdon?token=1"}, "public address"),
])  # fmt: skip
def test_an_entry_has_to_be_true(proposal: Proposal, change: dict[str, Any], reason: str) -> None:
    entry = {**proposal.make(manifest(**OPEN)), **change}
    if entry["package"] not in proposal.packages:
        proposal.packages[entry["package"]] = b"x"
    proposal.write(entry)
    good, (problem,) = proposal.check()
    assert not good
    assert re.search(reason, problem), problem


@pytest.mark.parametrize(("name", "content", "reason"), [
    ("ui/packed.js", "x" * 30_000, "too long to read"), ("ui/hidden.js", "const a = 1; // \u202e 1 = b", "hidden signs"),
    ("ui/tool.exe", b"MZ", "cannot be read"), ("ui/tool.wasm", b"\0asm", "cannot be read"),
])  # fmt: skip
def test_people_have_to_be_able_to_read_it(proposal: Proposal, name: str, content: str | bytes, reason: str) -> None:  # fmt: skip
    with pytest.raises(Problem, match=reason):
        proposal.make(manifest(**OPEN), files={name: content})


def test_nobody_takes_over_the_addon_of_somebody_else(proposal: Proposal) -> None:
    proposal.write(proposal.make(manifest(**OPEN)), proposal.old)
    proposal.write(proposal.make(manifest(**OPEN, version="2.0.0"), "https://github.com/thief/hello/raw/main/hello-2.0.0.veiladdon"))  # fmt: skip
    assert "another place" in proposal.check()[1][0]
    proposal.write(proposal.make(manifest(**OPEN, description="Different."), ADDRESS))
    assert "Raise the version" in proposal.check()[1][0]
    (proposal.new / "hello.json").unlink()
    assert "was removed" in proposal.check()[1][0]


def test_other_files_and_damaged_ones_are_refused(proposal: Proposal) -> None:
    (proposal.new / "run.sh").write_text("echo")
    (proposal.new / "a.json").write_text("{")
    wrong = proposal.check()[1]
    assert any("run.sh" in line for line in wrong) and any(line.startswith("a.json") for line in wrong)


def test_licences() -> None:
    assert is_open("MIT") and is_open("MIT OR Apache-2.0")
    assert not any(map(is_open, ("", "mit", "MIT OR Proprietary", "MIT AND ", "CC-BY-NC-4.0", "MIT; rm")))


def test_the_list_of_this_repository_is_right(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The example addon is in it. Its package lies here, so nothing has to be loaded for this."""
    folder = ROOT / "docs" / "community"
    entries = read_entries(folder / "addons")
    for name, entry in entries.items():
        check_entry(name, entry, script.TAKEN)
    data = json.loads((folder / "addons.json").read_text(encoding="utf-8"))
    assert all(item in entries.values() for item in data["addons"])
    own = entries["word-count.json"]
    file = folder / "packages" / own["package"].rpartition("/")[2]
    assert entry_of(file, tmp_path / "own", own["package"], script.TAKEN) == own
    # Whoever changes the example raises its version, and packs it again.
    with zipfile.ZipFile(file) as archive:
        packed = {name: archive.read(name).replace(b"\r\n", b"\n") for name in archive.namelist()}
    example = ROOT / "docs" / "example-addon"
    assert packed == {
        path.relative_to(example).as_posix(): path.read_bytes().replace(b"\r\n", b"\n")
        for path in files_of(example)
    }
    assert script.main(["check", "--offline"]) == 0
    assert script.main(["build", "--test"]) == 0


def test_the_script_writes_an_entry_and_the_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = package(manifest(**OPEN))
    monkeypatch.setattr(script, "fetch", lambda _address, target: target.write_bytes(data))
    assert script.main(["--folder", str(tmp_path), "add", ADDRESS]) == 0
    assert script.main(["--folder", str(tmp_path), "build", "--test"]) == 1
    assert script.main(["--folder", str(tmp_path), "build"]) == 0
    assert script.main(["--folder", str(tmp_path), "build", "--test"]) == 0
    assert json.loads((tmp_path / "addons.json").read_text())["addons"][0]["id"] == "hello"
    assert script.main(["--folder", str(tmp_path), "add", "http://example.org/a.veiladdon"]) == 1


def test_the_studio_writes_the_entry(browser: Browser, veil: Application, tmp_path: Path) -> None:
    def given(data: bytes) -> str:
        return str(upload(browser, "hello.veiladdon", data).json["file"]["ref"])

    made = browser.post("/api/studio/entry", {"ref": given(package(manifest(**OPEN))), "address": ADDRESS})
    assert made.status == 200 and made.json["name"] == "hello.json" and made.json["title"] == "Hello 1.0.0"
    check_entry("hello.json", json.loads(made.json["text"]), script.TAKEN)
    for ref, address in ((given(package(manifest())), ADDRESS), (given(b"no zip"), ADDRESS), (given(package(manifest(**OPEN))), "ftp://x"), ("upload:nothing", ADDRESS)):  # fmt: skip
        assert browser.post("/api/studio/entry", {"ref": ref, "address": address}).status >= 400
    folder = veil.jobs.folder.parent / "community"
    assert not folder.is_dir() or not list(folder.iterdir())
