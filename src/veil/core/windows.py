# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Windows functions that the Python standard library does not offer."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    import ctypes
    import subprocess
    import threading
    import uuid
    from ctypes import wintypes
    from pathlib import Path

    CREATE_SUSPENDED = 0x4
    _KILL_ON_CLOSE = 0x2000
    _LIMIT_MEMORY = 0x100
    _EXTENDED_LIMITS = 9

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)

    class _BasicLimits(ctypes.Structure):
        _fields_ = (
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = (
            ("Basic", _BasicLimits),
            ("IoCounters", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    class _Blob(ctypes.Structure):
        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char)))

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    _kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    )  # fmt: skip
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    _ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)

    class _Memory(ctypes.Structure):
        _fields_ = (
            ("Length", wintypes.DWORD),
            ("Load", wintypes.DWORD),
            ("Physical", ctypes.c_uint64),
            ("FreePhysical", ctypes.c_uint64),
            ("Others", ctypes.c_uint64 * 5),
        )

    _kernel32.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(_Memory),)

    def free_memory() -> int | None:
        """Return how many bytes of memory nobody uses."""
        state = _Memory(Length=ctypes.sizeof(_Memory))
        return int(state.FreePhysical) if _kernel32.GlobalMemoryStatusEx(ctypes.byref(state)) else None

    def total_memory() -> int | None:
        """Return all memory of this computer."""
        state = _Memory(Length=ctypes.sizeof(_Memory))
        return int(state.Physical) if _kernel32.GlobalMemoryStatusEx(ctypes.byref(state)) else None

    class ProcessGroup:
        """A job object. Closing it ends every program inside, even if Veil crashes."""

        def __init__(self, process: subprocess.Popen[bytes], memory: int = 0) -> None:
            self._handle: int | None = _kernel32.CreateJobObjectW(None, None)
            if not self._handle:
                raise ctypes.WinError(ctypes.get_last_error())
            limits = _ExtendedLimits()
            limits.Basic.LimitFlags = _KILL_ON_CLOSE | (_LIMIT_MEMORY if memory else 0)
            limits.ProcessMemoryLimit = memory
            handle = int(process._handle)  # type: ignore[attr-defined]
            if not (
                _kernel32.SetInformationJobObject(
                    self._handle, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
                )
                and _kernel32.AssignProcessToJobObject(self._handle, handle)
            ):
                error = ctypes.WinError(ctypes.get_last_error())
                self.kill()
                raise error
            if _ntdll.NtResumeProcess(handle) != 0:
                self.kill()
                raise OSError("The program could not be resumed.")

        def kill(self) -> None:
            handle, self._handle = self._handle, None
            if handle:
                _kernel32.TerminateJobObject(handle, 1)
                _kernel32.CloseHandle(handle)

    _kernel32.CreateWaitableTimerW.restype = wintypes.HANDLE
    _kernel32.CreateWaitableTimerW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel32.SetWaitableTimer.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(ctypes.c_int64), wintypes.LONG, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
    )  # fmt: skip
    _kernel32.CreateEventW.restype = wintypes.HANDLE
    _kernel32.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
    _kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
    _kernel32.WaitForMultipleObjects.argtypes = (
        wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD,
    )  # fmt: skip
    _FOREVER, _WAIT_FAILED = 0xFFFFFFFF, 0xFFFFFFFF
    _BEFORE_1970 = 11_644_473_600  # Windows counts from the year 1601, in steps of 100 nanoseconds.

    class ClockTimer:
        """Waits for a time of the clock, see ``core/sleeper.py``. Windows adjusts it if somebody changes the clock."""

        def __init__(self) -> None:
            self._lock = threading.Lock()
            self._closed = False
            self._timer = _kernel32.CreateWaitableTimerW(None, False, None)
            self._woken = _kernel32.CreateEventW(None, False, False, None)
            if not self._timer or not self._woken:
                raise ctypes.WinError(ctypes.get_last_error())

        def until(self, at: float) -> None:
            due = ctypes.c_int64(int((max(0.0, min(at, 2.0**38)) + _BEFORE_1970) * 10_000_000))
            if not _kernel32.SetWaitableTimer(self._timer, ctypes.byref(due), 0, None, None, False):
                raise ctypes.WinError(ctypes.get_last_error())
            both = (wintypes.HANDLE * 2)(self._timer, self._woken)
            if _kernel32.WaitForMultipleObjects(2, both, False, _FOREVER) == _WAIT_FAILED:
                raise ctypes.WinError(ctypes.get_last_error())

        def wake(self) -> None:
            with self._lock:
                if not self._closed:
                    _kernel32.SetEvent(self._woken)

        def close(self) -> None:
            with self._lock:
                self._closed = True
                _kernel32.CloseHandle(self._timer)
                _kernel32.CloseHandle(self._woken)

    def _crypt(function: str, data: bytes, purpose: bytes) -> bytes:
        def blob(value: bytes) -> _Blob:
            return _Blob(len(value), ctypes.create_string_buffer(value, len(value)))

        source, entropy, result = blob(data), blob(purpose), _Blob()
        no_window = 0x1
        if not getattr(_crypt32, function)(
            ctypes.byref(source), None, ctypes.byref(entropy), None, None, no_window, ctypes.byref(result)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(result.data, result.size)
        finally:
            _kernel32.LocalFree(result.data)

    def protect(data: bytes, purpose: bytes) -> bytes:
        """Encrypt with DPAPI. Only this Windows user can read the result."""
        return _crypt("CryptProtectData", data, purpose)

    def unprotect(data: bytes, purpose: bytes) -> bytes:
        return _crypt("CryptUnprotectData", data, purpose)

    class _Guid(ctypes.Structure):
        _fields_ = (("data", ctypes.c_ubyte * 16),)

    def _guid(text: str) -> _Guid:
        return _Guid((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))

    _ole32 = ctypes.OleDLL("ole32")
    _ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    _ole32.CoCreateInstance.argtypes = (
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
    )  # fmt: skip

    _ole32.CoTaskMemFree.argtypes, _ole32.CoTaskMemFree.restype = (ctypes.c_void_p,), None
    _shell32 = ctypes.OleDLL("shell32")
    _shell32.SHGetKnownFolderPath.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p,
    )  # fmt: skip

    def _call(instance: ctypes.c_void_p, number: int, *arguments: tuple[object, object]) -> None:
        """Call a method of a COM object by its position."""
        table = ctypes.cast(instance, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        types = [kind for kind, _ in arguments]
        method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[number])  # type: ignore[arg-type]
        method(instance, *(value for _, value in arguments))

    def create_shortcut(file: Path, target: str, arguments: str, folder: str, description: str) -> None:
        """Create a normal shortcut with the functions of the Windows shell."""
        text, multithreaded, in_process = wintypes.LPCWSTR, 0, 1
        _ole32.CoInitializeEx(None, multithreaded)
        link, saver = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            _ole32.CoCreateInstance(
                ctypes.byref(_guid("00021401-0000-0000-c000-000000000046")), None, in_process,
                ctypes.byref(_guid("000214f9-0000-0000-c000-000000000046")), ctypes.byref(link),
            )  # fmt: skip
            # IShellLinkW: 7 description, 9 folder, 11 arguments, 20 target.
            for number, value in ((7, description), (9, folder), (11, arguments), (20, target)):
                _call(link, number, (text, value))
            persist = _guid("0000010b-0000-0000-c000-000000000046")
            _call(
                link,
                0,
                (ctypes.c_void_p, ctypes.addressof(persist)),
                (ctypes.c_void_p, ctypes.addressof(saver)),
            )
            _call(saver, 6, (text, str(file)), (wintypes.BOOL, True))  # IPersistFile.Save
        finally:
            for instance in (saver, link):
                if instance.value:
                    table = ctypes.cast(instance, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(instance)
            _ole32.CoUninitialize()

    # --- How busy the computer is, see ``core/governor.py`` ---

    BELOW_NORMAL = 0x4000
    _IO_PRIORITY, _LOW = 33, 1
    _ntdll.NtSetInformationProcess.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
    )  # fmt: skip

    DESKTOP = "b4bfcc3a-db2c-424c-b029-7fe99a87c641"
    DOWNLOADS = "374de290-123f-4565-9164-39c4925e467b"

    def known_folder(name: str) -> Path | None:
        """Ask Windows, because such folders are often on another disk or in a folder of OneDrive."""
        found = ctypes.c_void_p()
        try:
            _shell32.SHGetKnownFolderPath(ctypes.byref(_guid(name)), 0, None, ctypes.byref(found))
            return Path(ctypes.wstring_at(found.value)) if found.value else None
        except OSError:
            return None
        finally:
            _ole32.CoTaskMemFree(found)

    def read_and_write_later(process: subprocess.Popen[bytes]) -> None:
        """Let everybody else use the disk first. If this does not work, the program is only a little less polite."""
        level = wintypes.ULONG(_LOW)
        handle = int(process._handle)  # type: ignore[attr-defined]
        _ntdll.NtSetInformationProcess(handle, _IO_PRIORITY, ctypes.byref(level), ctypes.sizeof(level))

    _Time = ctypes.POINTER(ctypes.c_uint64)
    _kernel32.GetSystemTimes.argtypes = (_Time, _Time, _Time)

    def processor_times() -> tuple[int, int] | None:
        """Return how long all processors have worked, and all time. Windows counts the idle time as time of the system."""
        idle, system, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
        if not _kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)):
            return None
        every = system.value + user.value
        return every - idle.value, every

    class _Counters(ctypes.Structure):
        _fields_ = (
            ("Size", wintypes.DWORD),
            ("Faults", wintypes.DWORD),
            ("PeakWorkingSet", ctypes.c_size_t),
            ("WorkingSet", ctypes.c_size_t),
            ("Others", ctypes.c_size_t * 6),
        )

    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD)

    def own_memory() -> int | None:
        """Return the memory that this process holds."""
        counters = _Counters(Size=ctypes.sizeof(_Counters))
        done = _kernel32.K32GetProcessMemoryInfo(
            _kernel32.GetCurrentProcess(), ctypes.byref(counters), ctypes.sizeof(counters)
        )
        return int(counters.WorkingSet) if done else None

    _SCREEN_IN_USE = {3, 4}  # A game that has the whole screen, and a presentation.

    def is_full_screen() -> bool:
        """Whether Windows itself would hold back messages now."""
        state = ctypes.c_int()
        shell = ctypes.WinDLL("shell32")
        return shell.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in _SCREEN_IN_USE

    class _Program(ctypes.Structure):
        _fields_ = (
            ("Size", wintypes.DWORD),
            ("Usage", wintypes.DWORD),
            ("ProcessId", wintypes.DWORD),
            ("DefaultHeap", ctypes.c_size_t),
            ("ModuleId", wintypes.DWORD),
            ("Threads", wintypes.DWORD),
            ("ParentId", wintypes.DWORD),
            ("Priority", wintypes.LONG),
            ("Flags", wintypes.DWORD),
            ("File", wintypes.WCHAR * 260),
        )

    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    for _step in (_kernel32.Process32FirstW, _kernel32.Process32NextW):
        _step.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Program))
    _PROCESSES, _NO_HANDLE = 0x2, ctypes.c_void_p(-1).value

    def program_names() -> set[str]:
        found: set[str] = set()
        snapshot = _kernel32.CreateToolhelp32Snapshot(_PROCESSES, 0)
        if snapshot in {None, _NO_HANDLE}:
            return found
        try:
            program = _Program(Size=ctypes.sizeof(_Program))
            more = _kernel32.Process32FirstW(snapshot, ctypes.byref(program))
            while more:
                found.add(program.File)
                more = _kernel32.Process32NextW(snapshot, ctypes.byref(program))
        finally:
            _kernel32.CloseHandle(snapshot)
        return found
