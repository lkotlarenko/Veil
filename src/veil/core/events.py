# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tells open pages what happens, without polling."""

from __future__ import annotations

import asyncio
import secrets
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

MAX_REMEMBERED = 512
MAX_WAITING = 256


@dataclass(frozen=True)
class Event:
    id: str
    kind: str
    data: dict[str, Any]


class Subscription:
    """The events for one open page. Used on the event loop only, filled by any thread."""

    def __init__(self, bus: EventBus, loop: asyncio.AbstractEventLoop) -> None:
        self._bus = bus
        self._loop = loop
        self._ready = asyncio.Event()
        self._waiting: deque[Event] = deque()
        self.closed = False
        self.missed = False

    def push(self, event: Event) -> None:
        if len(self._waiting) >= MAX_WAITING:
            # The page does not keep up. It has to load the current state again.
            self._waiting.clear()
            self.missed = True
        else:
            self._waiting.append(event)
        self.wake()

    def wake(self) -> None:
        try:
            self._loop.call_soon_threadsafe(self._ready.set)
        except RuntimeError:
            self.closed = True  # The event loop has ended.

    async def wait(self, seconds: float) -> list[Event]:
        """Return new events, or an empty list after ``seconds``."""
        try:
            async with asyncio.timeout(seconds):
                await self._ready.wait()
        except TimeoutError:
            return []
        self._ready.clear()
        with self._bus.lock:
            events = list(self._waiting)
            self._waiting.clear()
        return events

    def close(self) -> None:
        self._bus.forget(self)


class EventBus:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        # A page that reconnects after a restart must not mix up old and new numbers.
        self._epoch = secrets.token_hex(4)
        self._number = 0
        self._recent: deque[Event] = deque(maxlen=MAX_REMEMBERED)
        self._subscriptions: set[Subscription] = set()
        self._closed = False
        # Parts of Veil that want to know as well. They run in the thread of whoever tells, so they have to be quick.
        self.listeners: list[Callable[[str, dict[str, Any]], None]] = []

    def publish(self, kind: str, data: dict[str, Any]) -> None:
        with self.lock:
            self._number += 1
            event = Event(f"{self._epoch}-{self._number}", kind, data)
            self._recent.append(event)
            for subscription in self._subscriptions:
                subscription.push(event)
        for listener in self.listeners:
            listener(kind, data)

    @property
    def last_id(self) -> str:
        with self.lock:
            return f"{self._epoch}-{self._number}"

    def subscribe(self, last_id: str = "") -> tuple[Subscription, bool]:
        """Start listening. Also tell whether everything after ``last_id`` is included.

        If not, the page must load the current state before it uses the events.
        """
        subscription = Subscription(self, asyncio.get_running_loop())
        with self.lock:
            epoch, _, number = last_id.partition("-")
            complete = False
            if epoch == self._epoch and number.isdigit():
                missed = [event for event in self._recent if int(event.id.split("-")[1]) > int(number)]
                complete = self._number - int(number) == len(missed)
                if complete:
                    for event in missed:
                        subscription.push(event)
            subscription.closed = self._closed
            self._subscriptions.add(subscription)
        return subscription, complete

    def forget(self, subscription: Subscription) -> None:
        with self.lock:
            subscription.closed = True
            self._subscriptions.discard(subscription)

    def wake_all(self) -> None:
        """Let every open page check whether it is still logged in."""
        with self.lock:
            for subscription in self._subscriptions:
                subscription.wake()

    def close(self) -> None:
        with self.lock:
            self._closed = True
            for subscription in self._subscriptions:
                subscription.closed = True
                subscription.wake()
