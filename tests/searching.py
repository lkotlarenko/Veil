# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pretended search engines: a website with results, a wiki and a feed."""

from __future__ import annotations

import json
from html import escape
from typing import Any
from urllib.parse import parse_qs, urlsplit

from tests.files import picture
from tests.helpers import Answer, Browser, FakeWeb, Seen

ENGINE, WIKI = "find.example", "wiki.example"
LONG = "A long sentence about the harbour and its ships, which nobody has to read. "


def results(*found: tuple[str, str, str]) -> bytes:
    """A page for people, with what such pages have around their results."""
    rows = "".join(
        f'<div class="result"><h2><a class="title" href="/out?u={url}">{escape(title)}</a></h2><p class="text">{escape(text)}</p></div>'
        for url, title, text in found
    )
    return f"""<!doctype html><html><head><title>Find</title><script>var a = '<a href="https://evil.example/">evil evil</a>'</script></head><body>
      <nav><a href="https://find.example/about">About this engine</a><a href="https://shop.example/">Our shop of things</a></nav>
      <div class="ads"><h2><a href="https://paid.example/">A paid result that is very long indeed</a></h2></div>{rows}
      <footer><a href="https://social.example/find">Follow us there</a></footer></body></html>""".encode()


def site(number: int, name: str = "one") -> tuple[str, str, str]:
    return f"https://{name}{number}.example/page", f"Result {number} of {name}", f"{LONG}Number {number}."


def serve(web: FakeWeb, host: str = ENGINE, *found: tuple[str, str, str]) -> None:
    web.pages[host] = Answer(body=results(*(found or [site(number) for number in range(1, 9)])), headers={"Content-Type": "text/html; charset=utf-8"})  # fmt: skip


def serve_wiki(web: FakeWeb) -> None:
    def answer(seen: Seen) -> Answer:
        asked = parse_qs(urlsplit(seen.path).query)
        if "generator" in asked:
            pages: list[dict[str, Any]] = [
                {"index": number, "title": f"File:Ship {number}.png", "imageinfo": [{
                    "url": f"https://pictures.example/{number}.png", "thumburl": f"https://pictures.example/small/{number}.png",
                    "descriptionurl": f"https://{WIKI}/wiki/File:Ship_{number}.png", "width": 1200, "height": 800, "mime": "image/png"}]}
                for number in range(1, 13)
            ]  # fmt: skip
            return Answer(body=json.dumps({"query": {"pages": pages}}).encode())
        found = [{"title": title, "snippet": f'The <span class="searchmatch">harbour</span> of {title}', "timestamp": "2026-05-01T10:00:00Z"} for title in ("Harbour", "Ship & sea")]  # fmt: skip
        return Answer(body=json.dumps({"query": {"general": {"articlepath": "/wiki/$1", "sitename": "Examplepedia"}, "search": found}}).encode())  # fmt: skip

    web.pages[WIKI] = answer
    web.pages["pictures.example"] = Answer(body=picture(4, 300, 200), headers={"Content-Type": "image/png"})


def add(browser: Browser, name: str = "Find", host: str = ENGINE, **more: Any) -> str:
    given = {"name": name, "form": "page", "address": f"https://{host}/search?q={{query}}&p={{page}}", "kinds": ["web", "news"], **more}  # fmt: skip
    reply = browser.post("/api/addons/seek/engine/save", given)
    assert reply.status == 200, reply.body
    return str(reply.json["engine"]["id"])


def add_wiki(browser: Browser, web: FakeWeb) -> str:
    serve_wiki(web)
    return add(browser, "Wiki", WIKI, form="wiki", address=f"https://{WIKI}/w/api.php", kinds=["web", "pictures"], short="wi")  # fmt: skip
