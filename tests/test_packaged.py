# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is different in an installed Veil. tests/installed.py tries a real one."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from veil.core import packaged, process, workers
from veil.core.process import ProcessError, RunningProcess, passed_environment
from veil.core.workers import WorkerPool

SOURCE = Path(packaged.__file__).parents[1]
ANSWER = """import sys
for line in sys.stdin.buffer:
    sys.stdout.buffer.write(len(line).to_bytes(4, "big") + line)
    sys.stdout.buffer.flush()
"""


def test_a_helper_starts_although_its_folder_is_not_part_of_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Python files are inside the program. veil/core/media held nothing else, so it did not exist."""
    program = tmp_path / "helper.py"
    program.write_text(ANSWER)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(workers, "part_command", lambda script, options: [sys.executable, str(program)])
    pool = WorkerPool(tmp_path / "not" / "there" / "worker.py", parallel=1, memory=0)
    try:
        assert b"hello" in pool.ask({"text": "hello"}, timeout=20, limit=1000)
    finally:
        pool.close()


def test_every_file_that_runs_alone_is_known_to_the_package() -> None:
    names = {
        ".".join(("veil", *file.relative_to(SOURCE).with_suffix("").parts)) for file in SOURCE.rglob("*.py")
    }
    assert set(packaged.PARTS) <= names


def test_the_real_reason_is_in_the_log_and_not_on_the_screen(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, "veil")
    with pytest.raises(ProcessError, match="A part of Veil could not be started") as caught:
        RunningProcess([sys.executable, "-c", ""], tmp_path / "gone", passed_environment())
    assert Path(sys.executable).name not in str(caught.value)
    assert "folder in which it should start does not exist" in caplog.text
    assert str(tmp_path) not in caplog.text
    assert process.log.name == "veil"


def test_an_error_never_opens_a_window_that_waits_for_a_click(tmp_path: Path) -> None:
    """A program without a console shows a box for an error that nobody caught, on Windows, and hangs until then."""
    code = f"from veil.core import packaged; packaged.run_part([packaged.RUN, {'veil.core.backup.copy_worker'!r}])"
    ended = subprocess.run(  # It gets no task, so it cannot do anything.
        [sys.executable, "-c", code], input=b"", capture_output=True, cwd=tmp_path, timeout=60, check=False,
        env={**os.environ, "PYTHONPATH": str(SOURCE.parent)},
    )  # fmt: skip
    assert ended.returncode == 1
    assert b"JSONDecodeError" in ended.stderr


def test_a_program_ends_by_itself_in_the_way_it_wants(capsys: pytest.CaptureFixture[str]) -> None:
    def broken() -> None:
        raise ValueError("no")

    def wanted() -> None:
        raise SystemExit(7)

    with pytest.raises(SystemExit) as ended:
        packaged.without_window(broken)
    assert ended.value.code == 1 and "ValueError: no" in capsys.readouterr().err
    with pytest.raises(SystemExit) as ended:
        packaged.without_window(wanted)
    assert ended.value.code == 7


def test_an_error_is_no_problem_without_a_place_to_print(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit) as ended:
        packaged.without_window(lambda: int("nothing"))
    assert ended.value.code == 1


def test_a_package_runs_nothing_but_its_own_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["veil"])
    for name in ("http.server", "this", "veil", "veil.app", "../veil", ""):
        with pytest.raises(SystemExit) as ended:
            packaged.run_part([packaged.RUN, name])
        assert ended.value.code == 2, name
