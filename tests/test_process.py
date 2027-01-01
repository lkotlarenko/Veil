# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Other programs are started safely and never outlive their job."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.helpers import wait_for
from veil.core import process
from veil.core.process import NotHeard, ProcessError, RunningProcess, conversation, find_binary, run

PYTHON = Path(sys.executable)
# Starts a grandchild that keeps writing the time, then waits.
FAMILY = """
import subprocess, sys, time
child = "import time,pathlib\\nwhile True:\\n pathlib.Path('alive').write_text(str(time.time()))\\n time.sleep(0.02)"
subprocess.Popen([sys.executable, "-c", child])
print("ready", flush=True)
time.sleep(60)
"""


def is_quiet(file: Path) -> bool:
    """Tell whether nobody writes to the file any more."""
    before = file.read_text()
    time.sleep(0.3)
    return file.read_text() == before


def test_output_and_exit_code_are_returned(tmp_path: Path) -> None:
    code = "import sys; print(sys.stdin.read()); print('bad', file=sys.stderr); sys.exit(3)"
    result = run(PYTHON, ["-c", code], timeout=30, folder=tmp_path, data=b"hello")
    assert (result.code, result.output.strip(), result.errors.strip()) == (3, b"hello", b"bad")
    assert not result.truncated


def test_a_flood_of_output_is_cut_and_does_not_block() -> None:
    result = run(PYTHON, ["-c", "print('x' * 5_000_000)"], timeout=30, max_output=1000)
    assert len(result.output) == 1000
    assert result.truncated


def test_a_program_that_takes_too_long_is_stopped_with_its_children(tmp_path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(ProcessError, match="too long"):
        run(PYTHON, ["-c", FAMILY], timeout=1.5, folder=tmp_path)
    assert time.monotonic() - started < 15
    assert is_quiet(tmp_path / "alive")


def test_another_thread_can_stop_a_program_with_its_children(tmp_path: Path) -> None:
    processes: list[RunningProcess] = []
    results: list[object] = []

    def work() -> None:
        results.append(run(PYTHON, ["-c", FAMILY], timeout=60, folder=tmp_path, on_start=processes.append))

    thread = threading.Thread(target=work)
    thread.start()
    wait_for(lambda: (tmp_path / "alive").exists())
    processes[0].stop()
    thread.join(15)
    assert not thread.is_alive()
    assert is_quiet(tmp_path / "alive")


@pytest.mark.parametrize("value", ["-rf", "--output=/etc/passwd", "@file", "a\0b"])
def test_values_cannot_become_options(value: str) -> None:
    with pytest.raises(ValueError):
        run(PYTHON, ["-c", "pass"], [value], timeout=5)


def test_shell_characters_have_no_meaning() -> None:
    value = "$(id) `id` ; id | id > x %PATH% \"' &"
    result = run(PYTHON, ["-c", "import sys; print(sys.argv[1])"], [value], timeout=30)
    assert result.output.decode().strip() == value


def test_relative_programs_and_batch_files_are_refused() -> None:
    for binary in (Path("python"), Path("/tmp/x.bat").absolute(), Path("/tmp/x.CMD").absolute()):  # noqa: S108
        with pytest.raises(ValueError):
            run(binary, timeout=5)


def test_private_variables_are_not_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEIL_KEYED_API_KEY", "secret-value")
    result = run(PYTHON, ["-c", "import os; print(dict(os.environ))"], timeout=30)
    assert b"secret-value" not in result.output


def test_programs_are_found_in_path_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = "veil-test-tool"
    file = tmp_path / (f"{name}.exe" if os.name == "nt" else name)
    file.write_bytes(b"")
    file.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["", "."]))
    assert find_binary(name) is None, "a file in the current folder must not be started"
    monkeypatch.setenv("PATH", str(tmp_path))
    assert find_binary(name) == file
    with pytest.raises(ValueError):
        find_binary("../veil-test-tool")


@pytest.mark.skipif(
    sys.platform != "linux", reason="Windows ends it with Veil, and macOS offers no such limit"
)
def test_the_system_ends_a_program_that_never_stops_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody asks or stops it here, as if Veil had been ended by force."""
    monkeypatch.setattr(process, "MAX_WORK", 1)
    with process.conversation(PYTHON, ["-c", "while True: pass"], folder=tmp_path, environment={}) as busy:
        assert busy.wait(20) is not None


def test_a_program_that_ended_before_the_first_question_can_be_told_apart(tmp_path: Path) -> None:
    long = b"x" * 1_000_000  # More than fits between two programs, so somebody has to read it.
    with (
        conversation(PYTHON, ("-c", "raise SystemExit(3)"), folder=tmp_path, environment={}) as program,
        pytest.raises(NotHeard, match="ended with 3"),
    ):
        program.ask(long, 100, 10)
    echo = "import sys; sys.stdin.buffer.read(1); sys.stdout.buffer.write(bytes([0, 0, 0, 1, 65])); sys.stdout.flush()"
    with conversation(PYTHON, ("-c", echo), folder=tmp_path, environment={}) as program:
        assert program.ask(b"x", 100, 10) == b"A"
        with pytest.raises(OSError) as caught:  # It has heard something already.
            program.ask(long, 100, 10)
        assert not isinstance(caught.value, NotHeard)


def test_a_program_that_needs_long_to_end_is_no_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A busy Windows may need longer than Veil waits. The program is ended all the same."""
    ended: list[bool] = []

    class Slow:
        def wait(self, timeout: float) -> int:
            raise subprocess.TimeoutExpired("slow", timeout)

    class Group:
        def kill(self) -> None:
            ended.append(True)

    program = RunningProcess.__new__(RunningProcess)
    vars(program).update(_stopping=threading.Lock(), _process=Slow(), _group=Group())
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "win32")
        program.stop()
    assert ended == [True]
