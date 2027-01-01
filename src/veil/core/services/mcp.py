# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A server with more tools for Chat, which speaks the Model Context Protocol over HTTP.

Since the version 2026-07-28, every request stands for itself. Most servers are older and want to be greeted first, so Veil tries the
new way once, and then the old one. It never opens a browser for a login, never starts a program, and answers no questions of
a server: whatever wants more than an answer to a request does not get it.
"""

from __future__ import annotations

import base64
import json
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from veil import __version__
from veil.core.i18n import N, t
from veil.core.letters import visible
from veil.core.services.base import (
    BUSY,
    HERE,
    HOME,
    PLAIN,
    SHORT,
    TOOLS,
    Field,
    Preset,
    Service,
    ServiceProblem,
)
from veil.security.outbound import OutboundError, OutboundResponse

NEW = "2026-07-28"
OLD = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_TOOLS, MAX_PAGES = 100, 10
MAX_ANSWER = 2 * 1024**2
MAX_WORDS = 100_000
WAIT = 120.0
OnStop = Callable[[Callable[[], None]], Callable[[], None]]
_HEADER = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}")
_PLAIN = re.compile(r"[\x21-\x7e]([\x20-\x7e]*[\x21-\x7e])?")
_SESSION = re.compile(r"[\x21-\x7e]{1,500}")
_NEW_ERRORS = {-32020, -32021, -32022}
_UNKNOWN_VERSION = -32022
_NOT_UNDERSTOOD = N(
    "Veil does not understand the answer of this server. Check the address, which often ends with /mcp."
)


@dataclass(frozen=True)
class ServerTool:
    """A tool as its server describes it. All of this is only a claim of the server."""

    name: str
    title: str
    description: str
    schema: Mapping[str, Any]
    headers: Mapping[str, str] = field(default_factory=dict)  # Which argument also goes into which header.


class _OldServer(Exception):
    """The server wants to be greeted first."""


class _Forgotten(ServiceProblem):
    """The server does not know the session any more, so it did nothing."""


def encoded(value: object) -> str:
    """A value for a header. Nothing in it can begin another header."""
    words = json.dumps(value) if isinstance(value, bool | int) else str(value)
    if _PLAIN.fullmatch(words) and not (words.startswith("=?base64?") and words.endswith("?=")):
        return words
    return f"=?base64?{base64.b64encode(words.encode()).decode('ascii')}?="


def _headers_of(schema: Mapping[str, Any]) -> dict[str, str] | None:
    """Which arguments are also wanted as headers. None if that is described in a wrong way, or too complicated."""
    found: dict[str, str] = {}
    fields = schema.get("properties")
    for name, about in fields.items() if isinstance(fields, Mapping) else ():
        header = about.get("x-mcp-header") if isinstance(about, Mapping) else None
        if header is None:
            continue
        kinds = {"string", "integer", "boolean"}
        if not isinstance(header, str) or not _HEADER.fullmatch(header) or about.get("type") not in kinds or header.lower() in {one.lower() for one in found.values()}:  # fmt: skip
            return None
        found[str(name)] = header
    return found if json.dumps(schema).count('"x-mcp-header"') == len(found) else None


class ToolService(Service):
    type = "mcp"
    purpose = TOOLS
    name = N("Tools for Chat (MCP)")
    note = N(
        "A server that offers more tools to the models in Chat. You are asked each time before one of them is used."
    )
    config_schema = (
        Field("url", "address", N("Address"), placeholder=N("https://example.com/mcp"), help=N("It often ends with /mcp.")),
        Field("key", "secret", N("Access key"), required=False, help=N("Leave it empty if the server needs none.")),
        HERE, HOME, PLAIN,
    )  # fmt: skip
    presets = (
        Preset("mcp-here", N("MCP server on this computer"), N("For a server with tools that runs next to Veil."),
               {"here": True, "url": "http://localhost:3000/mcp"}),
        Preset("mcp-home", N("MCP server on another computer at home"), N("For a server with tools in your network."), {"home": True, "plain": True}),
        Preset("mcp-cloud", N("MCP server on the internet"), N("What a model wants to do there is sent to this server, after you agreed.")),
    )  # fmt: skip

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self._lock = threading.Lock()
        self._version = NEW
        self._session = ""
        self._number = 0
        self._agreed = False  # Whether both sides found a common way.

    # --- Requests ---

    def _send(self, method: str, params: Mapping[str, Any], headers: Mapping[str, str], on_stop: OnStop | None, *, wait: float,
              notice: bool = False) -> tuple[dict[str, Any], str]:  # fmt: skip
        """Send one message. Return its answer, and the session if the server began one."""
        with self._lock:
            self._number += 1
            number = self._number
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": dict(params)}
        if not notice:
            message["id"] = number
        told = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "User-Agent": "Veil", "MCP-Protocol-Version": self._version, **headers}  # fmt: skip
        if self._version == NEW:
            message["params"]["_meta"] = {
                "io.modelcontextprotocol/protocolVersion": NEW, "io.modelcontextprotocol/clientCapabilities": {},
                "io.modelcontextprotocol/clientInfo": {"name": "Veil", "version": __version__},
            }  # fmt: skip
            told["Mcp-Method"] = method
        elif self._session:
            told["Mcp-Session-Id"] = self._session
        if key := str(self.values.get("key") or ""):
            told["Authorization"] = f"Bearer {key}"
        body = json.dumps(message).encode()
        try:
            with self._client.open(self.place, "POST", urlsplit(self.place.url).path or "/", headers=told, body=(body,), size=len(body),
                                   max_bytes=MAX_ANSWER, total_timeout=wait, idle_timeout=wait) as response:  # fmt: skip
                withdraw = on_stop(response.abort) if on_stop else lambda: None
                try:
                    return self._answer(response, None if notice else number), response.headers.get("Mcp-Session-Id") or ""  # fmt: skip
                finally:
                    withdraw()
        except OutboundError as exc:
            raise ServiceProblem(str(exc), later=True) from None

    def _answer(self, response: OutboundResponse, number: int | None) -> dict[str, Any]:
        if number is None and response.status in {200, 202, 204}:
            return {}
        if response.status != 200:
            raise self._refused(response)
        pieces = _events(response) if response.media_type == "text/event-stream" else iter([response.read_decoded(MAX_ANSWER)])  # fmt: skip
        for piece in pieces:
            told = _object(piece)
            # Older servers can ask something in between. Nobody answers that.
            if told is None or told.get("id") != number or "method" in told:
                continue
            if isinstance(error := told.get("error"), dict):
                if not self._agreed and self._version == NEW:
                    raise _OldServer
                raise ServiceProblem(t("The server says: {what}", what=visible(str(error.get("message") or "?"), 300)))  # fmt: skip
            result = told.get("result")
            if isinstance(result, dict):
                if result.get("resultType", "complete") != "complete":
                    raise ServiceProblem("This tool wants to ask something in between. Veil does not support that.")  # fmt: skip
                return result
            break
        raise ServiceProblem(_NOT_UNDERSTOOD)

    def _refused(self, response: OutboundResponse) -> Exception:
        status = response.status
        if status in {401, 403}:
            return ServiceProblem("The server refused the access key, or wants a login that Veil does not support.")  # fmt: skip
        if 300 <= status < 400:
            return ServiceProblem("The server sends Veil to another address. Enter the right address.")
        if status == 404 and self._session:
            return _Forgotten(_NOT_UNDERSTOOD)
        if not self._agreed and status in {400, 404, 405, 406, 415, 422} and self._version == NEW:
            told = _object(response.read_decoded(64 * 1024))
            error = told.get("error") if told else None
            code = error.get("code") if isinstance(error, dict) else None
            if code not in _NEW_ERRORS or code == _UNKNOWN_VERSION:
                return _OldServer()
        if status in BUSY:
            return ServiceProblem("The service is busy or out of order. Try again later.", later=True)
        return ServiceProblem(t("The service answered with an error ({status}).", status=status))

    def _greet(self) -> None:
        """Begin in the old way, which servers before the summer of 2026 want."""
        self._version, self._session = OLD[0], ""
        params = {"protocolVersion": OLD[0], "capabilities": {}, "clientInfo": {"name": "Veil", "version": __version__}}  # fmt: skip
        found, session = self._send("initialize", params, {}, None, wait=SHORT)
        version = found.get("protocolVersion")
        if version not in OLD:
            raise ServiceProblem("This server speaks a version of the protocol that Veil does not know.")
        self._version, self._session = version, session if _SESSION.fullmatch(session) else ""
        self._send("notifications/initialized", {}, {}, None, wait=SHORT, notice=True)

    def _request(self, method: str, params: Mapping[str, Any], headers: Mapping[str, str] | None = None,
                 on_stop: OnStop | None = None, wait: float = SHORT) -> dict[str, Any]:  # fmt: skip
        try:
            found, _ = self._send(method, params, headers or {} if self._version == NEW else {}, on_stop, wait=wait)  # fmt: skip
        except (_OldServer, _Forgotten):
            self._greet()
            found, _ = self._send(method, params, {}, on_stop, wait=wait)
        self._agreed = True
        return found

    # --- What a server can do ---

    def test_connection(self) -> None:
        self.tools()

    def tools(self) -> Sequence[ServerTool]:
        """All tools that are described in a way that Veil can use."""
        from veil.core.agent.schema import is_usable

        found: dict[str, ServerTool] = {}
        cursor = ""
        for _ in range(MAX_PAGES):
            page = self._request("tools/list", {"cursor": cursor} if cursor else {})
            listed = page.get("tools")
            if not isinstance(listed, list):
                raise ServiceProblem(_NOT_UNDERSTOOD)
            for tool in listed:
                name = tool.get("name") if isinstance(tool, dict) else None
                if not isinstance(name, str) or not name.isprintable() or not 0 < len(name) <= 128:
                    continue
                schema = tool.get("inputSchema") or {"type": "object"}
                headers = _headers_of(schema) if is_usable(schema) else None
                if headers is None or len(found) >= MAX_TOOLS:
                    continue
                title, about = tool.get("title"), tool.get("description")
                found[name] = ServerTool(name, visible(title if isinstance(title, str) and title else name, 80),
                                         visible(about if isinstance(about, str) else "", 1000), schema, headers)  # fmt: skip
            following = page.get("nextCursor")
            if (
                not isinstance(following, str)
                or not following
                or following == cursor
                or len(following) > 2000
            ):
                break
            cursor = following
        return tuple(found.values())

    def use(self, tool: ServerTool, arguments: Mapping[str, Any], on_stop: OnStop) -> str:
        """Let the server do something. Return the words of its answer. Pictures and sounds are only named."""
        if not self._agreed:
            self.tools()  # So that nothing is ever asked for twice while both sides look for a common way.
        headers = {"Mcp-Name": encoded(tool.name)}
        for name, header in tool.headers.items():
            if arguments.get(name) is not None:
                headers[f"Mcp-Param-{header}"] = encoded(arguments[name])
        result = self._request("tools/call", {"name": tool.name, "arguments": dict(arguments)}, headers, on_stop, WAIT)  # fmt: skip
        parts = []
        content = result.get("content")
        for piece in content if isinstance(content, list) else ():
            if not isinstance(piece, dict):
                continue
            if isinstance(piece.get("text"), str):
                parts.append(piece["text"])
            elif isinstance(inside := piece.get("resource"), dict) and isinstance(inside.get("text"), str):
                parts.append(inside["text"])
            else:
                parts.append(f"[{visible(str(piece.get('type') or 'something'), 40)}, which cannot be shown here]")  # fmt: skip
        if not parts and "structuredContent" in result:
            parts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
        words = "\n\n".join(parts)[:MAX_WORDS]
        if result.get("isError"):
            raise ServiceProblem(words[:2000] or "The tool reported an error.")
        return words


def _object(data: bytes) -> dict[str, Any] | None:
    try:
        found = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _events(response: OutboundResponse) -> Iterator[bytes]:
    """The messages of a stream. How much may come in all is limited by the response."""
    rest, lines = b"", list[bytes]()
    while chunk := response.read():
        *whole, rest = (rest + chunk).split(b"\n")
        for line in whole:
            line = line.rstrip(b"\r")
            if line.startswith(b"data:"):
                lines.append(line[5:].removeprefix(b" "))
            elif not line and lines:
                yield b"\n".join(lines)
                lines = []
    if lines:
        yield b"\n".join(lines)
