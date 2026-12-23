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
| M6.6 Videos and text | 0.18.0 | The Editor cuts, joins and reshapes videos. A new addon for everyday work with text, with a finder for hidden characters | In progress |
| M6.7 Cards | 0.19.0 | Learning with cards: FSRS, decks, four kinds of cards, pictures and sound, Anki packages in and out | Planned |
| M6.8 Folio | 0.20.0 | A reader for comics, manga and books, with own files, OPDS catalogues and Aidoku extensions in a sandbox | Planned |
| M7 Launch | 1.0.0 | Performance, accessibility, outside security review, documentation | No open serious findings |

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
backups, then extensions. Before the third step, `wasmtime` and the Deno that Veil already sets up are
compared for size, support on every system and isolation, and the result is written down here. An
extension has no files, no programs and no network of its own. Veil ships no repository, no source and
no content, and says so if a site asks for a check that only a real browser passes.

**M7.** Four parts, in this order:

1. *Real people and devices.* People without technical knowledge install, pair, update and
   uninstall Veil on all three systems, with real phones, gamepads and a TV. What confuses them is
   changed.
2. *Accessibility.* A check of all addons with screen readers on each system, zoom of 200 % and
   reduced motion. A short guide for people who test Veil for the first time.
3. *Outside security review.* Somebody who did not build Veil attacks the network, updates and
   downloader. Every finding gets a test. The four older messages
   of the code scanner in `core/filing.py` and `shell/login.js` are settled or explained.
4. *Launch.* Signatures of Windows and Apple if the accounts exist, final pictures and documents, a
   week with a release candidate, then 1.0.0.

## Shared parts of the milestones before 1.0.0

These are decided together, so that no addon needs a special case in the core or the shell.

| Part | First used by | Later used by |
|---|---|---|
| Groups on the homepage: **Browse** (Gallery, Booru Explorer, Folio), **Between your devices** (Drop), **Words and learning** (Text, Cards), **Media tools** | 0.18.0 | 0.19.0, 0.20.0 |
| Kinds of files in `core/media_types.py` that addons hand over. `text` joins pictures, videos and sound | 0.18.0 | `deck` in 0.19.0, `book` in 0.20.0 |
| `keeps_files`: an addon takes files from others, as Drop does | 0.18.0 | Packages of cards, chapters as CBZ |
| `storage` with its own limits, outside of the copy before an update | 0.17.0 | Pictures and sound of cards, covers and chapters |
| `security/unpack.py`: archives with limits for size, number and paths | 0.16.0 | `.apkg`, `.cbz`, `.aix` |
| Jobs with progress, stop and a check of the disk | 0.11.0 | Import, export, downloads of chapters |
| `security/outbound.py` as the only way to the internet | 0.10.0 | OPDS, repositories, every request of an extension |

Each addon has its own numbered steps in the database, named after its id. No addon reads the tables
of another one, and a released step never changes. So 0.19.0 and 0.20.0 only add tables. 0.18.0 needs none.
