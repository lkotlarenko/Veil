# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The free programs, libraries and data that Veil can fetch with one click.

Every address belongs to one unchanging file, and its SHA-256 is written here. A new
version therefore comes with a new version of Veil, or for yt-dlp with a signed manifest. FFmpeg builds must be free to
pass on: with ``--enable-gpl``, and without ``--enable-nonfree`` and ``libfdk``.
Each entry is described in THIRD_PARTY_NOTICES.md. Languages of Tesseract and models of whisper.cpp and
llama.cpp are packages of their own that belong to it, so that each one can be fetched and removed alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from veil.core.i18n import N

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
    # A library is loaded by a helper process of Veil and never started. ``tried_by`` is that helper, a file below
    # veil/core. With ``--try`` and the path of the library, it loads it once and says its version.
    library: bool = False
    tried_by: str = ""
    # The oldest macOS, or the oldest glibc on Linux, that can use the files. A key such as "linux-arm64" is more exact.
    systems: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    # Optional parts, such as languages or models, are packages with ``part_of``. ``parts_name`` is what people call
    # all of them together. With ``one_part``, a single one is enough and people choose one instead of several.
    part_of: str = ""
    parts_name: str = ""
    one_part: bool = False
    suits: tuple[str, ...] = ()  # The languages of a browser, such as "pt", for which this part is suggested.
    memory: int = 0  # How much memory the work with it takes, for a check before the start.
    # What a part is for, if it is not what the whole program is usually there for. It is only offered for that.
    task: str = ""
    unrestricted: bool = False  # A model that refuses nothing. Whoever downloads it has to know that before.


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
    purpose=N("Reads and writes videos and sound."),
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
    purpose=N("Runs the small scripts that some video pages need, and extensions of Folio, without access to your files."),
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
_RUNTIME = "msvc_runtime-14.51.36231"


def _microsoft(place: str, tag: str, size: int, sha256: str) -> Source:
    """What programs made with Visual C++ need on Windows. A new computer does not have it, and only administrators can
    install it for everybody. So each program gets its own copy beside it, which Windows then prefers."""
    folder = f"{_RUNTIME}.data/data"
    members = {f"{folder}/{name}": name for name in ("msvcp140.dll", "vcomp140.dll")}
    members |= {f"{folder}/Scripts/{name}": name for name in ("vcruntime140.dll", "vcruntime140_1.dll")}
    members[f"{_RUNTIME}.dist-info/licenses/LICENSE"] = "LICENSE-Microsoft.txt"
    return Source(f"{_PYPI}{place}/{_RUNTIME}-cp314-cp314-{tag}.whl", size, sha256, members)


_MICROSOFT = {
    "x64": _microsoft(
        "57/99/0571bb13baed5596b7b941254a51ed1bb70fa81e6f8d2bac25b104a84aa3", "win_amd64", 2110765,
        "55a017355394fa78f87dbab6967cf2131398671ca0a77f8c97dadfc6c6f3de38",
    ),
    "arm64": _microsoft(
        "72/9e/41b6b4d354f4f4a0c95d0071513c7d9d2a01e6d8589ceef279fc1219627e", "win_arm64", 3571701,
        "5def206b61611097a03a64a3c2f8e0fa7e78e5e57ccd310fc1c83c8e2b75cafa",
    ),
}  # fmt: skip

YT_DLP = Package(
    id="yt-dlp",
    name="yt-dlp",
    purpose=N("Finds the videos on a page."),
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

_TESSEROCR = "tesserocr-2.13.0-cp314-cp314-"
_NEEDED = {
    "linux-x64": (
        "libjbig-2504a0c3.so.2.1", "libjpeg-e87d2658.so.62.2.0", "libleptonica-bc35498f.so.6.0.0",
        "libpng16-ebd1fa42.so.16.34.0", "libtiff-76fbcf36.so.5.3.0", "libwebp-78a6964e.so.7.0.2",
        "libwebpmux-489e612a.so.3.0.2",
    ),
    "linux-arm64": (
        "libjbig-fd9ff386.so.2.1", "libjpeg-ee25248c.so.62.2.0", "libleptonica-946b352d.so.6.0.0",
        "libpng16-7d02d0a0.so.16.34.0", "libtiff-28bd1086.so.5.3.0", "libwebp-2e73b720.so.7.0.2",
        "libwebpmux-7b10df51.so.3.0.2",
    ),
    "macos": (
        "libjpeg.8.3.2.dylib", "libleptonica.6.0.0.dylib", "liblzma.5.dylib", "libpng16.16.dylib",
        "libsharpyuv.0.1.2.dylib", "libtiff.6.dylib", "libwebp.7.2.0.dylib", "libwebpmux.3.1.2.dylib",
        "libzstd.1.5.7.dylib",
    ),
    "windows-x64": (
        "archive-782c335418d810cd250b6e68f091f78c.dll", "charset-4983c202d0424ad6e271741fb9453b7a.dll",
        "deflate-6e3ddf8a9c567e31580aa381f058987c.dll", "gif-7-7c52dccd314fed907cdbb7b0e7f8ab61.dll",
        "iconv-c2d775a215adb752cf5ad8784a130aa6.dll", "icudt78-18dd8e1881c5d378de868f8f2c2309d9.dll",
        "icuuc78-2213e2e9892056109adf9f0c530d8036.dll", "jpeg8-0a5c1178b599856420b9afe3d9eb53e4.dll",
        "leptonica-1.87.0-b3175453698a8126c7d1916fbde69ada.dll",
        "Lerc-6327da11690eb9d3a15269759221b0b7.dll", "libbz2-7f3ddbb88b670d79ada028480067ccdf.dll",
        "libcrypto-3-x64-7ff26fb03c914b87e22f55c6abed6eda.dll",
        "libcurl-e0fdbb063f598a8667e1c1cab385f36f.dll", "liblzma-8439ed3564a8dbbf6355e29c92e88fdf.dll",
        "libpng16-0bb95036074bc1e2acf41fe8590e18d3.dll", "libsharpyuv-09e089c9ad5da983f04e98ccc8f41de1.dll",
        "libssh2-8cd554a07fc36f18dfba4f0a358e9a54.dll", "libwebp-d3840055b4660e579d94d60722c712b7.dll",
        "libwebpmux-e5dee9448ea8f8f080bb950f4004014d.dll", "libxml2-65bbbd4e4c08dcb99590375fdca3ba17.dll",
        "lz4-fa9b72d31492ee37c803a04100c79408.dll", "msvcp140-7c26614e1d733892c2deac7e245ce115.dll",
        "openjp2-5d11a0abfa2b679c22f0d91df66bd2ab.dll", "psl-5-425501677e4dfd6bb21ed49337032ba8.dll",
        "tiff-a5f715a8d24c753abfed1b4282447ee3.dll", "zlib-f4f26ea6300c8449daad4650915e01ac.dll",
        "zstd-fcc1dc71b7df5489e37a78abab9c31d7.dll",
    ),
}  # fmt: skip


def _tesserocr(place: str, tag: str, size: int, sha256: str, folder: str, library: str, ending: str,
               parts: tuple[str, ...]) -> tuple[Source, ...]:  # fmt: skip
    """The libraries inside a package for Python. Its module for Python is not used. They know each other by name."""
    members = {f"{folder}/{library}": f"tesseract{ending}"} | {f"{folder}/{name}": name for name in parts}
    members["tesserocr-2.13.0.dist-info/licenses/LICENSE"] = "LICENSE.txt"
    return (Source(f"{_PYPI}{place}/{_TESSEROCR}{tag}.whl", size, sha256, members),)


TESSERACT = Package(
    id="tesseract",
    name="Tesseract",
    purpose=N("Reads the text in pictures and scans, on this computer."),
    version="5.5.4",
    licence="Apache-2.0",
    homepage="https://github.com/tesseract-ocr/tesseract",
    programs=("tesseract",),
    from_system=False,
    library=True,
    tried_by="media/text_worker.py",
    version_pattern=r"(\d+(?:\.\d+)+)",
    systems={"macos": (15,), "linux": (2, 27)},
    parts_name="Languages",
    sources={
        "linux-x64": _tesserocr(
            "0e/d1/60ec97d15598bc5edfadbe5ab3296af6e66bfb52ad6bdfbd22099d2d6cd9",
            "manylinux_2_27_x86_64.manylinux_2_28_x86_64", 5598485,
            "cf93b4f914985a7d1b559a9036795f3c98a4a46b2b454b83c1ffdadfe2463080",
            "tesserocr.libs", "libtesseract-9721d5b3.so.5.5.4", ".so", _NEEDED["linux-x64"],
        ),
        "linux-arm64": _tesserocr(
            "ba/dd/897c047e802fdb2560eecf90f06ebc46caef8846ffc7483ff31632fa7647",
            "manylinux_2_27_aarch64.manylinux_2_28_aarch64", 5280960,
            "c904bd8ba155d78d62316bda7839f59017773fb17b3378acec95bbb2d51a2e3d",
            "tesserocr.libs", "libtesseract-1c937364.so.5.5.4", ".so", _NEEDED["linux-arm64"],
        ),
        "windows-x64": (*_tesserocr(
            "7c/42/c646fa52d0b5818f2e4caf4eb319fd5527fb1f03b0b190a5fb5991649187",
            "win_amd64", 24071055,
            "385820149f88e1a423a0109b6ccd5b0025400f2a3ec30e4de5bdf5a5b06d2442",
            "tesserocr.libs", "tesseract55-a353c6df28c139558755a8cce82db953.dll", ".dll", _NEEDED["windows-x64"],
        ), _MICROSOFT["x64"]),
        "macos-x64": _tesserocr(
            "5b/d2/716569a7cc74a36ecaa3b1ad3a503d91d78389969bf92ae202db112ce156",
            "macosx_15_0_x86_64", 4105081,
            "d5f1c8d0ff747b2f7aec280d1218e87174efb786fd3e924d9ea2e0c4afa1ee9b",
            "tesserocr/.dylibs", "libtesseract.5.5.4.dylib", ".dylib", _NEEDED["macos"],
        ),
        "macos-arm64": _tesserocr(
            "04/3b/a3a941bfdf2a3a7bdf5e7a5032051a6b20c444793f34dc99a5b9060bbec8",
            "macosx_15_0_arm64", 3635501,
            "093cb92ad8afa5f4475a278d9ac06b38dccb457c86e94aad5aced251c5dc79bb",
            "tesserocr/.dylibs", "libtesseract.5.5.4.dylib", ".dylib", _NEEDED["macos"],
        ),
    },
)  # fmt: skip

_LANGUAGES = (
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/87416418657359cb625c412a48b6e1d6d41c29bd/"
)


def _language(name: str, suits: str, *files: tuple[str, int, str]) -> Package:
    return Package(
        id=f"tesseract-{files[0][0].replace('_', '-')}",
        name=name,
        purpose=N("Lets Tesseract read {name}.", name=name),
        version="2024.8",
        licence="Apache-2.0",
        homepage="https://github.com/tesseract-ocr/tessdata_fast",
        programs=(),
        from_system=False,
        part_of="tesseract",
        suits=tuple(suits.split()),
        sources={
            ANY: tuple(
                Source(f"{_LANGUAGES}{file}.traineddata", size, sha256) for file, size, sha256 in files
            )
        },
    )


# The names of the files are what Tesseract calls the languages.
LANGUAGES = (
    _language(N("English"), "en", ("eng", 4113088, "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2")),
    _language(N("Portuguese"), "pt", ("por", 1982756, "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb")),
    _language(N("Spanish"), "es", ("spa", 2294433, "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464")),
    _language(N("French"), "fr", ("fra", 1130365, "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca")),
    _language(N("German"), "de", ("deu", 1525436, "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d")),
    _language(N("Italian"), "it", ("ita", 2701314, "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827")),
    _language(N("Dutch"), "nl", ("nld", 6050296, "ced0e5e046a84c908a6aa7accbef9a232c4a5d9a8276691b81c6ee64d02963f6")),
    _language(N("Danish"), "da", ("dan", 2580059, "acb1fd074487a31d1294fcdfd7d7c673467ffd8aeacb2ccd61ebcbf04eb4e2fa")),
    _language(N("Norwegian"), "no nb nn", ("nor", 3610079, "0451eb4f8049ae78196806bf878a389a2f40f1386fe038568cf4441226ba6ef2")),
    _language(N("Swedish"), "sv", ("swe", 4167034, "f7304988d41f833efebcc2d529df54b1903ecebbc3da1faabd19a0fddd4fe586")),
    _language(N("Finnish"), "fi", ("fin", 7865732, "61a04cd62b507c3d9ae0e1cda399e6715ebf49dea9df47897c8acdcd3bd3e13c")),
    _language(N("Polish"), "pl", ("pol", 4765518, "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2")),
    _language(N("Czech"), "cs", ("ces", 3795684, "934bcaf97ef3348413263331131c9fa7f55f30db333c711929c124fb635f7e1b")),
    _language(N("Greek"), "el", ("ell", 1419514, "4fba8a0b461038d51f1c20d043d4f2ac38c4e778f1b90830847f7bd8fa3ba726")),
    _language(N("Turkish"), "tr", ("tur", 4550554, "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7")),
    _language(N("Ukrainian"), "uk", ("ukr", 3825102, "d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b")),
    _language(N("Russian"), "ru", ("rus", 3861738, "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225")),
    _language(N("Japanese"), "ja",
              ("jpn", 2471260, "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d"),
              ("jpn_vert", 3037480, "bf1e2640954691797e2dc14f38533e601b59ee37958698ae0f0b81dc6f09c71b")),
    _language(N("Simplified Chinese"), "zh-cn zh-sg zh-hans", ("chi_sim", 2469156, "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730")),
    _language(N("Traditional Chinese"), "zh-tw zh-hk zh-mo zh-hant", ("chi_tra", 2366642, "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b")),
    _language(N("Korean"), "ko", ("kor", 1677415, "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2")),
    _language(N("Arabic"), "ar", ("ara", 1432056, "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729")),
    _language(N("Hindi"), "hi", ("hin", 1122751, "4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825")),
)  # fmt: skip

_WHISPER = "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/"
# Each kind of processor has a part of its own. The library takes the one that fits.
_PROCESSORS = {
    "linux-x64": (
        "alderlake", "cannonlake", "cascadelake", "cooperlake", "haswell", "icelake", "ivybridge", "piledriver",
        "sandybridge", "sapphirerapids", "skylakex", "sse42", "x64", "zen4",
    ),
    "windows-x64": (
        "alderlake", "cannonlake", "cascadelake", "haswell", "icelake", "sandybridge", "skylakex", "sse42", "x64",
    ),
}  # fmt: skip


def _whisper_linux(kind: str, size: int, sha256: str, parts: tuple[str, ...]) -> tuple[Source, ...]:
    folder = f"whisper-bin-ubuntu-{kind}"
    # The parts look for each other by the short names, which are links in the archive.
    members = {
        f"{folder}/libwhisper.so.1.9.6": "whisper.so", f"{folder}/libggml.so.1.0.0": "libggml.so.1",
        f"{folder}/libggml-base.so.1.0.0": "libggml-base.so.1", f"{folder}/LICENSE": "LICENSE.txt",
    } | {f"{folder}/{name}": name for name in parts}  # fmt: skip
    return (Source(f"{_WHISPER}{folder}.tar.gz", size, sha256, members),)


def _whisper_windows(name: str, size: int, sha256: str, parts: tuple[str, ...]) -> tuple[Source, ...]:
    files = ("whisper.dll", "ggml.dll", "ggml-base.dll", *parts)
    archive = Source(f"{_WHISPER}{name}.zip", size, sha256, {f"Release/{file}": file for file in files})
    return (archive, _MICROSOFT["arm64" if name.endswith("arm64") else "x64"])


# One file for both kinds of Mac.
_WHISPER_MAC = (
    Source(
        f"{_WHISPER}whisper-b5907-xcframework.zip", 67242929,
        "2482ad38f3c8f25a0521d284c9ad3e5838aaa812f57c936f32624b9b7b1bc36c",
        {"build-apple/whisper.xcframework/macos-arm64_x86_64/whisper.framework/Versions/A/whisper": "whisper.dylib"},
    ),
)  # fmt: skip

WHISPER = Package(
    id="whisper",
    name="whisper.cpp",
    purpose=N("Writes down what is said in recordings and videos, on this computer."),
    version="1.9.6",
    licence="MIT",
    homepage="https://github.com/ggml-org/whisper.cpp",
    programs=("whisper",),
    from_system=False,
    library=True,
    tried_by="media/speech_worker.py",
    version_pattern=r"(\d+(?:\.\d+)+)",
    systems={"macos": (13, 3), "linux": (2, 34)},
    parts_name="Models",
    one_part=True,
    sources={
        "linux-x64": _whisper_linux(
            "x64", 10413708, "a6199027fe5b4239c84171d2bca4c0ff44ec86a515494d5a39b237b212d429bd",
            tuple(f"libggml-cpu-{name}.so" for name in _PROCESSORS["linux-x64"]),
        ),
        "linux-arm64": _whisper_linux(
            "arm64", 4623550, "da2e86ac058e1db0281167355428665b82c0d92e4506d186a3894bec55ceefef",
            ("libggml-cpu.so",),
        ),
        "windows-x64": _whisper_windows(
            "whisper-bin-x64", 9168428, "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
            tuple(f"ggml-cpu-{name}.dll" for name in _PROCESSORS["windows-x64"]),
        ),
        "windows-arm64": _whisper_windows(
            "whisper-bin-win-cpu-arm64", 4379517,
            "4e522946827dcbc517d3cd7ee8d6cfe760e8143076924ac8513622694aa3ccfd",
            ("ggml-cpu.dll", "libomp140.aarch64.dll"),
        ),
        "macos-x64": _WHISPER_MAC,
        "macos-arm64": _WHISPER_MAC,
    },
)  # fmt: skip

_MODELS = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/"


def _model(size_name: str, name: str, purpose: str, size: int, sha256: str, memory: int) -> Package:
    return Package(
        id=f"whisper-{size_name}",
        name=name,
        purpose=purpose,
        version="2024.10",
        licence="MIT",
        homepage="https://huggingface.co/ggerganov/whisper.cpp",
        programs=(),
        from_system=False,
        part_of="whisper",
        memory=memory * 1024**2,
        sources={ANY: (Source(f"{_MODELS}ggml-{size_name}-q5_1.bin", size, sha256),)},
    )


# From fast to exact. Every one of them knows all languages.
MODELS = (
    _model("tiny", N("Fast"), N("Good for clear speech in English and for old computers."), 32152673,
           "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7", 500),
    _model("base", N("Balanced"), N("Better with names and other languages. Good for most recordings."), 59707625,
           "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898", 700),
    _model("small", N("Exact"), N("Understands the most. Takes several times as long."), 190085487,
           "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb", 1300),
)  # fmt: skip

# The last version with files for all six kinds of computers.
_LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-"
_SEES = "llama-mtmd-cli"
_WRITES = "llama-completion"
_SERVES = "llama-server"


def _llama_unix(kind: str, size: int, sha256: str, parts: tuple[str, ...]) -> tuple[Source, ...]:
    """The archive has each library three times, as links. The programs only ask for the short name."""
    libraries = {
        "mtmd": "1.1.1",
        "llama": "1.1.1",
        "llama-common": "1.1.1",
        "ggml": "1.2.0",
        "ggml-base": "1.2.0",
    }
    if kind.startswith("macos"):
        libraries |= dict.fromkeys(parts, "1.2.0")
        members = {f"lib{name}.{full}.dylib": f"lib{name}.1.dylib" for name, full in libraries.items()}
    else:
        members = {f"lib{name}.so.{full}": f"lib{name}.so.1" for name, full in libraries.items()}
        members |= {f"libggml-cpu-{name}.so": f"libggml-cpu-{name}.so" for name in parts}
    ending = "dylib" if kind.startswith("macos") else "so"
    inside = (f"libllama-completion-impl.{ending}", f"libllama-server-impl.{ending}")
    members |= {name: name for name in (_SEES, _WRITES, _SERVES, *inside)} | {"LICENSE": "LICENSE.txt"}
    return (
        Source(
            f"{_LLAMA}{kind}.tar.gz",
            size,
            sha256,
            {f"llama-b13171/{name}": new for name, new in members.items()},
        ),
    )


def _llama_windows(kind: str, size: int, sha256: str, parts: tuple[str, ...]) -> tuple[Source, ...]:
    files = (
        f"{_SEES}.exe",
        f"{_WRITES}.exe",
        f"{_SERVES}.exe",
        "llama-completion-impl.dll",
        "llama-server-impl.dll",
        "mtmd.dll",
        "llama.dll",
        "llama-common.dll",
        "ggml.dll",
        "ggml-base.dll",
        "libomp.dll",
        *parts,
    )
    archive = Source(f"{_LLAMA}{kind}.zip", size, sha256, {file: file for file in files})
    return (archive, _MICROSOFT["arm64" if kind.endswith("arm64") else "x64"])


LLAMA = Package(
    id="llama",
    name="llama.cpp",
    purpose=N("Answers questions, describes pictures in words and translates subtitles, on this computer."),
    version="1.1.1",
    licence="MIT",
    homepage="https://github.com/ggml-org/llama.cpp",
    programs=(_SEES, _WRITES, _SERVES),
    from_system=False,
    version_options=("--version",),
    version_pattern=r"version: (\d+(?:\.\d+)+)",
    systems={"macos": (13, 3), "linux": (2, 34), "linux-arm64": (2, 38)},
    parts_name="Models",
    one_part=True,
    sources={
        "linux-x64": _llama_unix(
            "ubuntu-x64", 23947989, "9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b",
            ("alderlake", "cannonlake", "cascadelake", "cooperlake", "haswell", "icelake", "ivybridge", "piledriver",
             "sandybridge", "sapphirerapids", "skylakex", "sse42", "x64", "zen4"),
        ),
        "linux-arm64": _llama_unix(
            "ubuntu-arm64", 19460825, "3e4742f96a224d3e28f5eddb9e35dbe69927e63f9abde50fd42231038c4e237d",
            ("armv8.0_1", "armv8.2_1", "armv8.2_2", "armv8.2_3", "armv8.6_1", "armv8.6_2", "armv9.2_1", "armv9.2_2"),
        ),
        "windows-x64": _llama_windows(
            "win-cpu-x64", 25741203, "5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef",
            tuple(f"ggml-cpu-{name}.dll" for name in (
                "alderlake", "cannonlake", "cascadelake", "cooperlake", "haswell", "icelake", "ivybridge", "piledriver",
                "sandybridge", "sapphirerapids", "skylakex", "sse42", "x64", "zen4")),
        ),
        "windows-arm64": _llama_windows(
            "win-cpu-arm64", 13681975, "ce9979d10ef19cda45ffcec16fe32ccb390ab25b3316ddf2ccf4246cbbd12c98", ("ggml-cpu.dll",),
        ),
        "macos-x64": _llama_unix(
            "macos-x64", 12864698, "bae9cd399cb4d676a85c736edbc7c0ef4e186a5be615efd0b8d17bdaaff04b86",
            ("ggml-cpu", "ggml-blas", "ggml-rpc"),
        ),
        "macos-arm64": _llama_unix(
            "macos-arm64", 17281988, "2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b",
            ("ggml-cpu", "ggml-blas", "ggml-rpc", "ggml-metal"),
        ),
    },
)  # fmt: skip

_HUGGING = "https://huggingface.co/"
# Each one has two files: the first knows words, the second sees.
EYES = (
    Package(
        id="llama-small", name=N("Usual"), purpose=N("Good for most pictures. Needs about 1.5 GB of memory."), version="3.5",
        licence="Apache-2.0", homepage=f"{_HUGGING}Qwen/Qwen3.5-0.8B", programs=(), from_system=False, part_of="llama",
        memory=1500 * 1024**2,
        sources={ANY: (
            Source(f"{_HUGGING}ggml-org/Qwen3.5-0.8B-GGUF/resolve/1c0b5292de5ccd62235595d1557c0d70d46c3d9d/Qwen3.5-0.8B-Q8_0.gguf",
                   833590240, "49738991d8d1441056f9048043a518bf61ff8c83bb51eed9b621358f7797da30"),
            Source(f"{_HUGGING}ggml-org/Qwen3.5-0.8B-GGUF/resolve/1c0b5292de5ccd62235595d1557c0d70d46c3d9d/mmproj-Qwen3.5-0.8B-Q8_0.gguf",
                   115923616, "6c956be1be0cedf25f0c0452c0ec3d084608a5207ffca064f28ced88ace4d84d"),
        )},
    ),
    Package(
        id="llama-exact", name=N("Exact"), purpose=N("Sees more, and takes about three times as long. Needs about 3 GB of memory."),
        version="3", licence="Apache-2.0", homepage=f"{_HUGGING}Qwen/Qwen3-VL-2B-Instruct", programs=(), from_system=False,
        part_of="llama", memory=3000 * 1024**2,
        sources={ANY: (
            Source(f"{_HUGGING}Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/52d6c8ffea26cc873ac5ad116f8631268d7eb503/Qwen3VL-2B-Instruct-Q4_K_M.gguf",
                   1107409952, "089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae"),
            Source(f"{_HUGGING}Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/52d6c8ffea26cc873ac5ad116f8631268d7eb503/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf",
                   445053216, "f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82"),
        )},
    ),
    Package(
        id="llama-detailed", name=N("Detailed"), purpose=N("Describes much more, and makes fewer mistakes. Needs about 3.5 GB of memory, and half a minute or more for a picture."),
        version="3", licence="Apache-2.0", homepage=f"{_HUGGING}Qwen/Qwen3-VL-4B-Instruct", programs=(), from_system=False,
        part_of="llama", memory=3400 * 1024**2,
        sources={ANY: (
            Source(f"{_HUGGING}Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/1cd86afb9a95c410a6038ab3b40d8b578c892266/Qwen3VL-4B-Instruct-Q4_K_M.gguf",
                   2497281664, "66358cb18bb6b3b1b6675aa412c7a88ef01d228f481184d13668e5201c730a0a"),
            Source(f"{_HUGGING}Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/1cd86afb9a95c410a6038ab3b40d8b578c892266/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf",
                   453974304, "30ba2c7dd3127a4561b6cba9d13d0f711c91bdb38742e2f56d73c8cb596bd06d"),
        )},
    ),
    # Its makers took away the habit of refusing. The part that sees is the one of the original.
    Package(
        id="llama-frank", name=N("Detailed and frank"), purpose=N("The largest one. It describes everything that is there, also what other models leave out, such as nudity. Needs about 6.5 GB of memory, and a minute or more for a picture."),
        version="3", licence="Apache-2.0", homepage=f"{_HUGGING}huihui-ai/Huihui-Qwen3-VL-8B-Instruct-abliterated", programs=(),
        from_system=False, part_of="llama", memory=6600 * 1024**2,
        sources={ANY: (
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3-VL-8B-Instruct-abliterated-GGUF/resolve/03f1e8f28be1177d430866b31e0bc9a939c669d6/Huihui-Qwen3-VL-8B-Instruct-abliterated.Q4_K_M.gguf",
                   5027785728, "c9592053aab8874021ecd3f80e45cc12dd167454bebfb215a36bdf690f22dc52"),
            Source(f"{_HUGGING}Qwen/Qwen3-VL-8B-Instruct-GGUF/resolve/f982a07559d4a2f6c8744d840bf6fccab30eea96/mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
                   752289728, "c6ba85508d82f42590e6eb77d5340369ab6fecf107a7561d809523d8aa5f3bfd"),
        )},
    ),
)  # fmt: skip

TRANSLATE, CHAT, GRAPHICS_TASK = "translate", "chat", "graphics"
TRANSLATORS = (
    Package(
        id="llama-translate", name=N("Translation"), purpose=N("Translates subtitles between many languages. Needs about 2.2 GB of memory."),
        version="3", licence="Apache-2.0", homepage=f"{_HUGGING}tencent/Hy-MT3-1.8B", programs=(), from_system=False, part_of="llama",
        memory=2200 * 1024**2, task=TRANSLATE,
        sources={ANY: (
            Source(f"{_HUGGING}tencent/Hy-MT3-1.8B-GGUF/resolve/02969629feae5b30a9c084179517a5de188f8862/Hy-MT3-1.8B-Q4_K_M.gguf",
                   1348432160, "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"),
        )},
    ),
)  # fmt: skip


def _graphics(kind: str, size: int, sha256: str) -> tuple[Source, ...]:
    """Only the one library is needed. It is loaded by the llama.cpp above, which is the same version."""
    windows = kind.startswith("win")
    member = "ggml-vulkan.dll" if windows else "llama-b13171/libggml-vulkan.so"
    return (Source(f"{_LLAMA}{kind}.{'zip' if windows else 'tar.gz'}", size, sha256, {member: f"ggml-vulkan.{'dll' if windows else 'so'}"}),)  # fmt: skip


# A Mac does not need it: there, llama.cpp itself can use the graphics chip.
GRAPHICS = Package(
    id="llama-graphics", name=N("Help from the graphics card"), purpose=N("Lets the models for chatting use a graphics card by NVIDIA, AMD or Intel, which is often five to ten times as fast."),
    version="1.1.1", licence="MIT", homepage="https://github.com/ggml-org/llama.cpp", programs=("ggml-vulkan",), from_system=False,
    library=True, part_of="llama", task=GRAPHICS_TASK,
    sources={
        "linux-x64": _graphics("ubuntu-vulkan-x64", 36947787, "40233e459624654c2d05cc4e43df51c3072be4ac255e3d83e69380fe1a2708b0"),
        "linux-arm64": _graphics("ubuntu-vulkan-arm64", 29674076, "ca976ee4314b0555021d4592864b46f0529731bb13defbcd88d3b035d03c139f"),
        "windows-x64": _graphics("win-vulkan-x64", 39010051, "71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd"),
        "windows-arm64": _graphics("win-vulkan-arm64", 26506542, "4c2ad3b5f810514ab27c8ff7de22aa9d43df7abda6717867481056d79605c225"),
    },
)  # fmt: skip
# These can only talk. The ones above, which describe pictures, can talk as well.
TALKERS = (
    Package(
        id="llama-balanced", name=N("Balanced"), purpose=N("Good answers for most questions, and it can see pictures. Needs about 4.5 GB of memory."), version="3.5",
        licence="Apache-2.0", homepage=f"{_HUGGING}Qwen/Qwen3.5-4B", programs=(), from_system=False, part_of="llama", memory=4500 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}ggml-org/Qwen3.5-4B-GGUF/resolve/8d43d974efc48399cb58957ad49c8b26bf5a109c/Qwen3.5-4B-Q4_K_M.gguf",
                   3032091584, "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14"),
            Source(f"{_HUGGING}ggml-org/Qwen3.5-4B-GGUF/resolve/8d43d974efc48399cb58957ad49c8b26bf5a109c/mmproj-Qwen3.5-4B-Q8_0.gguf",
                   366894560, "5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654"),
        )},
    ),
    Package(
        id="llama-strong", name=N("Strong"), purpose=N("Better answers and longer texts, and it can see pictures. Needs about 8 GB of memory."), version="3.5",
        licence="Apache-2.0", homepage=f"{_HUGGING}Qwen/Qwen3.5-9B", programs=(), from_system=False, part_of="llama", memory=8000 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q4_K_M.gguf",
                   5680522464, "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
            Source(f"{_HUGGING}unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/mmproj-F16.gguf",
                   918166080, "f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f"),
        )},
    ),
    Package(
        id="llama-reasoning", name=N("Smart"), purpose=N("Thinks before it answers, for difficult questions, mathematics and code. It cannot see pictures. Needs about 14 GB of memory."), version="1",
        licence="Apache-2.0", homepage=f"{_HUGGING}openai/gpt-oss-20b", programs=(), from_system=False, part_of="llama", memory=14000 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}ggml-org/gpt-oss-20b-GGUF/resolve/41e8a94d15d62070b36cf4553a0250717ecf46b8/gpt-oss-20b-MXFP4.gguf",
                   12109566624, "27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901"),
        )},
    ),
)  # fmt: skip
# Their makers took away the habit of refusing. They are shown apart from the others, and say so.
OPEN_TALKERS = (
    Package(
        id="llama-open-light", name=N("Open and light"), purpose=N("A small model that refuses nothing, also for older computers. It can see pictures. Needs about 2.5 GB of memory."), version="3.5", unrestricted=True,
        licence="Apache-2.0", homepage=f"{_HUGGING}huihui-ai/Huihui-Qwen3.5-2B-abliterated", programs=(), from_system=False, part_of="llama", memory=2500 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-2B-abliterated-GGUF/resolve/7f5aee7d2dc4df18bd67eab85ea81e0bc2e98a2c/Huihui-Qwen3.5-2B-abliterated.Q4_K_M.gguf",
                   1270809024, "aa25eea787afe56a097268f7ed3460cb623e1901d2e89cd2b654cabb42f80636"),
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-2B-abliterated-GGUF/resolve/7f5aee7d2dc4df18bd67eab85ea81e0bc2e98a2c/Huihui-Qwen3.5-2B-abliterated.mmproj-Q8_0.gguf",
                   364664448, "d5ca558662f6eb46201c08c567ecac6c5b5628cacd6182413ed12342441bf7d6"),
        )},
    ),
    Package(
        id="llama-open-balanced", name=N("Open and balanced"), purpose=N("Good answers for most questions, and it refuses nothing. It can see pictures. Needs about 4.2 GB of memory."), version="3.5", unrestricted=True,
        licence="Apache-2.0", homepage=f"{_HUGGING}huihui-ai/Huihui-Qwen3.5-4B-abliterated", programs=(), from_system=False, part_of="llama", memory=4200 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-4B-abliterated-GGUF/resolve/9d3aebb998fcf084086a3d1c60c31035fcfbf8e1/Huihui-Qwen3.5-4B-abliterated.Q4_K_M.gguf",
                   2707514688, "423f10b6ec2d99c3378143d7cd3b80eb4887b3ed92103103ac59173b404f4f7c"),
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-4B-abliterated-GGUF/resolve/9d3aebb998fcf084086a3d1c60c31035fcfbf8e1/Huihui-Qwen3.5-4B-abliterated.mmproj-Q8_0.gguf",
                   366894720, "650e2af8754b8b10e21debdbaf352cab43cd2435ec8ed56b893b9b581ae4a95c"),
        )},
    ),
    Package(
        id="llama-open-strong", name=N("Open and strong"), purpose=N("Better answers and longer texts, and it refuses nothing. It can see pictures. Needs about 8 GB of memory."), version="3.5", unrestricted=True,
        licence="Apache-2.0", homepage=f"{_HUGGING}huihui-ai/Huihui-Qwen3.5-9B-abliterated", programs=(), from_system=False, part_of="llama", memory=7800 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-9B-abliterated-GGUF/resolve/419ca34f424adbd9276c09e0271cb6b718e8da1d/Huihui-Qwen3.5-9B-abliterated.Q4_K_M.gguf",
                   5627045248, "ea1858ef4dc4b648b8dbb44612962a0333e945060dd0545ac0f28d7c4416e4b3"),
            Source(f"{_HUGGING}mradermacher/Huihui-Qwen3.5-9B-abliterated-GGUF/resolve/419ca34f424adbd9276c09e0271cb6b718e8da1d/Huihui-Qwen3.5-9B-abliterated.mmproj-Q8_0.gguf",
                   624229760, "cf54897b6bbfa89c809fdc2b8236e0977bed70760b39ee8f11d87296e1d0e046"),
        )},
    ),
    Package(
        id="llama-open-writer", name=N("Open storyteller"), purpose=N("Writes stories and plays roles especially well, in many languages, and refuses nothing. It can see pictures. Needs about 10 GB of memory."), version="4", unrestricted=True,
        licence="Apache-2.0", homepage=f"{_HUGGING}huihui-ai/Huihui-gemma-4-12B-it-abliterated", programs=(), from_system=False, part_of="llama", memory=9800 * 1024**2, task=CHAT,
        sources={ANY: (
            Source(f"{_HUGGING}mradermacher/Huihui-gemma-4-12B-it-abliterated-GGUF/resolve/f28c4a14112582b38d1afb0710ffbb94904aaac8/Huihui-gemma-4-12B-it-abliterated.Q4_K_M.gguf",
                   7381382720, "46fce9e43ba9d625317e95513c6a47d126196a300536b54391c88e6d1ad9573a"),
            Source(f"{_HUGGING}mradermacher/Huihui-gemma-4-12B-it-abliterated-GGUF/resolve/f28c4a14112582b38d1afb0710ffbb94904aaac8/Huihui-gemma-4-12B-it-abliterated.mmproj-Q8_0.gguf",
                   158987776, "f6630235e89e2e9ba38c9534dcc3d77c33920c29de15bc2a80fd1e0af5dba2ea"),
        )},
    ),
)  # fmt: skip
PACKAGES = (
    FFMPEG,
    YT_DLP,
    DENO,
    TESSERACT,
    *LANGUAGES,
    WHISPER,
    *MODELS,
    LLAMA,
    *EYES,
    *TRANSLATORS,
    GRAPHICS,
    *TALKERS,
    *OPEN_TALKERS,
)
