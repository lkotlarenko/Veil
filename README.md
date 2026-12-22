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

You need Python 3.11 or newer. The first start needs the internet: Veil downloads the
packages it uses into its own folder and checks them. Installers that contain everything
are planned for 0.16.0.

| System | Start |
|---|---|
| Windows | Double-click `run.bat` |
| Linux, macOS | Run `./run.sh` |

Veil opens in your browser and asks you to choose an owner password. Forgot it? For now
this needs a command: `./run.sh --set-password`, or `run.bat --set-password` on Windows.

## Use it from your phone or TV

Open **settings** on the start page and turn on **Allow phones and computers in my
network to open Veil**. Veil shows the address for your other devices.

The connection is encrypted. Until a device trusts the certificate you can download in
the same place, its browser shows a warning. [SECURITY.md](SECURITY.md#use-in-your-network)
explains what it means. You can see and log out devices under **devices & logout**.

## Add an online source

Choose **Add Booru** on the start page and paste one or more HTTPS addresses. Veil
checks each site before saving it. If a site needs a user ID and an API key, enter them
under **settings**. They are stored encrypted. You are responsible for following the rules of
the sites you add and the law where you live.

## Show your own files

Open **settings** and enter the folder with your pictures and videos. Veil never changes
your files. All options are in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Update from an older version

Copy your old `sources.json` into the new folder before the first start. Veil takes over
your sources, keys, folder and password once. It then removes the passwords and keys from
the old file. After that, everything is changed inside Veil and the file is not used again.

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
