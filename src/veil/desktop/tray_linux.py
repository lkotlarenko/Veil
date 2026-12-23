# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The icon on Linux, through the desktop's message bus: StatusNotifierItem with a menu from DBusMenu.

KDE, Ubuntu, Cinnamon, XFCE and others show such icons. No window toolkit is loaded. If the
desktop has no place for icons, or comes later, this program just waits for one.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jeepney import (
    DBusAddress,
    HeaderFields,
    MatchRule,
    Message,
    MessageType,
    message_bus,
    new_error,
    new_method_call,
    new_signal,
)
from jeepney import new_method_return as answer
from jeepney.io.blocking import DBusConnection, open_dbus_connection

from veil.desktop import logo
from veil.desktop.menu import Item, View, view

ITEM, MENU = "/StatusNotifierItem", "/MenuBar"
ITEM_INTERFACE, MENU_INTERFACE = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu"
PROPERTIES = "org.freedesktop.DBus.Properties"
WATCHER = "org.kde.StatusNotifierWatcher"
SIZES = (22, 44)


def bus_address() -> str:
    """Return the address of the user's message bus, or an empty text."""
    if address := os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return address
    usual = Path(os.environ.get("XDG_RUNTIME_DIR", "")) / "bus"
    return f"unix:path={usual}" if usual.is_absolute() and usual.is_socket() else ""


def picture(badge: bool) -> list[tuple[int, int, bytes]]:
    """Return the logo as the desktop wants it: alpha first."""
    result = []
    for size in SIZES:
        pixels = logo.draw(size, badge=badge)
        turned = bytearray(len(pixels))
        turned[0::4], turned[1::4], turned[2::4], turned[3::4] = (
            pixels[3::4],
            pixels[0::4],
            pixels[1::4],
            pixels[2::4],
        )
        result.append((size, size, bytes(turned)))
    return result


class LinuxTray:
    def __init__(self, click: Callable[[str], None]) -> None:
        self._click = click
        self._view: View = view(None, "")
        self._pictures: dict[bool, list[tuple[int, int, bytes]]] = {}
        self._revision = 1
        self._stopped = threading.Event()
        self._changed = threading.Event()  # The icon has to appear, to disappear or to end.
        self._sending = threading.Lock()
        self._bus: DBusConnection | None = None

    # --- Life ---

    def run(self) -> None:
        while not self._stopped.is_set():
            self._changed.clear()
            if self._view.shown and not self._stopped.is_set():
                self._stay()
            self._changed.wait()

    @property
    def _wanted(self) -> bool:
        return self._view.shown and not self._stopped.is_set()

    def _stay(self) -> None:
        """Be on the desktop until the icon is hidden, Veil ends or the desktop is gone."""
        try:
            bus = open_dbus_connection(bus_address())
        except (OSError, ValueError, KeyError, RuntimeError):
            return  # Veil works without an icon too.
        self._bus = bus
        rule = MatchRule(
            type="signal",
            interface=message_bus.interface,
            member="NameOwnerChanged",
            path=message_bus.object_path,
        )
        rule.add_arg_condition(0, WATCHER)
        self._send(message_bus.AddMatch(rule))
        self._register()
        try:
            while self._wanted:
                self._handle(bus.receive())
        except (OSError, EOFError):
            pass  # The desktop is gone, for example after a logout.
        with self._sending:
            self._bus = None
            bus.close()  # An icon disappears together with its connection.

    def stop(self) -> None:
        self._stopped.set()
        self._wake()

    def _wake(self) -> None:
        self._changed.set()
        if (bus := self._bus) is not None:
            # A message to ourselves wakes the waiting thread.
            me = DBusAddress("/", bus_name=bus.unique_name, interface="io.github.lkotlarenko.veil")
            self._send(new_method_call(me, "Wake"))

    def show(self, new: View) -> None:
        before, self._view = self._view, new
        self._revision += 1
        if new.shown != before.shown:
            self._wake()
            return
        for name in ("NewIcon", "NewToolTip"):
            self._signal(ITEM, ITEM_INTERFACE, name)
        self._signal(MENU, MENU_INTERFACE, "LayoutUpdated", "ui", (self._revision, 0))

    def _send(self, message: Message) -> None:
        with self._sending:
            if self._bus is not None:
                try:
                    self._bus.send(message)
                except OSError:
                    pass

    def _signal(self, path: str, interface: str, name: str, signature: str | None = None, body: tuple[Any, ...] = ()) -> None:  # fmt: skip
        self._send(new_signal(DBusAddress(path, interface=interface), name, signature, body))

    def _register(self) -> None:
        assert self._bus is not None  # noqa: S101 - only called while connected
        watcher = DBusAddress("/StatusNotifierWatcher", WATCHER, WATCHER)
        self._send(new_method_call(watcher, "RegisterStatusNotifierItem", "s", (self._bus.unique_name,)))

    # --- Answers ---

    def _handle(self, message: Message) -> None:
        header = message.header
        fields = header.fields
        member, interface = fields.get(HeaderFields.member), fields.get(HeaderFields.interface)
        if header.message_type is MessageType.signal:
            if member == "NameOwnerChanged" and message.body[0] == WATCHER and message.body[2]:
                self._register()
            return
        if header.message_type is not MessageType.method_call:
            return
        path = fields.get(HeaderFields.path)
        if interface == PROPERTIES and member == "GetAll":
            reply = answer(message, "a{sv}", (self._properties(path),))
        elif interface == PROPERTIES and member == "Get":
            value = self._properties(path).get(message.body[1])
            reply = (
                answer(message, "v", (value,))
                if value
                else new_error(message, f"{PROPERTIES}.Error.UnknownProperty")
            )
        elif interface == ITEM_INTERFACE and member in {
            "Activate",
            "SecondaryActivate",
            "ContextMenu",
            "Scroll",
        }:
            if member == "Activate":
                self._do("open")
            reply = answer(message)
        elif interface == MENU_INTERFACE:
            reply = self._answer_menu(message, str(member))
        else:
            reply = new_error(message, "org.freedesktop.DBus.Error.UnknownMethod")
        self._send(reply)

    def _do(self, item: str) -> None:
        # Opening a browser takes a moment, and the desktop is waiting for an answer.
        threading.Thread(target=self._click, args=(item,), daemon=True).start()

    def _properties(self, path: Any) -> dict[str, tuple[str, Any]]:
        if path == MENU:
            return {"Version": ("u", 3), "Status": ("s", "normal"), "TextDirection": ("s", "ltr"), "IconThemePath": ("as", [])}  # fmt: skip
        if path != ITEM:
            return {}
        now = self._view
        if now.badge not in self._pictures:
            self._pictures[now.badge] = picture(now.badge)
        image = self._pictures[now.badge]
        return {
            "Category": ("s", "ApplicationStatus"), "Id": ("s", "veil"), "Title": ("s", "Veil"),
            "Status": ("s", "Active"), "WindowId": ("i", 0), "IconName": ("s", ""), "IconPixmap": ("a(iiay)", image),
            "OverlayIconName": ("s", ""), "AttentionIconName": ("s", ""),
            "ToolTip": ("(sa(iiay)ss)", ("", [], "Veil", now.tip)), "ItemIsMenu": ("b", False), "Menu": ("o", MENU),
        }  # fmt: skip

    # --- The menu ---

    @staticmethod
    def _describe(item: Item) -> dict[str, tuple[str, Any]]:
        if not item.label:
            return {"type": ("s", "separator")}
        # An underscore would become a keyboard shortcut.
        described: dict[str, tuple[str, Any]] = {
            "label": ("s", item.label.replace("_", "__")), "enabled": ("b", item.enabled), "visible": ("b", True)
        }  # fmt: skip
        if item.checked is not None:
            described |= {"toggle-type": ("s", "checkmark"), "toggle-state": ("i", int(item.checked))}
        return described

    def _answer_menu(self, message: Message, member: str) -> Message:
        items, body = self._view.items, message.body
        numbered = dict(enumerate(items, start=1))
        if member == "GetLayout":
            lines: list[Any] = [
                ("(ia{sv}av)", (number, self._describe(item), [])) for number, item in numbered.items()
            ]
            children = lines if body[0] == 0 else []
            root = (body[0], {"children-display": ("s", "submenu")} if body[0] == 0 else {}, children)
            return answer(message, "u(ia{sv}av)", (self._revision, root))
        if member == "GetGroupProperties":
            wanted = body[0] or list(numbered)
            found = [(number, self._describe(numbered[number])) for number in wanted if number in numbered]
            return answer(message, "a(ia{sv})", (found,))
        if member == "GetProperty":
            value = self._describe(numbered.get(body[0], Item())).get(body[1], ("s", ""))
            return answer(message, "v", (value,))
        if member == "AboutToShow":
            return answer(message, "b", (False,))
        if member == "AboutToShowGroup":
            return answer(message, "aiai", ([], []))
        if member in {"Event", "EventGroup"}:
            for number, kind, *_ in [body] if member == "Event" else body[0]:
                chosen = numbered.get(number)
                if kind == "clicked" and chosen and chosen.id and chosen.enabled:
                    self._do(chosen.id)
            return answer(message) if member == "Event" else answer(message, "ai", ([],))
        return new_error(message, "org.freedesktop.DBus.Error.UnknownMethod")
