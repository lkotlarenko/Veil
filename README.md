# Veil

Veil is a lightweight, self-hosted media toolbox. It runs on your computer and you
use it from a browser.

## What it does today

Everything in Veil is an addon with its own page:

- **Gallery:** view the pictures and videos in your folders. Veil never changes them.
- **Booru Explorer:** search image boards that you add yourself, hide posts by their rating
  and save posts into your Gallery. Veil ships with no sites.

In all of them you can

- save favourites, see them on all your devices and download them as a ZIP,
- use touch, mouse, keyboard or only a gamepad, with an on-screen keyboard,
- choose light or dark colours and blur pictures when somebody is watching.

Only this computer can connect until you allow your Wi-Fi, and everybody needs your
password or a code from you. A video downloader, compressor, converter and image editor
are planned.

## Start

You need Python 3.11 or newer. The first start needs the internet: Veil downloads the
packages it uses into its own folder and checks them. Installers that contain everything
are planned for 0.16.0.

| System | Start |
|---|---|
| Windows | Open the folder `scripts` and double-click `start.py` |
| Linux, macOS | Run `python3 scripts/start.py` in the folder of Veil |

Veil opens in your browser and asks you to choose a password. If you forget it, choose
**Forgot your password?** on the computer where Veil runs.

To start Veil together with your computer, open **Settings** and switch on **Run Veil
automatically in the background**. The same switch removes it again.

## Use it on your phone, tablet or TV

1. Choose **Connect a phone** on the homepage and switch on **Allow devices on my Wi-Fi**.
2. Scan the QR code with the camera of the other device, or enter the short code.
3. The first time, the browser of the device shows a warning, because it does not know your
   computer yet. Veil shows the few steps that remove it.

The connection is encrypted. [SECURITY.md](SECURITY.md#use-in-your-network) explains the
warning. Under **Settings** you can see and log out all devices.

## Add an online source

Open the Booru Explorer, choose **Add a source** and paste one or more HTTPS addresses.
Veil checks each site before saving it. If a site needs a user ID and an API key, enter them
under **Sources**. They are stored encrypted. You are responsible for following the rules of
the sites you add and the law where you live.

## Show your own files

Open the Gallery and choose the folders with your pictures and videos. Veil never changes
your files. It only adds new ones when you choose **Save to a Gallery folder**. All options are in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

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
