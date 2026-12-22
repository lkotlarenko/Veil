# Third-party notices

Veil is licensed under [AGPL-3.0-or-later](LICENSE). This file lists everything
in the repository that comes from someone else.

## Included in Veil

### Lucide 1.95.0

The `archive`, `pin`, `repeat` and `star` icons in `static/index.html` and
`static/app.js` come from [Lucide](https://lucide.dev). None of them is on
Lucide's list of icons derived from the Feather project.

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

## Not included

- **Runtime packages:** none. Veil uses only the Python standard library.
- **Fonts:** none. The page asks for fonts already installed on the device.
- **Favicon:** drawn for this project and covered by Veil's own licence.
- **Developer tools:** pytest, mypy and Ruff (all MIT) are listed with hashes in
  `requirements-dev.txt`. They are installed for development only and are never
  shipped with Veil.
