# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The voices that Veil can set up, and the program that speaks with them.

sherpa-onnx speaks with two families of models. Kokoro is one model with many natural voices. Each voice of Piper is a small model of
its own, which is fast on every computer. Only voices whose recordings and whose training are free are listed here, see
THIRD_PARTY_NOTICES.md. Version 2 of sherpa-onnx does not know any more how words are pronounced, so Veil keeps the last one that does.
"""

from __future__ import annotations

from dataclasses import dataclass

from veil.core.i18n import N
from veil.core.packages import ANY, Package, Source

LIBRARY = "speech"
RULES = "espeak-ng-data"  # How words are pronounced: a folder next to the library.
KOKORO = "speech-kokoro"
_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
_PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/8d2c956a41f53fda9e69322732b123196795ab29/"
_SPOKEN = (
    "phondata", "phondata-manifest", "phonindex", "phontab", "intonations", "en_dict", "es_dict", "pt_dict", "fr_dict", "it_dict", "hi_dict",
    "lang/gmw/en", "lang/gmw/en-US", "lang/gmw/en-GB-x-rp", "lang/roa/es", "lang/roa/es-419", "lang/roa/pt", "lang/roa/pt-BR", "lang/roa/fr",
    "lang/roa/it", "lang/inc/hi",
)  # fmt: skip
_WORDS = Source(
    f"{_SHERPA}tts-models/espeak-ng-data.zip", 9037020, "bc4525eafe31b4e3f5e43aea495f3169e97dd2544f1bbfe95514ce8a61baee39",
    {f"{RULES}/{name}": f"{RULES}/{name}" for name in _SPOKEN},
)  # fmt: skip


def _library(
    kind: str, size: int, sha256: str, runtime: str, library: str, ending: str
) -> tuple[Source, ...]:
    folder = f"sherpa-onnx-v1.13.8-{kind}"
    members = {f"{folder}/lib/{runtime}": runtime, f"{folder}/lib/{library}": f"speech{ending}"}
    return (Source(f"{_SHERPA}v1.13.8/{folder}.tar.bz2", size, sha256, members), _WORDS)


_MAC = _library("osx-universal2-shared-lib", 18819320, "c1cca5b4a1867543e27d42fbea513983e73f629d0aa53b43b51555a71d2108d9",
                "libonnxruntime.dylib", "libsherpa-onnx-c-api.dylib", ".dylib")  # fmt: skip

SPEECH = Package(
    id=LIBRARY,
    name="sherpa-onnx",
    purpose=N("Reads texts aloud with natural voices, on this computer."),
    version="1.13.8",
    licence="Apache-2.0, GPL-3.0-or-later",
    homepage="https://github.com/k2-fsa/sherpa-onnx",
    programs=("speech",),
    from_system=False,
    library=True,
    tried_by="media/voice_worker.py",
    version_pattern=r"(\d+(?:\.\d+)+)",
    systems={"macos": (11,), "linux": (2, 17)},
    parts_name="Voices",
    sources={
        "linux-x64": _library("linux-x64-shared-lib", 9816899, "3892d184be41027e18165e67f549cd4e4cdd8dcd73ac5579e97afd55e14e30b6",
                              "libonnxruntime.so", "libsherpa-onnx-c-api.so", ".so"),
        "linux-arm64": _library("linux-aarch64-shared-cpu-lib", 12595068, "fb98b80628a383909bf83626daca2e0d0ffc93bf1f7d222eaaa4282b388f072f",
                                "libonnxruntime.so", "libsherpa-onnx-c-api.so", ".so"),
        "windows-x64": _library("win-x64-shared-MT-Release-lib", 8032957, "b8eedf41bd6d3779218887b48367bb7a3ece5aaa7667f01f69ee823a12b0a9e7",
                                "onnxruntime.dll", "sherpa-onnx-c-api.dll", ".dll"),
        "windows-arm64": _library("win-arm64-shared-MT-Release-lib", 7622849, "22cd2b2b5e35c1132abc74a91ee77f683645437382617af6a4bd5818b9c509f4",
                                  "onnxruntime.dll", "sherpa-onnx-c-api.dll", ".dll"),
        "macos-x64": _MAC,
        "macos-arm64": _MAC,
    },
)  # fmt: skip

_KOKORO_FOLDER = "kokoro-multi-lang-v1_0"
NATURAL = Package(
    id=KOKORO,
    name=N("Natural voices (Kokoro)"),
    purpose=N("40 expressive voices for English, Spanish, Portuguese, French, Italian and Hindi. They need a computer of the last years."),
    version="1.0",
    licence="Apache-2.0",
    homepage="https://huggingface.co/hexgrad/Kokoro-82M",
    programs=(),
    from_system=False,
    part_of=LIBRARY,
    suits=("en", "es", "pt", "fr", "it", "hi"),
    memory=900 * 1024**2,
    sources={ANY: (Source(
        f"{_SHERPA}tts-models/{_KOKORO_FOLDER}.tar.bz2", 349894751, "554078e536e7f426be00f3bda601307dbc26b3baa3607af962abe61fe167c25c",
        {f"{_KOKORO_FOLDER}/{name}": name for name in ("model.onnx", "voices.bin", "tokens.txt", "lexicon-us-en.txt", "lexicon-gb-en.txt", "LICENSE")},
    ),)},
)  # fmt: skip


def _piper(key: str, name: str, purpose: str, place: str, licence: str, size: int, sha256: str, about: tuple[int, str]) -> Package:  # fmt: skip
    return Package(
        id=f"speech-{key}", name=name, purpose=purpose, version="2026.08", licence=licence, homepage="https://huggingface.co/rhasspy/piper-voices",
        programs=(), from_system=False, part_of=LIBRARY, memory=350 * 1024**2,
        sources={ANY: (Source(f"{_PIPER}{place}.onnx", size, sha256), Source(f"{_PIPER}{place}.onnx.json", *about))},
    )  # fmt: skip


_FAST_ENGLISH = N("A fast voice for English. It is good for old computers.")
_FAST_SPANISH = N("A fast voice for Spanish. It is good for old computers.")
FAST = (
    _piper("kristin", "Kristin (Piper)", _FAST_ENGLISH, "en/en_US/kristin/medium/en_US-kristin-medium", "Public domain", 63531379,
           "5849957f929cbf720c258f8458692d6103fff2f0e3d3b19c8259474bb06a18d4", (4968, "5681426d4aead22195de70531eeeeddb46493cfaffc5764b2ea3db73428b651c")),
    _piper("john", "John (Piper)", _FAST_ENGLISH, "en/en_US/john/medium/en_US-john-medium", "Public domain", 63531379,
           "789c6c875726e627ddee93d51d8727859abe9c091c3d141591f4b83c2072e988", (4965, "af60f177b6b550f3d7a302720c0fb89e7f94a82b5dca464775ef63b1c69ba09a")),
    _piper("cori", "Cori (Piper)", _FAST_ENGLISH, "en/en_GB/cori/high/en_GB-cori-high", "Public domain", 114219352,
           "470b4dd634c98f8a4850d7626ffc3dfc90774628eeef6605a6dd8f88f30a5903", (4963, "9e7fb5b5671612c22f3c81cbe46c1ae87b031a4632bcb509e499dad6f1e2adec")),
    _piper("claude", "Claude (Piper)", _FAST_SPANISH, "es/es_MX/claude/high/es_MX-claude-high", "Apache-2.0", 63122309,
           "3ef40a71ea63852cd8ab7e6fa7d2ecdcfa67a0b47c9c48e3f10e02ee02083ea0", (4963, "1afc81f703c0e4cb3b4d7c0dca096b8b54a98806807f0170cf5eb5557723c12d")),
    _piper("davefx", "Dave (Piper)", _FAST_SPANISH, "es/es_ES/davefx/medium/es_ES-davefx-medium", "CC0-1.0", 63221984,
           "d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07", (6175, "7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256")),
)  # fmt: skip
PACKAGES = (SPEECH, NATURAL, *FAST)


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    language: str  # Such as "pt-BR".
    gender: str  # "female" or "male".
    pack: str
    number: int = 0  # Its place in the model.


_LANGUAGES = {"a": "en-US", "b": "en-GB", "e": "es", "f": "fr", "h": "hi", "i": "it", "p": "pt-BR"}
# What the model calls them, with their places. Those for Japanese and Mandarin leave out sounds with this program, so they are missing here.
_KOKORO_VOICES = (
    "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky",
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx", "am_puck", "am_santa", "bf_alice", "bf_emma",
    "bf_isabella", "bf_lily", "bm_daniel", "bm_fable", "bm_george", "bm_lewis", "ef_dora", "em_alex", "ff_siwis", "hf_alpha", "hf_beta",
    "hm_omega", "hm_psi", "if_sara", "im_nicola", "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo", "pf_dora", "pm_alex",
    "pm_santa",
)  # fmt: skip
VOICES = (
    *(
        Voice(f"kokoro-{name}", name[3:].title(), _LANGUAGES[name[0]], "female" if name[1] == "f" else "male", KOKORO, number)
        for number, name in enumerate(_KOKORO_VOICES) if name[0] in _LANGUAGES
    ),
    Voice("piper-kristin", "Kristin", "en-US", "female", "speech-kristin"),
    Voice("piper-john", "John", "en-US", "male", "speech-john"),
    Voice("piper-cori", "Cori", "en-GB", "female", "speech-cori"),
    Voice("piper-claude", "Claude", "es-MX", "female", "speech-claude"),
    Voice("piper-davefx", "Dave", "es-ES", "male", "speech-davefx"),
)  # fmt: skip
# What the library calls the languages (for British English, only the list of words differs), and the list of words that Kokoro has for some of them.
SAID_AS = {
    "en-US": "en-us",
    "en-GB": "en",
    "es": "es",
    "fr": "fr",
    "hi": "hi",
    "it": "it",
    "pt-BR": "pt-br",
}
LEXICONS = {"en-US": "lexicon-us-en.txt", "en-GB": "lexicon-gb-en.txt"}
