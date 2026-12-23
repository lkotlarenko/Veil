# Veil

[![CI](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/lkotlarenko/Veil?label=release)](https://github.com/lkotlarenko/Veil/releases/latest)
[![Licence: AGPL-3.0-or-later](https://img.shields.io/badge/licence-AGPL--3.0--or--later-blue)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)

**A media toolbox that runs on your own computer.** Open it from any browser at home, on a
phone, a tablet, a TV or the computer itself, and use it by touch, mouse, keyboard or gamepad.
No account, no cloud, no tracking.

**[Try it in your browser](https://lkotlarenko.github.io/Veil/)** · **[Download](https://github.com/lkotlarenko/Veil/releases/latest)** · **[How to use it](docs/USER_GUIDE.md)** · **[Help with testing](docs/TESTER_GUIDE.md)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.png">
  <img src="docs/images/home-light.png" alt="The start page of Veil with its tools" width="840">
</picture>

## Available now

| Addon | What it does |
|---|---|
| **Gallery** | Shows the pictures and videos in your folders, also tens of thousands. Albums, tags, stars and filters. Adds pictures from the web. Reads HEIC photos |
| **Booru Explorer** | Searches image boards that you add yourself, filters by rating and saves posts into your Gallery. Veil ships with no sites |
| **Folio** | Reads comics, manga and books: CBZ, PDF and folders with pictures, catalogues, and extensions that you add. Keeps your place on every device. Veil ships with no sites |
| **Drop** | Passes files of any kind between your devices. Put them in on one, get them on another at once. You choose how much fits |
| **Text** | Finds and removes hidden characters, for example from AI chats. Tidies up, compares and converts text. Your text never leaves the browser |
| **Cards** | Learning with cards that come back right before you would forget them. Pictures, sound, gaps and typed answers. Opens and makes packages for Anki |
| **Kana** | Teaches the Japanese scripts hiragana and katakana: strokes in their order, drawing, memory aids, questions and first words. Makes cards for Cards |
| **Math** | Rule of three, percentages, units, equations, statistics, money and dates, each step explained. And a calculator with a history |
| **Compressor** | Makes videos, pictures and sound smaller, also down to a certain size. Says first how small they will get |
| **Converter** | Changes the format of videos, sound and pictures, for example HEIC photos into JPG |
| **Editor** | Pictures: crop, straighten, light and colours, watermark, up to 100 at once. Videos: cut, join, crop, turn, change speed and sound, save single pictures |
| **Video Downloader** | Saves videos or their sound from web pages. Off until you switch it on, and never gets around copy protection |

Everywhere in Veil:

- **Private by default.** Only this computer can connect until you allow your Wi-Fi. Other
  devices need your password or a code from you, and the connection is encrypted.
- **Your files stay yours.** Tools make new files. The Gallery only moves, renames or deletes a file when you
  ask it to, and a deleted file can come back for 30 days.
- **The tools work together.** Send files from the Gallery to a tool with a few clicks, and find the
  results in the Gallery right away.
- **Nothing to install by hand.** If a tool needs a free program such as FFmpeg, Veil offers to set
  it up with one click, and checks it first.
- **One place for all devices.** Favourites are shared and can be downloaded as a ZIP.
- **Made for the sofa, too.** Everything works with a gamepad alone, including typing.
- **Looks the way you like it.** Ten themes, light and dark, or make your own. Veil keeps every text readable.
- **Easy to see and use.** Larger text and buttons, high contrast, less motion and a stronger mark around what is
  selected, for each device.
- **Only what you need.** Switch off the tools that you do not use.
- **Open for more.** Add tools by other people, locked in and only with your permission.
- **Light.** No CPU use while idle and about 50 MB of memory.

## A look inside

| | |
|---|---|
| ![The Gallery with pictures in a grid](docs/images/gallery-light.png) | ![Math with the steps of a calculation](docs/images/math-light.png) |
| ![Kana with the strokes of a character](docs/images/kana-dark.png) | ![Cards with a question and its answer](docs/images/cards-dark.png) |

The [demo](https://lkotlarenko.github.io/Veil/) has the real pages of Text, Cards, Kana and Math, and the themes. Nothing you type there leaves
your browser. All tools that work with files need the program.

## Install

Get the newest file from the [release page](https://github.com/lkotlarenko/Veil/releases/latest).
It contains everything Veil needs.

| System | File | How |
|---|---|---|
| Windows 10 and 11 | `…-windows-x64-setup.exe` | Open it and follow the steps |
| Mac with Apple silicon (M1 or newer), macOS 11 or newer | `…-macos-arm64.dmg` | Open it and drag Veil into Applications |
| Mac with an Intel processor, macOS 15 or newer | `…-macos-x64.dmg` | Open it and drag Veil into Applications |
| Ubuntu, Debian, Mint | `…-linux-x64.deb` | Open it with the software manager |
| Other Linux systems | `…-linux-x64.AppImage` | Allow it to run in the properties of the file, then open it |

> [!NOTE]
> Veil is new and has no paid signature from Microsoft or Apple yet, so your system asks once.
> **Windows:** choose **More info**, then **Run anyway**. **Mac:** open Veil once, then choose
> **Open Anyway** under **System Settings → Privacy & Security**. Only do this for a file from the
> release page above.

Veil opens in your browser and asks you to choose a password. If you forget it, choose
**Forgot your password?** on the computer where Veil runs. The icon next to the clock opens,
stops and restarts Veil. To start it together with your computer, switch on **Start
automatically at login** there.

**Updates** are under **Settings**, **Program**. There you can also hide the icon and change the port. If a new version does not work, Veil goes back to the old one by itself.

**To remove Veil,** choose **Uninstall Veil** in the menu of the icon. It asks whether to keep your
settings. Your pictures and videos always stay.

## Use it on your phone, tablet or TV

1. Choose **Connect a phone** on the homepage and switch on **Allow devices on my Wi-Fi**.
2. Scan the QR code with the camera of the other device, or enter the short code.
3. The first time, the browser of the device shows a warning, because it does not know your
   computer yet. Veil shows the few steps that remove it.

The connection is encrypted. [SECURITY.md](SECURITY.md#use-in-your-network) explains the
warning. Under **Settings**, **Security** you can see and log out all devices.

## Update from an older version

Install Veil like above. It takes over the data of version 0.11.0 and newer by itself, and you can
delete the old folder. A `sources.json` from 0.10.0 or older is taken over if you first start
[Veil from its source](#run-from-source) with that file in the folder.

## Run from source

You need Python 3.11 or newer. The first start downloads the packages Veil uses into its own
folder and checks them. This copy does not update itself.

| System | Start |
|---|---|
| Windows | Open the folder `scripts` and double-click `start.py` |
| Linux, macOS | Run `python3 scripts/start.py` in the folder of Veil |

What was planned and what is still wanted is in the [roadmap](docs/ROADMAP.md).

## Documentation

| For users | For developers |
|---|---|
| [How to use the tools](docs/USER_GUIDE.md) | [Write an addon](docs/ADDON_SDK.md) |
| [Settings, folders and limits](docs/CONFIGURATION.md) | [Architecture](ARCHITECTURE.md) |
| [Security](SECURITY.md), and how to report a problem | [Contributing](CONTRIBUTING.md) |
| [Privacy](PRIVACY.md) | [Code of conduct](CODE_OF_CONDUCT.md) |
| [Changelog](CHANGELOG.md) | [Signing and releases](docs/SIGNING_AND_RELEASES.md) |
| [Help with testing](docs/TESTER_GUIDE.md) | [Software and icons from others](THIRD_PARTY_NOTICES.md) |

## Licence

Copyright 2026 Elly (lkotlarenko) and Veil contributors.
[AGPL-3.0-or-later](LICENSE). If you run a modified version for others over a
network, you must offer them its source code. Other people's work is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
