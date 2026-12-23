# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The icon in the menu bar of macOS, with the functions of macOS itself."""

from __future__ import annotations

import sys

if sys.platform == "darwin":
    import ctypes
    import ctypes.util
    import threading
    from collections.abc import Callable
    from typing import Any

    from veil.desktop import logo
    from veil.desktop.menu import View, view

    _objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    _system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    _Id = ctypes.c_void_p
    _objc.objc_getClass.restype = _objc.sel_registerName.restype = _objc.objc_allocateClassPair.restype = _Id
    _objc.objc_getClass.argtypes = _objc.sel_registerName.argtypes = (ctypes.c_char_p,)
    _objc.objc_allocateClassPair.argtypes = (_Id, ctypes.c_char_p, ctypes.c_size_t)
    _objc.objc_registerClassPair.argtypes = (_Id,)
    _objc.class_addMethod.argtypes = (_Id, _Id, _Id, ctypes.c_char_p)
    _objc.objc_autoreleasePoolPush.restype = _Id
    _objc.objc_autoreleasePoolPop.argtypes = (_Id,)
    _METHOD = ctypes.CFUNCTYPE(None, _Id, _Id, _Id)
    _REOPEN = ctypes.CFUNCTYPE(ctypes.c_bool, _Id, _Id, _Id, ctypes.c_bool)
    _WORK = ctypes.CFUNCTYPE(None, _Id)
    _system.dispatch_async_f.argtypes = (_Id, _Id, _WORK)
    _main_queue = ctypes.addressof(ctypes.c_char.in_dll(_system, "_dispatch_main_q"))
    ACCESSORY = 1  # No icon in the Dock.
    SQUARE = -2.0
    POINTS = 18

    class _Size(ctypes.Structure):
        _fields_ = (("width", ctypes.c_double), ("height", ctypes.c_double))

    def _name(text: str) -> int:
        return int(_objc.sel_registerName(text.encode()))

    def _send(target: Any, message: str, *arguments: tuple[Any, Any], result: Any = _Id) -> Any:
        """Call a method. Each argument is a pair of its C type and its value."""
        types = [kind for kind, _ in arguments]
        call = ctypes.CFUNCTYPE(result, _Id, _Id, *types)(("objc_msgSend", _objc))
        return call(target, _name(message), *(value for _, value in arguments))

    def _class(name: str) -> int:
        return int(_objc.objc_getClass(name.encode()))

    def _text(value: str) -> Any:
        return _send(_class("NSString"), "stringWithUTF8String:", (ctypes.c_char_p, value.encode()))

    class MacTray:
        def __init__(self, click: Callable[[str], None]) -> None:
            self._click = click
            self._view: View = view(None, "")
            self._stopped = threading.Event()
            self._running = False
            # The system calls these as long as the icon exists, so they must not be forgotten.
            self._chosen = _METHOD(self._on_chosen)
            self._reopened = _REOPEN(self._on_reopened)
            self._refresh = _WORK(lambda _: self._draw())
            self._finish = _WORK(lambda _: self._end())
            self._app: Any = None
            self._item: Any = None
            self._target: Any = None

        # --- Life ---

        def run(self) -> None:
            pool = _objc.objc_autoreleasePoolPush()
            kind = _objc.objc_allocateClassPair(_class("NSObject"), b"VeilMenuTarget", 0)
            _objc.class_addMethod(kind, _name("chosen:"), self._chosen, b"v@:@")
            _objc.class_addMethod(
                kind, _name("applicationShouldHandleReopen:hasVisibleWindows:"), self._reopened, b"c@:@c"
            )
            _objc.objc_registerClassPair(kind)
            self._target = _send(_send(kind, "alloc"), "init")
            self._app = _send(_class("NSApplication"), "sharedApplication")
            _send(self._app, "setActivationPolicy:", (ctypes.c_long, ACCESSORY), result=ctypes.c_bool)
            _send(self._app, "setDelegate:", (_Id, self._target), result=None)
            self._running = True
            self._draw()
            _objc.objc_autoreleasePoolPop(pool)
            if not self._stopped.is_set():
                _send(self._app, "run", result=None)

        def stop(self) -> None:
            self._stopped.set()
            if self._running:
                _system.dispatch_async_f(_main_queue, None, self._finish)

        def show(self, new: View) -> None:
            self._view = new
            if self._running:
                # Only the main thread may change what is on the screen.
                _system.dispatch_async_f(_main_queue, None, self._refresh)

        def _end(self) -> None:
            _send(self._app, "stop:", (_Id, None), result=None)
            # The loop only notices the end after one more event.
            application_defined = 15
            point = _Size(0, 0)
            event = _send(
                _class("NSEvent"),
                "otherEventWithType:location:modifierFlags:timestamp:windowNumber:context:subtype:data1:data2:",
                (ctypes.c_ulong, application_defined), (_Size, point), (ctypes.c_ulong, 0), (ctypes.c_double, 0.0),
                (ctypes.c_long, 0), (_Id, None), (ctypes.c_short, 0), (ctypes.c_long, 0), (ctypes.c_long, 0),
            )  # fmt: skip
            _send(self._app, "postEvent:atStart:", (_Id, event), (ctypes.c_bool, True), result=None)

        # --- The icon and its menu ---

        def _picture(self) -> Any:
            size = POINTS * 2
            data = logo.png(size, logo.draw(size, badge=self._view.badge, template=True))
            content = _send(
                _class("NSData"),
                "dataWithBytes:length:",
                (ctypes.c_char_p, data),
                (ctypes.c_ulong, len(data)),
            )
            image = _send(_send(_class("NSImage"), "alloc"), "initWithData:", (_Id, content))
            _send(image, "setSize:", (_Size, _Size(POINTS, POINTS)), result=None)
            _send(image, "setTemplate:", (ctypes.c_bool, True), result=None)  # Fits light and dark menu bars.
            return _send(image, "autorelease")

        def _draw(self) -> None:
            pool = _objc.objc_autoreleasePoolPush()
            now = self._view
            bar = _send(_class("NSStatusBar"), "systemStatusBar")
            if not now.shown:
                # The program itself stays: only it hears a second click on the app.
                if self._item:
                    _send(bar, "removeStatusItem:", (_Id, self._item), result=None)
                    _send(self._item, "release", result=None)
                    self._item = None
                _objc.objc_autoreleasePoolPop(pool)
                return
            if not self._item:
                self._item = _send(_send(bar, "statusItemWithLength:", (ctypes.c_double, SQUARE)), "retain")
            button = _send(self._item, "button")
            _send(button, "setImage:", (_Id, self._picture()), result=None)
            _send(button, "setToolTip:", (_Id, _text(now.tip)), result=None)
            menu = _send(_send(_send(_class("NSMenu"), "alloc"), "init"), "autorelease")
            _send(menu, "setAutoenablesItems:", (ctypes.c_bool, False), result=None)
            for number, item in enumerate(now.items):
                if not item.label:
                    _send(menu, "addItem:", (_Id, _send(_class("NSMenuItem"), "separatorItem")), result=None)
                    continue
                line = _send(
                    menu, "addItemWithTitle:action:keyEquivalent:",
                    (_Id, _text(item.label)), (_Id, _name("chosen:")), (_Id, _text("")),
                )  # fmt: skip
                _send(line, "setTarget:", (_Id, self._target), result=None)
                _send(line, "setTag:", (ctypes.c_long, number), result=None)
                _send(line, "setEnabled:", (ctypes.c_bool, item.enabled), result=None)
                _send(line, "setState:", (ctypes.c_long, int(bool(item.checked))), result=None)
            _send(self._item, "setMenu:", (_Id, menu), result=None)
            _objc.objc_autoreleasePoolPop(pool)

        def _on_chosen(self, _me: Any, _name: Any, sender: Any) -> None:
            number, items = int(_send(sender, "tag", result=ctypes.c_long)), self._view.items
            if number < len(items) and items[number].id:
                self._do(items[number].id)

        def _on_reopened(self, _me: Any, _name: Any, _app: Any, _visible: bool) -> bool:
            self._do("open")  # A second click on the app itself.
            return False

        def _do(self, item: str) -> None:
            threading.Thread(target=self._click, args=(item,), daemon=True).start()
