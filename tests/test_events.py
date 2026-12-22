# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import asyncio
import threading

from veil.core.events import MAX_REMEMBERED, MAX_WAITING, EventBus


def test_events_arrive_from_other_threads() -> None:
    async def scenario() -> None:
        bus = EventBus()
        subscription, _complete = bus.subscribe()
        threading.Thread(target=bus.publish, args=("job", {"n": 1})).start()
        events = await subscription.wait(5)
        assert [(event.kind, event.data) for event in events] == [("job", {"n": 1})]
        assert await subscription.wait(0.01) == []
        subscription.close()
        bus.publish("job", {"n": 2})
        assert bus._subscriptions == set()

    asyncio.run(scenario())


def test_a_page_that_reconnects_gets_what_it_missed() -> None:
    async def scenario() -> None:
        bus = EventBus()
        bus.publish("job", {"n": 0})
        seen = bus.last_id
        for number in (1, 2):
            bus.publish("job", {"n": number})
        subscription, complete = bus.subscribe(seen)
        assert complete
        assert [event.data["n"] for event in await subscription.wait(5)] == [1, 2]
        for number in range(MAX_REMEMBERED + 1):
            bus.publish("job", {"n": number})
        for last_id in (seen, "", "other-5", EventBus().last_id, f"{seen}0000"):
            assert not bus.subscribe(last_id)[1], last_id

    asyncio.run(scenario())


def test_a_slow_page_uses_limited_memory_and_is_told() -> None:
    async def scenario() -> None:
        bus = EventBus()
        subscription, _complete = bus.subscribe()
        for number in range(MAX_WAITING * 3):
            bus.publish("job", {"n": number})
        await subscription.wait(5)
        assert subscription.missed

    asyncio.run(scenario())


def test_closing_wakes_everybody() -> None:
    async def scenario() -> None:
        bus = EventBus()
        subscription, _complete = bus.subscribe()
        asyncio.get_running_loop().call_later(0.01, bus.close)
        await subscription.wait(5)
        assert subscription.closed
        assert bus.subscribe()[0].closed

    asyncio.run(scenario())
