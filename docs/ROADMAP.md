# Roadmap

The rules behind every milestone are in [CLAUDE.md](../CLAUDE.md). Finished work is in
the [changelog](../CHANGELOG.md).

| Milestone | Version | Delivers | Done when |
|---|---|---|---|
| M0 Foundation | 0.9.25 | Licence, rules, tests, CI, no default sources | Released |
| M1A Security | 0.10.0 | Login, network protection, safe outbound requests | Done |
| M1B New core | 0.11.0 | Tool contract, job engine, database, local HTTPS, encrypted secrets, setup in the browser | Done |
| M2 Interface | 0.12.0 | Design system, app shell, certificate and phone setup by QR code, gamepad, on-screen keyboard | Every flow works with only a controller, and nobody needs a terminal |
| M3 Gallery and sources | 0.13.0 | Grid, thumbnails, several folders, folder picker, sorting, save to folder | A library of 50,000 files stays responsive |
| M4 Video tools | 0.14.0 | Video downloader, compressor, converter, one-click setup of ffmpeg and yt-dlp | Cancel, timeout and full disk are tested |
| M5 Image editor | 0.15.0 | Edits that never touch the original, presets, batch export | Preview and export match |
| M6 Desktop app | 0.16.0 | Installers, tray icon, background service, updates, uninstall | A broken update recovers by itself on all three systems |
| M7 Launch | 1.0.0 | Performance, accessibility, outside security review, documentation | No open serious findings |

## What the principles mean for each milestone

**M1B.** Setup opens in the browser by itself. Network access is a switch in the app.
Traffic to other devices is encrypted. API keys and private keys are encrypted on disk.
A forgotten password still needs a command until M2 or M6 offers another way.

**M2.** A guided page lets a phone or computer trust Veil's certificate, with steps for
each system and a QR code. A second QR code pairs a phone. All text is rewritten in
plain language. Folders are chosen by clicking. The old page and
`web/compat.py` are deleted.

**M3.** Every hold gesture gets a visible button. Problems with a file or a site are
explained with a next step.

**M4.** ffmpeg, yt-dlp and a JavaScript runtime are found or downloaded inside the app,
after a clear question. Downloads are checked against pinned checksums. No "nonfree"
builds, and no DRM circumvention.

**M5.** Originals are never encrypted, changed or moved.

**M6.** A small tray or menu-bar app opens Veil, shows its status, and starts, stops,
restarts, updates or uninstalls it. It also switches network access.

| System | Installer | Background service |
|---|---|---|
| Windows | Folder build with Inno Setup | Starts with the user account |
| macOS | `.app` in a `.dmg` | LaunchAgent |
| Linux | AppImage and native package | `systemd --user` |

Python and all libraries are included. No self-extracting single files, because virus
scanners distrust them. Releases have `SHA256SUMS.txt`, build provenance and a signed
update manifest. Signing with SignPath and Apple notarization can be switched on when
the accounts exist.

**M7.** People without technical knowledge test installing, pairing, updating and
uninstalling on all three systems.
