# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The free programs that Veil can fetch with one click.

Every address belongs to one unchanging file, and its SHA-256 is written here. A new
version therefore comes with a new version of Veil, or for yt-dlp with a signed manifest. FFmpeg builds must be free to
pass on: with ``--enable-gpl``, and without ``--enable-nonfree`` and ``libfdk``.
Each entry is described in THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ANY = "any"


@dataclass(frozen=True)
class Source:
    """One file to download. ``members`` maps paths in the archive to file names.

    Without members, the file itself is kept.
    """

    url: str
    size: int
    sha256: str
    members: Mapping[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Package:
    """Programs that belong together. ``sources`` has an entry for each kind of computer.

    ``version_options`` and ``version_pattern`` ask a program for its version. A program
    of the system counts only if it is new enough and ``needs`` appear in the answer to
    ``probe``. A package without ``programs`` in the system is only used from Veil's copy.
    """

    id: str
    name: str
    purpose: str
    version: str
    licence: str
    homepage: str
    programs: tuple[str, ...]
    sources: Mapping[str, tuple[Source, ...]]
    from_system: bool = True
    signed_updates: bool = False  # A signed manifest may name a newer version.
    version_options: tuple[str, ...] = ()
    version_pattern: str = ""
    minimum: tuple[int, ...] = ()
    probe: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()


_BTBN = "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/"
_BUILD = "ffmpeg-n9.1-7-gb19b76de55"
_RIEDL = "https://ffmpeg.martin-riedl.de/download/macos/"
_DENO = "https://github.com/denoland/deno/releases/download/v2.9.10/deno-"
_LIBRARIES = (
    "avcodec-63.dll", "avdevice-63.dll", "avfilter-12.dll", "avformat-63.dll", "avutil-61.dll",
    "swresample-7.dll", "swscale-10.dll",
)  # fmt: skip


def _btbn(kind: str, ending: str, size: int, sha256: str, files: tuple[str, ...]) -> tuple[Source, ...]:
    folder = f"{_BUILD}-{kind}-9.1"
    members = {f"{folder}/bin/{name}": name for name in files} | {f"{folder}/LICENSE.txt": "LICENSE.txt"}
    return (Source(f"{_BTBN}{folder}{ending}", size, sha256, members),)


def _riedl(build: str, ffmpeg: tuple[int, str], ffprobe: tuple[int, str]) -> tuple[Source, ...]:
    return tuple(
        Source(f"{_RIEDL}{build}/{name}.zip", *facts, {name: name})
        for name, facts in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe))
    )


def _deno(target: str, size: int, sha256: str) -> tuple[Source, ...]:
    name = "deno.exe" if "windows" in target else "deno"
    return (Source(f"{_DENO}{target}.zip", size, sha256, {name: name}),)


_UNIX = ("ffmpeg", "ffprobe")
_WINDOWS = ("ffmpeg.exe", "ffprobe.exe", *_LIBRARIES)

FFMPEG = Package(
    id="ffmpeg",
    name="FFmpeg",
    purpose="Reads and writes videos and sound.",
    version="9.1",
    licence="GPL-3.0-or-later",
    homepage="https://ffmpeg.org",
    programs=("ffmpeg", "ffprobe"),
    version_options=("-hide_banner", "-version"),
    version_pattern=r"version n?(\d+(?:\.\d+)*)",
    minimum=(5,),
    probe=("-hide_banner", "-encoders"),
    # Some systems ship FFmpeg without the common formats.
    needs=("libx264", "aac", "libmp3lame", "libopus", "libvpx-vp9", "flac"),
    sources={
        "linux-x64": _btbn(
            "linux64-gpl", ".tar.xz", 64532092,
            "1baa4ab43583a6c9882e7c7e61ed3bf16f8f09254c9a4265d616c30fe1fdf173", _UNIX,
        ),
        "linux-arm64": _btbn(
            "linuxarm64-gpl", ".tar.xz", 54513760,
            "4d1269102e02fc809d6564c8c914b955e8210c7cda4a0ae6abaa8601a6388c0f", _UNIX,
        ),
        "windows-x64": _btbn(
            "win64-gpl-shared", ".zip", 92165160,
            "65b78c3dd8e2885e1ac98f8ff39ae04fde4d88e9373fe30f24b87a4644ff3df4", _WINDOWS,
        ),
        "windows-arm64": _btbn(
            "winarm64-gpl-shared", ".zip", 66153767,
            "5345e39b2db418beea68b6a89786510136075ab01c2ac4907d2fca0a5279197a", _WINDOWS,
        ),
        "macos-x64": _riedl(
            "amd64/1795212433_9.1",
            (34064287, "35b3d82cccc2c1d644d49d15f5e57eb913a08ef68f798042c90eecec62c51f1e"),
            (33959464, "41ca7b7cba7992e33f1da3f1bf54db8ec103a4d387b1bfac3162062e8b1074ad"),
        ),
        "macos-arm64": _riedl(
            "arm64/1795207104_9.1",
            (28623086, "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1"),
            (28541295, "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd"),
        ),
    },
)  # fmt: skip

DENO = Package(
    id="deno",
    name="Deno",
    purpose="Runs the small scripts that some video pages need, and extensions of Folio, without access to your files.",
    version="2.9.10",
    licence="MIT",
    homepage="https://deno.com",
    programs=("deno",),
    version_options=("--version",),
    version_pattern=r"deno (\d+(?:\.\d+)*)",
    minimum=(2, 3),
    sources={
        "linux-x64": _deno(
            "x86_64-unknown-linux-gnu", 43006120,
            "8ce63c0f2940d01c56d01c24669876398f2308ace98791f0648e882e09cb2b63",
        ),
        "linux-arm64": _deno(
            "aarch64-unknown-linux-gnu", 40843093,
            "1bd35139f9c0834e9b79d251584109cbe645954262f6378de313dae527d98e2c",
        ),
        "windows-x64": _deno(
            "x86_64-pc-windows-msvc", 44231544,
            "a450f28de01bcad49005eb4a1963883e871c19a0a1f642292882e5d079f3482d",
        ),
        "windows-arm64": _deno(
            "aarch64-pc-windows-msvc", 41973695,
            "e596785f62cff5b634258f31b09bb13dc4ed5d545e8a6daad387d48821ca009f",
        ),
        "macos-x64": _deno(
            "x86_64-apple-darwin", 44117220,
            "23cf3f22b41bed39eb3b417f75420125241a6813f82d2e13c582b3d7da54f26c",
        ),
        "macos-arm64": _deno(
            "aarch64-apple-darwin", 39611127,
            "ca251cc3a3e5372d6e3e45fe897f618b85b810996d23397d5c07c2581e7d0b85",
        ),
    },
)  # fmt: skip

_PYPI = "https://files.pythonhosted.org/packages/"

YT_DLP = Package(
    id="yt-dlp",
    name="yt-dlp",
    purpose="Finds the videos on a page.",
    version="2026.12.12",
    licence="Unlicense",
    homepage="https://github.com/yt-dlp/yt-dlp",
    programs=("yt-dlp",),
    # Veil runs it with its own protections, which a copy of the system would not have.
    from_system=False,
    signed_updates=True,
    sources={
        ANY: (
            Source(
                f"{_PYPI}c8/b0/648ddb4e9c0a03af66f85e363f8034def1ca281c48e73118238e00676299/"
                "yt_dlp-2026.12.12-py3-none-any.whl", 3201786,
                "76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974",
            ),
            Source(
                f"{_PYPI}96/5b/283da7401a1450e3da44781dc95c6877ffb66769094e4cccf2a3f5443a66/"
                "yt_dlp_ejs-0.9.0-py3-none-any.whl", 48415,
                "26645e3c6ef8cf9fe1ecd99fbbc56c4e2571ee00d0e405bf042b8ceeed55659b",
            ),
        )
    },
)  # fmt: skip

PACKAGES = (FFMPEG, YT_DLP, DENO)
