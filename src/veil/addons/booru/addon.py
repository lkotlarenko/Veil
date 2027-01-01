# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The booru addon: search, show and save pictures of sites the user added."""

from __future__ import annotations

import io
import re
import urllib.parse
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from veil.addons.booru.about import AboutBooru
from veil.addons.booru.adapters.base import RATING_FILTERS
from veil.addons.booru.adding import Access, add_handler, clean_urls, key_handler, test_handler
from veil.addons.booru.client import SourceClient
from veil.addons.booru.definition import SourceError, normalize_search_tags
from veil.addons.booru.discovery import discover_booru_source
from veil.addons.booru.downloads import to_folder, to_zip
from veil.addons.booru.favorites import INSIDE, Favorites, there, wanted, write_details
from veil.addons.booru.library import MAX_SAVED, Library
from veil.addons.booru.search import BooruSearch
from veil.addons.booru.sources import SourceStore
from veil.addons.booru.thumbs import Small
from veil.core.contract import Addon, AddonContext
from veil.core.errors import Problem
from veil.core.finding import Found, Query, best_first
from veil.core.i18n import t
from veil.core.job import Job, JobHandler
from veil.core.media_types import safe_media_type
from veil.core.routes import MAX_LIST_BODY, Call, Reply, Route, StreamReply
from veil.core.zipping import check_count, safe_name, unique, zip_name

_CONTENT_RANGE = re.compile(r"bytes (\d+-\d+|\*)/(\d+|\*)")


class BooruAddon(AboutBooru, Addon):
    min_interval = 0.65

    def __init__(self, context: AddonContext) -> None:
        super().__init__(context)
        self.sources = SourceStore(context, self.min_interval)
        self.library = Library(context.database)
        self.favorites = Favorites(context)
        self._access = Access()

    @property
    def routes(self) -> Sequence[Route]:
        return (
            Route("GET", "sources", lambda call: {"sources": self.sources.public()}),
            Route("POST", "sources/add", self.add_sources),
            Route("POST", "sources/remove", self.remove_source),
            Route("GET", "sources/access", lambda call: self.sources.access(call.text("id", 64))),
            Route("POST", "sources/key", self.set_key),
            Route("POST", "sources/rename", self.rename_source),
            Route("POST", "sources/test", self.test_source),
            Route("GET", "library", self.get_library),
            Route("POST", "library/save", self.save, MAX_LIST_BODY),
            Route("GET", "favorites", lambda call: self.favorites.state()),
            Route("POST", "favorites/folder", self.choose_favorites),
            Route("POST", "favorites/keep", self.keep_favorites),
            Route("POST", "library/unsave", self.unsave, MAX_LIST_BODY),
            Route("POST", "library/pin", self.pin),
            Route("POST", "search", self.search),
            Route("GET", "items", self.items),
            Route("POST", "avoid", self.avoid),
            Route("POST", "rating", self.set_rating),
            Route("GET", "media", lambda call: self.media(call, download=False)),
            Route("GET", "download", lambda call: self.media(call, download=True)),
            Route("POST", "export", self.export, MAX_LIST_BODY),
            Route("POST", "keep", self.keep, MAX_LIST_BODY),
        )

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {
            "add": add_handler(
                self.sources,
                lambda url, progress: discover_booru_source(self.sources.outbound, url, progress),
                self._access,
            ),
            "key": key_handler(self.sources, self._access),
            "test": test_handler(self.sources),
            "export": JobHandler(run=self._run_export, parallel=2, timeout=2 * 3600.0, resume=True),
            "favorites": JobHandler(
                run=self._run_favorites, parallel=1, timeout=2 * 3600.0, resume=True, keep=900.0
            ),
            "keep": JobHandler(run=self._run_keep, parallel=2, timeout=2 * 3600.0, resume=True, keep=900.0),
        }

    def new_state(self) -> BooruSearch:
        return BooruSearch(self.sources.clients)

    def same_state(self, state: BooruSearch) -> BooruSearch:
        state.use(self.sources.clients)
        return state

    def find_items(self, query: Query) -> Sequence[Found]:
        sources = (Found(source.alias, source.id, t("Source")) for source in self.sources.definitions())
        return best_first((source for source in sources if query.fits(source.title)), query)

    def close(self) -> None:
        self.sources.close()

    # --- Sources ---

    def add_sources(self, call: Call) -> Reply:
        urls = clean_urls(call.data.get("urls", ""))
        user_id, api_key = call.text("user_id", 600), call.text("api_key", 600)
        params: dict[str, Any] = {"urls": urls}
        if user_id.strip() or api_key.strip():
            if len(urls) > 1:
                raise Problem("A key belongs to one site. Add this site alone.")
            params["ticket"] = self._access.give(*self.sources.check_access(user_id, api_key))
        job = self.context.submit("add", params, title="Add sources", total=len(urls))
        return {"job": job.snapshot()}

    def remove_source(self, call: Call) -> Reply:
        source_id = call.text("id", 64).strip().lower()
        self.sources.remove(source_id)
        self.library.forget(source_id)
        return {"removed": source_id, "sources": self.sources.public()}

    def set_key(self, call: Call) -> Reply:
        """Save or delete the key of a source. A site that also works without one is asked first."""
        source, user_id, api_key = call.text("id", 64), call.text("user_id", 600), call.text("api_key", 600)
        if call.data.get("clear") is True:
            self.sources.forget_key(source)
        elif not self.sources.set_credentials(source, user_id, api_key):
            params = {"id": source, "ticket": self._access.give(user_id, api_key)}
            job = self.context.submit("key", params, title="Checking the key")
            return {"job": job.snapshot(), "sources": self.sources.public()}
        return {"sources": self.sources.public()}

    def rename_source(self, call: Call) -> Reply:
        self.sources.rename(call.text("id", 64), call.text("name", 200))
        return {"sources": self.sources.public()}

    def test_source(self, call: Call) -> Reply:
        source = self.sources.client(call.text("id", 64)).definition
        job = self.context.submit("test", {"id": source.id}, title=t("Testing {alias}", alias=source.alias))
        return {"job": job.snapshot()}

    # --- What the user keeps ---

    def get_library(self, call: Call) -> Reply:
        return self.library.everything(self.sources.client(call.text("source", 64)).source_id)

    def save(self, call: Call) -> Reply:
        items = call.data.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_SAVED:
            raise Problem(t("Choose between 1 and {most} posts.", most=MAX_SAVED))
        definition = self.sources.client(call.text("source", 64)).definition
        added = self.library.save(definition, items)
        reply: dict[str, Any] = {"added": added}
        if self.favorites.on:
            # The post is a favorite in any case. What the page shows is only about the file.
            try:
                reply["job"] = self._store(definition.id, self.library.cleaned(definition, items))
            except Problem as problem:
                reply["problem"] = t(str(problem))
        return reply

    def choose_favorites(self, call: Call) -> Reply:
        self.favorites.choose(call.text("folder", 64))
        return self.favorites.state()

    def keep_favorites(self, call: Call) -> Reply:
        """Also store the posts that were saved before somebody switched this on."""
        client = self.sources.client(call.text("source", 64))
        posts = self.library.saved(client.source_id)
        if not posts:
            raise Problem("There are no saved posts yet.")
        return {"job": self._store(client.source_id, posts)}

    def _store(self, source: str, posts: Sequence[dict[str, Any]]) -> dict[str, Any]:
        folder = self.favorites.needed()
        params = {"source": source, "folder": str(folder.path), "posts": wanted(posts)}
        title = t("Saving favorites to “{name}”", name=folder.name)
        return self.context.submit("favorites", params, title=title, total=len(posts)).snapshot()

    def _run_favorites(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        client = self.sources.client(params["source"])
        posts: dict[str, dict[str, Any]] = {}
        for number, post in enumerate(params["posts"], start=1):
            posts.setdefault(self._name_of(post, number), post)
        details = self.favorites.details

        def after(target: Path, name: str) -> None:
            if details:
                write_details(target, name, client.definition, posts[name])

        return to_folder(
            self.context, client, job, params["folder"], [(name, post["url"]) for name, post in posts.items()],
            # The id of a source never changes, but people can give it another name.
            inside=(INSIDE, safe_name(client.source_id, "source")), after=after,
            known=lambda target, name: there(target, name.partition(" ")[0]) if posts[name].get("id") else False,
        )  # fmt: skip

    def unsave(self, call: Call) -> Reply:
        urls = call.data.get("urls")
        if not isinstance(urls, list):
            raise Problem("Choose a post first.")
        self.library.unsave(call.text("source", 64), urls)
        return {}

    def pin(self, call: Call) -> Reply:
        source = self.sources.client(call.text("source", 64)).source_id
        change = self.library.pin if call.data.get("pinned") is True else self.library.unpin
        change(source, call.text("tags", 4000))
        return {"pinned": self.library.pinned(source)}

    # --- Search ---

    def search(self, call: Call) -> Reply:
        state: BooruSearch = call.state
        source = self.sources.client(call.text("source", 64)).source_id
        state.start_search(
            source,
            normalize_search_tags(call.text("tags", 4000)),
            self.library.avoided(source),
            call.data.get("random_mode") is True,
            self._ratings(),
        )
        with state.lock:  # The filters may have changed after they were read above.
            state.update_filters(self.library.avoided(source), self._ratings())
        status = state.status()
        if not state.queue and status["error"]:
            raise SourceError(status["error"])
        return {**status, **state.feed.page("")}

    def items(self, call: Call) -> Reply:
        state: BooruSearch = call.state
        state.maybe_fill(call.number("position", -1))
        with state.lock:
            return {**state.status(), **state.feed.page(call.text("cursor"), call.number("limit", 100))}

    def avoid(self, call: Call) -> Reply:
        tags = call.data.get("tags") or []
        if not isinstance(tags, list):
            raise Problem("Enter the tags again.")
        clean = normalize_search_tags(",".join(map(str, tags)))
        source = self.sources.client(call.text("source", 64)).source_id
        with call.state.lock:
            self.library.avoid(source, clean)
            return self._filter_again(call.state, clean)

    def _ratings(self) -> frozenset[str] | None:
        return RATING_FILTERS[self.context.settings.get("rating")]

    def set_rating(self, call: Call) -> Reply:
        """Remember which ratings to show, for all sources and devices."""
        with call.state.lock:
            self.context.settings.set("rating", call.text("rating"))
            return self._filter_again(call.state, sorted(call.state.avoid_tags))

    def _filter_again(self, state: BooruSearch, avoid: list[str]) -> Reply:
        state.update_filters(avoid, self._ratings())
        with state.lock:
            return {**state.status(), **state.feed.page("")}

    # --- Files ---

    def media(self, call: Call, download: bool) -> Reply:
        """Pass on a picture or video, so that its server never sees the browser."""
        client = self.sources.client(call.text("source", 64))
        url = call.text("url", 8192)
        thumbnail = call.data.get("kind") == "thumb"
        allowed = client.definition.is_allowed_thumbnail if thumbnail else client.definition.is_allowed_media
        if not allowed(url):
            raise Problem("This file does not belong to the source.")
        if thumbnail and not download:
            return self._thumb(client, url)
        if download:
            response, url = client.open_file(url)
        else:
            response = client.open_media(url, thumbnail=thumbnail, byte_range=call.byte_range)
        length = response.headers.get("Content-Length") or ""
        content_range = response.headers.get("Content-Range") or ""
        return StreamReply(
            status=response.status,
            media_type=safe_media_type(response.media_type, response.url) or "application/octet-stream",
            read=response.read,
            close=response.close,
            abort=response.abort,
            length=int(length) if length.isdigit() and len(length) < 16 else None,
            content_range=content_range if _CONTENT_RANGE.fullmatch(content_range) else "",
            ranges=bool(call.byte_range) and response.status == 206,
            download_name=Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
            if download
            else "",
        )

    def _thumb(self, client: SourceClient, url: str) -> Reply:
        found = self.sources.thumbs.get(f"{client.source_id} {url}", lambda: client.open_media(url, thumbnail=True))  # fmt: skip
        if isinstance(found, Small):
            data = io.BytesIO(found.data)
            return StreamReply(
                200, found.media_type, data.read, data.close, lambda: None, length=len(found.data)
            )
        begin, response = io.BytesIO(found.begin), found.response
        return StreamReply(
            200, safe_media_type(response.media_type, response.url) or "application/octet-stream",
            lambda count: begin.read(count) or response.read(count), response.close, response.abort,
        )  # fmt: skip

    # --- ZIP export ---

    def export(self, call: Call) -> Reply:
        """Check everything first, so that a bad request writes nothing."""
        client = self.sources.client(call.text("source", 64))
        used: set[str] = set()
        items = []
        for number, record in enumerate(check_count(call.data.get("records")), start=1):
            url = self._media_url(client, record)
            tags = record.get("search_tags")
            words = [safe_name(str(tag), "tag")[:40] for tag in tags[:4]] if isinstance(tags, list) else []
            name = safe_name(PurePosixPath(url.split("?", 1)[0]).name, f"media-{number:04d}")
            items.append([unique("+".join(words) or "untagged", name, used), url])
        params = {"source": client.source_id, "name": zip_name(client.source_id), "items": items}
        job = self.context.submit("export", params, title=client.definition.alias, total=len(items))
        return {"job": job.snapshot()}

    def _run_export(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        return to_zip(self.sources.client(params["source"]), job, params["name"], params["items"])

    # --- Saving into a folder ---

    def keep(self, call: Call) -> Reply:
        """Save posts into a folder that another addon shows. Existing files are never changed."""
        client = self.sources.client(call.text("source", 64))
        folder = self.context.shared.find(call.text("folder", 64))
        names: set[str] = set()
        items = []
        for number, post in enumerate(check_count(call.data.get("posts")), start=1):
            url = self._media_url(client, post)
            name = self._name_of({**post, "url": url}, number)
            if name.casefold() not in names:
                items.append([name, url])
                names.add(name.casefold())
        params = {"source": client.source_id, "folder": str(folder.path), "items": items}
        job = self.context.submit(
            "keep", params, title=t("Saving to “{name}”", name=folder.name), total=len(items)
        )
        return {"job": job.snapshot()}

    def _run_keep(self, job: Job, params: dict[str, Any]) -> dict[str, Any]:
        client = self.sources.client(params["source"])
        return to_folder(self.context, client, job, params["folder"], params["items"])

    @staticmethod
    def _name_of(post: Mapping[str, Any], number: int) -> str:
        """The name of a file without its ending. It begins with the number of its post."""
        file = PurePosixPath(
            safe_name(PurePosixPath(urllib.parse.urlsplit(str(post["url"])).path).name, f"media-{number}")
        )
        post_id = re.fullmatch(r"p?(\d{1,20})", str(post.get("id") or ""))
        return f"{post_id[1]} {file.stem}" if post_id else file.stem

    @staticmethod
    def _media_url(client: SourceClient, record: dict[str, Any]) -> str:
        url = record.get("url")
        if (
            not isinstance(url, str)
            or record.get("source", client.source_id) != client.source_id
            or not client.definition.is_allowed_media(url)
        ):
            raise Problem("One of the posts does not belong to this source.")
        return url
