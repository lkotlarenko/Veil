# Architecture

*This describes Veil 2.9.1.* It is the short version: how the parts fit together, and where to read on. The rules are in [CLAUDE.md](CLAUDE.md), all settings and
limits in [docs/CONFIGURATION.md](docs/CONFIGURATION.md), and what protects Veil in [SECURITY.md](SECURITY.md).

**New here?** Read this page and [How to add an addon](docs/architecture/addons.md#how-to-add-an-addon). They are enough for a first change.

| Read on | About |
|---|---|
| [The core and the shell](docs/architecture/core.md) | People, jobs, languages, messages, backups, data, the page, the installed program |
| [How the protection is built](docs/architecture/security.md) | Encryption, pairing, other programs, services, addons by others |
| [The tools](docs/architecture/addons.md) | How to add one, and how each built-in one works |
| [Shared parts](docs/architecture/subsystems.md) | Moving pictures, formatted texts, tables, the website |
| [For maintainers](docs/MAINTAINERS.md) | Checks, changes of the database, releases |
| [Measurements](docs/BENCHMARKS.md) | What Veil needs, and how to measure it yourself |

## Overview

```text
scripts/
  start.py      sets up the packages, then starts Veil
  i18n_check.py finds texts without a translation
  check.py      runs what CI runs
  addon.py      starts, checks and packs an addon for others
  build_*.py    build the programs and installers
  release_*.py, update_manifest.py, keygen_signing.py   what a release needs
packaging/      what each system wants to know about an installed program
src/veil/
  __main__.py   command line            app.py      puts everything together
  legacy.py     imports 0.10.0 data        space.py, household.py   the parts of one person, and all people
  network.py    who can reach Veil         locales/    translations of everything that is not in an addon
  web/          HTTP and HTTPS, request checks, the page
  addons/       one folder for each addon, with its own page in ui/
  desktop/      the launcher, the icon next to the clock, uninstalling
  core/         database, settings, jobs, events, programs, addon contract
  security/     login, secrets, certificates, files, internet access
```

Imports point inward: `web -> addons -> core and security`. The core never imports an
addon, addons never import each other, and there are no import cycles.
`tests/test_layers.py` checks this.

```mermaid
flowchart TB
  page["Page in the browser<br>web/static and the ui folder of each addon"]
  subgraph veil["Veil"]
    direction TB
    web["web<br>HTTPS, checks, routes"]
    addons["addons<br>one folder for each"]
    inner["core and security<br>jobs, database, settings, files,<br>login, secrets, ways to the internet"]
    web -->|uses| addons
    web -->|uses| inner
    addons -->|use| inner
  end
  page <-->|"HTTPS, JSON and live events"| web
  inner <--> disk[("Folders and database")]
  inner <--> net(["Public internet"])
```

An arrow between two parts of Veil means "may import". There is none back, and none from one addon to another. So an addon can be
removed, and the rest still works.

| Part | Task |
|---|---|
| `web/server.py` | Uvicorn with one port for HTTP and HTTPS and without idle wake-ups |
| `web/guard.py` | Every check before a request reaches a handler, and all headers |
| `web/account.py`, `web/system.py` | Login, pairing and devices; addons, settings, network, certificate, jobs, events |
| `core/contract.py`, `core/manifest.py`, `core/registry.py` | What an addon is and may use, its description, and which ones are on |
| `core/community/`, `web/community.py` | Addons by other people: finding, installing, services, their programs |
| `core/sandbox/` | How a program in Deno talks with Veil |
| `core/capabilities.py`, `core/permissions.py`, `core/routes.py` | What an addon may use, how that is said to people, and the addresses it answers |
| `core/job.py`, `core/jobs.py`, `core/zipping.py` | One background job, the engine that runs them, ZIP files |
| `core/events.py`, `core/paging.py` | Live events, lists that are never sent twice |
| `core/database.py`, `core/settings.py` | SQLite with numbered updates, typed settings |
| `core/process.py` | The only way to start another program |
| `core/addresses.py` | Which address other devices can use, also while a VPN runs |
| `tunnel.py`, `core/tailnet.py`, `web/tunnel.py` | The private way from outside: what the owner switched on, the few questions that Veil may ask Tailscale, and the page for it |
| `security/forwarded.py` | Which requests were passed on by another program, and whose they are |
| `core/picker.py` | Choosing folders without showing real paths |
| `core/workers.py` | Separate processes for risky work, ended after 20 idle seconds |
| `core/startup.py` | Starting Veil with the user account |
| `core/amounts.py` | Whether something from outside is a number that can be calculated with |
| `core/described.py`, `core/stands.py`, `core/lifecycle.py` | What is known about an addon without loading it, its place while it comes and goes, and when that happens |
| `core/i18n.py`, `locales/` | The languages of Veil |
| `core/sharing.py` | What people show each other on purpose |
| `core/diagnostics/` | Notes about crashes, safe mode and the report for whoever repairs Veil |
| `core/shortcut.py` | The icon on the desktop |
| `core/governor.py`, `core/condition.py` | Whether the computer is busy, and what Veil uses itself |
| `core/statistics.py`, `core/measures.py`, `core/figures.py`, `web/statistics.py` | How one person uses Veil, and graphs of addons |
| `core/updates.py`, `core/versions.py`, `core/snapshot.py` | Fetching new versions, which one runs, a copy of the data |
| `security/updates.py`, `security/trusted_keys.py` | Which updates are genuine |
| `security/unpack.py` | The only way to open an archive |
| `web/upkeep.py` | Updates, helper programs, restart and removal for the page |
| `security/requests.py`, `security/auth.py` | Allowed `Host` and `Origin`, password, sessions |
| `security/pairing.py`, `web/qr.py` | One-time codes for other devices, QR codes |
| `security/outbound.py` | The only way to the internet |
| `security/service_client.py` | The way to a storage service or a calendar server, which may be in the home network |
| `core/household/` | Who there is, which folders are open for them, what they share, and how they get into a backup |
| `core/calendar_feeds.py` | Dates of addons that a calendar can show, without either knowing the other |
| `core/web/` | Searching the web with the engines of one person, and reading the text of a page |
| `core/services/` | Storage services: S3, WebDAV and the folder that a part of Veil has there |
| `security/proxy.py` | The way to the internet for programs that Veil starts |
| `core/media/` | FFmpeg, writing pictures, fonts, and jobs that make new files |
| `core/pdf/` | Everything that has to do with the inside of a PDF |
| `core/text/` | Formatted texts as plain data, and reading them from HTML and Markdown |
| `security/paths.py`, `security/files.py` | The only way to the user's files; private files |
| `security/secrets.py`, `security/tls.py` | Encrypted secrets, certificates |

## Life of a request

1. The connection counts against the total and per-address limits. Its first byte
   tells whether it is HTTPS. Headers and body must arrive within 20 seconds.
2. `Host` must be an address Veil listens on. The computer's own name only counts over
   HTTPS, where a certificate proves it.
3. A plain HTTP request from another device is sent on to HTTPS.
4. A `POST` must come from the same origin and be JSON.
5. Everything except the page, login, setup, session info and health check needs a
   session cookie. A `POST` also needs the session's CSRF token.
6. The session says whose request it is, and nothing else does. The handler only gets the `Space` of this person. A route that belongs to the computer answers
   everybody but the owner with `403`.
7. The handler runs in a thread, so it never blocks the server. A `Problem` becomes a
   short message for the user. Any other error is logged and shown without details.

## Where to change what

| You want to | Look at |
|---|---|
| Add a tool | A new folder in `addons/`, and one line in `app.py` |
| Change what a tool shows | `addons/<id>/ui/index.js`, with the parts of `kit/` and `components/` |
| Change what a tool does | `addons/<id>/addon.py`. Its table of routes shows where each request ends up |
| Keep something new | The migrations of the addon, often in `tables.py`. [For maintainers](docs/MAINTAINERS.md#change-the-database) has the rules |
| Add a setting of a tool | `settings_schema` in its `veil-addon.json`. The page builds the form from it |
| Add a setting of Veil | `SETTINGS` in `app.py` and `web/static/shell/settings*.js`. Name it in `settings-map.js`, so that the search finds it |
| Change a colour or a size | `web/static/tokens.css`. Components never contain one of their own |
| Reach something on the internet | `context.outbound`, which is `security/outbound.py` and the only way |
| Start another program | `core/process.py`, and `core/binaries.py` if Veil has to set it up first |
| Read a file that could be dangerous | A worker like `core/media/picture_worker.py`, with its name in `core/packaged.py` |
| Say something to people | `t()` in Python and in the page, then `scripts/i18n_check.py` |
| Remind somebody | `core/notifications/`. An addon only announces its next moment |
| Offer something to other tools | `accepts`, `shares`, `dates`, `measures` or `can_search` in its description |

## The ideas behind it

**Everything a person can do is an addon.** It describes itself in `veil-addon.json` and gets everything from its `AddonContext`. The shell shows whatever the registry names, so no file outside of an addon knows
its name, except the list in `app.py`. [More](docs/architecture/addons.md#how-to-add-an-addon)

**People are kept apart by where their data lies.** Each has a `Space` with an own database and own addon objects. What belongs to the computer is in the `Application`, once. What people share on purpose goes only
through `core/sharing.py`. [More](docs/architecture/core.md#users)

**Nothing runs while nobody needs it.** Addons load at their first use and rest afterwards. There are no loops that look for something: threads sleep until the next moment that is already known.
[More](docs/architecture/core.md#cold-warm-and-at-rest)

**Long work is a job.** It has progress, a limit of time and space, and can be stopped. It survives a restart, and steps back while the computer is busy with a game or a recording.
[More](docs/architecture/core.md#jobs)

**Risky work happens in processes of their own.** Files from outside are read by helpers with little memory and no network, which end after 20 idle seconds. Whatever they answer is checked like anything else from
outside. [More](docs/architecture/security.md#other-programs)

**There is one way to everything dangerous.** Files, archives, the internet, programs and secrets each have one module that checks. A second way is a fault, even if it is safe.
[More](docs/architecture/security.md)

**New files appear complete or not at all.** Veil writes to a temporary name, checks the result and renames it. Originals are never written over. Where a smaller file takes the place of one (`swap_file`, in `gallery/swapping.py`), the original goes into the recycle bin first.

**The page has no build step.** Native modules, checked types, one set of design tokens. Every device ends up as the same actions, so a page that works with a keyboard works with a gamepad.
[More](docs/architecture/core.md#page)

**An update can always go back.** The launcher keeps two versions and a copy of the data, and tries a new one only once. [More](docs/architecture/core.md#installed-veil)

## Tests

`tests/test_exploits.py` attacks a running server from outside and knows nothing about
the code. `tests/test_ui.py` uses the page in a real browser, also with a simulated
gamepad alone. The other `test_ui_*.py` do the same for single addons, and run the rules of Text and of cutting videos. All tests use fake servers on this computer. The test setup blocks every
other connection and never touches the real key store.

`tests/test_ui_screens.py` opens every screen in 24 looks, which are listed in `tests/looks.py`: five sizes from 320 to 1920 pixels, 200 % zoom, large text,
three languages, wide letters, and light, dark, own and high-contrast themes. It finds small or pale text, small buttons, broken words, words that leave their place, pages that are too wide and missing names or headings.
`tests/test_ui_site.py` does this for the website, which it serves from a folder without a program.

`tests/test_nonsense.py` sends requests that no page would send, and `tests/test_odd_values.py` takes files that are right and puts something absurd into each place, one after the other. The answer is always
clear, and never an internal error.

`tests/test_sharing.py` lets one person share something of every kind, and tries to get more than that as the receiver and as a third person.
`tests/test_household_attacks.py` puts something into every part of Veil for one person, and tries every route as another person, as a member and as a stranger. The other `test_household*.py` test
folders, backups and the shared Drop, and `tests/test_ui_household.py` two people in one browser.

`tests/test_ui_languages.py` opens every page with made-up words that are a third longer, and `tests/test_ui_translations.py` with the real translations. Both look for texts that lost their place on a small phone.

`tests/test_signed_updates.py` attacks manifests, and `tests/test_launcher.py` starts versions that crash,
hang or lie. `tests/installed.py` tries a finished installer on a real system: start, signed update,
broken update with its way back, removal. The workflow **Installers** runs it on all three.

`tests/test_community.py`, `tests/test_community_programs.py` and `tests/test_ui_community.py` install addons that attack Veil: false lists and
packages, a page that tries every way out of its frame, and a program that tries every way out of Deno. `tests/test_kit.py`, `tests/test_kit_programs.py` and
`tests/test_ui_kit.py` do the same for the database, the library, services, FFmpeg and everything outside of the page. `tests/test_studio.py` installs the first files
of the studio and uses them.
