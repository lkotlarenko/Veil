# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What authors of addons rely on: the script that packs addons, and the examples in the guide."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import addon as author
import pytest

from tests.tools import FOLDER, needs_tools
from veil.core.community.packages import open_package
from veil.core.community.sources import read_index
from veil.core.folders import Folders
from veil.core.i18n import clean_catalog
from veil.core.manifest import CATEGORIES, FILE, SDK, SDK_VERSION, SETTING_KINDS, check_manifest
from veil.core.media_types import FILE_KINDS

ROOT = Path(__file__).parents[1]
GUIDE = (ROOT / "docs" / "ADDON_SDK.md").read_text(encoding="utf-8")
EXAMPLE = ROOT / "docs" / "example-addon"
STATIC = ROOT / "src" / "veil" / "web" / "static"


def test_from_nothing_to_a_repository(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "my-addon"
    assert author.main(["new", str(folder), "My addon", "--author", "Somebody"]) == 0
    assert author.main(["check", str(folder)]) == 0
    assert author.main(["pack", str(folder)]) == 0
    assert "My addon is fine." in capsys.readouterr().out
    package = folder / "my-addon-0.1.0.veiladdon"
    first = package.read_bytes()
    (offer,) = read_index((folder / "addons.json").read_bytes(), "https://a.example/b/addons.json", []).offers
    assert offer.package == "https://a.example/b/my-addon-0.1.0.veiladdon" and offer.size == len(first)
    # Packing again changes nothing, and neither the old package nor hidden files get in.
    (folder / ".tests").mkdir()
    (folder / ".tests" / "secret.txt").write_text("x")
    assert author.main(["pack", str(folder)]) == 0
    assert package.read_bytes() == first
    assert set(open_package(package, tmp_path / "open").files) == {
        "README.md",
        FILE,
        "ui/index.js",
        "ui/style.css",
    }


@pytest.mark.parametrize(
    ("folder", "name", "words"),
    [("My Addon", "My addon", "small letters"), ("gallery", "My addon", "Gallery"), ("mine", "Veil", "Veil")],
)
def test_mistakes_of_authors_are_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], folder: str, name: str, words: str
) -> None:
    assert author.main(["new", str(tmp_path / folder), name, "--author", "Somebody"]) == 1
    assert words.lower() in capsys.readouterr().err.lower()


def test_an_existing_folder_stays_as_it_is(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "mine").mkdir()
    assert author.main(["new", str(tmp_path / "mine"), "Mine", "--author", "Somebody"]) == 1
    assert author.main(["pack", str(tmp_path / "mine")]) == 1
    assert list((tmp_path / "mine").iterdir()) == []


def test_the_example_can_be_packed(tmp_path: Path) -> None:
    folder = tmp_path / "word-count"
    shutil.copytree(EXAMPLE, folder)
    assert author.main(["pack", str(folder)]) == 0
    assert not (EXAMPLE / "addons.json").exists()


# --- Hints ---


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ("eval('1')", "eval"), ("host.root.innerHTML = '<p style=\"color:red\">'", "ui/style.css"), ("import x from 'https://a.example/x.js'", "another website"),
        ("localStorage.a = 1", "host.store"), ("if (confirm('Sure?')) go()", "dialogs"), ("await fetch('x')", "host.fetch"), ("await host.fetch('x')", "“network” is missing"),
        ("host.store.get('a')", "“storage” is missing"), ("host.db.all('SELECT 1')", "“database” is missing"), ("host.library.list()", "“library” is missing"),
        ("host.badge(1)", "“badge” is missing"), ("host.icon('trash-2')", "no icon “trash-2”"), ("host.button({ label: 'A', icon: 'magic' })", "no icon “magic”"),
    ],
)  # fmt: skip
def test_authors_hear_early_what_will_not_work(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], code: str, words: str
) -> None:
    folder = tmp_path / "mine"
    author.main(["new", str(folder), "Mine", "--author", "Somebody"])
    page = folder / "ui" / "index.js"
    page.write_text(f"{page.read_text(encoding='utf-8')}\n{code};\n", encoding="utf-8")
    capsys.readouterr()
    assert author.main(["check", str(folder)]) == 0  # Only a hint, because it may be wrong.
    (hint, end) = capsys.readouterr().out.splitlines()
    assert hint.startswith("Look at this: ") and words in hint and end == "Mine is fine."


def test_good_addons_get_no_hints(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "mine"
    author.main(["new", str(folder), "Mine", "--author", "Somebody"])
    (folder / "ui" / "more.js").write_text(
        "// eval() and localStorage are blocked, see https://a.example/\nask.confirm(1);\n"
    )
    capsys.readouterr()
    for place in (folder, EXAMPLE):
        assert author.main(["check", str(place)]) == 0
        assert "Look at this" not in capsys.readouterr().out
    # Every permission makes people think twice, so an unused one is worth a word.
    about = json.loads((folder / FILE).read_text(encoding="utf-8"))
    (folder / FILE).write_text(json.dumps({**about, "permissions": {"storage": True}}), encoding="utf-8")
    author.main(["check", str(folder)])
    assert "“storage” does not seem to be used" in capsys.readouterr().out


# --- Testing and trying ---


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PATH", f"{Path(FOLDER).resolve() / 'deno'}{os.pathsep}{os.environ['PATH']}")
    shutil.copytree(EXAMPLE, tmp_path / "word-count")
    return tmp_path / "word-count"


@needs_tools
def test_the_example_answers_its_questions(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert author.main(["test", str(example)]) == 0
    said = capsys.readouterr().out
    assert said.count("right") == len(
        json.loads((example / ".tests" / "questions.json").read_text(encoding="utf-8"))
    )
    assert "WRONG" not in said


@needs_tools
def test_wrong_answers_are_noticed(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = {"text": "a b"}
    wrong = [
        {"run": "count", "data": text, "answer": {"words": 3}}, {"run": "count", "data": text, "answer": {"lines": 1}},
        {"run": "count", "data": text, "problem": "no text"}, {"run": "count", "data": {}}, {"run": "count", "data": {}, "problem": "something else"},
        {"run": "missing"}, {"task": "report", "files": ["short.txt"], "file": "other.csv"}, {"run": "count", "data": text, "answer": {"words": [2]}},
    ]  # fmt: skip
    questions = example / ".tests" / "questions.json"
    questions.write_text(json.dumps(wrong), encoding="utf-8")
    assert author.main(["test", str(example)]) == 1
    assert capsys.readouterr().out.count("WRONG") == len(wrong)
    for bad, words in ((5, "a list"), ([{"run": "a", "task": "b"}], "either"), ([{"run": "a", "wish": 1}], "wish"),
                       ([{"task": "report", "files": ["../veil-addon.json"]}], "no usable file")):  # fmt: skip
        questions.write_text(json.dumps(bad), encoding="utf-8")
        assert author.main(["test", str(example)]) == 1
        assert words in capsys.readouterr().err


def test_a_trial_never_touches_the_veil_at_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VEIL_DATA_DIR", str(tmp_path / "home"))
    home, other = Folders.for_user().create().data, tmp_path / "other"
    other.mkdir()
    (other / "veil.db").touch()
    for folder in (home, other):
        assert author.main(["test", str(EXAMPLE), "--keep", str(folder)]) == 1
        assert "Choose" in capsys.readouterr().err
    assert (other / "veil.db").stat().st_size == 0 and not (home / "veil.db").exists()


def test_trying_an_addon_opens_a_private_veil(tmp_path: Path) -> None:
    folder = tmp_path / "mine"
    author.main(["new", str(folder), "Mine", "--author", "Somebody"])
    command = [sys.executable, str(ROOT / "scripts" / "addon.py"), "try", str(folder), "--no-browser", "--keep", str(tmp_path / "kept")]  # fmt: skip
    environment = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1", "VEIL_KEY_STORE": "file"}
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment, encoding="utf-8")  # fmt: skip
    assert process.stdin and process.stdout
    try:
        said = ""
        while "code for it is" not in said:
            line = process.stdout.readline()
            assert line, said
            said += line
        (address,) = re.findall(r"http://127\.0\.0\.1:\d+/#/x-mine", said)
        with urllib.request.urlopen(address.replace("/#/x-mine", "/api/health"), timeout=10) as reply:
            assert json.load(reply) == {"ok": True}
        # A mistake does not end the trial.
        page = (folder / "ui" / "index.js").read_text(encoding="utf-8")
        (folder / "ui" / "index.js").unlink()
        process.stdin.write("\n")
        process.stdin.flush()
        while "index.js" not in (line := process.stdout.readline()):
            assert line
        (folder / "ui" / "index.js").write_text(page, encoding="utf-8")
        out, _ = process.communicate("\n", timeout=30)
        assert "Loaded again." in out and process.returncode == 0
    finally:
        process.kill()
        process.wait()


# --- The guide ---


def test_every_part_names_the_same_sdk() -> None:
    assert SDK.split(".")[0] == str(SDK_VERSION)
    for file in (STATIC / "guest" / "host.js", ROOT / "src" / "veil" / "core" / "community" / "backend.js"):
        assert re.findall(r"^ +sdk: '([\d.]+)',$", file.read_text(encoding="utf-8"), re.MULTILINE) == [SDK]
    assert f"| {SDK} | Veil " in GUIDE


def _examples(language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", GUIDE, re.DOTALL)


def test_the_descriptions_in_the_guide_are_right() -> None:
    manifest, words, index = map(json.loads, _examples("json"))
    assert set(words) == {"page", "program"} and clean_catalog(words) == words
    assert check_manifest(manifest).entry_backend == "backend.js"
    found = read_index(json.dumps(index).encode(), "https://a.example/addons.json", [])
    assert len(found.offers) == 1 and found.problems == []


def test_the_guide_names_every_choice() -> None:
    for name in (*CATEGORIES, *SETTING_KINDS, *FILE_KINDS):
        assert f"`{name}`" in GUIDE, name


def test_the_tokens_in_the_guide_exist() -> None:
    tokens = set(re.findall(r"(--[a-z0-9-]+):", (STATIC / "tokens.css").read_text(encoding="utf-8")))
    used = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*[a-z0-9])", "".join(re.findall(r"`[^`\n]*`|```css.*?```", GUIDE, re.DOTALL))))  # fmt: skip
    assert len(used) > 25 and used - tokens == {"--keep"}  # An option of scripts/addon.py.
    styles = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("base.css", "kit/controls.css"))
    paragraph = GUIDE[GUIDE.index("Useful classes are") :].split("\n\n")[0]
    for name in re.findall(r"`([a-z]+)`", paragraph):
        assert f".{name}" in styles, name
