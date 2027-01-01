# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks whether a site works as a source before it is saved."""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from typing import Any
from urllib import parse

from veil.addons.booru.client import USER_AGENT
from veil.addons.booru.definition import dedupe, host_matches_source
from veil.addons.booru.polite import PoliteClient, refusal
from veil.core.errors import Problem
from veil.core.i18n import N, t
from veil.core.markup import tokens
from veil.core.media_types import safe_media_type
from veil.security.outbound import CHUNK, OutboundError

BOORU_PROBE_TIMEOUT = 8.0
BOORU_PROBE_MAX_HTML = 4 * 1024 * 1024
BOORU_PROBE_MAX_IMAGE = 128 * 1024
BOORU_PROBE_POST_ATTEMPTS = 10
MAX_TITLE = 500


def normalize_booru_input(raw: str) -> tuple[str, str]:
    """Normalize one user-entered booru URL into an HTTPS listing endpoint and origin."""
    value = str(raw or "").strip()
    if not value or value.startswith("#"):
        raise Problem("Enter an address.")
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", value):
        value = "https://" + value
    try:
        parsed = parse.urlsplit(value)
        if parsed.scheme.casefold() != "https" or not parsed.hostname:
            raise Problem("The address must start with https://.")
        if parsed.username or parsed.password:
            raise Problem("The address must not contain a password.")
        port = parsed.port
        if port not in (None, 443):
            raise Problem("The address must not contain a port number.")
        host = parsed.hostname.casefold().rstrip(".")
    except Problem:
        raise
    except ValueError as exc:
        raise Problem("This is not a valid address.") from exc
    path = parsed.path or "/"
    if path.endswith("/"):
        path = path[:-1]
    if not path or path.lower().endswith(("/index.php", ".php")):
        listing_path = path or "/index.php"
        if listing_path == "/":
            listing_path = "/index.php"
    else:
        listing_path = path + "/index.php"
    # Existing query parameters are retained when useful, then standard booru fields are forced.
    values = parse.parse_qs(parsed.query, keep_blank_values=True)
    values["page"] = ["post"]
    values["s"] = ["list"]
    values["tags"] = ["all"]
    values.pop("pid", None)
    query = parse.urlencode(values, doseq=True)
    listing = parse.urlunsplit(("https", host, listing_path or "/index.php", query, ""))
    origin = parse.urlunsplit(("https", host, "/", "", ""))
    return listing, origin


def _probe_request(
    outbound: PoliteClient,
    url: str,
    referer: str,
    accept: str,
    max_bytes: int,
    *,
    same_host: str = "",
    first_part_only: bool = False,
) -> tuple[dict[str, str], bytes, str]:
    """Fetch a small page or the beginning of an image from exactly one host."""
    host = _url_host(url)
    if same_host and host != same_host.casefold().rstrip("."):
        raise Problem("The site forwards to another site.")
    try:
        with outbound.open(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Encoding": "identity" if first_part_only else "gzip, deflate",
                "Accept-Language": "en-US,en;q=0.8",
                "Referer": referer,
            },
            allow=lambda target: _url_host(target) == host,
            max_bytes=max_bytes + CHUNK if first_part_only else max_bytes,
            idle_timeout=BOORU_PROBE_TIMEOUT,
            spaced=not first_part_only,
        ) as response:
            if not 200 <= response.status < 300:
                raise refusal(response.status)
            headers = {name.title(): value for name, value in response.headers.items()}
            body = response.read() if first_part_only else response.read_decoded(max_bytes)
            return headers, body, response.url
    except OutboundError as exc:
        raise Problem(str(exc)) from exc


def _url_host(url: str) -> str:
    try:
        return (parse.urlsplit(url).hostname or "").casefold().rstrip(".")
    except ValueError:
        return ""


def _is_image(headers: dict[str, str], url: str, body: bytes) -> bool:
    media_type = safe_media_type(headers.get("Content-Type", ""), url) or ""
    return bool(body) and media_type.startswith("image/")


class _ProbeListingParser:
    """Extract a small set of post IDs and thumbnail URLs from a generic booru listing."""

    def __init__(self) -> None:
        self.posts: list[tuple[int, str]] = []
        self._depth = 0
        self._anchor: dict[str, str] | None = None
        self._img: dict[str, str] | None = None

    def feed(self, text: str) -> None:
        for kind, name, attributes in tokens(text):
            if kind == "start":
                self._start(name, attributes)
            elif kind == "end":
                self._end(name)

    def _start(self, low: str, attrs_d: dict[str, str]) -> None:
        if low == "span" and "thumb" in {x.casefold() for x in attrs_d.get("class", "").split()}:
            if self._depth == 0:
                self._anchor = None
                self._img = None
            self._depth += 1
        if self._depth and low == "a" and self._anchor is None:
            self._anchor = attrs_d
        if self._depth and low == "img" and self._img is None:
            self._img = attrs_d

    def _end(self, low: str) -> None:
        if low == "span" and self._depth:
            self._depth -= 1
            if self._depth == 0:
                a = self._anchor or {}
                img = self._img or {}
                href = html.unescape(a.get("href", ""))
                src = html.unescape(img.get("src", "")).replace("\\/", "/")
                if not href or not src:
                    return
                q = parse.parse_qs(
                    parse.urlsplit(
                        href if "://" in href else "https://probe.invalid/" + href.lstrip("/")
                    ).query
                )
                if q.get("page", [""])[0] != "post" or q.get("s", [""])[0] != "view":
                    return
                raw = q.get("id", [""])[0]
                if not raw.isdigit():
                    m = re.fullmatch(r"p(\d+)", a.get("id", ""), re.I)
                    raw = m.group(1) if m else ""
                if raw.isdigit():
                    item = (int(raw), src)
                    if item not in self.posts:
                        self.posts.append(item)


def find_picture(text: str) -> str:
    """Return the address of the picture on the page of a post, as the usual themes mark it."""
    other = ""
    for kind, name, attributes in tokens(text):
        if kind != "start" or name != "img" or not attributes.get("src"):
            continue
        address = attributes["src"].replace("\\/", "/")
        if attributes.get("id", "").lower() == "image":
            return address
        if not other and attributes.get("alt", "").lower() == "img":
            other = address
    return other


def _title(text: str) -> str:
    inside = False
    for kind, name, _attributes in tokens(text):
        if kind == "text" and inside:
            return name[:MAX_TITLE]
        inside = kind == "start" and name == "title"
    return ""


def site_name(text: str, fallback: str) -> str:
    title = re.sub(r"\s+", " ", _title(text)).strip()
    title = re.sub(r"\s*[-|–—:]?\s*(?:booru|imageboard|image board)\s*$", "", title, flags=re.I).strip(
        " -|–—:"
    )
    for sep in (" - ", " – ", " — ", " | ", " : "):
        if sep in title:
            title = title.split(sep, 1)[0].strip()
            break
    words = title.split()
    if len(words) > 3:
        title = " ".join(words[:3]).rstrip(" ,;:|-")
    return title or fallback.replace("_", " ").replace("-", " ").title()


def _image_root(image_url: str, source_host: str) -> tuple[str, str] | None:
    parsed = parse.urlsplit(image_url)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if parsed.scheme != "https" or not host:
        return None
    source_base = source_host.casefold().rstrip(".")
    if host != source_base and not host.endswith("." + source_base):
        return None
    match = re.search(r"/images/", parsed.path, re.I)
    if not match:
        return None
    root = parse.urlunsplit(("https", host, parsed.path[: match.end()], "", ""))
    return root, host


def _probe_thumb_candidate(
    outbound: PoliteClient, thumb_url: str, source_host: str
) -> tuple[str, str] | None:
    """Try the common booru thumbnail -> /images/ convention without requiring post HTML."""
    value = html.unescape(str(thumb_url or "")).replace("\\/", "/").strip()
    try:
        parsed = parse.urlsplit(parse.urljoin(f"https://{source_host}/", value))
    except ValueError:
        return None
    thumb_host = (parsed.hostname or "").casefold().rstrip(".")
    if parsed.scheme != "https" or not host_matches_source(thumb_host, source_host):
        return None
    match = re.search(
        r"(?:^|/)thumbnails/+?(?P<bucket>[^/]+)/thumbnail_(?P<stem>[^/?#]+)\.(?P<ext>[^/?#]+)$",
        parsed.path,
        re.I,
    )
    if not match:
        return None
    bucket = match.group("bucket")
    stem = match.group("stem")
    ext = match.group("ext").lower()
    base = re.sub(r"/thumbnails/?(?:/|$)", "/images/", parsed.path, count=1, flags=re.I)
    base_dir = base[: base.lower().rfind("/images/") + len("/images/")]
    if "/images/" not in base.lower():
        return None
    for candidate_ext in dedupe([ext, "jpg", "jpeg", "png", "webp", "gif", "avif"]):
        image_url = parse.urlunsplit(
            ("https", thumb_host, f"{base_dir}{bucket}/{stem}.{candidate_ext}", "", "")
        )
        try:
            headers, body, final = _probe_request(
                outbound,
                image_url,
                f"https://{source_host}/",
                "image/avif,image/webp,image/*;q=0.9",
                BOORU_PROBE_MAX_IMAGE,
                same_host=thumb_host,
                first_part_only=True,
            )
        except ValueError:
            continue
        if _is_image(headers, final, body):
            final_parts = parse.urlsplit(final)
            image_root = re.split(r"/images/", final_parts.path, maxsplit=1, flags=re.I)[0] + "/images/"
            root = parse.urlunsplit(("https", final_parts.netloc, image_root, "", ""))
            return root, final
    return None


def discover_booru_source(
    outbound: PoliteClient, raw: str, progress: Callable[[str], None] | None = None
) -> dict[str, Any]:
    """Validate a generic booru and return a config-ready source definition.

    ``progress`` is an optional callable used by the UI source manager to expose
    the current validation phase without coupling this module to HTTP handlers.
    """
    listing_url, origin = normalize_booru_input(raw)
    source_parts = parse.urlsplit(listing_url)
    host = (source_parts.hostname or "").casefold().rstrip(".")
    if progress:
        progress(N("Checking the list of posts…"))
    _headers, body, _final = _probe_request(
        outbound,
        listing_url,
        origin,
        "text/html,application/xhtml+xml;q=0.9,*/*;q=0.2",
        BOORU_PROBE_MAX_HTML,
        same_host=host,
    )
    text = body.decode("utf-8", "replace")
    parser = _ProbeListingParser()
    parser.feed(text)
    ids: list[tuple[int, str]] = []
    seen_ids: set[int] = set()
    for pid, thumb in parser.posts:
        if pid > 0 and pid not in seen_ids:
            ids.append((pid, thumb))
            seen_ids.add(pid)
    # First try a real thumbnail directly. This is faster and supports themes whose
    # post page hides the original image behind JavaScript or unusual markup.
    for pid, thumb in ids[:BOORU_PROBE_POST_ATTEMPTS]:
        if not thumb:
            continue
        if progress:
            progress(N("Checking a preview picture…"))
        thumb_result = _probe_thumb_candidate(outbound, thumb, host)
        if thumb_result:
            image_root, image_final = thumb_result
            key = re.sub(r"[^a-z0-9_-]+", "_", host.removeprefix("www.")).strip("_") or "booru"
            alias = site_name(text, key)
            post_url = parse.urlunsplit(
                (
                    source_parts.scheme,
                    source_parts.netloc,
                    source_parts.path,
                    parse.urlencode({"page": "post", "s": "view", "id": str(pid)}),
                    "",
                )
            )
            return {
                "key": key[:32],
                "alias": alias[:80],
                "source_url": listing_url,
                "source_img_path": image_root,
                "validated_post": post_url,
                "validated_image": image_final,
            }

    fallback_ids = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 50, 100, 250, 500, 1000, 2500, 5000)
    for pid in fallback_ids:
        if pid not in seen_ids:
            ids.append((pid, ""))
            seen_ids.add(pid)
        if len(ids) >= BOORU_PROBE_POST_ATTEMPTS * 2:
            break
    last_error: str = N("No matching pictures were found.")
    seen_post_urls = set()
    for pid, _thumb in ids[: BOORU_PROBE_POST_ATTEMPTS * 2]:
        post_url = parse.urlunsplit(
            (
                source_parts.scheme,
                source_parts.netloc,
                source_parts.path,
                parse.urlencode({"page": "post", "s": "view", "id": str(pid)}),
                "",
            )
        )
        if post_url in seen_post_urls:
            continue
        seen_post_urls.add(post_url)
        try:
            if progress:
                progress(N("Checking a post…"))
            _ph, post_body, post_final = _probe_request(
                outbound,
                post_url,
                origin,
                "text/html,application/xhtml+xml;q=0.9,*/*;q=0.2",
                BOORU_PROBE_MAX_HTML,
                same_host=host,
            )
            post_text = post_body.decode("utf-8", "replace")
            image = find_picture(post_text)
            if not image:
                last_error = N("Its posts have no picture that Veil can find.")
                continue
            image = parse.urljoin(post_final, image)
            image_parts = parse.urlsplit(image)
            image_host = (image_parts.hostname or "").casefold().rstrip(".")
            if image_parts.scheme != "https" or not image_host:
                last_error = N("Its pictures are not encrypted (https).")
                continue
            if progress:
                progress(N("Checking a picture…"))
            _ih, image_body, image_final = _probe_request(
                outbound,
                image,
                post_final,
                "image/avif,image/webp,image/*;q=0.9",
                BOORU_PROBE_MAX_IMAGE,
                same_host=image_host,
                first_part_only=True,
            )
            if not _is_image(_ih, image_final, image_body):
                last_error = N("Its pictures could not be loaded.")
                continue
            root_info = _image_root(image_final, host)
            if not root_info:
                # Permit source-owned CDN subdomains while retaining a strict same-site boundary.
                final_parts = parse.urlsplit(image_final)
                final_host = (final_parts.hostname or "").casefold().rstrip(".")
                if not host_matches_source(final_host, host):
                    last_error = N("Its pictures are stored on another site.")
                    continue
                match = re.search(r"/images/", final_parts.path, re.I)
                if not match:
                    last_error = N("Its pictures have unusual addresses.")
                    continue
                image_root = parse.urlunsplit(
                    ("https", final_parts.netloc, final_parts.path[: match.end()], "", "")
                )
            else:
                image_root, _ = root_info
            key = re.sub(r"[^a-z0-9_-]+", "_", host.removeprefix("www.")).strip("_") or "booru"
            alias = site_name(post_text or text, key)
            return {
                "key": key[:32],
                "alias": alias[:80],
                "source_url": listing_url,
                "source_img_path": image_root,
                "validated_post": post_url,
                "validated_image": image_final,
            }
        except ValueError as exc:
            last_error = str(exc)
    raise Problem(t("Veil cannot use this site. {last_error}", last_error=last_error))
