# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The only place where Veil starts other programs."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from veil.core.i18n import t

log = logging.getLogger("veil")

KILL_GRACE = 2.0
MAX_WORK = 600  # Seconds of processor time for a program that answers questions.
MAX_OUTPUT = 1024 * 1024
MAX_ARGUMENTS = 256
POLITE = 10  # How far helpers step back on Linux and macOS, from 0 to 19.
NEWS = 0xFFFFFFFF  # No answer is ever this long.
# Everything else, such as API keys in variables, stays hidden from other programs.
_PASSED_ON = (
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
)


class ProcessError(RuntimeError):
    """The program could not be started or did not finish. The message is for the user."""


class NotHeard(OSError):
    """The program ended before it read its first question, so nothing has happened yet."""


@dataclass(frozen=True)
class ProcessResult:
    code: int
    output: bytes
    errors: bytes
    truncated: bool


def find_binary(name: str) -> Path | None:
    """Look for a program in the folders of PATH, and only there.

    The system's own search also looks in the current folder on Windows, where a
    planted file would be started.
    """
    if not name or Path(name).name != name:
        raise ValueError("A program name must not contain a folder.")
    file = f"{name}.exe" if sys.platform == "win32" else name
    # Apps that are opened with a click do not know the folders of macOS package managers.
    usual = ["/opt/homebrew/bin", "/usr/local/bin"] if sys.platform == "darwin" else []
    for entry in [*os.environ.get("PATH", os.defpath).split(os.pathsep), *usual]:
        folder = Path(entry)
        if not entry or not folder.is_absolute():
            continue
        try:
            found = (folder / file).resolve(strict=True)
            if found.is_file() and os.access(found, os.X_OK):
                # Keep the name: some programs act differently depending on it.
                return folder / file
        except OSError:
            continue
    return None


def _check(binary: Path, options: Sequence[str], values: Sequence[str]) -> list[str]:
    if not binary.is_absolute() or binary.suffix.lower() in {".bat", ".cmd"}:
        raise ValueError("Programs need an absolute path and must not be batch files.")
    for value in values:
        if value.startswith(("-", "@")) or (sys.platform == "win32" and value.startswith("/")):
            raise ValueError("This value could be mistaken for an option.")
    command = [str(binary), *options, *values]
    if len(command) > MAX_ARGUMENTS or any("\0" in part for part in command):
        raise ValueError("Invalid arguments.")
    return command


class _Collector(threading.Thread):
    """Reads everything a program writes and keeps the first part."""

    def __init__(self, stream: IO[bytes], limit: int, watch: Callable[[bytes], None] | None = None) -> None:
        super().__init__(daemon=True)
        self._watch = watch
        self._stream = stream
        self._limit = limit
        self.data = bytearray()
        self.truncated = False
        self.start()

    def run(self) -> None:
        try:
            while chunk := self._stream.read1(65536):  # type: ignore[attr-defined]
                room = self._limit - len(self.data)
                self.data += chunk[:room]
                self.truncated |= len(chunk) > room
                if self._watch is not None:
                    self._watch(chunk)
        except (OSError, ValueError):
            pass


# Numbers of the system for ``ioprio_set``, which Python does not offer.
_SET_DISK_PRIORITY = {"x86_64": 251, "aarch64": 30}
_ONLY_WHEN_IDLE = 3 << 13


def _step_back(process: subprocess.Popen[bytes]) -> None:
    """Let everybody else use the processor and the disk first. Whatever the program starts later does the same."""
    if sys.platform == "win32":
        from veil.core import windows

        windows.read_and_write_later(process)
        return
    ids = [process.pid]
    if sys.platform == "linux":
        # Here, every thread has its own priority, and the program may have started some already.
        try:
            ids = [int(entry.name) for entry in Path(f"/proc/{process.pid}/task").iterdir()]
        except OSError:
            return  # It has ended already.
    for number in ids:
        try:
            os.setpriority(os.PRIO_PROCESS, number, POLITE)
        except OSError:
            continue
    if sys.platform == "linux" and (call := _SET_DISK_PRIORITY.get(os.uname().machine)):
        import ctypes

        for number in ids:
            ctypes.CDLL(None).syscall(call, 1, number, _ONLY_WHEN_IDLE)


def _not_started(program: str) -> str:
    if program == sys.executable:  # The name of its own program file means nothing to anybody.
        return t(
            "A part of Veil could not be started. Restart Veil. If that does not help, install it again."
        )
    return t("{stem} could not be started.", stem=Path(program).stem)


class RunningProcess:
    """A program together with every program it starts."""

    def __init__(
        self,
        command: list[str],
        folder: Path | None,
        environment: dict[str, str],
        limit: int = 0,
        has_input: bool = False,
        *,
        talk: bool = False,
        memory: int = 0,
        watch: Callable[[bytes], None] | None = None,
        polite: bool = False,
    ) -> None:
        """Start the program. With ``talk`` it stays open for questions, see ``ask``. A ``polite`` one lets others go first."""
        options: dict[str, Any] = {}
        if sys.platform == "win32":
            from veil.core import windows

            # Start paused, so that no child can escape before the group exists.
            options["creationflags"] = (
                windows.CREATE_SUSPENDED
                | subprocess.CREATE_NO_WINDOW
                | (windows.BELOW_NORMAL if polite else 0)
            )
        else:
            options["start_new_session"] = True
        try:
            self._process = subprocess.Popen(  # noqa: S603 - a checked list, never a shell
                command, cwd=folder, env=environment, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL if talk else subprocess.PIPE,
                stdin=subprocess.PIPE if has_input or talk else subprocess.DEVNULL, close_fds=True, **options,
            )  # fmt: skip
        except OSError as exc:
            log.warning(
                "%s could not be started: %s", Path(command[0]).name, exc.strerror or type(exc).__name__
            )
            if folder is not None and not folder.is_dir():
                log.warning("The folder in which it should start does not exist.")
            raise ProcessError(_not_started(command[0])) from exc
        if polite:
            _step_back(self._process)
        self._stopping = threading.Lock()
        self._heard = False
        if sys.platform == "win32":
            try:
                self._group = windows.ProcessGroup(self._process, memory)
            except OSError as exc:
                self._process.kill()
                raise ProcessError(
                    t("{stem} could not be started safely.", stem=Path(command[0]).stem)
                ) from exc
        self._collectors: list[_Collector] = []
        if not talk:
            assert self._process.stdout is not None and self._process.stderr is not None  # noqa: S101
            self._collectors = [
                _Collector(self._process.stdout, limit, watch), _Collector(self._process.stderr, limit),
            ]  # fmt: skip

    @property
    def output(self) -> _Collector:
        return self._collectors[0]

    @property
    def errors(self) -> _Collector:
        return self._collectors[1]

    @property
    def questions(self) -> IO[bytes]:
        """What the program reads. Only with ``talk``."""
        assert self._process.stdin is not None  # noqa: S101
        return self._process.stdin

    @property
    def messages(self) -> IO[bytes]:
        """What the program writes. Only with ``talk``."""
        assert self._process.stdout is not None  # noqa: S101
        return self._process.stdout

    def ask(self, question: bytes, limit: int, timeout: float, hear: Callable[[float], None] | None = None) -> bytes:  # fmt: skip
        """Send one question and read one answer: four bytes for its length, then the answer.

        A program that needs longer is stopped, which raises an OSError here. With ``hear``, it may say in between how
        far it is: ``NEWS`` in place of the length, and then four bytes from 0 to 1000.
        """
        assert self._process.stdin is not None and self._process.stdout is not None  # noqa: S101
        guard = threading.Timer(max(0.0, timeout), self.stop)
        guard.daemon = True
        guard.start()
        try:
            try:
                self._process.stdin.write(question)
                self._process.stdin.flush()
            except OSError as exc:
                raise exc if self._heard else NotHeard(f"The program ended with {self.wait(1.0)}.") from exc
            self._heard = True
            while (size := int.from_bytes(self._read(4), "big")) == NEWS and hear is not None:
                hear(min(1.0, int.from_bytes(self._read(4), "big") / 1000))
            if size > limit:
                raise ValueError("The answer is too long.")
            return self._read(size)
        finally:
            guard.cancel()

    def _read(self, size: int) -> bytes:
        assert self._process.stdout is not None  # noqa: S101
        data: bytes = self._process.stdout.read(size)
        if len(data) != size:
            raise OSError("The program ended.")
        return data

    def limit_work(self, seconds: int) -> None:
        """Let the system end the program after this much processor time. Only Linux can do this from outside."""
        if sys.platform == "linux":
            import resource

            try:
                resource.prlimit(self._process.pid, resource.RLIMIT_CPU, (seconds, seconds))
            except (OSError, ValueError):
                pass  # It has ended already. The first question notices that.

    def limit_memory(self, most: int) -> None:
        """Let the system refuse more memory than this. Linux does it from outside, Windows with ``memory`` from the start."""
        if sys.platform == "linux":
            import resource

            try:
                # Files that are only read, such as a model, do not count.
                resource.prlimit(self._process.pid, resource.RLIMIT_DATA, (most, most))
            except (OSError, ValueError):
                pass  # It has ended already.

    def send(self, data: bytes) -> None:
        assert self._process.stdin is not None  # noqa: S101
        try:
            self._process.stdin.write(data)
            self._process.stdin.close()
        except OSError:
            pass  # The program ended without reading its input.

    def wait(self, seconds: float) -> int | None:
        try:
            return self._process.wait(max(0.0, seconds))
        except subprocess.TimeoutExpired:
            return None

    def stop(self) -> None:
        """End the program and all its children, politely first where possible."""
        with self._stopping:
            if sys.platform == "win32":
                self._group.kill()
                self._process.wait(KILL_GRACE)
                return
            # The group outlives its first program, so always signal the group.
            for number in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(self._process.pid, number)
                except (ProcessLookupError, PermissionError):
                    break
                if number == signal.SIGTERM:
                    self.wait(KILL_GRACE)
            self.wait(KILL_GRACE)

    def close(self) -> None:
        self.stop()
        for collector in self._collectors:
            collector.join(KILL_GRACE)
        for stream in (self._process.stdin, self._process.stdout, self._process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass


def passed_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the few variables that other programs may see."""
    passed = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
    return passed | {"LC_ALL": "C.UTF-8", **(extra or {})}


def run(
    binary: Path,
    options: Sequence[str] = (),
    values: Sequence[str] = (),
    *,
    timeout: float,
    folder: Path | None = None,
    data: bytes | None = None,
    environment: Mapping[str, str] | None = None,
    max_output: int = MAX_OUTPUT,
    on_start: Callable[[RunningProcess], None] | None = None,
    watch: Callable[[bytes], None] | None = None,
    memory: int = 0,
    polite: bool = False,
) -> ProcessResult:
    """Run a program to its end.

    ``options`` come from Veil's own code. ``values`` come from the user and are
    refused if the program could take them for options. ``on_start`` receives the
    process, so that another thread can stop it. ``watch`` gets the output while it arrives.
    ``memory`` is a limit that Windows enforces. Elsewhere, a program has to limit itself.
    Every program that works for longer has to be ``polite``: it lets all others use the processor and the disk first.
    """
    command = _check(binary, options, values)
    passed = passed_environment({"PATH": str(binary.parent), **(environment or {})})
    process = RunningProcess(
        command, folder, passed, max_output, data is not None, watch=watch, memory=memory, polite=polite
    )
    try:
        if on_start is not None:
            on_start(process)
        if data is not None:
            threading.Thread(target=process.send, args=(data,), daemon=True).start()
        end = time.monotonic() + timeout
        code = process.wait(timeout)
        if code is None:
            raise ProcessError(t("{stem} took too long and was stopped.", stem=binary.stem))
        for collector in (process.output, process.errors):
            collector.join(max(0.1, min(KILL_GRACE, end - time.monotonic())))
    finally:
        process.close()
    return ProcessResult(
        code, bytes(process.output.data), bytes(process.errors.data),
        process.output.truncated or process.errors.truncated,
    )  # fmt: skip


@contextmanager
def conversation(
    binary: Path,
    options: Sequence[str],
    *,
    folder: Path,
    environment: Mapping[str, str],
    memory: int = 0,
) -> Iterator[RunningProcess]:
    """Start a program that answers questions, see ``RunningProcess.ask``. It ends with the block.

    If Veil itself is ended by force, Windows ends the program too. On Linux, the system ends it
    at the latest after ``MAX_WORK``, and everywhere as soon as it reads the next question.
    """
    command = _check(binary, options, ())
    passed = passed_environment({"PATH": str(binary.parent), **environment})
    process = RunningProcess(command, folder, passed, talk=True, memory=memory, polite=True)
    try:
        process.limit_work(MAX_WORK)
        yield process
    finally:
        process.close()


@contextmanager
def window(
    binary: Path,
    options: Sequence[str],
    values: Sequence[str],
    *,
    folder: Path,
    environment: Mapping[str, str],
) -> Iterator[RunningProcess]:
    """Start a program that a person uses on the screen, such as a browser. It ends with the block."""
    command = _check(binary, options, values)
    passed = passed_environment({"PATH": str(binary.parent), **environment})
    process = RunningProcess(command, folder, passed, MAX_OUTPUT)
    try:
        yield process
    finally:
        process.close()


class OwnProgram:
    """Another part of Veil itself, such as a new version. It may outlive the one that started it."""

    def __init__(
        self, command: Sequence[str], environment: Mapping[str, str], folder: Path | None = None
    ) -> None:
        options: dict[str, Any] = {} if sys.platform == "win32" else {"start_new_session": True}
        if not Path(command[0]).is_absolute():
            raise ValueError("Programs need an absolute path.")
        try:
            self._process = subprocess.Popen(  # noqa: S603 - only Veil's own files
                list(command),
                env=dict(environment),
                cwd=folder,
                stdin=subprocess.DEVNULL,
                close_fds=True,
                **options,
            )
        except OSError as exc:
            raise ProcessError("Veil could not be started.") from exc

    @property
    def code(self) -> int | None:
        """Return how it ended, or None while it runs."""
        return self._process.poll()

    def wait(self) -> int:
        return self._process.wait()

    def ask_to_end(self) -> None:
        self._process.terminate()

    def end(self, patience: float) -> None:
        """Ask it to end, then make sure."""
        self._process.terminate()
        try:
            self._process.wait(patience)
        except subprocess.TimeoutExpired:
            pass
        if sys.platform != "win32":
            try:
                os.killpg(self._process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        elif self._process.poll() is None:
            self._process.kill()
        self._process.wait(patience)


def end_process(pid: int) -> None:
    """End a leftover part of Veil at once."""
    try:
        if sys.platform == "win32":
            os.kill(pid, signal.SIGTERM)  # Leaves a program no choice on Windows.
        else:
            os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def become(command: Sequence[str], environment: Mapping[str, str]) -> None:
    """Continue as another part of Veil. On Windows, the other one is a new process."""
    if sys.platform == "win32":
        OwnProgram(command, environment)
        raise SystemExit(0)
    os.execve(command[0], list(command), dict(environment))  # noqa: S606 - only Veil's own files
