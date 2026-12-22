# Veil

Veil is a lightweight, self-hosted media toolbox. It runs on your computer and you
use it from a browser.

## What it does today

- **Local gallery:** view images and videos from one folder, read-only.
- **Online explorer:** search booru-style sites that you add yourself. Veil ships
  with no sources.
- **Saved items:** keep favourites in your browser and download them as a ZIP.
- **Private by default:** one owner password, and only this computer can connect
  unless you allow your network.

A YouTube downloader, compressor, file converter, image editor and full gamepad
support are planned.

## Start

You need Python 3.11 or newer. Nothing else is installed.

| System | Command |
|---|---|
| Linux, macOS | `./run.sh --open` |
| Windows | `run.bat` |

Veil opens at `http://127.0.0.1:8765/`. On the first start, enter the code from the
terminal and choose your owner password. Forgot it? Run `./run.sh --set-password`, or
`run.bat --set-password` on Windows.

## Use it from your phone or TV

```bash
./run.sh --lan
```

Veil prints the address for your other devices. **The connection is not encrypted.**
Use this only in a home network you trust, and read
[SECURITY.md](SECURITY.md#network-use-is-not-encrypted) first. You can see and log out
devices under **devices & logout** on the start page.

## Add an online source

Choose **Add Booru** on the start page and paste one or more HTTPS addresses. Veil
checks each site before saving it. You are responsible for following the rules of
the sites you add and the law where you live.

## Show your own files

The first start creates `sources.json`. Set a folder there, then restart
Veil:

```json
{
  "local": {
    "alias": "Local Files",
    "local_path": "/absolute/path/to/media"
  }
}
```

Veil never changes your files. All settings are in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Upgrade from 0.9.x

Copy your `sources.json` into the new folder. Your sources stay, including keyed
ones. If a source used the site's post API without a key, add `"api": "dapi"` to it.

Your old Local password becomes the owner password, and its plain text is deleted.

## Documentation

- [Configuration](docs/CONFIGURATION.md)
- [Architecture](ARCHITECTURE.md)
- [Security](SECURITY.md) and [privacy](PRIVACY.md)
- [Contributing](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md)
- [Changelog](CHANGELOG.md)

## Licence

Copyright 2026 Elly (lkotlarenko) and Veil contributors.
[AGPL-3.0-or-later](LICENSE). If you run a modified version for others over a
network, you must offer them its source code. Other people's work is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
