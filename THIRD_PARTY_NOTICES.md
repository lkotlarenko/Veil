# Third-party notices

Veil is licensed under [AGPL-3.0-or-later](LICENSE). This file lists everything
in the repository that comes from someone else.

## Included in Veil

### Lucide 1.95.0

Licence: ISC, and MIT for the icons of Feather

Used for: All icons of Veil

All icons of the page come from [Lucide](https://lucide.dev). They are in
`src/veil/web/static/kit/icons.js`. Some of them were made for the Feather project,
which has its own licence below.

```text
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

Icons derived from Feather:

```text
The MIT License (MIT)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### parse5 8.1.1 and entities 9.0.0

Licence: MIT and BSD-2-Clause

Used for: Reading web pages for extensions of Folio

Extensions of Folio read web pages with [parse5](https://github.com/inikulin/parse5), which
uses [entities](https://github.com/fb55/entities). Both are in the one file
`src/veil/addons/folio/host/parse5.js` (305 KB), which only runs in the locked-in process for
extensions. Python's own parser reads broken pages differently from a browser, and the
extensions expect what a browser sees. The file was made from the packages on npm with
esbuild 0.28.2 (`--bundle --format=esm --target=es2022 --charset=utf8 --legal-comments=none`):

- parse5: `sha512-EcR/6WDcU7b2N3vQSxKALCk9lXGtUMQxXio008OEMBE0kavu/7JLfBEeFPzi43nMqVDSbEn3QCK+BMCc9zO//w==`
- entities: `sha512-oJFNDJg3kTPwAD1cNn2+WmUq4wFoo09npc3Ydf1D7ED4smRiWrsKnaLxykrTWgyGEcusc87P5dxlAleol9kpkg==`

parse5:

```text
Copyright (c) 2013-2019 Ivan Nikulin (ifaaan@gmail.com, https://github.com/inikulin)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

entities:

```text
Copyright (c) Felix Böhm
All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

THIS IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS,
EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### The interface of Aidoku extensions

Licence: MIT

Used for: The names and numbers that extensions of Folio use

Folio runs extensions that were written for the app [Aidoku](https://github.com/Aidoku/Aidoku).
Veil contains no code and no extensions of that project. The names and numbers of the
interface come from its public library for extension authors,
[aidoku-rs](https://github.com/Aidoku/aidoku-rs) (MIT). Its branch `legacy` describes the older
interface, which extensions in lists for Rakuyomi use.

### The strokes of KanjiVG, release of 2026-07-14

Licence: CC BY-SA 4.0

Used for: How each character of Kana is written

Kana shows how each character is written. The strokes in `src/veil/addons/kana/ui/strokes.js` are an excerpt of
[KanjiVG](https://kanjivg.tagaini.net), Copyright (C) 2009-2013 Ulrich Apel, which is shared under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Changed for Veil: only hiragana and katakana, only the paths of
the strokes, and numbers with one digit after the point.

The excerpt is shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), as section 4(b) of the
older version allows. Creative Commons lists the GPL 3.0 as compatible with it, and so it can be a part of Veil under the AGPL
3.0. The same applies to the pictures of strokes on cards that Kana makes. The material comes without any
warranty.

The memory aids, the explanations, the list of words and the whole learning path in Kana, with its lessons, sentences and short texts, were written for Veil. So were the texts from which Compress in Text knows
usual words.

## Added to the installers

The installers contain the [runtime packages](#runtime-packages) and the parts below. The folder
`licences` next to the program holds the full licence texts.

| Part | Licence | In | Why |
|---|---|---|---|
| [Python 3.14](https://www.python.org) with OpenSSL, SQLite, zlib, libffi and others | PSF-2.0. The parts: Apache-2.0, public domain, Zlib, MIT | all | Runs Veil |
| [PyInstaller](https://pyinstaller.org) start program | GPL-2.0-or-later with an exception for every licence | all | Starts Python |
| [Inno Setup 6](https://jrsoftware.org/isinfo.php) setup and uninstall program | Inno Setup License | Windows | Installs and removes Veil |
| [AppImage runtime 20251108](https://github.com/AppImage/type2-runtime) with squashfuse, libfuse, zstd, zlib and musl | MIT. The parts: BSD-2-Clause, LGPL-2.1, BSD-3-Clause, Zlib, MIT | AppImage | Opens the AppImage. `scripts/build_installer.py` compares its SHA-256 |

### FSRS 6

Licence: MIT

Used for: The formulas that decide when a card comes back

`src/veil/addons/cards/fsrs.py` is written for Veil. Its formulas and the 21 standard weights come from the
[Open Spaced Repetition](https://github.com/open-spaced-repetition) project, whose Python library has this licence:

```text
MIT License

Copyright (c) 2022 Open Spaced Repetition

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Veil contains no code of Anki. It only reads and writes the files of Anki. Anki is a trademark of its owner,
and Veil has no connection to it.

## Not included

- **Runtime packages:** see the table. They are part of the installers, but not of the repository or
  its source archive. A copy that runs from source downloads them at the first start.
- **Fonts:** none. The page asks for fonts already installed on the device.
- **Favicon:** drawn for this project and covered by Veil's own licence.
- **Developer tools:** pytest, pytest-xdist with execnet, mypy and Ruff (all MIT), Playwright (Apache-2.0) with the
  Chromium it downloads, TypeScript (Apache-2.0), and what they need. They are listed with
  hashes in `requirements-dev.txt`, `requirements-ui.txt` and `tests/types/package-lock.json`,
  are installed for development only and are never shipped with Veil.
- **Build tool:** PyInstaller (GPL-2.0-or-later) with what it needs, listed with hashes in
  `requirements-build.txt`. Its licence has an exception that allows the small start program
  it adds to be shipped under any licence.
- **For the Intel app only:** maturin (MIT OR Apache-2.0) and setuptools (MIT) build `cryptography`,
  listed with hashes in `requirements-mac-intel.txt`. They are not part of the app.

### Programs that Veil fetches on request

Nothing here is part of Veil. If you click **Set up**, Veil downloads the program from the
address in `src/veil/core/binary_catalog.py`, compares it with the SHA-256 written there, and
keeps it in its private data folder. Programs that are already on the computer are used first.

| Program | Licence | Download | Source code | Used for |
|---|---|---|---|---|
| FFmpeg 9.1 | GPL-3.0-or-later | [BtbN](https://github.com/BtbN/FFmpeg-Builds) for Linux and Windows, [Martin Riedl](https://ffmpeg.martin-riedl.de) for macOS | [ffmpeg.org](https://ffmpeg.org/download.html) and the pages of both builds | Reading and writing videos and sound |
| yt-dlp 2026.12.12 | Unlicense | [PyPI](https://pypi.org/project/yt-dlp/) | [GitHub](https://github.com/yt-dlp/yt-dlp) | Finding the videos on a page |
| yt-dlp-ejs 0.9.0 | Unlicense, MIT and ISC | [PyPI](https://pypi.org/project/yt-dlp-ejs/) | [GitHub](https://github.com/yt-dlp/ejs) | Scripts for yt-dlp |
| Deno 2.9.10 | MIT | [GitHub](https://github.com/denoland/deno) | the same page | Runs the scripts of yt-dlp and the extensions of Folio, without access to files or the network |
| Tesseract 5.5.4 | Apache-2.0 | The libraries inside [tesserocr 2.13.0](https://pypi.org/project/tesserocr/) (MIT). Its module for Python is not used | [GitHub](https://github.com/tesseract-ocr/tesseract) | Reading the text of scanned pages |
| 23 languages for Tesseract | Apache-2.0 | [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast), commit 87416418657359cb625c412a48b6e1d6d41c29bd | the same page | One file for each language, two for Japanese |
| whisper.cpp 1.9.6 | MIT | [GitHub](https://github.com/ggml-org/whisper.cpp), build b5907 | the same page | Writing down what is said |
| 3 models for whisper.cpp | MIT | [Hugging Face](https://huggingface.co/ggerganov/whisper.cpp), commit 5359861c739e955e79d9a303bcbc70fb988958b1. They are the models of [OpenAI Whisper](https://github.com/openai/whisper) in a smaller form | the same page | One file for each: 32, 60 or 190 MB |
| Microsoft Visual C++ runtime 14.51 | [Microsoft Software License Terms](https://visualstudio.microsoft.com/license-terms/) | [msvc-runtime](https://pypi.org/project/msvc-runtime/), unmodified and signed by Microsoft. Veil does not contain it | [Microsoft](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) | Only on Windows: lets whisper.cpp, llama.cpp and Tesseract start |
| llama.cpp 1.1.1 | MIT | [GitHub](https://github.com/ggml-org/llama.cpp), build b13171 | the same page | Chatting, describing pictures in words, and translating subtitles. Its library `ggml-vulkan` from the same build lets Chat use a graphics card |
| Qwen3.5-0.8B | Apache-2.0 | [Hugging Face](https://huggingface.co/ggml-org/Qwen3.5-0.8B-GGUF), commit 1c0b5292de5ccd62235595d1557c0d70d46c3d9d | [Qwen](https://huggingface.co/Qwen/Qwen3.5-0.8B) | Model for descriptions, 950 MB |
| Qwen3-VL-2B-Instruct | Apache-2.0 | [Hugging Face](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF), commit 52d6c8ffea26cc873ac5ad116f8631268d7eb503 | [Qwen](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) | The more exact model for descriptions, 1.6 GB |
| Qwen3-VL-4B-Instruct | Apache-2.0 | [Hugging Face](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF), commit 1cd86afb9a95c410a6038ab3b40d8b578c892266 | [Qwen](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) | The detailed model for descriptions, 3 GB |
| Huihui-Qwen3-VL-8B-Instruct-abliterated | Apache-2.0 | [Hugging Face](https://huggingface.co/mradermacher/Huihui-Qwen3-VL-8B-Instruct-abliterated-GGUF), commit 03f1e8f28be1177d430866b31e0bc9a939c669d6, with the seeing part of [Qwen3-VL-8B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF), commit f982a07559d4a2f6c8744d840bf6fccab30eea96 | [huihui-ai](https://huggingface.co/huihui-ai/Huihui-Qwen3-VL-8B-Instruct-abliterated), made from the model of [Qwen](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | The detailed and frank model for descriptions, 5.8 GB |
| Hy-MT3-1.8B | Apache-2.0 | [Hugging Face](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF), commit 02969629feae5b30a9c084179517a5de188f8862 | [Tencent](https://huggingface.co/tencent/Hy-MT3-1.8B) | Model for translating subtitles, 1.3 GB |
| Qwen3.5-4B | Apache-2.0 | [Hugging Face](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF), commit 8d43d974efc48399cb58957ad49c8b26bf5a109c | [Qwen](https://huggingface.co/Qwen/Qwen3.5-4B) | The balanced model for Chat, 3.4 GB |
| Qwen3.5-9B | Apache-2.0 | [Hugging Face](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF), commit 3885219b6810b007914f3a7950a8d1b469d598a5 | [Qwen](https://huggingface.co/Qwen/Qwen3.5-9B) | The strong model for Chat, 6.6 GB |
| gpt-oss-20b | Apache-2.0 | [Hugging Face](https://huggingface.co/ggml-org/gpt-oss-20b-GGUF), commit 41e8a94d15d62070b36cf4553a0250717ecf46b8 | [OpenAI](https://huggingface.co/openai/gpt-oss-20b) | The model for Chat that thinks first, 12.1 GB |
| Huihui-Qwen3.5-2B-abliterated | Apache-2.0 | [Hugging Face](https://huggingface.co/mradermacher/Huihui-Qwen3.5-2B-abliterated-GGUF), commit 7f5aee7d2dc4df18bd67eab85ea81e0bc2e98a2c | [huihui-ai](https://huggingface.co/huihui-ai/Huihui-Qwen3.5-2B-abliterated), made from the model of [Qwen](https://huggingface.co/Qwen/Qwen3.5-2B) | The open and light model for Chat, 1.6 GB |
| Huihui-Qwen3.5-4B-abliterated | Apache-2.0 | [Hugging Face](https://huggingface.co/mradermacher/Huihui-Qwen3.5-4B-abliterated-GGUF), commit 9d3aebb998fcf084086a3d1c60c31035fcfbf8e1 | [huihui-ai](https://huggingface.co/huihui-ai/Huihui-Qwen3.5-4B-abliterated), made from the model of [Qwen](https://huggingface.co/Qwen/Qwen3.5-4B) | The open and balanced model for Chat, 3.1 GB |
| Huihui-Qwen3.5-9B-abliterated | Apache-2.0 | [Hugging Face](https://huggingface.co/mradermacher/Huihui-Qwen3.5-9B-abliterated-GGUF), commit 419ca34f424adbd9276c09e0271cb6b718e8da1d | [huihui-ai](https://huggingface.co/huihui-ai/Huihui-Qwen3.5-9B-abliterated), made from the model of [Qwen](https://huggingface.co/Qwen/Qwen3.5-9B) | The open and strong model for Chat, 6.3 GB |
| Huihui-gemma-4-12B-it-abliterated | Apache-2.0 | [Hugging Face](https://huggingface.co/mradermacher/Huihui-gemma-4-12B-it-abliterated-GGUF), commit f28c4a14112582b38d1afb0710ffbb94904aaac8 | [huihui-ai](https://huggingface.co/huihui-ai/Huihui-gemma-4-12B-it-abliterated), made from the model of [Google](https://huggingface.co/google/gemma-4-12B-it) | The open storyteller for Chat, 7.5 GB |
| sherpa-onnx 1.13.8 | Apache-2.0, GPL-3.0-or-later | [GitHub](https://github.com/k2-fsa/sherpa-onnx), release 1.13.8 | the same page | Reading texts aloud |
| eSpeak NG data | GPL-3.0-or-later | [GitHub](https://github.com/k2-fsa/sherpa-onnx), release tts-models | [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | How words are pronounced, for the voices |
| Kokoro-82M 1.0 | Apache-2.0 | [GitHub](https://github.com/k2-fsa/sherpa-onnx), release tts-models | [hexgrad](https://huggingface.co/hexgrad/Kokoro-82M) | 40 of its voices, one file with 350 MB |
| Piper voices Kristin, John and Cori | Public domain | [Hugging Face](https://huggingface.co/rhasspy/piper-voices), commit 8d2c956a41f53fda9e69322732b123196795ab29 | the same page. They are trained on recordings of [LibriVox](https://librivox.org), which are in the public domain | Fast English voices, 64 to 114 MB each |
| Piper voice Claude | Apache-2.0 | [Hugging Face](https://huggingface.co/rhasspy/piper-voices), the same commit | the same page | Fast Spanish voice, 63 MB |
| Piper voice Dave (davefx) | CC0-1.0 | [Hugging Face](https://huggingface.co/rhasspy/piper-voices), the same commit | the same page | Fast Spanish voice, 63 MB |

The FFmpeg builds contain x264 and x265 (GPL-2.0-or-later), LAME (LGPL), libvpx, Opus, dav1d,
SVT-AV1 and other libraries under licences that fit the GPL. They are built with `--enable-gpl`
and `--enable-version3`, never with `--enable-nonfree` or `libfdk-aac`. Veil starts a new copy once
and refuses it if it says otherwise. H.264, H.265 and AAC are patented formats, for which
some countries ask companies that sell software for a licence.

The download of Tesseract also contains Leptonica (BSD-2-Clause), libjpeg-turbo (IJG and BSD-3-Clause), libpng (libpng-2.0), libtiff (libtiff),
libwebp (BSD-3-Clause), JBIG-KIT (GPL-2.0-or-later, only for Linux), liblzma (0BSD) and Zstandard (BSD-3-Clause). The one for Windows also contains libarchive, Lerc,
bzip2, curl, giflib, ICU, libdeflate, GNU libiconv (LGPL-2.1-or-later), libpsl, libssh2, libxml2, lz4, OpenJPEG, OpenSSL (Apache-2.0), zlib, and a runtime library of Microsoft with
terms of its own for passing it on. Veil passes none of these files on: your Veil fetches the unchanged package from PyPI.

whisper.cpp contains ggml (MIT). It uses the runtime library for OpenMP: on Linux the one of the system (libgomp), and the package for Windows on ARM
brings the one of LLVM (Apache-2.0 WITH LLVM-exception). llama.cpp contains ggml, too, and small libraries: cpp-httplib and nlohmann/json (MIT), stb_image and miniaudio (public domain or MIT).
Its packages for Windows bring the runtime library of LLVM.

sherpa-onnx contains eSpeak NG (GPL-3.0-or-later), ONNX Runtime (MIT), kaldi-native-fbank, OpenFst and other small libraries (Apache-2.0, MIT or BSD). Veil only
starts it in a process of its own. Veil offers only voices whose recordings are free, so some well-known voices of Piper are missing.

### Runtime packages

`requirements.txt` fixes these versions and their hashes. Sizes are measured on Linux.

| Package | Licence | Size | Why Veil needs it |
|---|---|---|---|
| [Starlette 1.11.2](https://pypi.org/project/starlette/) | BSD-3-Clause | 348 KB | Requests and answers for the web server |
| [Uvicorn 0.58.0](https://pypi.org/project/uvicorn/) | BSD-3-Clause | 380 KB | Web server |
| [cryptography 51.0.1](https://pypi.org/project/cryptography/) | Apache-2.0 OR BSD-3-Clause | 16 MB | Certificates and encrypted secrets. Python has neither |
| [certifi 2026.11.20](https://pypi.org/project/certifi/) | MPL-2.0 | 256 KB | Mozilla's list of trusted authorities, for computers whose own list Veil cannot find. Its licence may be combined with the AGPL |
| [Segno 1.6.6](https://pypi.org/project/segno/) | BSD-3-Clause | 288 KB | Draws the QR code on this computer. No other package is needed |
| [Pillow 13.0.0](https://pypi.org/project/pillow/) | MIT-CMU | 20 MB | Makes the previews of the Gallery, and smaller or converted pictures. Python cannot read pictures itself |
| [pillow-heif 1.9.0](https://pypi.org/project/pillow-heif/) | BSD-3-Clause | 26 MB | Photos of iPhones (HEIC). Most browsers cannot show them |
| [pypdfium2 5.16.0](https://pypi.org/project/pypdfium2/) | BSD-3-Clause OR Apache-2.0 | 9 MB | Draws the pages of PDF files for Folio, and copies pages for PDF, in a separate process. Without its script engine, so nothing in a PDF can run |
| [mutagen 1.48.1](https://pypi.org/project/mutagen/) | GPL-2.0-or-later | 1.7 MB | Reads the title, artist, album, cover and lyrics inside music files for Tunes, in a separate process. Python cannot read them itself. Its licence allows version 3 of the GPL, which may be combined with the AGPL of Veil |
| [jeepney 0.9.0](https://pypi.org/project/jeepney/) | MIT | 488 KB | Shows the icon next to the clock on Linux through the message bus of the desktop. It needs no window toolkit. Not used on Windows and macOS |
| [AnyIO 4.16.0](https://pypi.org/project/anyio/) | MIT | 608 KB | Needed by Starlette |
| [h11 0.16.0](https://pypi.org/project/h11/) | MIT | 124 KB | Needed by Uvicorn |
| [Click 8.5.1](https://pypi.org/project/click/) | BSD-3-Clause | 468 KB | Needed by Uvicorn |
| [idna 3.22](https://pypi.org/project/idna/) | BSD-3-Clause | 356 KB | Needed by AnyIO |
| [typing_extensions 4.16.0](https://pypi.org/project/typing-extensions/) | PSF-2.0 | 164 KB | Needed by AnyIO and Starlette before Python 3.15 |
| [CFFI 2.1.1](https://pypi.org/project/cffi/) | MIT-0 | 760 KB | Needed by cryptography |
| [pycparser 3.12](https://pypi.org/project/pycparser/) | BSD-3-Clause | 256 KB | Needed by CFFI |

The `cryptography` package contains OpenSSL (Apache-2.0). There is no finished package for Macs with
an Intel processor, so there it is built from its source with locked tools and uses the OpenSSL of
[Homebrew](https://brew.sh) from GitHub's build computer, which needs macOS 15. Pillow contains libjpeg-turbo,
libpng, libwebp, libavif and other libraries under permissive licences. pillow-heif contains
libheif and libde265 (LGPL-3.0-or-later) and x265 (GPL-2.0-or-later). x265 only writes files
and is not used by Veil. pypdfium2 contains PDFium (BSD-3-Clause and Apache-2.0) with FreeType,
libjpeg-turbo, OpenJPEG and other libraries under permissive licences. HEIC uses a patented format, for which some countries ask companies
that sell software for a licence. All of these licences are
compatible with AGPL-3.0-or-later.
