# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the tray icon offers. The same for every system."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Item:
    """One line of the menu. Without a label it is a separator, without an id only information."""

    id: str = ""
    label: str = ""
    enabled: bool = True
    checked: bool | None = None


SEPARATOR = Item()


@dataclass(frozen=True)
class View:
    tip: str
    items: tuple[Item, ...]
    badge: bool = False
    shown: bool = True  # The owner can hide the icon. Veil goes on without it.


class Tray(Protocol):
    """An icon of one system. ``show`` and ``stop`` may be called from any thread."""

    def run(self) -> None:
        """Show the icon until ``stop``. Has to be called in the main thread."""

    def show(self, view: View) -> None: ...

    def stop(self) -> None: ...


Make = Callable[[Callable[[str], None]], Tray]


def view(state: dict[str, Any] | None, version: str, *, busy: bool = False) -> View:
    """Describe the icon and its menu. ``state`` is the last message of Veil, None if it does not run."""
    leave = Item("quit", "Quit Veil")
    if state is None:
        status = "Veil is starting…" if busy else "Veil is stopped"
        start = Item("start", "Start Veil", enabled=not busy)
        return View(
            status, (Item(label=f"{status} · {version}", enabled=False), SEPARATOR, start, SEPARATOR, leave)
        )
    on_network, ready = bool(state.get("network")), state.get("update") in {"available", "ready"}
    status = "Running on your Wi-Fi" if on_network else "Running on this computer"
    startup, items = state.get("startup"), [
        Item("open", "Open Veil"),
        Item(label=f"{status} · {state.get('version') or version}", enabled=False),
    ]  # fmt: skip
    if state.get("other_port"):
        items.append(
            Item(label=f"Address ends with {state['other_port']}, the usual one is taken", enabled=False)
        )
    if ready:
        items.append(Item("updates", f"Veil {state.get('newest')} is ready to install…"))
    items += [
        SEPARATOR,
        Item("connect", "Connect a phone…"),
        Item("network", "Allow devices on my Wi-Fi", bool(state.get("can_change_network")), on_network),
        Item("startup", "Start automatically at login", startup != "unavailable", startup == "on"),
        SEPARATOR,
        Item("restart", "Restart Veil"),
        Item("stop", "Stop Veil"),
        SEPARATOR,
    ]
    if not ready:
        items.append(Item("updates", "Check for updates…"))
    if state.get("installed"):
        items.append(Item("uninstall", "Uninstall Veil…"))
    return View(f"Veil: {status}", (*items, leave), badge=ready)
