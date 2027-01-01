# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model can do with the music of somebody, if this person wants that."""

from __future__ import annotations

from typing import TYPE_CHECKING

from veil.addons.tunes.given import SharedTunes
from veil.addons.tunes.library import Choice
from veil.core.agent.schema import fields, text, whole
from veil.core.agent.tools import AgentTool, ToolAnswer
from veil.core.i18n import N

if TYPE_CHECKING:
    from veil.core.job import Job

MAX_FOUND = 50
MAX_SONGS = 200
_SONGS = {"type": "array", "description": "The ids of the songs, in the order in which they shall play.", "minItems": 1, "maxItems": MAX_SONGS, "items": {"type": "integer", "minimum": 1}}  # fmt: skip
TOOLS = (
    AgentTool("find", N("Look for songs"), "Find songs by words in their title, artist or album. Without words, the newest ones.",
              fields(words=text("One to five words.", 200), start=whole("Where to go on, as told by the part before."))),
    AgentTool("playlists", N("Look at the playlists"), "All playlists, and the songs of one if you name its id.", fields(id=whole("The number of the playlist.", 1))),
    AgentTool("create_playlist", N("Make a playlist"), "Make a new playlist. Only use ids that the tool for finding songs returned.",
              fields("name", "songs", name=text("What the playlist is called.", 80, minLength=1), songs=_SONGS), changes=True),
    AgentTool("add_to_playlist", N("Add songs to a playlist"), "Put songs at the end of a playlist. Songs that are in it already stay where they are.",
              fields("id", "songs", id=whole("The number of the playlist.", 1), songs=_SONGS), changes=True),
)  # fmt: skip


def _line(song: dict[str, object]) -> str:
    album = f", on {song['album']}" if song.get("album") else ""
    return f"- id {song['id']}: {song['title']}{' by ' + str(song['artist']) if song.get('artist') else ''}{album}"  # fmt: skip


class TunesTools(SharedTunes):
    def tool_find(self, job: Job, words: str = "", start: int = 0) -> str:
        songs, total, _ = self.library.songs(Choice(search=words, sort="title" if words else "newest"), start, MAX_FOUND)  # fmt: skip
        end = start + len(songs)
        more = f"\n\n[{total} in all. Go on with start = {end}.]" if songs and end < total else ""
        return "\n".join(map(_line, songs)) + more or "No songs were found."

    def tool_playlists(self, job: Job, id: int = 0) -> ToolAnswer:
        if not id:
            lists = [f"- id {one['id']}: {one['name']}" for one in self.playlists.all()]
            return ToolAnswer("\n".join(lists) or "There are no playlists yet.")
        one = self.playlists.show(id)
        rest = len(one["songs"]) - MAX_SONGS
        more = f"\n\n[And {rest} more.]" if rest > 0 else ""
        return ToolAnswer("\n".join(map(_line, one["songs"][:MAX_SONGS])) + more or "This playlist is empty.", one["name"], f"playlists/{id}")  # fmt: skip

    def tool_create_playlist(self, job: Job, name: str, songs: list[int]) -> ToolAnswer:
        known = self._there(songs)
        if not known:
            return ToolAnswer("None of these songs exists. Look for songs first. No playlist was made.")
        made = self.playlists.save(0, name)
        return self._put(made, known, len(songs))

    def tool_add_to_playlist(self, job: Job, id: int, songs: list[int]) -> ToolAnswer:
        return self._put(id, self._there(songs), len(songs))

    def _there(self, songs: list[int]) -> list[int]:
        return [int(song["id"]) for song in self.library.describe(list(dict.fromkeys(songs)))]

    def _put(self, playlist: int, songs: list[int], wanted: int) -> ToolAnswer:
        added = self.playlists.add(playlist, songs) if songs else 0
        self.context.tell_pages()
        missing = wanted - len(songs)
        note = f" {missing} of the ids do not exist or were named twice." if missing else ""
        name = self.playlists.row(playlist)["name"]
        return ToolAnswer(f"{added} songs were added to the playlist {name} with the id {playlist}.{note}", name, f"playlists/{playlist}")  # fmt: skip
