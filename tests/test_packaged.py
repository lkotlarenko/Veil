# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is different in an installed Veil. tests/installed.py tries a real one."""

from __future__ import annotations

import logging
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
