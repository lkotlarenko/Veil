<div align="center">

<img src="src/veil/web/static/favicon.svg" alt="" width="88" height="88">

# Veil

**Your private toolbox, on every device at home**

Photos, music, books, documents, notes, your calendar, money and health. Veil runs on your own computer, and you open it in any browser:
on a phone, a tablet, a TV or the computer itself.

[![CI](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lkotlarenko/Veil/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/lkotlarenko/Veil?label=release&color=0a6157)](https://github.com/lkotlarenko/Veil/releases/latest)
[![Live demo](https://img.shields.io/badge/demo-in%20your%20browser-0a6157)](https://lkotlarenko.github.io/Veil/)
[![Licence: AGPL-3.0-or-later](https://img.shields.io/badge/licence-AGPL--3.0--or--later-0a6157)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0a6157)](https://www.python.org/)

**[Try it in your browser](https://lkotlarenko.github.io/Veil/)** · **[Download](#install)** · **[User guide](docs/USER_GUIDE.md)** · **[Write an addon](docs/ADDON_SDK.md)** · **[Get help](docs/SUPPORT.md)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/showcase-dark.webp">
  <img src="docs/assets/showcase-light.webp" alt="The Gallery of Veil in a computer window, and the start page of Veil on a phone in front of it" width="930">
</picture>

</div>

## Why Veil?

- **It stays at home.** Your files stay in your folders, on your computer. No account, and nobody else learns what you do with Veil.
  A cloud is only used if you connect one of your own.
- **Safe in your network.** Only this computer can connect until you allow your Wi-Fi. Then every device needs your password or a code
  from you, and the connection is encrypted.
- **For everybody at home.** Everybody can have their own password and their own things that nobody else sees. Share a note, an album or a deck when you want to.
- **Light.** 0 ms of processor time and no wake-ups while idle, and about 50 MB of memory for the server after the start ([measured](docs/BENCHMARKS.md) from the source code on Linux with a Ryzen 5 4600G, all tools on, one
  person, without the icon next to the clock). Tools load when you open them and rest when you do not need them.
- **Out of the way.** While you play, record or work with something heavy, Veil uses less of the computer and nothing pops up.
- **From the desk to the sofa.** Everything works by touch, mouse, keyboard, or with a gamepad alone, including typing.
- **One app for many small jobs.** The tools work together: send files from the Gallery to a tool, and find the results in the Gallery.
- **Nothing gets lost.** One encrypted file keeps everything of Veil, made by hand or by itself, and Veil brings it back with a few clicks.
- **The way you like it.** Arrange the homepage and the bar, and choose what greets you. Ten themes or your own, large text, high contrast and less motion.
- **In your language.** English, português and español, for each person. [More can follow](docs/TRANSLATING.md).
- **Easy for everybody.** Installed, updated and removed with clicks.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/phones-dark.webp">
  <img src="docs/assets/phones-light.webp" alt="Four phones with the Gallery, Drop, Kana and Cards" width="920">
</picture>
</div>

## The tools

| Addon | What it does |
|---|---|
| **Gallery** | Shows the pictures and videos in your folders, also tens of thousands. Albums, tags that Veil can find by itself, stars and filters, moving pictures that move, and videos that show a few moments when you point at them. Adds pictures from the web. Reads HEIC photos |
| **Boards** | Searches image boards that you add yourself, filters by rating and saves posts into your Gallery, also every favorite by itself. Asks the sites slowly and never twice for the same. Veil ships with no sites |
| **Feeds** | Reads the news of websites that you choose: RSS, Atom and JSON Feed, folders, search, whole articles without clutter or trackers. Brings your feeds from another reader and gives them back |
| **Tunes** | Plays the music in your folders, with playlists, lyrics, an equalizer and mixes, and follows podcasts that you add yourself. Brings songs from links into tidy folders |
| **Books** | Reads e-books: EPUB, FB2, MOBI, PDF and more. Marks, notes, shelves, reading aloud, and your place on every device |
| **Folio** | Reads comics, manga and books: CBZ, PDF and folders with pictures, catalogues, and extensions that you add. Keeps your place on every device. Veil ships with no sites |
| **Drop** | Passes files of any kind between your devices. Put them in on one, get them on another at once. You choose how much fits, and whether they wait on your computer or in your own cloud storage. A second Drop can be there for everybody who uses this Veil |
| **Meds** | A logbook for medicines and supplements: when to take what, what you took, how much is left, and a summary for your doctor. Reminds you if you like. It gives no advice |
| **Health** | Water, weight, sleep, mood and trackers of your own with trends, and support for leaving a habit behind. Reads Apple Health, Health Connect and tables, and gives you everything back |
| **Calendar** | Month, week, day and list, with reminders and events that repeat. Reads and writes `.ics` files, connects your calendars elsewhere, and shows dates of your other tools |
| **Finances** | Accounts in any currency, income, expenses, bills, budgets, savings goals and debts, with charts. Reads and makes CSV and Excel files. Never talks to your bank |
| **Text** | Finds and removes hidden characters, for example from AI chats. 20 small tools: tidy up, compare, JSON and tables, passwords, recipes with several steps, patterns built from blocks, and a compressor that puts a text into very few characters. Your text never leaves the browser |
| **Cards** | Learning with cards that come back right before you would forget them. Pictures, sound, gaps and typed answers. Opens and makes packages for Anki |
| **Kana** | Teaches Japanese from the first sign on: a path of short lessons through hiragana, katakana, words, kanji, grammar and short texts, all without the internet. Strokes, drawing, typing, a voice that always works, and reviews in time. Makes cards for Cards |
| **Math** | Rule of three, percentages, units, equations, statistics, money and dates, each step explained. And a calculator with a history |
| **Compressor** | Makes videos, pictures and sound smaller, also down to a certain size. Says first how small they will get, and shows how much of the picture is lost before you start. H.264, HEVC, AV1 and VP9, also with the graphics card |
| **Converter** | Changes the format of videos, sound and pictures, for example HEIC photos into JPG, or a video into a GIF |
| **Fetch** | A download manager for many links: packages, a link collector, several connections, a speed limit, checksums, unpacking, and a folder for each site |
| **Notes** | Share a text, link, screenshot or photo with every device at once, and keep notes with pictures, lists to tick off and voice memos, which Veil can write down for you |
| **Docs** | Writes documents with tables, pictures and older versions, opens and makes Word and OpenDocument files. Puts texts, pictures and signatures on PDFs, and fills in forms |
| **Scan** | Photograph letters and receipts with the phone, and get clean, straight pages and PDFs on every device. Reads the text on them, too |
| **PDF** | Join, split, sort and turn pages, make files smaller, take out hidden details, pictures to PDF and back |
| **Seek** | Searches the web in private, with the search engines that you choose, and shows first what several of them found. Reads pages without adverts, and keeps results. Veil ships with no engines |
| **Chat** | Ask a language model on your own computer, also with its graphics card, and also about pictures, PDFs and documents. Looks things up on the web and names its sources, if you want that. Instructions for each chat, and characters of your own. As an agent, it works with your other tools and asks before it changes something |
| **Caption** | Describes pictures in words, on your own computer: a short sentence, an alternative text for posts, or words to search for. The Gallery shows them below a picture and finds pictures by them. Writes and translates subtitles for videos, too |
| **Editor** | Pictures: crop, light and colours, arrows, boxes and texts, hide private places, up to 100 at once. Made for phones, too. GIFs: frame by frame, also from photos and videos. Videos: cut, join, crop, change speed, subtitles from speech. Sound: cut, join, remove noise and silence. Shows and removes hidden details of all files |
| **Media Downloader** | Saves videos or their sound from web pages, also whole playlists, with covers, chapters and subtitles. Off until you switch it on, and never gets around copy protection |
| **Addon Creator** | Build a tool of your own by arranging parts, or write it as code, with a live preview. Begin with one of 21 templates. Under **Settings**, **Advanced** |
| **Guide** | Explains all of this inside Veil: every tool with tips, first steps, ways through several tools, and your keys and buttons |

Switch off what you do not need, or add tools by other people. Those are [locked in](SECURITY.md#where-the-walls-are) and only get what
you allow. You can also [build your own](docs/USER_GUIDE.md#build-a-tool-of-your-own), without writing code. Your originals are safe: tools make new files, and a file that you delete in the Gallery can come back for 30 days.

## How it works

<div align="center">
<picture>
  <source media="(max-width: 600px)" srcset="docs/assets/how-it-works-tall.svg">
  <img src="docs/assets/how-it-works.svg" alt="Your devices reach Veil on your own computer over an encrypted connection and through a check. Behind it are the tools, your folders, and a guarded way to the internet." width="930">
</picture>
</div>

Your computer does the work, and your other devices only need a browser. Every request is checked, also the ones of tools by other people. More
drawings are in [Security](SECURITY.md#where-the-walls-are), [Architecture](ARCHITECTURE.md) and the [guide for addons](docs/ADDON_SDK.md#how-an-addon-works).

## A look inside

| | |
|---|---|
| ![The Gallery with pictures in a grid](docs/images/gallery-light.png) | ![Tunes with mixes and album covers](docs/images/tunes-dark.png) |
| ![Books with the book you are reading, a goal for the year and new books](docs/images/books-light.png) | ![Finances with accounts, bills that come next and budgets](docs/images/finances-dark.png) |
| ![Docs with a list of documents and PDFs](docs/images/docs-light.png) | ![Health with the water of today and questions about the day](docs/images/wellbeing-dark.png) |
| ![Calendar with a month, appointments and the doses of a vitamin](docs/images/calendar-light.png) | ![Meds with what to take today](docs/images/meds-dark.png) |
| ![Math with the steps of a calculation](docs/images/math-light.png) | ![Kana with the strokes of a character](docs/images/kana-dark.png) |
| ![A homepage with its own greeting, small cards and summaries](docs/images/own-home-light.png) | ![Cards with a question and its answer](docs/images/cards-dark.png) |
| ![Chat with an agent that asks before it writes a note](docs/images/chat-light.png) | ![The permissions of an addon by somebody else, each with a switch](docs/images/permissions-light.png) |
| ![The Addon Creator with the parts of a page and its preview](docs/images/creator-light.png) | ![The code of an addon, with its preview](docs/images/creator-code-dark.png) |
| ![Statistics with the tools that were opened in the last weeks](docs/images/statistics-light.png) | ![Server health with memory, processor and tools at rest](docs/images/health-dark.png) |

The [demo](https://lkotlarenko.github.io/Veil/) has the real pages of Notes, Books, Docs, Feeds, Scan, Meds, Finances, Health, Calendar, Text, Cards, Kana, Math and Guide, the statistics, the themes, the homepage and a map of how addons work. Nothing you type there leaves
your browser. All tools that work with files need the program.

## Install

The [download page](https://lkotlarenko.github.io/Veil/download/) finds the right file for your computer. All files are also on the
[release page](https://github.com/lkotlarenko/Veil/releases/latest). They contain everything Veil needs.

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

**Updates** are under **Settings**, **General**. There you can also hide the icon. The port is under **Advanced**. If a new version does not work, Veil goes back to the old one by itself.

**To remove Veil,** choose **Uninstall Veil** under **Settings**, **Advanced**. It offers a backup first and asks whether to keep your
settings. Your pictures and videos always stay.

## Use it on your phone, tablet or TV

1. Choose **Connect a phone** on the homepage and switch on **Allow devices on my Wi-Fi**.
2. Scan the QR code with the camera of the other device, or enter the short code.
3. The first time, the browser of the device shows a warning, because it does not know your
   computer yet. Veil shows the few steps that remove it.

The connection is encrypted. [SECURITY.md](SECURITY.md#use-in-your-network) explains the
warning. Under **Settings**, **Phone & Remote Access** you can see and log out all devices.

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
| [Get help](docs/SUPPORT.md) | [Contributing](CONTRIBUTING.md) |
| [Settings, folders and limits](docs/CONFIGURATION.md) | [Architecture](ARCHITECTURE.md) |
| [Security](SECURITY.md), and how to report a problem | [Signing and releases](docs/SIGNING_AND_RELEASES.md) |
| [Privacy](PRIVACY.md) | [Roadmap](docs/ROADMAP.md) |
| [Help with testing](docs/TESTER_GUIDE.md) | [Translate Veil](docs/TRANSLATING.md) |
| [Measurements](docs/BENCHMARKS.md) | [For maintainers](docs/MAINTAINERS.md) |
| [Changelog](CHANGELOG.md) | [Code of conduct](CODE_OF_CONDUCT.md) |

## Take part

Questions, ideas and addons you made are welcome in the [discussions](https://github.com/lkotlarenko/Veil/discussions). You can also
[try Veil on your devices](docs/TESTER_GUIDE.md) and tell what went wrong, which needs no code. Report security problems
[privately](https://github.com/lkotlarenko/Veil/security/advisories/new).

## Licence

Copyright 2026 Elly (lkotlarenko) and Veil contributors.
[AGPL-3.0-or-later](LICENSE). If you run a modified version for others over a
network, you must offer them its source code. Other people's work is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
