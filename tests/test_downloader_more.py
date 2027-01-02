# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists, subtitles, chapters, covers and own choices of the Media Downloader, with the real yt-dlp and FFmpeg."""

from __future__ import annotations

import base64
import io
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.captions import pretend_translator
from tests.helpers import Answer, Browser, finish
from tests.test_downloader import MP4, SITE, Loader, clip, loader, page  # noqa: F401
from tests.test_http import gallery_items
from tests.tools import film, needs_tools, pretend_speech, program
from veil.addons.downloader import runner
from veil.addons.downloader.choice import MAX_PRESETS, MAX_SAVED, Choice, Presets
from veil.addons.downloader.fetch import MAX_ITEMS, Fetcher
from veil.addons.downloader.packing import picture_tag, write_details
from veil.addons.downloader.saved import Saved
from veil.addons.gallery.addon import GalleryAddon
from veil.app import Application
from veil.core.errors import Problem
from veil.core.job import FAILED, SUCCEEDED
from veil.core.media.metadata import web_source
from veil.core.transcription import Transcriber

WORDS = "WEBVTT\n\n00:00.000 --> 00:01.000\nHello <b>there</b>\n\n00:01.000 --> 00:01.900\nGoodbye\n"


def photo_bytes() -> bytes:
    """A wide picture, like the preview of a film."""
    result = io.BytesIO()
    Image.effect_noise((640, 360), 40).convert("RGB").save(result, "PNG")
    return result.getvalue()


def about(path: Path) -> dict[str, Any]:
    """Everything FFmpeg finds in a file."""
    command = [
        program("ffprobe"),
        "-v",
        "error",
        "-of",
        "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        str(path),
    ]
    return dict(json.loads(subprocess.run(command, check=True, capture_output=True, timeout=30).stdout))


def rich(loader: Loader, clip: bytes, *, title: str = "Sea song", words: str = WORDS) -> str:  # noqa: F811
    """A page that says a lot about its video, in the way that search engines want it."""
    loader.site("/film.mp4", clip, "video/mp4")
    loader.site("/words.vtt", words, "text/vtt")
    loader.site("/cover.png", photo_bytes(), "image/png")
    facts = {
        "@context": "https://schema.org", "@type": "VideoObject", "name": title, "contentUrl": f"{SITE}/film.mp4",
        "thumbnailUrl": f"{SITE}/cover.png", "uploadDate": "2024-05-06", "author": {"@type": "Person", "name": "Nora Lind"},
        "hasPart": [
            {"@type": "Clip", "name": "Begin = #1", "startOffset": 0, "endOffset": 1},
            {"@type": "Clip", "name": "End", "startOffset": 1, "endOffset": 2},
        ],
    }  # fmt: skip
    return loader.site(
        "/rich",
        f'<html><head><title>{title}</title><script type="application/ld+json">{json.dumps(facts)}</script></head></html>',
    )


def playlist(loader: Loader, clip: bytes, count: int = 3) -> str:  # noqa: F811
    """A feed is the simplest list that every version of yt-dlp knows."""
    loader.site("/film.mp4", clip, "video/mp4")
    for number in range(1, count + 1):
        loader.site(f"/watch{number}", page(f"Part {number}"))
    items = "".join(
        f"<item><title>Part {n}</title><link>{SITE}/watch{n}</link></item>" for n in range(1, count + 1)
    )
    feed = f'<?xml version="1.0"?><rss version="2.0"><channel><title>All parts</title>{items}</channel></rss>'
    return loader.site("/feed", feed, "application/rss+xml")


# --- What a page offers ---


@needs_tools
def test_a_page_tells_about_its_cover_and_chapters(loader: Loader, clip: bytes) -> None:  # noqa: F811
    found = loader.run("look", rich(loader, clip))
    assert found.state == SUCCEEDED, found.error
    assert (
        found.result["title"] == "Sea song"
        and found.result["cover"] is True
        and found.result["chapters"] == 2
    )


@needs_tools
@pytest.mark.parametrize(("choice", "ending"), [({}, "mp4"), ({"container": "mkv"}, "mkv"), ({"sound": "m4a"}, "m4a"), ({"sound": "mp3"}, "mp3"), ({"sound": "opus"}, "opus")])  # fmt: skip
def test_names_chapters_and_the_cover_are_put_into_the_file(
    loader: Loader,  # noqa: F811
    clip: bytes,  # noqa: F811
    choice: dict[str, Any],
    ending: str,
) -> None:
    job = loader.save(rich(loader, clip), cover=True, chapters=True, **choice)
    assert job.state == SUCCEEDED, job.error
    (path,) = loader.files()
    assert path.name == f"Sea song.{ending}"
    found = about(path)
    tags = {
        name.lower(): value
        for name, value in (found["format"].get("tags") or found["streams"][0]["tags"]).items()
    }
    assert tags["title"] == "Sea song"
    assert [item["tags"]["title"] for item in found["chapters"]] == ["Begin = #1", "End"]
    pictures = [item for item in found["streams"] if item["codec_name"] in {"mjpeg", "png"}]
    assert len(pictures) == 1, [item["codec_name"] for item in found["streams"]]
    if choice.get("sound"):  # The cover of a song is a square.
        assert pictures[0]["width"] == pictures[0]["height"] == 360
    info = loader.veil.addons.addons["downloader"].ffmpeg.look_at(path)  # type: ignore[attr-defined]
    assert (info.picture is None) == bool(choice.get("sound")), "a cover is not a film"
    assert loader.left() == []


@needs_tools
def test_without_the_wish_a_file_says_nothing_about_itself(loader: Loader, clip: bytes) -> None:  # noqa: F811
    assert loader.save(rich(loader, clip)).state == SUCCEEDED
    found = about(loader.files()[0])
    assert "title" not in found["format"]["tags"] and found["chapters"] == [] and len(found["streams"]) == 2


@needs_tools
@pytest.mark.parametrize(("choice", "ending"), [({}, "mp4"), ({"container": "mkv"}, "mkv"), ({"sound": "m4a"}, "m4a"), ({"sound": "mp3"}, "mp3"), ({"sound": "opus"}, "opus")])  # fmt: skip
def test_a_file_says_which_page_it_came_from(loader: Loader, browser: Browser, clip: bytes, choice: dict[str, Any], ending: str) -> None:  # noqa: F811  # fmt: skip
    """Also after it was made smaller, and after it was converted."""
    url = rich(loader, clip)
    assert loader.save(url, **choice).state == SUCCEEDED
    (path,) = loader.files()
    gallery = loader.veil.addons.addons["gallery"]
    assert isinstance(gallery, GalleryAddon)

    def refs() -> dict[str, str]:
        gallery.index.scan(lambda: None, lambda seen: None)
        return {item["name"]: item["ref"] for item in browser.get("/api/files?source=gallery&limit=60").json["items"]}  # fmt: skip

    def source(name: str) -> str:
        number = refs()[name].rpartition(":")[2]
        return str(browser.get(f"/api/addons/gallery/about/{number}").json["facts"]["source"])

    assert source(path.name) == url
    folder = browser.get("/api/shared-folders").json["folders"][0]["id"]
    for tool, options in (
        ("compressor", {"preset": "small"}),
        ("converter", {"formats": {"video": "webm", "audio": "opus"}}),
    ):
        data = {"files": [refs()[path.name]], "folder": folder, **options}
        reply = browser.post(f"/api/addons/{tool}/start", data)
        assert reply.status == 200, reply.json
        row = finish(loader.veil.jobs, reply.json["job"]["id"]).result["files"][0]
        if row["state"] == "kept" and choice.get("sound"):  # A song this small cannot get smaller.
            continue
        assert row["state"] == "done", row
        assert source(row["name"]) == url, (tool, row)


@pytest.mark.parametrize(("text", "kept"), [
    ("https://videos.example/watch?v=1&t=2#x", True), ("http://videos.example", True), (" https://videos.example/a ", True),
    ("javascript:alert(1)", False), ("https://name:secret@videos.example/", False), ("My holiday, see https://videos.example", False),
    ("https://videos.example/\n-y", False), ("https://videos.example/" + "x" * 3000, False), ('https://videos.example/"onclick=', False), (None, False), (5, False),
])  # fmt: skip
def test_only_plain_web_addresses_count_as_a_source(text: object, kept: bool) -> None:
    assert web_source(text) == (str(text).strip() if kept else "")


@needs_tools
@pytest.mark.parametrize("cover", [b"", b"<html>no picture</html>", b"\x89PNG\r\n\x1a\nbroken", b"#EXTM3U\nfile:///etc/passwd"])  # fmt: skip
def test_a_broken_cover_is_left_out(loader: Loader, clip: bytes, cover: bytes) -> None:  # noqa: F811
    url = rich(loader, clip)
    loader.site("/cover.png", cover, "image/png")
    job = loader.save(url, cover=True)
    assert job.state == SUCCEEDED, job.error
    assert [item["codec_type"] for item in about(loader.files()[0])["streams"]] == ["video", "audio"]


@pytest.fixture
def subtitled(loader: Loader, tmp_path: Path) -> str:  # noqa: F811
    """A film in pieces, with subtitles in two languages."""
    folder = tmp_path / "big"
    film(folder / "list.m3u8", *MP4, "-hls_time", "1", "-hls_list_size", "0")
    for path in folder.iterdir():
        kind = "application/vnd.apple.mpegurl" if path.suffix == ".m3u8" else "video/mp2t"
        loader.site(f"/big/{path.name}", path.read_bytes(), kind)
    lines = ["#EXTM3U"]
    for code, text in (("en", WORDS), ("pt-BR", WORDS.replace("Hello", "Olá"))):
        loader.site(f"/{code}.vtt", text, "text/vtt")
        loader.site(f"/{code}.m3u8", f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n/{code}.vtt\n#EXT-X-ENDLIST\n", "application/vnd.apple.mpegurl")  # fmt: skip
        lines.append(
            f'#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="s",NAME="{code}",LANGUAGE="{code}",URI="/{code}.m3u8"'
        )
    lines += ['#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x240,CODECS="avc1.64001f,mp4a.40.2",SUBTITLES="s"', "/big/list.m3u8", ""]  # fmt: skip
    return loader.site("/all.m3u8", "\n".join(lines), "application/vnd.apple.mpegurl")


@needs_tools
@pytest.mark.parametrize(("container", "codec"), [("", "mov_text"), ("mkv", "subrip")])
def test_subtitles_are_put_into_the_file(loader: Loader, subtitled: str, container: str, codec: str) -> None:  # noqa: F811
    found = loader.run("look", subtitled).result
    assert [item["code"] for item in found["words"]] == ["en", "pt-BR"]
    job = loader.save(subtitled, words=["pt-BR", "en", "xx"], container=container)
    assert job.state == SUCCEEDED, job.error
    (path,) = loader.files()
    words = [item for item in about(path)["streams"] if item["codec_type"] == "subtitle"]
    assert [item["codec_name"] for item in words] == [codec] * 2
    assert [item["tags"]["language"] for item in words] == ["por", "eng"]
    if container == "mkv":  # Files with the ending .mp4 always switch on their first one.
        assert not any(item["disposition"]["default"] for item in words)
    text = subprocess.run(
        [program("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:s:0", "-f", "srt", "-"], capture_output=True, check=True, timeout=30
    ).stdout.decode()  # fmt: skip
    assert "Olá there" in text and "Goodbye" in text and "<b>" not in text
    assert loader.left() == []


@needs_tools
def test_subtitles_that_cannot_be_read_do_not_stop_the_film(loader: Loader, subtitled: str) -> None:  # noqa: F811
    loader.web.pages["videos.example/en.vtt"] = Answer(200, {"Content-Type": "text/vtt"}, b"\0\xff" * 100)
    loader.web.pages["videos.example/pt-BR.vtt"] = Answer(404)
    job = loader.save(subtitled, words=["pt-BR", "en"])
    assert job.state == SUCCEEDED, job.error
    assert [item["codec_type"] for item in about(loader.files()[0])["streams"]] == ["video", "audio"]


# --- Lists ---


@needs_tools
def test_a_list_shows_its_videos_and_saves_the_chosen_ones(loader: Loader, clip: bytes) -> None:  # noqa: F811
    url = playlist(loader, clip)
    found = loader.run("look", url)
    assert found.state == SUCCEEDED, found.error
    assert found.result["title"] == "All parts" and found.result["more"] is False
    items = found.result["items"]
    assert [(item["number"], item["title"]) for item in items] == [
        (1, "Part 1"),
        (2, "Part 2"),
        (3, "Part 3"),
    ]
    assert items[1]["url"] == f"{SITE}/watch2"
    job = loader.save(url, title="All parts", items=[items[2], items[0]], numbered=True)
    assert job.state == SUCCEEDED, job.error
    assert [row["name"] for row in job.result["files"]] == ["03 Part 3.mp4", "01 Part 1.mp4"]
    assert [path.name for path in loader.files()] == [
        "01 Part 1.mp4",
        "03 Part 3.mp4",
    ] and loader.left() == []
    assert all(row["id"] for row in job.result["files"]) and "2 videos" in job.title


@needs_tools
def test_one_bad_video_does_not_stop_the_others(loader: Loader, clip: bytes) -> None:  # noqa: F811
    url = playlist(loader, clip)
    items = loader.run("look", url).result["items"]
    loader.web.pages["videos.example/watch2"] = Answer(404)
    job = loader.save(url, items=items)
    assert job.state == SUCCEEDED, job.error
    assert [row["state"] for row in job.result["files"]] == ["done", "failed", "done"]
    assert "did not answer" in job.result["files"][1]["note"] and job.result["files"][1]["name"] == "Part 2"
    assert len(loader.files()) == 2 and loader.left() == []


@needs_tools
def test_a_list_without_a_folder_is_one_download(loader: Loader, clip: bytes) -> None:  # noqa: F811
    url = playlist(loader, clip, 2)
    job = loader.run("start", url, items=loader.run("look", url).result["items"], sound="mp3")
    assert job.state == SUCCEEDED and job.file == "Downloads.zip", job.error
    assert loader.browser.get(f"/api/jobs/{job.id}/file").body[:2] == b"PK" and loader.files() == []


@needs_tools
@pytest.mark.parametrize(
    "items",
    [[], "x", [5], [{"number": 0}], [{"number": True}], [{"number": 10**9}], [{"number": 1}] * (MAX_ITEMS + 1),
     [{"number": 1, "url": "http://127.0.0.1/"}], [{"number": 1, "url": "file:///etc/passwd"}], [{"number": 1, "url": "http://10.0.0.1/"}],
     [{"number": 1, "url": 7}], [{"number": 1, "url": "--exec=x"}]],
)  # fmt: skip
def test_made_up_lists_start_nothing(loader: Loader, items: object) -> None:  # noqa: F811
    loader.web.addresses |= {"127.0.0.1": [["127.0.0.1"]], "10.0.0.1": [["10.0.0.1"]]}
    assert loader.ask("start", f"{SITE}/feed", items=items).status == 400
    assert loader.web.connections == []


@needs_tools
def test_a_list_cannot_lead_into_the_own_network(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.web.addresses["inside.example"] = [["192.168.1.1"]]
    playlist(loader, clip, 2)
    feed = '<?xml version="1.0"?><rss version="2.0"><channel><title>L</title><item><title>a</title><link>http://inside.example/a</link></item><item><title>b</title><link>http://inside.example/b</link></item></channel></rss>'  # fmt: skip
    url = loader.site("/feed", feed, "application/rss+xml")
    items = loader.run("look", url).result["items"]
    assert items[0]["url"] == "http://inside.example/a" and len(set(loader.web.connections)) == 1
    assert loader.ask("start", url, items=items).status == 400


def test_what_a_website_says_about_a_list_is_checked() -> None:
    good = [3, "https://x.example/a", "A\u202e  b\n", 61.5, "Nora"]
    wrong: list[Any] = [
        None,
        5,
        [],
        [1, 2],
        [0, "", "", 0, ""],
        ["x", "", "", 0, ""],
        [float("nan"), "", "", 0, ""],
    ]
    found = Fetcher._items([good, *wrong, [4, "x" * 5000, None, "long", None]])
    assert found == [
        {"number": 3, "url": "https://x.example/a", "duration": 61.5, "by": "Nora", "title": "A b"},
        {"number": 4, "url": "", "duration": 0.0, "by": "", "title": "Video 4"},
    ]
    assert Fetcher._items("x") == [] and len(Fetcher._items([good] * 500)) == MAX_ITEMS


def test_only_own_subtitles_are_offered() -> None:
    """A computer of the website can translate into a hundred languages. That would only be confusing."""

    def files(*endings: str) -> list[dict[str, str]]:
        return [{"ext": ending, "url": f"https://x/{ending}"} for ending in endings]

    info = {
        "language": "ja", "subtitles": {"en": files("json3", "srt", "vtt"), "live_chat": files("json")},
        "automatic_captions": {"ja-orig": files("vtt"), "de": files("vtt"), "en": files("vtt")},
    }  # fmt: skip
    found = runner.spoken(info)
    assert {code: (item["ext"], automatic) for code, (item, automatic) in found.items()} == {
        "en": ("vtt", False),
        "ja": ("vtt", True),
    }


# --- What is written into a file ---


def test_names_cannot_add_lines_of_their_own(tmp_path: Path) -> None:
    evil = "x\n[CHAPTER]\nartist=me;#\\"
    text = write_details(tmp_path / "d", {"title": evil, "album": ""}, [(0, 1.5, evil)]).read_text("utf-8")
    plain = re.sub(
        r"\\.", "", text, flags=re.DOTALL
    )  # Without everything that is marked as a part of a name.
    assert plain.splitlines() == [";FFMETADATA1", "title=x[CHAPTER]artistme", "[CHAPTER]", "TIMEBASE=1/1000", "START=0", "END=1500", "title=x[CHAPTER]artistme"]  # fmt: skip


@needs_tools
def test_strange_names_arrive_unchanged(loader: Loader, clip: bytes) -> None:  # noqa: F811
    title = "a=b; #c \\ [CHAPTER] 日本 é"
    assert loader.save(rich(loader, clip, title=title), cover=True).state == SUCCEEDED
    assert about(loader.files()[0])["format"]["tags"]["title"] == title


def test_the_cover_of_an_opus_file_is_a_picture_block() -> None:
    data = base64.b64decode(picture_tag(b"JPEG"))
    assert data[:8] == b"\0\0\0\x03\0\0\0\x0a" and data.endswith(b"\0\0\0\x04JPEG") and b"image/jpeg" in data


# --- Own choices ---


def test_choices_are_checked() -> None:
    assert Choice.read({}) == Choice()
    kept = Choice.read(
        {"height": 720, "container": "mkv", "words": ["en", "en", "pt-BR"], "chapters": True, "cover": True}
    )
    assert kept.words == ("en", "pt-BR") and Choice.read(kept.public()) == kept
    assert Choice.read({"sound": "mp3", "height": 720, "words": ["en"], "container": "mp4"}) == Choice(
        sound="mp3"
    )
    for wrong in ({"sound": "exe"}, {"container": "avi"}, {"height": "720"}, {"height": -1}, {"words": "en"}, {"words": ["-i"]},
                  {"words": ["en/../x"]}, {"words": ["en"] * 11}, {"words": [5]}):  # fmt: skip
        with pytest.raises(Problem):
            Choice.read(wrong)


def test_choices_get_a_name(veil: Application, browser: Browser) -> None:
    base = "/api/addons/downloader"
    assert browser.get(f"{base}/state").json["presets"] == []
    reply = browser.post(
        f"{base}/preset", {"name": " For  my phone ", "height": 480, "words": ["en"], "cover": True}
    )
    (preset,) = reply.json["presets"]
    assert preset["name"] == "For my phone" and preset["height"] == 480 and preset["words"] == ["en"]
    (preset,) = browser.post(f"{base}/preset", {"name": "for my PHONE", "sound": "mp3"}).json["presets"]
    assert preset["sound"] == "mp3", "the same name replaces it"
    assert browser.post(f"{base}/preset", {"name": "", "sound": "mp3"}).status == 400
    assert browser.post(f"{base}/preset", {"name": "x" * 41}).status == 400
    assert browser.post(f"{base}/preset", {"name": "x", "sound": "exe"}).status == 400
    for number in range(MAX_PRESETS - 1):
        assert browser.post(f"{base}/preset", {"name": f"n{number}"}).status == 200
    assert browser.post(f"{base}/preset", {"name": "one more"}).status == 400
    assert len(browser.post(f"{base}/preset/remove", {"id": preset["id"]}).json["presets"]) == MAX_PRESETS - 1
    presets: Presets = veil.addons.addons["downloader"].presets  # type: ignore[attr-defined]
    presets._database.write("UPDATE downloader_presets SET choice = 'broken'")
    assert presets.all() == []


# --- Going on with a file ---


@needs_tools
def test_other_tools_can_go_on_with_saved_files(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", clip, "video/mp4")
    job = loader.save(loader.site("/watch", page("Lake")))
    number = job.result["files"][0]["id"]
    (item,) = loader.browser.get("/api/files?source=downloader&search=lake").json["items"]
    assert item["ref"] == f"downloader:{number}" and item["kind"] == "video"
    given = loader.ask("give", None, id=number, keeper="drop")
    assert given.status == 200 and given.json["name"] == "Lake.mp4"
    assert loader.browser.get("/api/files?source=drop").json["items"][0]["name"] == "Lake.mp4"
    assert loader.ask("give", None, id=number, keeper="tunes").status == 400, "a film is no song"
    loader.files()[0].unlink()
    assert loader.browser.get("/api/files?source=downloader").json["total"] == 0
    assert loader.ask("give", None, id=number, keeper="drop").status == 404


@needs_tools
def test_sound_goes_straight_into_another_addon(loader: Loader, clip: bytes, tmp_path: Path) -> None:  # noqa: F811
    tunes = loader.veil.addons.addons["tunes"]
    (tmp_path / "songs").mkdir()
    tunes.context.settings.set("folders", [str(tmp_path / "songs")])
    job = loader.run("start", rich(loader, clip), sound="m4a", cover=True, keeper="tunes")
    assert job.state == SUCCEEDED, job.error
    assert job.result["keeper"] == "Tunes" and [path.name for path in (tmp_path / "songs").iterdir()] == [
        "Sea song.m4a"
    ]
    assert loader.files() == [] and loader.left() == []
    assert loader.ask("start", f"{SITE}/rich", keeper="nobody").status == 400
    waiting = loader.run("start", rich(loader, clip), sound="mp3")
    assert loader.ask("keep", None, job=waiting.id, keeper="tunes").json["name"] == "Sea song.mp3"


def test_saved_files_are_only_found_in_folders_that_are_still_open(
    veil: Application, gallery: GalleryAddon
) -> None:
    saved: Saved = veil.addons.addons["downloader"].saved  # type: ignore[attr-defined]
    folder = gallery.context.folders("folders")[0]
    (folder / "Downloads").mkdir()
    (folder / "Downloads" / "a.mp4").write_bytes(b"x")
    (folder / "secret.mp4").write_bytes(b"x")
    good, up = saved.add(folder, "a.mp4", 1), saved.add(folder, "../secret.mp4", 1)
    assert saved.locate(good) and saved.locate(up) is None
    assert [saved.locate(wrong) for wrong in ("", "x", "-1", "1 OR 1", None, "9" * 40, "²")] == [None] * 7
    for _ in range(MAX_SAVED + 5):
        last = saved.add(folder, "a.mp4", 1)
    assert saved.locate(good) is None and saved.locate(last)
    gallery.context.settings.set("folders", [])
    assert saved.locate(last) is None and saved.find("", ["video"], 0, 10).total == 0


@needs_tools
def test_the_choices_of_old_pages_still_work(loader: Loader, clip: bytes) -> None:  # noqa: F811
    loader.site("/film.mp4", b"<html></html>", "video/mp4")
    assert loader.save(loader.site("/watch", page()), items=[{"number": 1, "title": "A"}]).state == FAILED


# --- Subtitles from Veil ---


def shown(loader: Loader) -> dict[str, str]:  # noqa: F811
    """What a player offers for the video that was saved into the folder of the Gallery."""
    gallery = loader.veil.addons.addons["gallery"]
    assert isinstance(gallery, GalleryAddon)
    media = gallery_items(loader.browser, gallery)
    found = loader.browser.get(f"/api/subtitles?ref=gallery:{media[0]['id']}").json["tracks"]
    return {track["id"]: track["label"] for track in found}


@needs_tools
def test_a_saved_video_gets_subtitles_that_other_tools_find(
    loader: Loader,  # noqa: F811
    clip: bytes,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pretend_speech(monkeypatch)
    tongue = pretend_translator(monkeypatch)
    url = loader.site("/one", page("One"))
    loader.site("/film.mp4", clip, "video/mp4")
    options = loader.browser.get("/api/addons/downloader/subtitles/options").json
    assert options["translators"] and options["targets"]
    wish = {"model": "whisper-tiny", "language": "auto", "to": "pt-BR", "translator": options["translators"][0]["id"]}  # fmt: skip
    job = loader.save(url, subtitles=wish)
    assert job.state == SUCCEEDED, job.error
    assert job.result["files"][0]["note"] == "With subtitles from Veil."
    assert tongue.asked and tongue.asked[0][1] == "pt-BR"
    assert set(shown(loader)) == {"veil", "veil:pt-BR"} and loader.left() == []


@needs_tools
def test_a_video_is_saved_although_its_subtitles_did_not_work(
    loader: Loader,  # noqa: F811
    clip: bytes,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pretend_speech(monkeypatch)

    def broken(*args: Any, **more: Any) -> Any:
        raise Problem("The model is damaged.")

    monkeypatch.setattr(Transcriber, "write_down", broken)
    loader.site("/film.mp4", clip, "video/mp4")
    job = loader.save(loader.site("/one", page("One")), subtitles={"model": "whisper-tiny"})
    assert job.state == SUCCEEDED, job.error
    (row,) = job.result["files"]
    assert row["state"] == "done" and "The model is damaged." in row["note"] and len(loader.files()) == 1


@needs_tools
def test_nobody_makes_subtitles_without_being_asked(
    loader: Loader,  # noqa: F811
    clip: bytes,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pretend_speech(monkeypatch)
    loader.site("/film.mp4", clip, "video/mp4")
    url = loader.site("/one", page("One"))
    assert loader.save(url).result["files"][0]["note"] == ""
    assert shown(loader) == {}
    assert loader.ask("start", url, subtitles="yes").status == 400
    assert loader.ask("start", url, subtitles={"source": "file:x", "to": "de"}).status == 400
    assert loader.ask("start", url, subtitles={"model": "whisper-tiny", "to": "klingon"}).status == 400
