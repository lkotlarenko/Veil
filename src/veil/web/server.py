# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The network side: listening, limits, and HTTPS and HTTP on the same port."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import socket
import ssl
import sys
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from functools import partial
from types import FrameType
from typing import Any

import h11
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.requests import is_loopback
from veil.security.tls import CertificateManager
from veil.web.exchange import ACCEPTED

log = logging.getLogger("veil")

MAX_CONNECTIONS = 128
MAX_CONNECTIONS_PER_ADDRESS = 32
READ_DEADLINE = 20.0
WRITE_TIMEOUT = 60.0
KEEP_ALIVE = 15
MAX_HEADERS = 32 * 1024
BACKLOG = 32
_TLS_HANDSHAKE = b"\x16"


class Connection(H11Protocol):
    """An HTTP connection that a slow or silent client cannot hold open.

    A request has to arrive completely within READ_DEADLINE, no matter how
    slowly its bytes drip in, and the client has to keep taking the answer.
    Only uploads that a logged-in owner started may last longer, while data arrives.
    """

    def __init__(self, on_close: Callable[[], None], **options: Any) -> None:
        super().__init__(**options)
        self._on_close = on_close
        self._read_timer: asyncio.TimerHandle | None = None
        self._write_timer: asyncio.TimerHandle | None = None

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._read_timer = self.loop.call_later(READ_DEADLINE, transport.abort)

    def connection_lost(self, exc: Exception | None) -> None:
        self._stop_reading_clock()
        self._stop_writing_clock()
        super().connection_lost(exc)
        self._on_close()

    def _stop_reading_clock(self) -> None:
        if self._read_timer is not None:
            self._read_timer.cancel()
            self._read_timer = None

    def _stop_writing_clock(self) -> None:
        if self._write_timer is not None:
            self._write_timer.cancel()
            self._write_timer = None

    def data_received(self, data: bytes) -> None:
        if self._read_timer is None and self.conn.their_state is h11.IDLE:
            self._read_timer = self.loop.call_later(READ_DEADLINE, self.transport.abort)
        super().data_received(data)
        if self._read_timer is not None and (self.scope or {}).get(ACCEPTED):
            self._stop_reading_clock()
            self._read_timer = self.loop.call_later(READ_DEADLINE, self.transport.abort)
        if self.conn.their_state not in (h11.IDLE, h11.SEND_BODY):
            self._stop_reading_clock()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        self._watch_buffer()

    def timeout_keep_alive_handler(self) -> None:
        super().timeout_keep_alive_handler()
        self._watch_buffer()

    def _watch_buffer(self) -> None:
        """Closing waits until the client took everything. Do not wait forever."""
        if self.transport.get_write_buffer_size() and self._write_timer is None:
            self._write_timer = self.loop.call_later(WRITE_TIMEOUT, self.transport.abort)

    def pause_writing(self) -> None:
        super().pause_writing()
        self._stop_writing_clock()
        self._write_timer = self.loop.call_later(WRITE_TIMEOUT, self.transport.abort)

    def resume_writing(self) -> None:
        super().resume_writing()
        self._stop_writing_clock()


def open_socket(host: str, port: int) -> socket.socket:
    """Listen on an address. Raises OSError if that is not possible."""
    listener = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # On Windows, only this stops other programs from taking over the port.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))
        listener.listen(BACKLOG)
        listener.setblocking(False)
    except BaseException:
        listener.close()
        raise
    return listener


class PortTakenError(Problem):
    """Another program is using the port."""


def _resolve(ready: asyncio.Future[None]) -> None:
    if not ready.done():
        ready.set_result(None)


class WebServer(uvicorn.Server):
    """Uvicorn without its regular wake-ups, and with a port for HTTP and HTTPS.

    The first byte of a connection tells which of the two it is.
    """

    def __init__(self, app: Any, tls: CertificateManager, host: str, port: int) -> None:
        super().__init__(
            uvicorn.Config(
                app,
                http=Connection,
                ws="none",
                lifespan="off",
                log_config=None,
                access_log=False,
                date_header=False,
                server_header=False,
                # Believe nobody who claims to speak for another address.
                proxy_headers=False,
                timeout_keep_alive=KEEP_ALIVE,
                timeout_graceful_shutdown=3,
                h11_max_incomplete_event_size=MAX_HEADERS,
            )
        )
        # Veil reports its own errors. Uvicorn would log addresses without removing secrets.
        logging.getLogger("uvicorn").disabled = True
        logging.getLogger("uvicorn.error").disabled = True
        self._tls = tls
        self._listener = open_socket(host, port)
        self.host = host
        self.port: int = self._listener.getsockname()[1]
        self.before_stop: Callable[[], None] = lambda: None
        self._open: Counter[str] = Counter()
        self._accepting: asyncio.Task[None] | None = None
        self._welcoming: set[asyncio.Task[bool]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stopped = asyncio.Event()
        # After a move, the old port goes on for a while, so that open pages find the new one.
        self.old_port = 0
        self._old: tuple[socket.socket, asyncio.Task[None], asyncio.TimerHandle] | None = None
        self._closing: asyncio.Task[None] | None = None

    # --- Start and stop ---

    def run(self, sockets: list[socket.socket] | None = None) -> None:
        # The default loop of Windows cannot look at the first byte of a connection.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(self.serve())

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        self._loop = asyncio.get_running_loop()
        self.servers = []
        self._accepting = self._loop.create_task(self._accept(self._listener))
        self.started = True

    async def main_loop(self) -> None:
        """Wait for the end without looking at the clock ten times per second."""
        with self._signals_wake_the_loop():
            if not self.should_exit:
                await self._stopped.wait()

    @contextlib.contextmanager
    def _signals_wake_the_loop(self) -> Iterator[None]:
        """Without this, Ctrl+C on Windows has no effect until the next request."""
        if threading.current_thread() is not threading.main_thread() or self._loop is None:
            yield
            return
        reading, writing = socket.socketpair()
        reading.setblocking(False)
        writing.setblocking(False)
        before = signal.set_wakeup_fd(writing.fileno(), warn_on_full_buffer=False)
        self._loop.add_reader(reading, lambda: reading.recv(64))
        try:
            yield
        finally:
            signal.set_wakeup_fd(before)
            self._loop.remove_reader(reading)
            reading.close()
            writing.close()

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        super().handle_exit(sig, frame)
        self.stop()

    def stop(self) -> None:
        """End the server. May be called from any thread."""
        self.should_exit = True
        if self._loop is not None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._stopped.set)

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        await self._leave_old_port()
        await self._stop_listening()
        self.before_stop()
        for task in self._welcoming:
            task.cancel()
        await self._finish_answers()

    async def _finish_answers(self) -> None:
        """Uvicorn sleeps a tenth of a second for this, even if nobody is connected."""
        state = self.server_state
        for connection in list(state.connections):
            connection.shutdown()
        try:
            async with asyncio.timeout(self.config.timeout_graceful_shutdown):
                while (state.connections or state.tasks) and not self.force_exit:
                    await asyncio.sleep(0.005)
        except TimeoutError:
            for task in state.tasks:
                task.cancel()

    def close(self) -> None:
        """Free the port if the server never ran."""
        self._listener.close()

    async def _stop_listening(self) -> None:
        """Close the port once the loop no longer watches it. Windows fails on closed sockets."""
        if self._accepting is not None:
            self._accepting.cancel()
            await asyncio.wait([self._accepting])
        self._listener.close()

    # --- Another address ---

    def listen_on(self, host: str, port: int = 0, keep_old: float = 0.0) -> None:
        """Move to another address or port. Called from a worker thread.

        For ``keep_old`` seconds, the old port also stays open.
        """
        if self._loop is None:
            raise Problem("Veil is still starting. Please try again.", status=503)
        port = port or self.port
        move = self._move(host) if port == self.port else self._move_to_port(host, port, keep_old)
        asyncio.run_coroutine_threadsafe(move, self._loop).result(10)

    async def _move_to_port(self, host: str, port: int, keep_old: float) -> None:
        assert self._loop is not None and self._accepting is not None  # noqa: S101 - set in startup
        if port == self.old_port:
            await self._leave_old_port()
        try:
            listener = open_socket(host, port)  # Only then the old one is given up.
        except (OSError, OverflowError) as exc:
            log.debug("Could not listen on port %s: %s", port, exc)
            raise PortTakenError(t("Another program is using {port}.", port=port)) from exc
        await self._leave_old_port()

        def leave() -> None:
            assert self._loop is not None  # noqa: S101
            self._closing = self._loop.create_task(self._leave_old_port())

        self._old = self._listener, self._accepting, self._loop.call_later(keep_old, leave)
        self.old_port = self.port
        self.host, self.port, self._listener = host, port, listener
        self._accepting = self._loop.create_task(self._accept(listener))

    async def _leave_old_port(self) -> None:
        if self._old is None:
            return
        (listener, accepting, timer), self._old = self._old, None
        self.old_port = 0
        timer.cancel()
        accepting.cancel()
        await asyncio.wait([accepting])
        listener.close()

    async def _move(self, host: str) -> None:
        if host == self.host:
            return
        await self._leave_old_port()
        assert self._loop is not None  # noqa: S101 - set in startup
        # The old address must be free first, because one contains the other.
        await self._stop_listening()
        try:
            self._listener = open_socket(host, self.port)
            self.host = host
        except OSError as exc:
            self._listener = open_socket(self.host, self.port)
            log.debug("Could not listen on %s: %s", host, exc)
            raise Problem("The network could not be opened. Another program may be using it.") from exc
        finally:
            self._accepting = self._loop.create_task(self._accept(self._listener))

    # --- Connections ---

    async def _accept(self, listener: socket.socket) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                # Nothing may be cancelled between accepting a connection and taking care of it.
                await self._readable(loop, listener)
                connection, address = listener.accept()
            except (BlockingIOError, InterruptedError):
                continue
            except OSError as exc:
                if listener.fileno() < 0:
                    return
                log.debug("A connection could not be accepted: %s", exc)
                await asyncio.sleep(0.5)
                continue
            with contextlib.suppress(OSError):  # The other side may already be gone.
                # Send the end of each answer at once instead of 40 ms later. asyncio only does that where a connection
                # knows the name of its protocol, which it does not on Windows and macOS.
                connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            source = str(address[0])
            if self._open.total() >= MAX_CONNECTIONS or (
                self._open[source] >= MAX_CONNECTIONS_PER_ADDRESS and not is_loopback(source)
            ):
                connection.close()
                continue
            self._open[source] += 1
            task = loop.create_task(self._welcome(connection, source))
            self._welcoming.add(task)
            task.add_done_callback(partial(self._welcomed, connection, source))

    def _welcomed(self, connection: socket.socket, source: str, task: asyncio.Task[bool]) -> None:
        """Clean up if no protocol took over, even if the task was cancelled before it began."""
        self._welcoming.discard(task)
        if not task.cancelled() and (error := task.exception()):
            log.error("A connection failed", exc_info=error)
        elif not task.cancelled() and task.result():
            return
        connection.close()
        self._release(source)

    def _release(self, source: str) -> None:
        self._open[source] -= 1
        if self._open[source] <= 0:
            del self._open[source]

    async def _welcome(self, connection: socket.socket, source: str) -> bool:
        """Return whether a protocol took over the connection."""
        loop = asyncio.get_running_loop()
        try:
            connection.setblocking(False)
            context: ssl.SSLContext | None = None
            async with asyncio.timeout(READ_DEADLINE):
                await self._readable(loop, connection)
                first = connection.recv(1, socket.MSG_PEEK)  # Look at it without taking it.
                if not first:
                    raise ConnectionError("The client left.")
                if first == _TLS_HANDSHAKE:
                    local = str(connection.getsockname()[0])
                    if not self._tls.is_ready(local):
                        await loop.run_in_executor(None, self._tls.context, local)
                    context = self._tls.context(local)
            await loop.connect_accepted_socket(
                lambda: Connection(
                    lambda: self._release(source),
                    config=self.config, server_state=self.server_state, app_state={}, _loop=loop,
                ),
                connection,
                ssl=context,
                ssl_handshake_timeout=READ_DEADLINE if context else None,
                ssl_shutdown_timeout=5.0 if context else None,
            )  # fmt: skip
        except (OSError, TimeoutError, Problem) as exc:
            log.debug("A connection ended early: %s", exc)
            return False
        return True

    @staticmethod
    async def _readable(loop: asyncio.AbstractEventLoop, waiting: socket.socket) -> None:
        ready = loop.create_future()
        loop.add_reader(waiting, _resolve, ready)
        try:
            await ready
        finally:
            loop.remove_reader(waiting)
