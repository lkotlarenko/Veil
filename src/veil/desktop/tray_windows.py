# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The icon next to the clock of Windows, with the functions of Windows itself."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    import ctypes
    import threading
    from collections.abc import Callable
    from ctypes import wintypes

    from veil.desktop import logo
    from veil.desktop.menu import View, view

    _LRESULT = ctypes.c_ssize_t
    _PROCEDURE = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    CLASS = "VeilTray"
    WM_DESTROY, WM_CLOSE, WM_ENDSESSION, WM_NULL = 0x2, 0x10, 0x16, 0x0
    WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU = 0x202, 0x205, 0x7B
    TRAY, REFRESH = 0x8001, 0x8002  # Our own messages.
    NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
    NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_SHOWTIP = 1, 2, 4, 0x80
    MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 1, 8, 0x800
    TPM_RETURNCMD, TPM_RIGHTBUTTON = 0x100, 2
    SM_CXSMICON = 49

    class _WindowClass(ctypes.Structure):
        _fields_ = (
            ("style", wintypes.UINT), ("procedure", _PROCEDURE), ("extra", ctypes.c_int), ("more", ctypes.c_int),
            ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE),
            ("background", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR),
        )  # fmt: skip

    class _Notify(ctypes.Structure):
        _fields_ = (
            ("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
            ("message", wintypes.UINT), ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128),
            ("state", wintypes.DWORD), ("mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256),
            ("version", wintypes.UINT), ("title", wintypes.WCHAR * 64), ("kind", wintypes.DWORD),
            ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON),
        )  # fmt: skip

    class _IconInfo(ctypes.Structure):
        _fields_ = (
            ("is_icon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
            ("mask", wintypes.HBITMAP), ("colour", wintypes.HBITMAP),
        )  # fmt: skip

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32")
    _shell32 = ctypes.WinDLL("shell32")
    _kernel32 = ctypes.WinDLL("kernel32")
    _kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    _kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
    _user32.RegisterClassW.argtypes = (ctypes.POINTER(_WindowClass),)
    _user32.RegisterWindowMessageW.argtypes = (wintypes.LPCWSTR,)
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.CreateWindowExW.argtypes = (
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    )  # fmt: skip
    for _name in ("DefWindowProcW", "PostMessageW"):
        getattr(_user32, _name).argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _user32.DefWindowProcW.restype = _LRESULT
    _user32.DestroyWindow.argtypes = _user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    _user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
    _user32.DispatchMessageW.argtypes = (ctypes.POINTER(wintypes.MSG),)
    _user32.DispatchMessageW.restype = _LRESULT
    _user32.CreatePopupMenu.restype = wintypes.HMENU
    _user32.AppendMenuW.argtypes = (wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR)
    _user32.TrackPopupMenu.argtypes = (
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
    )  # fmt: skip
    _user32.DestroyMenu.argtypes = (wintypes.HMENU,)
    _user32.CreateIconIndirect.restype = wintypes.HICON
    _user32.CreateIconIndirect.argtypes = (ctypes.POINTER(_IconInfo),)
    _user32.DestroyIcon.argtypes = (wintypes.HICON,)
    _gdi32.CreateBitmap.restype = wintypes.HBITMAP
    _gdi32.CreateBitmap.argtypes = (ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p)
    _gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    _shell32.Shell_NotifyIconW.argtypes = (wintypes.DWORD, ctypes.POINTER(_Notify))

    def _icon(badge: bool) -> int:
        size = _user32.GetSystemMetrics(SM_CXSMICON) or 16
        pixels = bytearray(logo.draw(size, badge=badge))
        pixels[0::4], pixels[2::4] = pixels[2::4], pixels[0::4]  # Windows wants blue first.
        colour = _gdi32.CreateBitmap(size, size, 1, 32, bytes(pixels))
        mask = _gdi32.CreateBitmap(size, size, 1, 1, bytes(((size + 15) // 16) * 2 * size))
        try:
            return int(_user32.CreateIconIndirect(ctypes.byref(_IconInfo(True, 0, 0, mask, colour))) or 0)
        finally:
            _gdi32.DeleteObject(colour)
            _gdi32.DeleteObject(mask)

    class WindowsTray:
        def __init__(self, click: Callable[[str], None]) -> None:
            self._click = click
            self._view: View = view(None, "")
            self._procedure = _PROCEDURE(self._receive)  # Windows calls it as long as the window exists.
            self._window: int | None = None
            self._stopped = threading.Event()
            self._icons: dict[bool, int] = {}
            self._taskbar_is_back = 0
            self._visible = False

        # --- Life ---

        def run(self) -> None:
            # Sharp icons and menus on screens with a high resolution.
            per_monitor = ctypes.c_void_p(-4)
            _user32.SetProcessDpiAwarenessContext(per_monitor)
            instance = _kernel32.GetModuleHandleW(None)
            kind = _WindowClass(procedure=self._procedure, instance=instance, name=CLASS)
            _user32.RegisterClassW(ctypes.byref(kind))
            self._taskbar_is_back = _user32.RegisterWindowMessageW("TaskbarCreated")
            # A normal window that is never shown: only those hear when Windows shuts down.
            self._window = _user32.CreateWindowExW(
                0, CLASS, "Veil", 0, 0, 0, 0, 0, None, None, instance, None
            )
            if not self._window:
                self._stopped.wait()
                return
            self._refresh()
            message = wintypes.MSG()
            while not self._stopped.is_set() and _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                _user32.DispatchMessageW(ctypes.byref(message))
            if self._visible:
                self._notify(NIM_DELETE)
            for icon in self._icons.values():
                _user32.DestroyIcon(icon)
            _user32.DestroyWindow(self._window)
            self._window = None

        def stop(self) -> None:
            self._stopped.set()
            self._post(WM_NULL)

        def show(self, new: View) -> None:
            self._view = new
            self._post(REFRESH)

        def _post(self, message: int) -> None:
            if self._window:
                _user32.PostMessageW(self._window, message, 0, 0)

        def _refresh(self) -> None:
            before, self._visible = self._visible, self._view.shown
            if before or self._visible:
                self._notify(NIM_DELETE if not self._visible else NIM_MODIFY if before else NIM_ADD)

        def _notify(self, action: int) -> None:
            now = self._view
            if now.badge not in self._icons:
                self._icons[now.badge] = _icon(now.badge)
            data = _Notify(
                window=self._window, id=1, message=TRAY, icon=self._icons[now.badge], tip=now.tip[:127]
            )
            data.size = ctypes.sizeof(data)
            data.flags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP
            _shell32.Shell_NotifyIconW(action, ctypes.byref(data))

        # --- Messages of Windows ---

        def _receive(self, window: int, message: int, first: int, second: int) -> int:
            if message == TRAY:
                if second == WM_LBUTTONUP:
                    self._do("open")
                elif second in {WM_RBUTTONUP, WM_CONTEXTMENU}:
                    self._open_menu()
            elif message == REFRESH:
                self._refresh()
            elif message == self._taskbar_is_back:
                self._visible = False
                self._refresh()
            elif message == WM_CLOSE or (message == WM_ENDSESSION and first):
                # An installer or the end of the session. Windows waits for the answer.
                self._click("quit")
            else:
                return int(_user32.DefWindowProcW(window, message, first, second))
            return 0

        def _do(self, item: str) -> None:
            threading.Thread(target=self._click, args=(item,), daemon=True).start()

        def _open_menu(self) -> None:
            menu, items = _user32.CreatePopupMenu(), self._view.items
            for number, item in enumerate(items, start=1):
                if not item.label:
                    _user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                    continue
                flags = (0 if item.enabled else MF_GRAYED) | (MF_CHECKED if item.checked else 0)
                _user32.AppendMenuW(menu, flags, number, item.label.replace("&", "&&"))
            place = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(place))
            # Without this, the menu stays open after a click somewhere else.
            _user32.SetForegroundWindow(self._window)
            chosen = _user32.TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, place.x, place.y, 0, self._window, None
            )
            _user32.PostMessageW(self._window, WM_NULL, 0, 0)
            _user32.DestroyMenu(menu)
            if chosen and items[chosen - 1].id:
                self._do(items[chosen - 1].id)
