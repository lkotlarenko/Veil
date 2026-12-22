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

## Not included

- **Runtime packages:** see the table. They are downloaded at the first start and are not
  part of the repository or its release archive.
- **Fonts:** none. The page asks for fonts already installed on the device.
- **Favicon:** drawn for this project and covered by Veil's own licence.
- **Developer tools:** pytest, mypy and Ruff (all MIT), Playwright (Apache-2.0) with the
  Chromium it downloads, TypeScript (Apache-2.0), and what they need. They are listed with
  hashes in `requirements-dev.txt`, `requirements-ui.txt` and `tests/types/package-lock.json`,
  are installed for development only and are never shipped with Veil.

### Runtime packages

`requirements.txt` fixes these versions and their hashes. Sizes are measured on Linux.

| Package | Licence | Size | Why Veil needs it |
|---|---|---|---|
| Starlette 1.11.2 | BSD-3-Clause | 348 KB | Requests and answers for the web server |
| Uvicorn 0.58.0 | BSD-3-Clause | 380 KB | Web server |
| cryptography 51.0.1 | Apache-2.0 OR BSD-3-Clause | 16 MB | Certificates and encrypted secrets. Python has neither |
| Segno 1.6.6 | BSD-3-Clause | 288 KB | Draws the QR code on this computer. No other package is needed |
| Pillow 13.0.0 | MIT-CMU | 20 MB | Makes the previews of the Gallery. Python cannot read pictures itself |
| pillow-heif 1.9.0 | BSD-3-Clause | 26 MB | Photos of iPhones (HEIC). Most browsers cannot show them |
| AnyIO 4.16.0 | MIT | 608 KB | Needed by Starlette |
| h11 0.16.0 | MIT | 124 KB | Needed by Uvicorn |
| Click 8.5.1 | BSD-3-Clause | 468 KB | Needed by Uvicorn |
| idna 3.22 | BSD-3-Clause | 356 KB | Needed by AnyIO |
| typing_extensions 4.16.0 | PSF-2.0 | 164 KB | Needed by AnyIO and Starlette before Python 3.15 |
| CFFI 2.1.1 | MIT-0 | 760 KB | Needed by cryptography |
| pycparser 3.12 | BSD-3-Clause | 256 KB | Needed by CFFI |

The `cryptography` package contains OpenSSL (Apache-2.0). Pillow contains libjpeg-turbo,
libpng, libwebp, libavif and other libraries under permissive licences. pillow-heif contains
libheif and libde265 (LGPL-3.0-or-later) and x265 (GPL-2.0-or-later). x265 only writes files
and is not used by Veil. HEIC uses a patented format, for which some countries ask companies
that sell software for a licence. All of these licences are
compatible with AGPL-3.0-or-later.
