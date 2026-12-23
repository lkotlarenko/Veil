# Veil

[![CI](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/lkotlarenko/Veil?label=release)](https://github.com/lkotlarenko/Veil/releases/latest)
[![Licence: AGPL-3.0-or-later](https://img.shields.io/badge/licence-AGPL--3.0--or--later-blue)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)

**A media toolbox that runs on your own computer.** Open it from any browser at home, on a
phone, a tablet, a TV or the computer itself, and use it by touch, mouse, keyboard or gamepad.
No account, no cloud, no tracking.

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
- **Only what you need.** Switch off the tools that you do not use.
- **Open for more.** Add tools by other people, locked in and only with your permission.
- **Light.** No CPU use while idle and about 50 MB of memory.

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

## Add an online source

Open the Booru Explorer, choose **Add a source** and paste one or more HTTPS addresses.
Veil checks each site before saving it. If a site needs a user ID and an API key, enter them
under **Sources**. They are stored encrypted. You are responsible for following the rules of
the sites you add and the law where you live.

## Show your own files

Open the Gallery and choose the folders with your pictures and videos. All options are in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

- **Find:** the search knows names, folders and tags. **Sort and filter** also knows stars, date, shape and size.
- **Collect:** choose **Select**, then some files, and give them tags or stars or put them into an album. Your
  files do not change for that and stay where they are.
- **Change:** **Details** of a picture has everything about it, and buttons to rename, move, copy or delete it.
  Veil never replaces a file. What you delete waits under **Sort and filter**, **Recently deleted** for 30 days.
- **From the web:** choose **Add** and paste the address of a picture or video. Veil saves it into your folder, or keeps
  only the link. Please add only what you are allowed to use.

## Subtitles

Open a video and choose **Subtitles**, or press C. Files with the same name next to the video are found by
themselves, such as `Film.en.srt` for `Film.mp4`. You can also open one from your device or from Drop. Veil reads SRT, VTT, SSA and
ASS, and you choose size, colour, background, place and timing.

## Pass files between your devices

Open **Drop** on both devices. Choose files on one, or drag them onto the page, and download them on
the other. Large files survive a short loss of the Wi-Fi if you leave the page open. Pictures, videos and
sound can be opened there, too. Under **Settings**, **Addons** you choose how much Drop may hold, and whether files disappear after 24 hours or 7 days. Everybody
who is logged in to your Veil sees these files.

## Clean a text

Open **Text** and paste. Veil counts everything that cannot be seen and names each character with its
code. **Show them in the text** marks the places, and **Clean the text** removes them. Emoji, accents and
line breaks stay. The other tools there tidy up lines, change capital letters, find and replace, compare two
texts, and read or write Base64, web addresses, HTML and JSON.

## Learn with cards

Open **Cards**, create a deck and add cards, or choose **Import** for a package from Anki. Then choose the deck.
Think of the answer, show it, and say honestly how well you knew it: **Again**, **Hard**, **Good** or
**Easy**. Veil plans the rest. Under **···** each deck has options, for example how many new cards you want a
day. If you learn on your phone, your computer shows the same state at once.

| | Show the answer | Again, Hard, Good, Easy | Take back | Play again |
|---|---|---|---|---|
| Keyboard | Space or Enter | 1, 2, 3, 4 | U | R |
| Gamepad (Xbox) | A | X, LT, A, Y | LB | RB |

## Learn hiragana and katakana

Open **Kana** and choose **Start**. It shows five new characters with their strokes and something to remember them by, and then
asks for them. The next row comes when you can read all of the last one, or you choose your own rows under **My choice**. Besides
reading, you can write, draw, listen, match the two scripts, and practise the ones that look alike. **Words** opens
as soon as you can read five of them.

Listening needs a Japanese voice on your device. Veil does not use voices that work through the internet, and
explains each sound in words as well. **Practise in Cards** makes a deck of the characters you choose, or of your weakest.
Doing it again updates the same cards.

## Calculate

Open **Math** and choose a tool. Results appear while you type, and **Step by step** shows how they come about. For the
rule of three, leave the box empty that you want to know. Number fields also take small calculations such as `3/4` or `12*5`.

Under **Customize tools** you pin the tools you use, hide the others and change their order, for all your devices. There
you also choose between a decimal point and a comma.

## Read comics and books

Open **Folio** and choose the folders with your CBZ and PDF files or pictures, or add single files. Choose a work, then
a chapter. Under **Display** you choose the direction, the size and the background, and Veil remembers it for each work.

Under **Discover** you can add a catalogue by its address. If you want to read from sites, choose **Allow
extensions** there. They are small programs by other people, made for the app Aidoku. Veil contains none and recommends none, so
you need the address of a repository or a file. Extensions need the free program Deno, which Veil sets up with
one click. You are responsible for following the rules of the sites and the law where you live.

| | Turn the page | Chapters | Bookmark | Display | Zoom |
|---|---|---|---|---|---|
| Touch and mouse | Tap left or right | Tap the middle | Tap the middle | Tap the middle | Two fingers, or **Display** |
| Keyboard | Arrows or Space | Enter | B | D | Plus and minus |
| Gamepad (Xbox) | LB, RB or the D-pad | Y | X | Menu | LT, RT |

## Add tools by other people

1. Open **Settings**, then **Addons**, and switch on **Allow addons by other people**.
2. Paste the address of a repository that you know, for example from GitHub, and choose **Add**.
3. Choose **Install**, and read who made the addon and what it may do before you confirm.

Such an addon cannot see your files, your passwords or the rest of Veil. It can still misuse what you type into it or hand to
it, so only install what you trust. Veil comes with no addresses. If you want to write an addon, start with
the [guide](docs/ADDON_SDK.md).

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

The next step is version 1.0.0, see the [roadmap](docs/ROADMAP.md).

## Documentation

| For users | For developers |
|---|---|
| [Settings, folders and limits](docs/CONFIGURATION.md) | [Write an addon](docs/ADDON_SDK.md) |
| [Security](SECURITY.md), and how to report a problem | [Contributing](CONTRIBUTING.md) |
| [Privacy](PRIVACY.md) | [Code of conduct](CODE_OF_CONDUCT.md) |
| [Changelog](CHANGELOG.md) | [Signing and releases](docs/SIGNING_AND_RELEASES.md) |
| | [Architecture](ARCHITECTURE.md) |
| | [Software and icons from others](THIRD_PARTY_NOTICES.md) |

## Licence

Copyright 2026 Elly (lkotlarenko) and Veil contributors.
[AGPL-3.0-or-later](LICENSE). If you run a modified version for others over a
network, you must offer them its source code. Other people's work is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
