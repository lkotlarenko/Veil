# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Servers with tools for an agent: both versions of the protocol, and what such a server must never get or reach."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.helpers import Browser
from tests.household import invite
from tests.speaking import open_mouth, says, uses
from tests.test_agent import decide, script, settle, steps
from tests.test_chat import CHAT, Talk
from tests.tool_servers import WEATHER, ToolServer, open_tools
from veil.app import Application
from veil.core.services.base import ServiceProblem
from veil.core.services.mcp import ToolService, encoded
from veil.security.outbound import OutboundClient
from veil.security.service_client import ServiceClient


@pytest.fixture
def talk(veil: Application, browser: Browser) -> Iterator[Talk]:
    with open_mouth() as mouth:
        yield Talk(veil, browser, mouth, f"service:{mouth.connect(veil)}/small")


@pytest.fixture(params=["new", "old", "stream"])
def offering(request: pytest.FixtureRequest) -> Iterator[ToolServer]:
    with open_tools(old=request.param != "new", stream=request.param == "stream") as tools:
        yield tools


def connect(talk: Talk, server: ToolServer, name: str = "Weather", key: str = "") -> str:
    return talk.veil.services.save("mcp", name, {"url": server.url, "here": True, "key": key})


def test_a_server_offers_tools_which_always_ask(talk: Talk, offering: ToolServer) -> None:
    server = offering
    service = connect(talk, server, key="very-secret")
    source = f"~mcp:{service}"
    offered = {one["id"]: one for one in talk.browser.get(f"{CHAT}tools").json["sources"]}
    assert not offered[source]["on"] and offered[source]["outside"]
    talk.ask("?", agent={"on": True})
    assert not any(tool["function"]["name"].startswith("mcp") for tool in talk.mouth.asked[-1]["tools"])
    (tool,) = talk.browser.get(f"{CHAT}server?id={source}").json["tools"]
    assert tool["title"] == "Look at the weather" and "very-secret" not in str(offered)

    script(talk, uses((tool["name"], {"city": "São Paulo"})), says("Sunny."))
    chat = talk.ask("?", agent={"on": True, "ask_reads": False, "tools": {source: True}})
    assert steps(chat)[0]["state"] == "asked" and "tools/call" not in server.called()
    decide(talk, chat, {"id": steps(chat)[0]["id"], "yes": True})
    chat = settle(talk, chat)
    assert steps(chat)[0]["answer"] == "Sunny in São Paulo" and server.called().count("tools/call") == 1
    _, _, headers = server.asked[-1]
    assert headers["authorization"] == "Bearer very-secret"
    assert headers.get("mcp-param-city") == (None if server.old else encoded("São Paulo"))
    assert talk.post("decide", id=chat["messages"][-1]["id"], steps=[]).status == 409


def test_a_server_that_forgot_the_session(talk: Talk) -> None:
    with open_tools(old=True) as server:
        service = talk.veil.services.tool_server(connect(talk, server))
        (tool,) = service.tools()
        server.sessions.append("restarted")
        assert service.use(tool, {"city": "Rome"}, lambda stop: lambda: None) == "Sunny in Rome"


@pytest.mark.parametrize("answer", [
    {"content": [{"type": "text", "text": "No such city"}], "isError": True}, {"resultType": "input_required", "inputRequests": {}},
])  # fmt: skip
def test_errors_go_back_to_the_model(talk: Talk, answer: dict[str, Any]) -> None:
    with open_tools() as server:
        source = f"~mcp:{connect(talk, server)}"
        server.answer = lambda given: answer
        name = talk.browser.get(f"{CHAT}server?id={source}").json["tools"][0]["name"]
        script(talk, uses((name, {"city": "x"})), says("It did not work."))
        chat = talk.ask("?", agent={"on": True, "tools": {source: True}})
        decide(talk, chat, {"id": steps(chat)[0]["id"], "yes": True})
        chat = settle(talk, chat)
        assert steps(chat)[0]["state"] == "failed" and chat["messages"][-1]["text"] == "It did not work."


def test_a_server_that_is_gone_does_not_stop_the_agent(talk: Talk) -> None:
    with open_tools() as server:
        source = f"~mcp:{connect(talk, server)}"
    script(talk, says("Hello."))
    assert talk.ask("?", agent={"on": True, "tools": {source: True}})["messages"][-1]["text"] == "Hello."


@pytest.mark.parametrize("status", [301, 401, 404, 500])
def test_answers_of_a_server_never_become_ours(talk: Talk, status: int) -> None:
    """A 401 from there must not log anybody out here, and a redirect is not followed."""
    with open_tools() as server:
        service = connect(talk, server)
        server.status = status
        reply = talk.browser.get(f"{CHAT}server?id=~mcp:{service}")
        assert reply.status not in {301, 401} and talk.browser.get(f"{CHAT}overview").status == 200


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest", "http://127.0.0.1:9/mcp", "http://192.168.1.5/mcp", "https://[::1]/mcp", "file:///etc/passwd", "http://user:pass@example.com/",
])  # fmt: skip
def test_forbidden_addresses(veil: Application, url: str) -> None:
    for more in ({}, {"home": True, "plain": True}):
        if "192.168" in url and more:
            continue
        with pytest.raises(ServiceProblem):
            veil.services.save("mcp", "x", {"url": url, **more})


def test_veil_itself_is_no_server_for_tools(talk: Talk) -> None:
    with pytest.raises(ServiceProblem):
        talk.veil.services.save("mcp", "x", {"url": f"http://127.0.0.1:{talk.browser.port}/api/state", "here": True})  # fmt: skip


def test_only_the_owner_has_servers(talk: Talk) -> None:
    with open_tools() as server:
        source = f"~mcp:{connect(talk, server)}"
        before = len(server.asked)
        anna = invite(talk.veil, talk.browser, "Anna")
        assert source not in {one["id"] for one in anna.browser.get(f"{CHAT}tools").json["sources"]}
        assert not anna.browser.get(f"{CHAT}server?id={source}").json.get("tools")
        assert anna.browser.post("/api/services/save", {"type": "mcp", "name": "x", "values": {"url": server.url, "here": True}}).status in {403, 404}  # fmt: skip
        assert len(server.asked) == before


def test_strange_tools_are_left_out(talk: Talk) -> None:
    with open_tools() as server:
        bad = [
            {"name": "", "inputSchema": {}}, {"name": "x\nInjected: 1", "inputSchema": {"type": "object"}}, "text", {"name": "list", "inputSchema": {"type": "array"}},
            {"name": "ref", "inputSchema": {"type": "object", "properties": {"a": {"$ref": "http://evil.example/"}}}},
            {"name": "head", "inputSchema": {"type": "object", "properties": {"a": {"type": "string", "x-mcp-header": "A\r\nB: c"}}}},
        ]  # fmt: skip
        server.tools = [*bad, WEATHER]
        service = ToolService(ServiceClient(OutboundClient(), talk.veil.is_veil), {"url": server.url, "here": True})  # fmt: skip
        assert [tool.name for tool in service.tools()] == ["weather"]


@pytest.mark.parametrize("value", ["a\r\nX: y", "ü", " a", "", "=?base64?eA==?="])
def test_no_value_begins_another_header(value: str) -> None:
    assert encoded(value).startswith("=?base64?") and encoded(value).isascii() and "\n" not in encoded(value)
