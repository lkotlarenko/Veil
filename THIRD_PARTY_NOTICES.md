# Third-party notices

Veil is licensed under [AGPL-3.0-or-later](LICENSE). This file lists everything
in the repository that comes from someone else.

## Included in Veil

### Lucide 1.95.0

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
- **Developer tools:** pytest, mypy and Ruff (all MIT), Playwright (Apache-2.0) with the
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
| Deno 2.9.10 | MIT | [GitHub](https://github.com/denoland/deno) | the same page | Running these scripts without access to files or the network |

The FFmpeg builds contain x264 and x265 (GPL-2.0-or-later), LAME (LGPL), libvpx, Opus, dav1d,
SVT-AV1 and other libraries under licences that fit the GPL. They are built with `--enable-gpl`
and `--enable-version3`, never with `--enable-nonfree` or `libfdk-aac`. Veil starts a new copy once
and refuses it if it says otherwise. H.264, H.265 and AAC are patented formats, for which
some countries ask companies that sell software for a licence.

### Runtime packages

`requirements.txt` fixes these versions and their hashes. Sizes are measured on Linux.

| Package | Licence | Size | Why Veil needs it |
|---|---|---|---|
| Starlette 1.11.2 | BSD-3-Clause | 348 KB | Requests and answers for the web server |
| Uvicorn 0.58.0 | BSD-3-Clause | 380 KB | Web server |
| cryptography 51.0.1 | Apache-2.0 OR BSD-3-Clause | 16 MB | Certificates and encrypted secrets. Python has neither |
| Segno 1.6.6 | BSD-3-Clause | 288 KB | Draws the QR code on this computer. No other package is needed |
| Pillow 13.0.0 | MIT-CMU | 20 MB | Makes the previews of the Gallery, and smaller or converted pictures. Python cannot read pictures itself |
| pillow-heif 1.9.0 | BSD-3-Clause | 26 MB | Photos of iPhones (HEIC). Most browsers cannot show them |
| pypdfium2 5.16.0 | BSD-3-Clause OR Apache-2.0 | 9 MB | Draws the pages of PDF files for Folio, in a separate process. Without its script engine, so nothing in a PDF can run |
| jeepney 0.9.0 | MIT | 488 KB | Shows the icon next to the clock on Linux through the message bus of the desktop. It needs no window toolkit. Not used on Windows and macOS |
| AnyIO 4.16.0 | MIT | 608 KB | Needed by Starlette |
| h11 0.16.0 | MIT | 124 KB | Needed by Uvicorn |
| Click 8.5.1 | BSD-3-Clause | 468 KB | Needed by Uvicorn |
| idna 3.22 | BSD-3-Clause | 356 KB | Needed by AnyIO |
| typing_extensions 4.16.0 | PSF-2.0 | 164 KB | Needed by AnyIO and Starlette before Python 3.15 |
| CFFI 2.1.1 | MIT-0 | 760 KB | Needed by cryptography |
| pycparser 3.12 | BSD-3-Clause | 256 KB | Needed by CFFI |

The `cryptography` package contains OpenSSL (Apache-2.0). There is no finished package for Macs with
an Intel processor, so there it is built from its source with locked tools and uses the OpenSSL of
[Homebrew](https://brew.sh) from GitHub's build computer, which needs macOS 15. Pillow contains libjpeg-turbo,
libpng, libwebp, libavif and other libraries under permissive licences. pillow-heif contains
libheif and libde265 (LGPL-3.0-or-later) and x265 (GPL-2.0-or-later). x265 only writes files
and is not used by Veil. pypdfium2 contains PDFium (BSD-3-Clause and Apache-2.0) with FreeType,
libjpeg-turbo, OpenJPEG and other libraries under permissive licences. HEIC uses a patented format, for which some countries ask companies
that sell software for a licence. All of these licences are
compatible with AGPL-3.0-or-later.
