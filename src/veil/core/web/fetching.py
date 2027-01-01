# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opens pages and pictures that a search has found, without the person visiting the website."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.core.markup import tokens
from veil.core.media_types import picture_type
from veil.core.web.articles import Article, decoded, main_part, read_article
from veil.core.web.links import clean_blocks, site_name
from veil.security.outbound import OutboundClient, OutboundError, OutboundResponse

MAX_PAGE, MAX_PICTURE = 6 * 1024**2, 24 * 1024**2
MAX_PREVIEW = 4 * 1024**2
PATIENCE = 12.0


@dataclass(frozen=True)
class WebPage:
    title: str
    site: str
    article: Article


class Fetcher:
    def __init__(self, outbound: OutboundClient) -> None:
        self._outbound = outbound

    @contextmanager
    def _open(self, address: str, accept: str, limit: int, patience: float) -> Iterator[OutboundResponse]:
        try:
            with self._outbound.open(
                address, headers={"User-Agent": "Veil", "Accept": accept, "Accept-Encoding": "gzip"}, allow=lambda url: url.startswith("https://"),
                max_bytes=limit, idle_timeout=patience, total_timeout=patience,
            ) as response:  # fmt: skip
                if response.status in {401, 403, 429, 503}:
                    raise Problem("The website does not let Veil read this.", status=502)
                if response.status != 200:
                    raise Problem(t("The website could not answer (status {status}).", status=response.status), status=502)  # fmt: skip
                yield response
        except OutboundError as exc:
            raise Problem(str(exc), status=502) from None

    def page(self, address: str, patience: float = PATIENCE) -> WebPage:
        """The text of a web page as blocks, which cannot hold anything that runs. Pictures are left out."""
        with self._open(address, "text/html", MAX_PAGE, patience) as response:
            if "html" not in response.media_type.lower():
                raise Problem("There is no text at this address that Veil can show.")
            data, base = response.read_decoded(MAX_PAGE), response.url
            charset = response.headers.get_content_charset("") or ""
        html = decoded(data, charset)
        article = read_article(main_part(html), base)
        clean_blocks(article.blocks)
        return WebPage(_title(html), site_name(base), article)

    def picture(self, address: str, *, small: bool = False) -> bytes:
        limit = MAX_PREVIEW if small else MAX_PICTURE
        with self._open(address, "image/avif,image/webp,image/*", limit, PATIENCE) as response:
            data = response.read_decoded(limit)
        if not picture_type(data[:32]):
            raise Problem("This picture cannot be shown.", status=404)
        return data


def _title(html: str) -> str:
    """What the page calls itself."""
    begins = html.lower().find("<title")
    if begins < 0:
        return ""
    part = html[begins : begins + 2000]
    inside = part[part.find(">") + 1 :]
    inside = inside[: inside.lower().find("</title")]
    return " ".join(" ".join(words for kind, words, _ in tokens(inside) if kind == "text").split())[:300]
