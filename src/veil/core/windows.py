# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Windows functions that the Python standard library does not offer."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    import ctypes
    import subprocess
    from ctypes import wintypes

    CREATE_SUSPENDED = 0x4
    _KILL_ON_CLOSE = 0x2000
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

    class ProcessGroup:
        """A job object. Closing it ends every program inside, even if Veil crashes."""

        def __init__(self, process: subprocess.Popen[bytes]) -> None:
            self._handle: int | None = _kernel32.CreateJobObjectW(None, None)
            if not self._handle:
                raise ctypes.WinError(ctypes.get_last_error())
            limits = _ExtendedLimits()
            limits.Basic.LimitFlags = _KILL_ON_CLOSE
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
