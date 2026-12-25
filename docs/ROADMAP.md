# Roadmap

The rules behind every milestone are in [CLAUDE.md](../CLAUDE.md). Finished work is in
the [changelog](../CHANGELOG.md).

| Milestone | Version | Delivers | Done when |
|---|---|---|---|
| M0 Foundation | 0.9.25 | Licence, rules, tests, CI, no default sources | Released |
| M1A Security | 0.10.0 | Login, network protection, safe outbound requests | Done |
| M1B New core | 0.11.0 | Addon contract, job engine, database, local HTTPS, encrypted secrets, setup in the browser | Done |
| M2 Interface | 0.12.0 | New interface with an addon homepage, phone pairing by QR code, certificate guide, gamepad, on-screen keyboard, optional background service | Done |
| M3 Gallery and Booru Explorer | 0.13.0 | Several folders, index, thumbnails, fast grid, sorting, HEIC, source adapters, rating filter, save to a gallery folder | Done |
| M4 Video addons | 0.14.0 | Video downloader, compressor, converter, one-click setup of ffmpeg and yt-dlp | Done |
| M5 Image editor | 0.15.0 | Edits that never touch the original, presets, watermark, batch export | Done |
| M6 Desktop app | 0.16.0 | Installers, tray icon, signed updates with a way back, uninstall | Done |
| M6.5 Drop | 0.17.0 | Files between your own devices, with a limit, live updates and a way to the other tools | Done |
| M6.6 Videos and text | 0.18.0 | The Editor cuts, joins and reshapes videos. A new addon for everyday work with text, with a finder for hidden characters | Done |
| M6.7 Cards | 0.19.0 | Learning with cards: FSRS, decks, four kinds of cards, pictures and sound, Anki packages in and out | Done |
| M6.8 Folio | 0.20.0, published with 0.21.0 | A reader for comics, manga and books, with own files, OPDS catalogues and Aidoku extensions in a sandbox | Done |
| M6.9 Settings, themes, subtitles, Gallery | 0.21.0 | Tray, port and addons in the settings, a theme studio with a contrast guard, subtitles for videos, albums, tags and pictures from the web in the Gallery | Done |
| M6.10 Kana and Math | 0.22.0 | A trainer for hiragana and katakana that fills decks in Cards, and a toolbox for everyday and technical maths | Done |
| M6.11 Addons by others | 0.23.0 | A documented way to write addons, repositories, and a manager that keeps addons of strangers in a sandbox | Done |
| M6.12 Polish and demo | 0.24.0 | A pass over every screen, controls for accessibility, and Veil's own pages as a demo on GitHub Pages | Done |
| M7 Launch | 1.0.0 | Attack tests of every surface, performance, the whole chain of updates, cleaned-up code | Done |
| 1.1 Paper, notes and safety | 1.1.0 | PDF, Notes, Scan, an own order for the bar, Services, Drop in the cloud, backups, an easier way to write addons | Done |
| 1.2 Pictures, downloads and sound | 1.2.0 | Pictures in Notes, Fetch for downloads, sound in the Editor and a calmer Editor, many more tools in Text | Done |
| 1.3 Your own Veil | 1.3.0 | Addons by others that can do what built-in ones can, a studio for writing them, layouts for the homepage, a pointer for gamepads | Done |
| 1.4 Find, hear and read | 1.4.0 | A search over everything, straight rows and ordered settings, notifications, moving pictures everywhere, a stronger Editor, folders in the Gallery, text recognition in Scan, speech to text | Done |
| 1.5 Day by day | 1.5.0 | A logbook for medicine, a calendar that can also show what other addons plan, and a guide inside Veil | Done |
| 1.6 A Veil for the household | 1.6.0 | Own profiles with own passwords and completely separate data, an owner and members | Done |
| 1.7 Quiet and quick | 1.7.0 | Graphs for addons and the computer, tools that rest while nobody needs them, room for games, new pages on the website | Done | Planned |

## What the principles mean for each milestone

**M1B.** Setup opens in the browser by itself. Network access is a switch in the app.
Traffic to other devices is encrypted. API keys and private keys are encrypted on disk.
A forgotten password needed a command until M2.

**M2.** Every feature is an addon with its own page inside one shell. A phone joins with a
switch, a QR code and one tap, and gets a certificate guide made for it. Veil can start with
the user account if the owner wants that. Everything works with a controller alone. The old
page and `web/compat.py` are deleted.

**M3.** Folders are chosen by clicking. Problems with a file or a site are
explained with a next step.

**M4.** ffmpeg, yt-dlp and a JavaScript runtime are found or downloaded inside the app,
after a clear question. Downloads are checked against pinned checksums. No "nonfree"
builds, and no DRM circumvention.

**M5.** Originals are never encrypted, changed or moved. The preview is made by the same code as
the finished file. No layers, brushes or AI, so that the editor stays small and quick to learn.

**M6.** A small tray or menu-bar app opens Veil, shows its status, and starts, stops,
restarts, updates or uninstalls it. It also switches network access.

| System | Installer |
|---|---|
| Windows | Folder build with Inno Setup |
| macOS | `.app` in a `.dmg`, for Apple silicon and Intel |
| Linux | AppImage and `.deb` |

Python and all libraries are included. No self-extracting single files, because virus
scanners distrust them. Releases have `SHA256SUMS.txt`, build provenance and a signed
update manifest. Signing with SignPath and Apple notarization can be switched on when
the accounts exist.

**M6.5.** Any file goes from one device to another over the own network, never over a cloud. It can
never fill the disk, and never opens as a page. No folders, no previews and no links for people
without a login, so that it stays a place to pass things on.

**M6.6.** Videos follow the same idea as pictures: a small recipe that never touches the original.
Nothing is encoded again if that can be avoided. Text is worked on in the browser itself and never
leaves the device. There are no effects, titles or tracks for sound, so that the Editor stays small.

**M6.7.** Everything lies in the database of this computer, so every device sees the same state without
any service. The order is: the FSRS engine with its tests, decks and cards, the study page with a
gamepad mode, Anki packages, then statistics. Cards from strangers are hostile until proven otherwise:
their text passes a list of allowed elements, and their files are only pictures and sound.

**M6.8.** Three steps, each useful alone: a library with a reader for own files, OPDS catalogues and
backups, then extensions. The extensions run in Deno and not in
`wasmtime`: Veil already sets it up on every system, it adds nothing to the installers, and one process without
permissions holds both the programs and the scripts of web pages that some of them need. An
extension has no files, no programs and no network of its own. Veil ships no repository, no source and
no content, and says so if a site asks for a check that only a real browser passes.

**M6.9.** The settings get four parts: *Program* (tray icon, start with the computer, port),
*Addons* (switch off and on), *Appearance* and *Security*. An addon that is switched off is gone from the
homepage, the menu, the search and every list of tools, and does no work at the start. Its data stays.
A theme is a small set of checked values (colours, roundness, density) and never CSS. All other
colours are worked out from them, so that text and buttons always keep the contrast of WCAG 2.2 AA.
Subtitles become plain cues before a page sees them: no markup, no styles, no positions from the file
except the safe ones. The Gallery keeps albums, tags, favourites and ratings in the database, never in
the files. A folder is added by choosing it, or by an address that the owner confirms. Pictures from the
web are saved into a folder or kept as a bookmark that is shown through Veil.

**M6.10.** *Kana* works without the internet. Its strokes come from a free source whose licence is checked
and recorded, or are drawn for Veil. It hands decks to Cards through a service in the core that
no addon has to know: an addon offers a deck with a name of its own, and an addon that keeps decks takes it
and updates the same cards the next time. *Math* reads what people type with its own small parser. It has
limits for length, depth and the size of numbers, and never runs text as a program. Every tool shows its
steps. People choose which tools they see.

**M6.11.** The rules for addons get a version number and a guide, and the addons of Veil follow them too.
Addons by others are off until the owner allows them, and each one is confirmed with its address, author,
licence and rights. They never run inside Veil:

- Their pages run in a frame with an origin of its own. They have no session, no cookies and no network, and
  talk with Veil only through messages that Veil checks against the confirmed rights.
- Their programs run in the process without permissions that extensions of Folio use, with the same limits.

A damaged addon is switched off by itself and explained. It can never take the name of a built-in addon
or stop Veil from starting.

**M6.12.** Every screen is looked at in five sizes and four themes. The settings get the size of
text, reduced motion, more contrast and a stronger focus ring. The demo on GitHub Pages is built from the real
pages of the newest release. Addons that work inside the browser are usable there, and all others lead to a page about the program
with its downloads.

**M7.** Four parts, in this order:

1. *Attacks.* Every surface is attacked again, and every protection is taken out once to see that a
   test notices. The older messages of the code scanner in `core/filing.py` and `shell/login.js` are
   settled.
2. *Speed and size.* Start, idle work, memory, installers and a Gallery with 50 000 files, compared with 0.20.0.
3. *Errors.* All addons on a phone, with zoom of 200 %, in every theme, with a keyboard and a gamepad.
   Updates from 0.11.0 over 0.16.0, 0.20.0 and 0.24.0 to 1.0.0 lose nothing.
4. *Launch.* Final documents and pictures.

**After 1.0.0** these are still wanted, because no test replaces them: signatures of Windows and Apple, which need paid or approved
accounts, people without technical knowledge who try Veil on their own devices, and a security review by somebody from outside. On Windows, the
program Deno rarely ends right after its start. Veil starts it again and notes how it ended, and the cause is still to be found.

**1.1.0.** In this order, each with its tests before the next one started:

1. *Three tools.* **PDF** works with pages and takes out hidden details. **Notes** has a strip of texts that every device sees at once, and
   notes that can be searched. **Scan** makes a clean document from photos of paper, taken with the phone and finished on the computer,
   without a service that sees the paper.
2. *Your own bar.* People choose which tools are in the bar and in which order, or let Veil order them by use. The counts stay in the database.
   The bar only shows as many as fit, on every screen.
3. *One look.* Scrollbars, lists to choose from, sliders and all other controls follow the theme.
4. *Services.* Storage that somebody already has, by S3 or WebDAV. It is one part of the core with one small module for each kind, and
   every use has a folder of its own with a marker. Private addresses need a switch for that one service.
5. *Drop in the cloud and backups.* Both use services. Backups are encrypted, or they contain no secrets at all. A restore first makes a
   copy of the present state and returns to it if anything fails. Without a schedule, nothing wakes up.
6. *Addons by others.* What the three tools needed becomes part of the guide for addons, and one command tests an addon.
7. *Attacks, speed and documents*, as for 1.0.0.

**1.2.0.** In this order:

1. *Pictures in Notes.* Paste, drop or photograph them, in shared texts and in notes. They are read and written again before they are kept,
   go to other tools through the core, and disappear with their note.
2. *Fetch.* Collects links from a text, looks up names and sizes, and downloads in a queue that survives a restart: several connections for one
   file, a limit for the speed, checksums, and unpacking with the limits of `core/unpacking.py`. Every request goes through `security/outbound.py`.
3. *Editor.* Sound with a waveform, cutting, joining, cleaning, loudness and tags. Pictures, videos and sound share one calm layout: the work in
   the middle, and only the controls of the chosen task.
4. *Text.* A tester for patterns, converters for data, checksums, passwords, tools for lines and saved chains of steps, with a search and favourites.
5. *Attacks, speed and documents*, as for 1.0.0.

**1.3.0.** Starts when 1.2.0 is tagged:

1. *Addons by others* get a database, files, tasks, handing over files, services and a checked way to use ffmpeg. Each ability is declared,
   shown in plain words before the installation, and enforced by the core. An example addon proves it.
2. *A studio for addons* in the settings: a map of Veil, a form that writes the description of an addon, and all colours and parts to look at.
   Drawings explain the documents.
3. *Homepage and looks.* Layouts, an own greeting, a page to start with, and small cards with news that never wake Veil up.
4. *Gamepad.* A pointer moved by the stick, own buttons for every action, and a page that shows what the gamepad sends.
5. *Attacks, speed and documents*, as for 1.0.0.

**1.4.0.** The first two parts change what all addons share, so they come first. The others do not depend on each other.

1. *Order.* Every icon, word and button of a row stands in one line, and a test measures that on every screen. The bar gives every tool the same
   place, and the settings get clear sections with a search.
2. *Search.* One field finds tools, settings and what is inside of the addons. The core asks each addon and knows none of them. Addons that are
   off are not asked, and an answer only leads to a place in its own addon.
3. *Notifications.* Off until somebody wants them. The list is the same on all devices. While nothing is planned, there is no clock running.
   Quiet hours and *Do not disturb* are there from the start.
4. *Moving pictures.* GIF, WebP, APNG and AVIF keep moving in every tool that can keep them so, with limits against pictures that would fill the memory.
5. *Editor.* Finer light and single colours, before and after, and hidden places for pictures. Single frames of moving pictures. Clean sound for videos, and
   details inside of files. Still recipes that never touch the original.
6. *Folders in the Gallery.* A way through folders inside of folders, still with opaque names and never outside of what the owner chose.
7. *Text recognition* in Scan, on this computer, for the languages that somebody sets up with one click.
8. *Speech to text* as a part of the core, for voice memos in Notes and subtitles in the Editor. Nothing that is spoken leaves the computer.
9. *Attacks, speed and documents*, as for 1.0.0.

**1.5.0.** Starts when 1.4.0 is tagged. Everything new keeps its data, times and caches through the parts of the core that an addon is given.
Nothing assumes that there is only one person, so that 1.6.0 can put profiles underneath.

1. *Meds.* A logbook for medicine and supplements: dose, form, colour, instructions and a photo. Schedules with fixed times, every few hours, some
   weekdays, cycles, or only when needed. A list for today with *Taken*, *Taken later* and *Skipped*, a history, streaks, and a supply that
   counts down and reminds in time. A summary to print, and CSV and JSON for an appointment. It keeps what somebody writes down, and never gives medical advice.
2. *Calendar.* Month, week, day and agenda. Own calendars with colours, dates that repeat, reminders, and `.ics` files in and out. Those who want it
   connect a CalDAV account or follow an address with a calendar. Both are off until then, and without a schedule nothing wakes up.
3. *What other addons plan.* The core gets a contract for dates, `core/calendar_feeds.py`. An addon offers dates for a span of time, and the calendar
   shows them without knowing the addon: doses and refills, notes with a date, cards that are due, planned backups. A click opens the addon that they belong to.
4. *Guide.* A tour and a handbook: what every installed tool does, first steps, pairing a phone, the gamepad with the buttons as they are set, ways
   through several tools, keys, and what Veil does for privacy.
5. *Attacks, speed and documents*, as for 1.0.0. Hostile calendars are a part of the attacks: XML that grows without end or reads files, redirects
   to the home network, huge files, dates that repeat for ever, and code in titles.

**1.6.0. Household profiles.** Starts when the owner says so. The separation comes from how the data lies on the disk, not from care in every query.

In the end, the data of the owner stayed where it always was, and only the other people got new folders, see [ARCHITECTURE.md](../ARCHITECTURE.md#household). So an older
installer still finds, saves and deletes everything. Sessions still only live in the memory.

1. *Own database, own folder.* A small `server.db` holds what belongs to the computer: profiles, roles, hashes of passwords, sessions that are tied to a
   profile and a role, port, certificates, tray, start with the computer, updates, installed programs and addons, and which folders the owner gave to whom.
   Each profile has `profiles/<profile_id>/veil.db` and `profiles/<profile_id>/data/`. So a forgotten condition in a query can never show the
   notes, medicine, cards, books, files in Drop, dates, saved pictures, settings, themes or search results of somebody else.
   Who uses Veil alone notices nothing: the update makes the present data the profile of the owner, and nobody has to choose a profile until there is a second one.
2. *Two roles.* The **owner** looks after the computer: creates, renames and switches off members, gives them a new password, deletes them, and decides about
   the network, the certificates, updates, programs, addons by others and services. The owner also opens folders of the Gallery for a member, each one only to read or
   also to write. A new member sees no folder at all. A **member** has an own password, own sessions and paired devices, own look, homepage, bar, gamepad and
   notifications, own data in every addon, and an own backup. Every address for the owner answers a member with `403`.
   Drop stays private. The owner can switch on a shared Drop for the household, with its own folder and its own limit.
3. *Nothing leaks while Veil runs.* The profile comes only from the session on the server, never from an address, a header or a message. Live events, tasks,
   uploads, handed-over files, previews and caches, the search, planned notifications, and the storage of addons by others are separated by profile. Who asks
   for something of another profile gets the same `404` as for something that does not exist.
4. *Backups.* The owner can save and restore everything, encrypted or without secrets as today. A member can only save and restore the own profile.
5. *Tests with several people.* An owner, two members and somebody without a login try every address, method, download, task, event stream, handed-over file,
   search and action of the owner with the wrong account. Every protection is taken out once to see that a test notices.
6. *Attacks, speed and documents*, as for 1.0.0, with an update from 1.5.0 that loses nothing and can be taken back.

**1.7.0.** Starts when 1.6.0 is tagged:

1. *Statistics and Server health.* Graphs about the addons and this computer. They measure only while somebody looks at them.
2. *Rest.* Addons that nobody uses let go of their memory and come back when they are needed, and so do the databases of profiles that nobody uses.
   While a game or another heavy program runs, Veil steps back: less work at once, and no messages on the screen.
3. *Better together.* The ways between the addons get shorter where people really go them.
4. *Website.* Its pages, the demo and the documents follow the new parts.
5. *Attacks, speed and documents*, as for 1.0.0.

In the end, most of the gain came from not loading things at all: Veil starts with fewer parts, and a page fetches a tool when somebody opens it. Going to rest closes databases, helpers and
kept lists. It gives back little memory by itself, because Python keeps the parts of a program that it has loaded once. [ARCHITECTURE.md](../ARCHITECTURE.md#cost) has the numbers.

## Shared parts of the milestones before 1.0.0

These are decided together, so that no addon needs a special case in the core or the shell.

| Part | First used by | Later used by |
|---|---|---|
| Groups on the homepage: **Browse** (Gallery, Booru Explorer, Folio), **Between your devices** (Drop, Notes, Scan), **Words, numbers and learning** (Text, Cards, Kana, Math), **Media tools** | 0.18.0 | 0.19.0, 0.20.0 |
| Kinds of files in `core/media_types.py` that addons hand over. `text` joins pictures, videos and sound | 0.18.0 | `deck` in 0.19.0, `book` in 0.20.0 |
| `keeps_files`: an addon takes files from others, as Drop does | 0.18.0 | Packages of cards, chapters as CBZ |
| `storage` with its own limits, outside of the copy before an update | 0.17.0 | Pictures and sound of cards, covers and chapters |
| `security/unpack.py`: archives with limits for size, number and paths | 0.16.0 | `.apkg`, `.cbz`, `.aix` |
| Jobs with progress, stop and a check of the disk | 0.11.0 | Import, export, downloads of chapters |
| `security/outbound.py` as the only way to the internet | 0.10.0 | OPDS, repositories, every request of an extension |

| Switching addons off and on, with the reason why one is off | 0.21.0 | Addons by others, broken addons (0.23.0) |
| Design values as checked data (`tokens.css` stays the only place for sizes) | 0.21.0 | Frames of addons by others (0.23.0), contrast and size of text (0.24.0) |
| Subtitles as plain cues, and one viewer for videos | 0.21.0 | Gallery, Drop, Editor |
| Decks that one addon offers and another one keeps, through the core | 0.22.0 | Kana to Cards, later addons by others |
| Pages that work without the program | 0.18.0 (Text) | Math and Kana (0.22.0), the demo (0.24.0) |
| Programs without permissions that only talk with Veil | 0.20.0 (extensions of Folio) | Addons by others (0.23.0) |

Each addon has its own numbered steps in the database, named after its id. No addon reads the tables
of another one, and a released step never changes. So 0.19.0 and 0.20.0 only add tables. 0.18.0 needs none.
