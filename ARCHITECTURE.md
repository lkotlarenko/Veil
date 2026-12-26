# Architecture

This describes how Veil is built today. The rules are in [CLAUDE.md](CLAUDE.md), all settings and
limits in [docs/CONFIGURATION.md](docs/CONFIGURATION.md), and what protects Veil in [SECURITY.md](SECURITY.md).

**New here?** Read the overview, [Life of a request](#life-of-a-request) and [How to add an addon](#how-to-add-an-addon). They are enough for a
first change. Everything after that is about one part each, for the day on which you work on it.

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

## Users

Several people can use one Veil. What keeps them apart is how the data lies on the disk, not care in every query.

```mermaid
flowchart TB
  request["Request with a session"] --> guard["web/guard.py<br>whose session is it?"]
  guard --> anna & owner
  subgraph app["Application: the computer, once"]
    direction TB
    subgraph owner["Space of the owner"]
      o["Addons, jobs, events, settings,<br>secrets, notifications, picker"]
    end
    subgraph anna["Space of Anna"]
      a["Addons, jobs, events, settings,<br>secrets, notifications, picker"]
    end
    host["Server, network, certificate, programs,<br>updates, services, addons by others"]
  end
  owner --> od[("veil.db<br>of the owner")]
  anna --> ad[("veil.db<br>of Anna")]
  host --> hd[("server.db")]
```

| Part | Task |
|---|---|
| `space.py` | `Space`: everything that belongs to one person, with an own set of addon objects |
| `household.py` | `Household`: opens and closes spaces, and what only the owner may do with people |
| `core/household/people.py` | Profiles, hashes of passwords, invitations and open folders |
| `core/household/portraits.py` | The pictures of people. Each is written anew as a small WebP, so nothing else in a file gets in |
| `core/household/host.py` | `server.db`, and moving there what older versions kept in the database of the owner |
| `core/household/common.py` | `Commons`: what an addon offers to all people together, such as the shared Drop |
| `core/household/copies.py`, `keys.py` | How everybody gets into a backup of the owner, and how keys end |
| `security/paths.py` | `FolderRights`: which folders somebody may use, only to look or also to change |

**Where it lies.** The data of the owner is where it always was: `veil.db`, `auth.json` and `backups/files`. Everything else is in `backups/household`: `server.db`, a folder in `profiles` for
each other person, and `shared`. The launcher that copies the data before an update, and the uninstaller that deletes it, belong to the version that somebody installed once, and an update never replaces
them. They only know these names. So nothing else would have been safe for people who started with 0.16.0. If an update fails, the launcher brings the database of the owner back, and
`database.fit` does the same for all others from the copy that each makes before it changes.

**Rules.**

- An addon gets its `AddonContext` and does not know that there are other people. `context.seat` says who somebody is only for what is shared, and `context.common` is that shared part or `None`.
- `context.rights.check_change(path)` comes before every change of a file in a folder of the user. Members cannot choose folders, only get them.
- What people share on purpose goes through `core/sharing.py`, and only through it. A row in `shares` (in `server.db`) says who gave what to whom, and how. Somebody who got something only knows the id of the
  share. `Sharing.opened` looks up the row for every request, checks person, answer and mode, opens the space of the giver, and lets the addon there describe the thing. So nothing has to be copied to take it back,
  and an id of a note or a file never comes from the other person. If the thing is gone, or its `mark` shows that the same id is something new, the share ends.
- An addon lists what can be shared in `shares` and answers `shared_item`, `shared_file`, `change_shared`, `pack_shared` and `unpack_shared`. All of them speak the same words, so one page (`shell/shares.js`) shows
  every kind. A copy is packed in the space of the giver and unpacked by the same addon in the space of the receiver, as a task of the receiver.
- A route for the computer is marked with `owner=True`. `tests/test_household_attacks.py` lists all of them and fails for a new route that is in no list.
- Unknown ids and those of other people get the same `404`.
- Members have no storage services, reach no server in the home network, and never write to the screen of the computer.
- Files are answered with `Vary: Cookie`, and `kit/memory.js` keeps what a browser remembers for each person. So two people can share a browser.
- All people together share the threads, the processes and the limits for jobs. Only somebody who is switched on has an open space.

## Cold, warm and at rest

Nobody in Veil holds an addon. They hold its `Stand`, which knows its description and gets the addon when it is needed.

```mermaid
stateDiagram-v2
  direction LR
  [*] --> cold: Veil starts
  cold --> warm: first request, task or search
  warm --> rest: nobody uses it
  rest --> warm: a request, a task or its own moment
  state "Cold, only about.py is loaded" as cold
  state "Warm" as warm
  state "At rest, closed" as rest
```

- **Cold.** At the start, Veil loads only the descriptions. `Later` announces how many steps for the database an addon has. The addon is loaded for them only if one is new. `tests/test_rest.py` lists what may not be loaded.
- **Warm.** `Stand.using()` and `enter()` count who uses the addon, also while an answer is still on its way or a task runs. It never rests before the last one is done.
- **At rest.** `core/lifecycle.py` has one thread that sleeps until the next moment at which something may rest or has to wake up. If there is none, there is no thread. The same happens to the `Space` of a person
  who is not there: its database closes. Only a session of this person or a reminder opens it again.
- **Rhythm.** Veil remembers the usual pause between two uses, and waits longer for somebody who comes back soon. If something is needed again right after it went to rest, the patience doubles, at most four times. So nothing is
  put away and fetched again all the time.
- **What it brings.** Resting closes databases, helpers and lists. Python keeps the parts of a program that it has loaded once, so most of the gain is in what is never loaded, see [Cost](#cost).

`web/guard.py` checks the origin, the session and its token before the waking. A stranger never makes Veil load anything.

## Stepping back

`core/governor.py` decides whether the computer has time. It looks once when a task starts or a message is about to pop up, and an answer counts for 20 seconds. Only while a task waits, it looks again every 5 minutes.
There are no other looks.

| System | What it can see |
|---|---|
| Linux | Processor without the helpers of Veil, load of AMD graphics cards, free memory, names of programs |
| Windows | Processor, free memory, a program in full screen, names of programs |
| macOS | Load of the processor, names of programs |

On Windows and macOS, the processor does not count while Veil works itself, because the system does not tell both apart. While the computer is busy, tasks with `background=True` wait for up to 12 hours. Nobody asked for those, such as
looking for new files. All others run one at a time, with a quarter of the cores and at most two. Messages stay in the list. A waiting task can always be started by hand. Names of programs are compared and forgotten.

## Languages

English stands in the code and is the key of every translation, so it loads nothing. `core/i18n.py` and `kit/i18n.js` follow the same rules for plurals, numbers and dates.

- **Which one.** The choice of the person counts, then the cookie `veil_language` of the page for logging in, then what the browser asks for. `web/guard.py` sets it for one request, and a task or a reminder keeps the language of the person it belongs to.
- **When.** Python marks texts that are written down early with `N`. Such a `Text` remembers its key and its values, and becomes a translation only on its way out. Messages of a `Problem` do the same by themselves.
- **What is loaded.** A page gets the words of the shell part that it needs, and those of an addon together with the page of this addon. The server reads a catalog when somebody uses it for the first time.
- **Addons by others** bring `words` in their manifest. Veil checks them like everything else from outside, and shows them as text only.

`scripts/i18n_check.py` reads the code without running it and compares every marked text with every catalog. [docs/TRANSLATING.md](docs/TRANSLATING.md) explains the files.

## When something goes wrong

`core/diagnostics/crash.py` writes a small file when Veil starts and takes it away when Veil ends. If it is still there at the next start, something went wrong. The program behind the icon also sees the end of Veil at once, and starts it again.

| Crashes within 10 minutes | What happens |
|---|---|
| 1 or 2 | Veil starts normally and tells the owner |
| 3 or more | Safe mode: no addons by others, no automatic backups, no unfinished tasks. Reminders still come |
| 6 | Veil stays closed, and a message of the system says so |

The trail, the notes about crashes and the report only take what cannot be private: names of modules and functions, line numbers, kinds of errors and texts from the code of Veil. Nothing has to be cleaned afterwards. As a second lock,
`report.py` searches the finished report for names, folders and addresses of this computer. Nothing is sent. The page shows the whole report first, and the owner copies it.

## Statistics and server health

`core/statistics.py` writes one number for each day, tool and kind into the database of the person. Everything else is worked out when somebody looks: `figures()` of the addons that have some, and the size of files, for at most 2 seconds.
Looking closer at one tool reads its `measures` for the chosen time and the time before, adds them up for each day, week, month or year in `core/measures.py`, and asks `insight()` for lists such as the genres heard most.
What leaves no trace, such as a file that went through Drop, is a `counted` measure: the addon calls `context.count()`, and the person can switch that off with the rest. Whatever fails is left out, and nothing private gets into the log.
Server health belongs to the owner. The page asks every few seconds while it is visible, and the server keeps nothing of it. `kit/chart.js` draws all graphs, with a table for each of them.

## How to add an addon

This is about addons that are a part of Veil. [Write an addon](docs/ADDON_SDK.md) explains those by other people, and the
file `veil-addon.json` that both use.

1. Create `src/veil/addons/<id>/veil-addon.json`, which says what the addon is and what it needs, `about.py` with a subclass of
   `Described`, and `addon.py` with a subclass of that and of `Addon`.
2. Create `src/veil/addons/<id>/ui/index.js` with its page, and `style.css` if needed.
3. Add the class of `about.py` to `ADDONS` in `src/veil/app.py`. Nothing else changes. The homepage,
   navigation and settings show the addon by themselves.

```json
{
  "sdk_version": 1, "id": "notes", "name": "Notes", "version": "1.0.0", "author": "Your name", "license": "AGPL-3.0-or-later",
  "description": "A place for short notes.", "icon": "notebook", "category": "browse",
  "permissions": { "folders": ["folders"], "input_files": true, "programs": ["ffmpeg"] },
  "accepts": { "action": "Attach to a note", "kinds": ["image"] },
  "settings_schema": [{ "name": "folders", "kind": "folders", "label": "Folder with your notes", "maximum": 1 }]
}
```

```python
# about.py: all that Veil loads at the start. Everything in veil-addon.json becomes an attribute.
class AboutNotes(Described):
    migrations = Later(1, _tables)  # _tables imports and returns the steps below.

    @classmethod
    def load(cls) -> type[Addon]:
        from veil.addons.notes.addon import NotesAddon

        return NotesAddon


class NotesAddon(AboutNotes, Addon):  # addon.py: loaded when somebody needs it.
    migrations = (("CREATE TABLE notes (text TEXT NOT NULL)",),)

    @property
    def routes(self) -> Sequence[Route]:
        return (Route("POST", "export", self.export),)

    @property
    def job_handlers(self) -> Mapping[str, JobHandler]:
        return {"export": JobHandler(run=self._run_export)}

    def export(self, call: Call) -> Reply:
        return {"job": self.context.submit("export", {}, title="Export").snapshot()}
```

```js
/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const run = async () => host.watchJob((await host.api('export', {})).job);
  host.fill(host.root, host.h('h1', { tabIndex: -1 }, host.addon.name),
    host.button({ label: 'Export', first: true, onClick: () => { void run(); } }));
  return { show: path => {}, receive: files => {} };
}
```

- **Routes** appear below `/api/addons/<id>/` and are always behind the login.
- **Settings** appear on the settings page by themselves. The kinds are `text`,
  `number`, `switch`, `choice`, `folders` and `secret`. Folders are chosen by clicking. The
  page only knows their names and random ids.
- **Capabilities** list folders, internet access and programs. `AddonContext` refuses
  everything that is not listed. This prevents mistakes. It is not a sandbox against
  hostile code, so only add addons you trust.
- **Shared folders.** A `folders` setting with `"shared": true` lets other addons put new files
  there. They need the capability `shared_folders` and only know `context.shared`. The addon
  that owns the folder hears about new files in `files_added`. Neither imports the other.
- **Other programs** such as FFmpeg are named in `programs`. `host.setupCard()`
  returns a card with one button if one is missing, or nothing. See [Other programs](#other-programs).
- **Subtitles.** An addon that offers videos can offer files of the kind `subtitle`, too. `core/subtitles.py` finds the ones next to
  a video and turns them into times and plain text. The viewer asks for them if an item has a `ref`.
- **Loading and resting.** `about.py` imports nothing heavy, and `tests/test_rest.py` watches over that. Whoever needs an addon goes through its `Stand`, see [Cold, warm and at rest](#cold-warm-and-at-rest). An addon
  that holds something which must not be lost says so in `may_rest()`, or hands it over in `carry_over()` and `carry_on()`. One that does something by itself declares `own_times` and asks for one moment with `context.wake_at()`.
- **Found and counted.** With `can_search`, the search asks `find_items`. With `tells_figures`, `figures()` returns graphs for the statistics, see `core/figures.py`.
- **Off and on.** The owner can switch every addon off while Veil runs. `AddonRegistry` then closes it: its routes, jobs and offers are
  gone. Everything that runs beside requests must end in `close()`.
- **Category** is a key of `CATEGORIES` in `core/manifest.py`. The homepage shows headings
  as soon as the addons use more than one.
- **Handing over files.** An addon with `accepts`
  appears as a choice wherever another addon shows such files. An addon with `offers_files`
  answers `find_files` and `locate_file`. Between them only references travel, such as
  `gallery:12`. `context.inputs.open()` asks the owner of the file to find and check it
  again each time, so a reference is never a path. In the page, `host.sendTo()` hands files
  over, and `receive` gets them. `context.inputs.add_beside()` asks the owner of a video to put subtitles next to it. The owner checks who may change the folder,
  and never replaces a file.

  ```mermaid
  sequenceDiagram
    participant G as Page of the Gallery
    participant S as Shell
    participant C as Page of the Compressor
    participant A as Compressor
    participant K as Core
    participant F as Gallery
    G->>S: sendTo the reference gallery:12
    S->>C: receive the reference gallery:12
    C->>A: start with gallery:12
    A->>K: context.inputs.open gallery:12
    K->>F: locate_file 12
    F-->>K: the file, found and checked now
    K-->>A: the open file, never its path to the page
  ```

  Both addons only talk with the core and the shell, and neither knows the name of the other one.
- **Uploads** for a tool are streamed to a private folder and get a reference, too. They are removed
  after a day.
- **Receiving files itself.** A `Route` with `upload` gets the body as it arrives instead of JSON. Its
  function returns a `Receiver` with `write`, `finish` and `close`, and must check the announced length.
- **Storage.** With the capability `storage`, `context.storage` is a private folder for files that
  only this addon knows. It must limit them itself. The folder is not copied before an update.
- **Cards.** With the capability `study_cards`, an addon can give flash cards to one that keeps them. `context.card_keepers()`
  lists those, and `context.keep_cards(keeper, deck, cards)` hands over `StudyCard`s, see `core/learning.py`. Each has a key of its
  own, so giving it again updates the card. An addon that keeps cards declares `keeps_cards` and has `keep_cards()`.
- **Live news.** After `context.tell_pages()`, every open page of the addon hears it in
  `host.onChange()` and loads its state again. The news itself contains nothing.
- **Checks for settings** that need more than a range go into `context.settings.checks`.
- **Tools that make new files** build on `FileTool` in `core/media/work.py`. The addon only
  writes the function that makes one file. Checks, progress, stopping, free names, the folder
  or the download, and files that did not work are the same for all of them. `host.fileTool()`
  is the page for it, and the addon only brings its options. See Compressor and Converter. An
  addon with a page of its own, such as the Editor, uses the same parts one by one.
- **State** from `new_state()` belongs to one logged-in browser.
- **A page that is not needed** leaves nothing behind: `host.signal` ends its listeners and requests, and `canClose()` says that nothing would be lost. The shell keeps a few hidden pages and closes the others.
- **The page** gets everything from `host`: requests, dialogs, messages, a grid for lists of
  any length, the viewer, and settings. It imports nothing from the shell or other addons.
  Everything in `ui` can be read without a login, so it must not contain anything private.
- Never change a released migration. Add a new one.

`tests/test_contract.py` contains a complete example that no other file knows about.

## Jobs

Anything longer than about a second is a job: `queued`, `running`, then `succeeded`,
`failed` or `cancelled`. Jobs are rows in the database, so they survive a restart.

- Each job has its own folder in the cache, a time limit and a size limit. Free disk
  space is checked before and during the work.
- A handler calls `job.check()` often. To interrupt a wait, it registers an action with
  `job.on_stop()`, such as closing a connection. This also works on Windows.
- After a crash, jobs marked `resume` start again, at most twice. Others are shown as
  failed with an explanation. Unknown folders are deleted.
- Jobs belong to this Veil, not to one browser. Every logged-in device of the owner
  sees them.

`/api/events` reports progress as server-sent events. A page that reconnects sends the
last event it saw and receives what it missed, or is told to load everything again. A new page sends the event that was the
last one before its list of tools was made (`last_event`), so it loads nothing twice.

If a job works on one long item, `job.progress(part=0.4)` says how much of it is done.

## Other programs

`core/binaries.py` finds the programs that addons start. Veil's own copy comes first, because
the owner asked for it, then a program of the system if it is new enough and knows the common
formats. `core/binary_catalog.py` holds the address, size and SHA-256 of every download for six
kinds of computers. A new version of Veil can change it. For yt-dlp, a signed manifest can name a
newer file in between, see `core/signed_programs.py`. The version before stays as a way back.

Setting up is a job: check the disk, download, compare, copy only the expected files out of
the archive, start the program once, and rename the folder into place. Until the rename,
an older copy stays usable. yt-dlp is kept as it was downloaded and compared before each use.
It never comes from the system, because it only runs inside the protections of Veil.

**Libraries and parts.** Not everything is a program. A library (`library`) is never started: a helper of Veil loads it, and does that once (`tried_by`) before it counts as set up. Optional
parts (`part_of`), such as the languages of Tesseract, are packages of their own with size, SHA-256 and licence. A part brings its library along if that is missing, and leaves together with it. Its
files are compared with their checksums before each use. `host.setupCard(reason, ready, programs)` asks for what is missing, names size and source, and lets people choose the parts.

**Reading text.** `core/recognition.py` is for every addon that declares the program `tesseract`. Two processes share the work, so that none has to be trusted. The one for pictures opens
the file and hands out grey pixels. `core/media/text_worker.py` loads the library with `ctypes`, locks itself, and reads the pixels. It exists only while a task runs. What it answers is checked like
anything that comes from outside.

**Writing down speech.** `core/transcription.py` works the same way for addons that declare `whisper`. FFmpeg turns the sound into plain samples of 16 kHz in the folder of the job.
`core/media/speech_worker.py` loads whisper.cpp with `ctypes`, checks a few known defaults so that a library with another layout is refused, loads the model and locks itself. Then it gets ten minutes of samples at a
time. The whole Veil writes down one sound at a time, with half of the processors. `components/speech-dialog.js` asks for model and language.

## Moving pictures

| Part | Task |
|---|---|
| `core/media/animated_files.py` | Finds the frames of GIF, WebP, APNG and AVIF without decoding anything, and checks all limits |
| `core/media/animated_worker.py` | The separate process. Opens one frame at a time and puts it together with what was there before, so memory does not grow with the number of frames |
| `core/media/animated_painting.py`, `animated_writing.py` | Used by that process: put frames together, write WebP and APNG |
| `core/media/frame_plan.py` | A result as a list of frames with their times. Contains no pictures |
| `core/media/animated.py` | What addons use: look, one frame, write, frames of a film |
| `core/media/playback.py` | Frames for pages, several below each other as one still picture, kept in `cache/frames` |
| `components/animated-player.js` | The player. Draws on a canvas |

FFmpeg makes films and GIFs with few colours, from a copy that the helper wrote. Its results are read again. A GIF that lost a frame is replaced by one that Veil writes itself.

The player gets its frames from the browser where that is possible, and otherwise from `GET /api/animated` and `GET /api/animated/sheet`. One timer waits for the next frame. There is none while the player is paused,
hidden or outside of the screen.

A helper can say how far it is: in place of a length it sends `0xFFFFFFFF` and four bytes from 0 to 1000, see `RunningProcess.ask`.

## Lists

A list has an identity, and a page keeps a cursor into it. The server only sends what
comes after the cursor. A new search makes a new list, so an old cursor receives
`reset` and starts over.

## Services

| Part | Task |
|---|---|
| `base.py` | `StorageService`: what every service can do, and the fields and presets of its form |
| `s3.py`, `webdav.py` | One kind of service each |
| `folder.py` | `ScopedFolder`: the only way for the rest of Veil to files at a service |
| `registry.py` | The services of the owner, their secrets, and who uses them |

To add a kind, write a class with `config_schema`, `presets` and the methods of `StorageService`, and name it in `TYPES`. The page builds its form from that.
There is no library for S3: a request is signed in 25 lines, which `tests/test_services.py` compares with the examples of the standard. SFTP would need a
library of several megabytes, and Google Drive and Dropbox a secret of the app inside Veil, so they are left out.

A file never has to fit into the memory. S3 gets the SHA-256 of what it receives, which is read from the disk first. Files over 64 MB go in parts of
16 MB or more, and are given up properly if something stops them. WebDAV gets `<name>.part`, which only gets its real name once its size is right.
Busy services are asked three times, with short waits. Redirects are errors, because the login would go along.

```mermaid
flowchart LR
  drop["Drop"] --> d["veil-drop/"]
  backup["Backup"] --> b["veil-backups/"]
  guest["An addon by others"] --> x["veil-addon-its id/"]
  subgraph scoped["ScopedFolder: checks names and the marker file"]
    d
    b
    x
  end
  scoped --> client["service_client.py<br>checks the address, no redirects"]
  client --> cloud[("Bucket or network drive<br>of the owner")]
  keys["secrets.py<br>keys, encrypted"] --> client
```

An addon uses a service through a setting of the kind `service`. `context.service_folder(id)` then opens the folder `veil-<addon id>`. A marker file
says which installation it belongs to. `registry.py` refuses to remove a service while a setting or `services_in_use()` names it.

`RemoteReply` passes a file from a service to the browser, with ranges, without keeping it.

## Search over everything

`core/finding.py` asks every addon that is switched on, one after another, and knows none of them. There are two ways to be found:

- `shortcuts` in `veil-addon.json` are places that are always there, such as the tools of Math. The page searches them by itself, without a request. Addons by others
  can only use this way, so their programs never learn what somebody types.
- `find_items(query)` returns up to 6 `Found` with a title, a short text, an icon and a path. It has to be quick, because it runs while somebody types.

A path is a place inside of the addon that answered. `finding.py` checks its signs and puts the id of the addon in front, so an answer cannot lead anywhere else. Titles and texts lose control characters
and are cut. An addon that fails is left out, and the log only gets its id and the kind of error, never the words. After two seconds the rest is not asked any more, and the page says that something is missing.

`shell/search.js` shows the results. It sends one question at a time, and the next one contains whatever is in the field by then. Settings are found in `shell/settings-map.js`, which also builds the list of
all parts. `shell/point.js` leads to one entry of a list: an address such as `#/drop/file/<id>` marks the element with this `data-item` and gives it the focus.

## Notifications

| Part of `core/notifications` | Task |
|---|---|
| `center.py` | Decides what is said, to whom and when. Its one thread sleeps until something is due |
| `notes.py` | What a part of Veil can say, and what it declares for that |
| `store.py`, `wishes.py`, `quiet.py` | The list and the plans in the database, what somebody chose, quiet hours |
| `host.py`, `tasks.py` | Messages on the screen of this computer, and jobs that took long |

`core/notifications` holds the list, the plans and one thread. `core/sleeper.py` waits for one exact moment. An addon declares topics and uses its context:

- `notifies = (Topic(id, label, help, usual, settings),)` is what the owner can switch. `settings` names settings of the addon that are shown there, too.
- `context.notify(Note(...))` says something now, and `context.withdraw_note(key)` takes it back.
- `context.remind(Reminder(..., key, at))` plans a moment. The same key replaces the older plan, and `context.cancel_reminder(key)` ends it.
- `plan_reminders(now)` is called when plans may be missing: at the start, when somebody switches the topic on, and after the clock was set back.
- `reminder_due(reminder)` is asked at the moment itself and returns what to show, or nothing. Things are counted here, not earlier.
- `note_action(key, action)`: somebody pressed a button of the note, such as "Done". Only the first device gets through.

While the owner does not want a topic, nothing is stored and nothing is planned. `Note.private` is only shown in the list. Tasks that ran longer than a minute are told by a listener of the jobs, and a task that tells its own end
sets `job.told`. `Notifications.busy` asks the governor whether nothing may pop up now, see [Stepping back](#stepping-back).

The thread exists only while something is planned or about to be shown. It sleeps with an absolute timer of the system: `timerfd` on Linux, which also wakes when the clock is set, and a waitable timer on Windows. macOS has
nothing that fits, so there it looks every 15 minutes while a reminder waits. `core/notifications/host.py` shows messages with programs of the system: `notify-send` or `gdbus`, `osascript`, and PowerShell. The scripts
are fixed, and texts travel next to them.

A hidden page usually ends its connection for live events. With messages of the browser on, exactly one hidden page of a browser stays connected. The service worker `shell/alerts-worker.js` exists only then. It opens Veil after
a press and does nothing else: no cache and no requests.

## One number for each day

An addon can declare `measures`: a name, a unit and one number for each day, such as the water of a day. `core/measures.py` collects them. Another
built-in addon reads them with the permission `other_measures`, without knowing who offers what: Health shows the taken doses of Meds this way. A measure
that is `private` is never offered to other addons. Numbers are only worked out when somebody looks.

## Dates for the calendar

`core/calendar_feeds.py` is the only thing that Calendar and the other addons share. Neither imports the other.

- An addon lists `calendar_feeds = (Feed(id, label, help),)` and answers `dated_items(feed, first, last)` with `DatedItem`s: a title, a day, a time if there is one, and a path inside of the addon. It has to be quick.
- An addon with the permission `calendar_feeds` reads them through `context.calendar_feeds`. Only Calendar has it. Addons by others can neither ask for it nor offer dates.
- Veil itself offers one feed, the next automatic backups.

Nothing is stored or worked out in advance. The dates come from the addon at the moment when somebody looks, for 400 days and 2,000 dates at most. As with the search, a path cannot lead out of the addon it comes from, and an addon that
fails is only marked. Everything is asked through the context of an addon, so nothing here assumes that there is only one person.

## Backup and restore

| Part in `core/backup/` | Task |
|---|---|
| `contents.py` | What goes in, what never does, and how large it is |
| `rebuild.py`, `copy_worker.py` | Make a clean database out of another one |
| `archive.py` | The file: a ZIP with a list of sizes and checksums. `security/sealed.py` encrypts it in pieces of 64 KB |
| `swap.py` | Puts restored data in place, and goes back |
| `cloud.py`, `schedule.py` | Backups at a service, and when the next one is due |
| `center.py` | `Backups`: the jobs, the settings and the state |

```mermaid
flowchart TB
  subgraph make["Make a backup"]
    direction LR
    copy["Copy the database<br>while Veil runs"] --> strip["Leave out what belongs<br>to this computer"]
    strip --> lock{"With a<br>passphrase?"}
    lock -->|yes| sealed["Encrypt all of it<br>AES-256-GCM"]
    lock -->|no| bare["Remove every password<br>and key, build it new"]
    sealed --> file["One file"]
    bare --> file
  end
  subgraph back["Restore it"]
    direction LR
    check["Check sizes, names<br>and checksums"] --> rows["Copy plain rows into<br>a new database"]
    rows --> restart["Restart with the new data<br>and keep the old"]
    restart --> works{"Does Veil answer?"}
    works -->|yes| done["Keep the old data<br>for 14 days"]
    works -->|no| old["Return to the old data"]
  end
  make --> back
```

**Making one.** SQLite copies the database while Veil runs. Tables that only make sense on this computer are emptied. Without encryption, every secret is removed and
the file is rebuilt, so that no deleted bytes stay in it. An addon names its files in `own_files`, and tables that stay out in `stays_here`.

**Restoring one.** The file is checked while it is unpacked into `backups/restore`. The database in it is never opened by Veil itself. `copy_worker.py` runs as another
process and copies plain rows of known tables into a new database with the schema of this Veil, after the usual updates for older backups. Then the owner restarts
Veil. `swap.py` writes each step to the disk before doing it, so it can continue or go back after a power cut at any point. Veil asks itself for an answer after the
restart. If none comes within 90 seconds, or the database does not open, the old data returns. It is kept for 14 days.

**At a service.** Backups lie in the folder `veil-backups`, which several computers may share. The name of a file says when, by which version and by which
installation it was made. After sending, Veil reads the first and the last megabyte again and compares them. Only then are old ones of the same installation deleted.

**Several people.** The backup of an owner has a database and files for each person, and says who they are, without passwords. It is restored completely or not at all: the restart opens every profile before the
new data counts. A member only makes and restores the own profile, while everybody else goes on. Such a backup says nothing about a computer, whoever restores it.

**When.** If automatic backups are off, there is no timer. If they are on, one timer sleeps until the next time, but for 6 hours at most, because timers do not count
the time that a computer sleeps. A start and a look at the page also notice a missed backup. After a failure Veil waits 15 minutes, then 1, 4 and 12 hours.

## Gallery

| Part | Task |
|---|---|
| `index.py` | The list of all files, and finding in it |
| `marks.py`, `library.py` | Tags, stars, albums and saved files; facts about one file |
| `changes.py`, `desk.py` | Rename, move, copy and delete |
| `links.py` | Files from the web, saved or kept as a link |
| `places.py`, `explorer.py` | The folders inside of the chosen ones, and going through them |
| `motion.py` | Which pictures move, and small previews that move |

A job compares the folders with the table `gallery_media` and only writes differences. A
request makes a list of matching numbers, and the page asks for the hundred files around the
visible part. Previews are made on first sight by `core/media/picture_worker.py`, at most four at a time,
and kept in the cache folder under a name that changes with the file. The page can also
prepare all of them in a job.

Tags, stars, albums and saved files are rows with the folder and the place of a file in it. So they survive when a drive
is away for a while, and `Marks.moved` takes them along when Veil itself moves the file. A link is a row of `gallery_media`
in folder 0, which is never a folder on the disk. No other addon gets it until it is saved.

Whether a picture moves is looked up for those that are on the screen, or for all in a job when somebody asks for moving pictures. It is a column of the index and reset when the file changes. The grid plays one
preview at a time, of at most 6 seconds and 480 pixels, and none with less motion.

Width and height are only read when somebody filters by them, in a job, and kept until the file changes. Details of a
camera come from the separate process for pictures.

**Folders.** The search for files also keeps `gallery_places`: one row for each folder with the folder around it. A page only ever gets its number. A folder is shown from the
index alone, except for one look whether it is still there and is no link. The index `gallery_by_place` holds folder, place and kind. So the number of files below a folder is a range of that index, and up to
four covers are found without sorting all files. With more than 50,000 folders, those with files are kept. The table is part of a backup, so addresses stay the same: `#/gallery/folder/<number>` is one folder,
`#/gallery/all/<number>` everything in it, and `#/gallery/file/<number>/<file>` opens a file there.

`Target` in `changes.py` is a checked folder that gets files, and it is checked again right before each file. Undo is a list in memory of what a task moved. It only touches files that are still where the task put them.

**Changing files.** `core/filing.py` gives a file its new name in one step that fails if there is one already. To
another drive, Veil writes a copy under a temporary name, compares it, renames it, and only then removes the original. Deleting
is a rename into `.veil-deleted/<random id>` of the same folder, which the search for files skips like everything hidden.

Measured on Linux with 50,000 files on a memory disk: 0.8 s for the first search for files,
0.4 s for later ones, 43 ms for a list of all files, 26 ms for a search, 7 ms for files with a tag and stars, and 74 ms for the
preview of a 12-megapixel photo.
Veil then uses about 6 MB more memory. The page shows its first pictures after 0.5 s and scrolls through all files with 60 frames per second,
because it never has more than about 60 tiles.

With 50,000 files in 5,020 folders, on a busy computer: 55 to 60 ms for all files, 6 ms for a deep folder, 19 ms for 20 folders with their numbers and covers, and 9 ms for one level of the tree.

## Compressor and Converter

Both run through `FileTool`, one file after another, in the folder of the job. A finished file
is copied to the chosen folder under a temporary name, then gets a free name, and the owner of
the folder hears about it at once. A damaged file is reported and the others go on.

- **Videos and sound** go through `core/media/ffmpeg.py`. FFmpeg only reads the containers
  listed there, only from the disk, and never decides from a file's content what else to open.
  Stopping a job ends FFmpeg and everything it started.
- **Pictures** are written by `core/media/picture_worker.py` in a separate process.
- **Compressor.** A preset stands for a quality and a largest height. A certain size is
  reached in two passes, with the bitrate worked out from the length. FFmpeg is stopped as soon
  as the result is larger than the original, which then stays as it is.
- **Converter.** If the new format can hold the video as it is, it is copied without loss.

## Drop

| Part | Task |
|---|---|
| `store.py` | How much may be there, how files arrive and when they go |
| `arriving.py` | A file, or a part of it, on its way to this computer |
| `cloud.py` | Files at a service: sends, deletes and brings back |
| `names.py` | Makes names from other devices harmless |
| `keeping.py`, `together.py` | What both Drops do the same way, and the shared Drop |
| `ui/shelf.js` | One Drop on the page: the own one or the shared one |
| `ui/sender.js` | Sends files in parts, one after another. Knows nothing about the page |

1. `start` counts everything that is there or promised, and adds a row with the whole size, all under
   one lock and in one transaction. From then on the space is taken.
2. The page cuts the file into parts of 8 MB with `File.slice()` and sends each with its place and SHA-256.
   A part is written to `<random id>.part` as it arrives. It only counts once it is complete, undamaged
   and on the disk. A newer request for the same file takes over from one that hangs.
3. After a lost connection the page asks how much is safe and goes on from there. It waits longer each
   time, up to 8 times.
4. `finish` compares the size, renames the file and tells all pages.

The database knows a file before it exists and until it is gone, so every start can bring both
together. A complete file without a row is kept as "Recovered file". One timer waits for the next
file that gets too old or upload that went silent. Without either, there is none.

With a service, a complete file waits here until one thread has sent it and compared its size. The copy here goes an hour later, or as soon as the room is
needed. The database remembers a file until it is deleted at the service, too. A service that does not answer is asked again after 1, 5, 15 and then every 60
minutes, but only while something waits for it. After a start, the first contact compares the folder with the database: unfinished uploads are deleted, and unknown files come back as "Recovered file".

The files lie in `backups/files`, because the launcher of 0.16.0 already leaves `backups` out when
it copies the data before an update, and deletes it together with all data. An update never changes that launcher.

## Editor

Pictures, moving pictures, videos and sounds have a page each, `ui/pictures.js`, `ui/motion.js`, `ui/film.js` and `ui/sound.js`. `ui/index.js` lets the user choose files and
opens the right one. Only the open page is part of the document. All put their parts into the same frame, `ui/bench.js`: the way out and the file on
the left, undo, redo, before and export on the right, the preview, and up to six sections of controls. `ui/sections.js` hides what is rarely needed.

### Pictures

| Part | Task |
|---|---|
| `recipe.py` | What an edit may contain. Checks everything that comes from a page or the database |
| `shape.py` | Which part of a picture is used, and how large the result gets |
| `draw.py`, `fonts.py` | Follow a recipe: turn, straighten, crop, resize, colours, sharpen, watermark |
| `hues.py`, `effects.py`, `hiding.py` | Single ranges of colours, clarity to film grain strip by strip, and places that nobody should see |
| `edit_worker.py`, `engine.py` | The separate process that draws, and how Veil talks to it |
| `presets.py` | Presets of Veil and of the user |
| `ui/edits.js` | Shared and own edits, undo. Knows nothing about the page |
| `ui/shown.js`, `ui/split.js`, `ui/box.js` | The newest preview, the line between before and after, and a box with four corners |

A **recipe** is a small piece of JSON with a version. Places and sizes in it are parts of the
picture, never pixels. The preview and the finished file both come from `render()`, once with a
small copy and once with the full picture. `tests/test_editor_engine.py` compares the two for
every kind of change.

Recipes kept version 1 with 1.4.0: new parts are optional, so old presets look exactly as before. The order is hide, turn, straighten, crop, resize, colours, clarity and structure, sharpen, grain, watermark.
Hidden places are drawn on the original pixels, before anything else.

A batch has one `shared` recipe and an `own` part for each picture that differs. A change for all
pictures leaves the `own` parts of the others alone. The frame always belongs to one picture.

All colour changes together become one table with 33 steps for each colour, so the size of a
picture hardly matters. Measured on Linux with a 12-megapixel photo: 0.3 s for the first preview, 0.16 s
for each move of a slider and 1 s for an export as JPG.

The page asks for one preview at a time and only draws the newest one. The original file is
only read. Location and camera are left out of the result unless the user wants to keep them.

### Moving pictures

| Part | Task |
|---|---|
| `motion_desk.py` | The routes and three jobs: export (`motion`), one frame (`frame`), and frames of a video (`reel`) |
| `motion_worker.py` | The separate process: `render()` for every frame, and everything else as in the core |
| `ui/frames.js` | Changes the list of steps: cut, sort, double, time, turn around. Knows nothing about the page |
| `ui/reel.js`, `ui/sheets.js` | The row of frames, of which only those near the screen exist, and their pictures |

An edit is a list of **steps**, each with a source, a frame and a time, together with one recipe as for pictures. Photos are sources with one frame, and a part of a video first becomes an APNG. So nothing is changed until the export.

### Details

`core/media/metadata.py` has the fields and their checks, and the arguments for FFmpeg. `picture_details.py` reads and writes EXIF, XMP and texts in the helper process, and `picture_chunks.py` copies only known
parts of a JPG, PNG, WebP or GIF without encoding it. `details_desk.py` is the desk for all pages of the Editor.

### Videos

| Part | Task |
|---|---|
| `film_recipe.py` | What a page may ask for. Checks every number, and turns nothing into words for FFmpeg |
| `films.py` | Plans each part: copy it or make it anew. Then joins them |
| `film_desk.py` | The routes and the two jobs, for a film and for a single picture |
| `core/media/encoding.py` | How FFmpeg writes each format, shared with the Converter |
| `ui/cuts.js` | Parts, places in time and undo. Knows nothing about the page |
| `ui/player.js`, `ui/timeline.js` | The preview from the original file, and the bar below it |

A film is a list of **parts**. Each has a source, a beginning, an end, and its shape, speed and sound. Splitting
makes two parts of one, and deleting a part cuts it out.

1. If nothing about the picture changes and all parts begin at a key frame and have the same format, the picture is
   copied without loss. The user can allow Veil to begin parts a little earlier for that. The page says before
   the export which way it will be.
2. Otherwise every part is made with the same codec, size, frame rate and sound, one after another. A part
   without sound gets silence, and one with another shape gets black edges. So only one part at a time is open.
3. FFmpeg joins the parts from a list that Veil writes itself, with names that Veil chose.

The browser plays the original for the preview, and CSS shows the crop, turn and speed. If it cannot play the
format, FFmpeg makes single pictures instead.

`cleaning.py` has the filters for the sound of videos and for sounds, and `hearing.py` the few seconds to listen to. They are measured over the whole joined film. `speech_desk.py` keeps what was said in the memory, with
the times of the source, so that text and subtitles follow every cut and speed.

### Sound

| Part | Task |
|---|---|
| `sound_recipe.py` | What a page may ask for. Checks every number, and makes one line of plain text of each tag |
| `sounds.py` | Plans the work and writes the filters: copy, or cut, join, clean, even out and compress |
| `sound_desk.py` | The routes, and the jobs for exporting, for the picture of a sound, and for a few seconds to listen to |
| `core/media/listening.py` | Measures loudness, quiet places and samples with FFmpeg |
| `ui/wave.js`, `ui/sound-player.js`, `ui/sound-look.js` | The picture of the sound, playing the parts with most changes at once, and what each change means |

A sound is a list of parts, as with videos, and one look for all of them. If nothing but a single cut was made and the format stays, the sound is copied. Otherwise
each part is written without compression, all are joined, and filters, loudness and fades follow. It is only compressed at the very end. Each step
deletes what the one before needed. Very short fades at the cuts prevent clicks.

The picture has one byte for each 20 milliseconds, or fewer for sounds over four hours. FFmpeg sends the samples through a pipe, so nothing large is
in the memory. The last 12 pictures are kept in the memory and never on the disk.

## Fetch

| Part | Task |
|---|---|
| `links.py` | Links and checksums in a text, names, and what the answers of servers mean |
| `store.py` | The list in the database: groups, files, and which parts of each file are there |
| `loader.py` | One file over several connections, with pauses, new attempts and limits for the speed |
| `runner.py` | The one job that works through the list, then checks, moves and unpacks |
| `addon.py` | The routes |
| `core/unpacking.py` | Takes plain files out of ZIP and TAR archives |

The first connection asks for the whole file as a range. If the server answers with one, others take the second half of the largest part that is left, down to
2 MB. Every answer must name exactly the wanted bytes, the same size, and the same version by `ETag` or `Last-Modified`. If not, the file starts again. A
server that refuses more connections keeps one. What arrived is written to an unfinished file with a hidden name in the folder where it will stay, and the database
only learns about bytes that are safely on the disk. At the end the checksum is compared, and the file gets a name that is still free.

The job exists only while something is left to do, so an empty or paused list costs nothing. After a restart of Veil, it goes on.

`core/unpacking.py` never uses the functions of Python that write whole archives. It opens every entry itself, checks its name, counts what is really
written, and puts everything into a new folder that gets its name at the end.

| Limit | Value |
|---|---|
| The list | 2,000 files, 500 links from one text of up to 2,000,000 characters |
| At the same time | 1 to 6 files with 1 to 8 connections each. Usually 3 and 4 |
| Waiting | 45 seconds without data. Then 7 attempts with breaks from 2 seconds to 2 minutes, or up to 5 minutes if the server asks for it |
| An archive | 20,000 files, 200 GB, 24 folders deep. Above 200 MB, not more than 200 times its own size |
| Free disk space | At least 1 GB is always left. This is looked at before the start and every 16 MB |

## PDF

PDFs come from strangers, so nothing of them is opened in Veil itself. `addon.py` checks requests. The rest is in `core/pdf/`, because Docs uses
it, too: `paper.py` asks for work, and `pdf_worker.py` does it in a process with limited memory, time and size of files, with PDFium as in Folio.

A new PDF is made in two steps. PDFium copies the pages in the wanted order into a new file. It keeps more than people expect, such as the
place where a photo inside was taken. So `objects.py` reads the simple file that PDFium wrote, and `cleaning.py` keeps only what a page needs to look
the same: no notes by programs, scripts, attached files or names in comments, and no camera data in pictures. The result is opened and
searched once more. If something is still hidden in it, there is no result.

`objects.py` deliberately understands only what PDFium writes. Everything else is refused instead of guessed.

| Limit | Value |
|---|---|
| One PDF | 1 GB, 3,000 pages |
| Pages in all results of one task | 3,000 |
| Results of one task | 300 |
| Small pictures of pages | 256 MB, the oldest go first |
| One step of the helper | 5 minutes, 3 GB of memory |

## Notes

`store.py` keeps the notes and `clips.py` the shared texts, both in the database. The events of Veil only say that something changed. Every open page then
loads its state again, so a text is on all devices within a moment.

`images.py` keeps pictures for both. A separate process opens each one and writes it again. A note shows a picture with `image:` and its random
number in place of an address, and a table says which notes show which pictures. A picture that nothing shows any more waits for a day, so that taking back a change still
finds it. Then it is deleted, at the next change or start. Nothing wakes up for that.

`sounds.py` does the same for voice memos and sound files. FFmpeg writes every sound again without details. `attached.py` has what both share: which note shows what, and when something is deleted. Recording happens in the
browser, and nothing is sent before somebody saves it.

A change of a note names the version it is based on. If another device was faster, the answer is "changed", and the page asks which text to keep.
The search looks for every word in one column with all texts of a note in small letters. This also finds parts of words and scripts without spaces.

Markdown is shown by [`kit/markdown.js`](src/veil/web/static/kit/markdown.js), which only creates elements of a fixed list. It never uses a text as HTML. Pictures from the web become links,
because loading them would tell a server who reads the note.

| Limit | Value |
|---|---|
| Notes | 10,000 with together 200 million characters |
| One note | 400,000 characters, 20 tags |
| Pictures | 5,000 with together 4 GB. Up to 60 MB each, kept with up to 5,000 pixels on the longer side and 30 MB. 500 in one note |
| Sounds | 2,000 with together 4 GB. Up to 300 MB and 4 hours each. 100 in one note |
| Shared texts | 100, each up to 100,000 characters. The oldest go first, pinned ones never |
| Timer for shared texts | One, and only while a text waits to be deleted |

## Scan

The browser does the work, because it has the photo already and the computer may be a small one. [`ui/find.js`](src/veil/addons/scan/ui/find.js) looks for the paper:
the edges of a small copy vote for straight lines, and of all shapes that four lines make, the one with the most edge along its sides wins.
[`ui/flatten.js`](src/veil/addons/scan/ui/flatten.js) works out the form of the sheet, straightens it, and divides each part by the colour of the empty paper around it, which
removes shadows. Both run in a worker. `ui/pdf-file.js` writes the PDF, and packs pages in black and white with one bit for each pixel.

The server keeps the photo, the finished page and how it was made, so that every device can change it later. A page has a version, like a note.
Pictures are never kept as they were sent: a separate process reads them and writes new ones, without the details of the camera.

| Limit | Value |
|---|---|
| Documents | 2,000 with up to 200 pages each |
| One photo | 60 MB, kept with up to 4,000 pixels on the longer side |
| Photos that arrive at the same time | 4 |
| Free disk space | At least 1 GB is always left |

**Text.** `texts.py` keeps the text of each page with the places of its words, and with the version of the page that was read. If the page changes, the text stays, but counts as old. A second form
without capitals and accents is there for the search. The PDF with invisible words is made in the browser by `ui/text-layer.js`. Every word lies where it stands on the page, also in columns from top to bottom.

`host.shareFile` offers what can be done with a file that a page made. It uses the same upload as every other file.

## Meds

| Part | Task |
|---|---|
| `plans.py` | When something is to be taken. Knows neither storage nor the present time |
| `cabinet.py` | Medicines and their schedules, now and before |
| `log.py`, `numbers.py` | What was taken, and how well a schedule was kept |
| `exporting.py` | Table and JSON |
| `given.py` | What a relative may see, and what never |

A dose that is planned is not stored. It is worked out from the schedule, and only gets an entry when somebody ticks it. A schedule is never changed: the old one ends and a new one begins, so the past stays as it was. All times are
those of the clock on the wall.

There is one reminder for all of Meds, the one for the next moment. It counts what is still open only when it is due. If no dose is planned or nobody wants to be reminded, nothing waits.
Somebody can choose to be asked once more, which is a second entry in the same list. It is taken away as soon as the dose has an entry.

| Limit | Value |
|---|---|
| Medicines | 200, each with up to 500 schedules, 24 times a day and 200 refills |
| Entries | 500,000 |

## Calendar

| Part | Task |
|---|---|
| `ics.py`, `events.py` | Calendar files as a tree, and what an event is |
| `rules.py`, `zones.py` | How something repeats, and time zones |
| `book.py` | Calendars and events, and what a change of one repeat means |
| `remote.py`, `dav.py`, `sync.py` | Asking servers, CalDAV, and changes in both directions |
| `given.py` | Events that people share |

**Repeats.** `rules.between` jumps to the first period that matters, so a month costs the same for a rule that began in 1950. A rule with a number of repeats gets its last day once, when it is saved. A repeat that differs from the others is an
event of its own with the time that it replaces.

**Files.** What Veil does not understand in an event stays with it and is written again, so a program that knows more loses nothing.

**Servers.** Changes go first, then Veil fetches what is new. Each change names the version that Veil knows (`If-Match`). If the server has another one by then, its version stays and the one from here is added next to it. Every request, also after a redirect,
goes through `security/service_client.py`, and is always encrypted. The address and the password lie in `security/secrets.py`, because the address alone often opens a calendar. A failed update is tried again after 15 minutes or later,
and never after a wrong password.

| Limit | Value |
|---|---|
| Calendars | 100 with up to 30,000 events each, 5 reminders for an event, 20 connections |
| A file or an answer of a server | 20 MB |
| Shown at once | 5,000 events within 400 days |
| Updates | Every 15 minutes at most. Off at first. The thread for them only exists while a calendar is updated by itself |

## Guide

Guide has no program on the server. Its page reads the list of addons with their `description`, `shortcuts` and `tips`, so it explains every tool that is there, also those by others, and knows none of them by name. Only the ways through several
tools name addons. If one is missing or off, the page says so. The pictures of keys and buttons in `components/controls.js` are the same as in the settings.

## Text

The server only opens and saves files, and `memory.py` keeps the pinned tools and the recipes. Everything else is JavaScript in `ui`, in modules without any
page, such as `hidden.js`, `lines.js`, `patterns.js`, `yaml.js`, `hash.js` or `words.js`. `catalog.js` lists all tools. The page of a tool, `…-tool.js`, is
only loaded when somebody opens it.

`ops.js` names every step that a recipe can have, with its choices. A page never sends a function, only such a name and plain values, and a step that this
version does not know stops the recipe. The readers for YAML and TOML are written for Veil. They are compared with those of Python in the tests. YAML
is a large language, so Veil refuses its types, anchors, merging and several documents instead of guessing.

`markup.js` needs the browser's own reader for HTML, so it runs in the page and has smaller limits: 400,000 characters and 200 elements inside each other.

`run.js` starts `worker.js` when there is something to do, and ends it after 30 seconds of rest or when the page is left.
A task that takes too long is ended together with its worker. JavaScript cannot stop a regular expression in any other way.
Patterns have a worker of their own, so the counters go on meanwhile.

`scan()` finds what is hidden, and `clean()` repeats it until nothing is left, because removing one character can make
the next one useless. What is needed stays: a joiner between two emoji, a style selector after a character that has
styles, the letters of the three flags that are written with them, and joiners in scripts that shape their letters.

## Cards

| Module | Task |
|---|---|
| `fsrs.py`, `schedule.py` | How well a card is remembered; steps, limits, and the state after each answer. Pure functions with the time as a parameter |
| `study.py` | Which card is next, answers, and taking them back |
| `decks.py`, `notes.py`, `media.py`, `browse.py`, `stats.py` | The tables, one part each |
| `markdown.py`, `template.py`, `markup.py`, `content.py` | From the text of a note to the tree that a page may show |
| `reader.py`, `importing.py`, `stage.py`, `exporting.py` | Packages |
| `desk.py` | Puts them together at the first use |

**An answer** names the revision of the card that the page saw. If another device was faster, Veil refuses it and
the page shows the next card. Each answer stores the exact state before it, and taking it back restores that state and
deletes the answer from the log. A study day begins at 4 in the morning.

**The content of a card** never travels as HTML. `markup.py` splits it in one pass, however broken it is.
`content.py` keeps a fixed list of elements and attributes, and sends lists such as `["b", {}, ["text"]]`.
`ui/content.js` builds elements from them. Styles of other programs become one of four colours or nothing.

**An import** trusts nothing in the package:

1. `reader.py` runs as its own Python process with limits. It checks the archive, unpacks the database to a
   private folder, and opens it read-only with an authorizer that allows only reading of known tables.
2. It sends one line of JSON for each note. `importing.py` checks every line like input from a stranger.
3. `stage.py` collects the notes in a separate database. At the end, one transaction moves them into the
   database of Veil, which takes 0.3 seconds for 30,000 notes. Until then, stopping leaves nothing behind.

Newer packages are compressed with zstd. Python has it since 3.14, which all installers contain. An older Python says
how to export the package in a way that it can read. No new package was needed.

**Cards of other addons** come through `receiving.py`. The table `cards_received` knows for each one the text and the deck that it
came with. If the owner rewrote the note, its text stays. If they moved it, its deck stays. A deleted card is made again
only when somebody sends it again.

## Kana

| Module | Task |
|---|---|
| `content.py` | All characters, sounds, memory aids, words and pairs that look alike. It checks itself at the first use |
| `material.py` | Loanwords, sentences, and pairs of words that differ in one beat |
| `progress.py` | How well each one is known, when it comes back, what was mixed up, and how somebody wants to learn |
| `cards.py` | Characters, words and sentences as `StudyCard`s |
| `ui/strokes.js`, `ui/glyph.js` | The strokes, drawing them in order, and judging a line that somebody drew |
| `ui/drill.js`, `ui/sounds.js`, `ui/draw.js` | Questions and drawing |
| `ui/reading.js`, `ui/typing.js` | Sentences, and typing in Latin letters |
| `ui/voice.js`, `ui/synth.js` | Speaking with a voice of the device, or with one that is calculated |

Each answer moves a value between 0 and 1 a third of the way. From 0.5 on a character is known, from 0.8 on it is not weak any more. The
next row comes when somebody can read every character of the one before. A drawn line is compared with the real one at 24 points, on
average and at its ends, also backwards and with the strokes that come later. So Veil can say what was wrong. The page draws the pictures for Cards itself and
sends them as PNG.

**A sound for every character.** `ui/voice.js` takes a Japanese voice of the device, never one that works through a service. If there is none, or if it has not begun after 1.5 seconds, `ui/synth.js` calculates the
sound: a buzz and a hiss go through a few resonances that move like a mouth. It has no recordings and nothing of anybody else, is about 20 KB of source, and needs a few milliseconds for a word. The result is played as a WAV file from
memory, because phones also play that with their ringer switched off. If the browser refuses, the page says why.

**Reviews.** A right answer sends a character away for 1, 3, 7, 16, 35 and then 90 days, but only if it was due. A wrong one brings it back after ten minutes.

## Math

The page calculates, and the server only remembers. So no text is ever evaluated on the computer with Veil.

| Module | Task |
|---|---|
| `ui/exact.js` | Fractions of whole numbers without a limit of 16 digits. Only roots and the like become ordinary numbers |
| `ui/parse.js`, `ui/evaluate.js` | From a text to a tree with a few kinds of nodes, to a number, and to a text for people |
| `ui/proportion.js`, `ui/algebra.js`, `ui/figures.js`, `ui/units.js` | What the tools work out, without a page |
| `ui/forms.js` | A tool that is some fields and a result. `ui/tools.js` and `ui/everyday.js` only describe such tools |
| `memory.py` | History, names, pinned and hidden tools |

## Formatted texts

Books and Docs show texts of strangers. Neither ever sends markup to a page. `core/text/` turns HTML and Markdown into **blocks**: small
dictionaries that say "a heading with these words" or "a table with these cells". `blocks.py` lists all of them. A reader only takes over what
it knows, so a script or a handler has no way into the result. `checked.py` does the same with what a browser sends. In the page, `kit/rich-text.js`
builds elements out of the blocks, one by one, and never uses `innerHTML`. Colours are names, so every theme shows them in a way people can read.

## Tunes

| Module | Task |
|---|---|
| `library.py`, `playlists.py`, `listening.py` | Songs, lists, and what somebody heard |
| `tags.py`, `tag_worker.py`, `lyrics.py` | Reads names, covers and lyrics in a process of its own, with mutagen |
| `podcasts.py`, `rss.py` | Follows podcasts: reads their feeds, plays and downloads episodes |

The browser plays the files, and Veil only sends the parts that it asks for. The music goes on while other tools are open, because the player belongs to the page
of Tunes, which is not closed while something plays. The graph of the equalizer is only made when somebody uses it.

Veil only asks the server of a podcast when somebody opens Tunes, hears or loads something, and at most once an hour by itself. There is no clock for it. A feed is
XML of a stranger: declarations of document types are refused, and every text becomes plain and short.

| Limit | Value |
|---|---|
| Songs | 200,000 |
| Playlists, songs in one | 500, 5,000 |
| Podcasts, episodes of one | 300, 3,000 |
| A feed, an episode | 24 MB, 4 GB |
| Covers | 512 MB, the oldest go first |

## Books

| Part | Task |
|---|---|
| `library.py`, `kinds.py` | The list of all books, and which files are books |
| `reading.py`, `marks.py`, `shelves.py` | Places and times, marked passages, shelves |
| `prepared.py`, `book_worker.py` | Books that are ready to be shown, and the helper that makes them |
| `formats/` | One reader for each kind of file |
| `given.py` | Books and shelves that people share |

`book_worker.py` opens a book in a process with little memory and time. It makes one **prepared file** of it: all parts as blocks, all pictures, and a list
where each of them is. A page only ever reads the part that it needs. Prepared files can be made again, so they may be deleted at any time.
`formats/` has one reader for each kind. MOBI files are read by Veil's own code, which stops at a lock instead of opening it. PDFs are shown as pictures with
their words on top, so that people can select them.

Marks lie at the number of a letter in a part, not at an element of the page. So they stay right with every size of letters.

| Limit | Value |
|---|---|
| Books, shelves | 50,000, 200 |
| Marks in one book | 5,000 |
| Prepared books, covers | 1 GB, 256 MB, the oldest go first |
| The helper | 1 minute, or 15 for very large books, and 1.5 GB of memory |

## Tables

`core/sheets/` reads and writes CSV and `.xlsx` for every addon. `xlsx_reader.py` runs in a process of its own with 1 GB of memory and one minute, and only takes
over the values of cells: formulas, macros, links and pictures are left out. `values.py` finds out how a file writes days and amounts.

A text that begins with `=`, `+`, `-`, `@`, a tab or a line break can become a formula in the program that opens a table. `cells.py` puts an
apostrophe before such a text in CSV, and `.xlsx` files name every text as a text. Numbers stay numbers. Every addon that exports tables has to use these functions.

| Limit | Value |
|---|---|
| A file | 16 MB, 20 tables, 50,000 rows, 100 columns, 2,000 characters in a cell |

## Finances

| Module | Task |
|---|---|
| `ledger.py`, `schema.py`, `checked.py` | Accounts, categories and entries, and what may be written |
| `planning.py` | Bills with their dates, budgets, goals and debts |
| `insights.py` | Sums for the charts, made by the database |
| `exchange.py` | Reads tables of other programs in three steps (look, try, write), and makes exports |
| `given.py` | Budgets that somebody shares. Others see the budget and nothing else |

Amounts are whole numbers in the smallest unit of their currency, so nothing is lost by rounding. Veil never adds up two currencies. The dates of a bill are
worked out when somebody looks, so nothing runs in the background. A reminder is one entry in the list of the notifications.

| Limit | Value |
|---|---|
| Entries | 500,000 |
| One amount | 100 million million of the smallest unit |

## Health

| Module | Task |
|---|---|
| `diary.py`, `schema.py`, `checked.py` | What somebody drank, measured and wrote down, trackers of their own, and what may be written |
| `habits.py` | Habits, their milestones, cravings, and the times before a new start |
| `tables.py`, `export_worker.py`, `exchange.py` | Read tables, exports of phones and own files in two steps (look, write), take an import back, and make exports |

Everything is kept in kilograms, centimetres and millilitres. Pounds and ounces only exist on the page, so a change of the setting never rounds anything.

`export_worker.py` runs in a process of its own with 768 MB of memory. It reads an Apple Health export as a stream, drops the document type at the
beginning unread, and refuses every other one, so entities never exist. A Health Connect export is a database. It is opened read-only, may only be read
with `SELECT`, and is refused if one of its tables has a computed column, because SQLite runs the functions of such a column without asking. Views are not used.

| Limit | Value |
|---|---|
| Values | 500,000, and 200 of one kind on one day |
| An export of a phone | 16 GB of XML or a database of 1 GB, 300,000 values of it, 20 minutes |
| An own file | 64 MB |

## Docs

| Module | Task |
|---|---|
| `store.py`, `papers.py`, `pictures.py`, `schema.py` | Documents with versions, PDFs that somebody works on, pictures, tables |
| `exchange.py`, `docs_worker.py`, `formats/` | Reads and writes Word, OpenDocument, web pages, Markdown and text, in a process of its own |
| `typeset.py`, `letters.py` | Sets a document into the pages of a PDF, with the fonts of this computer |
| `compose.py` | Puts things onto the pages of a PDF, and fills in its form |
| `ui/model.js`, `ui/tables.js` | Every change of a text as a pure function: old blocks in, new blocks out |
| `ui/surface.js`, `ui/reading.js` | The writing area: what the browser typed becomes blocks, and new blocks are drawn |
| `ui/geometry.js`, `ui/stage.js`, `ui/paper.js` | The editor for PDFs |

**Writing.** The browser only types letters into a paragraph. Everything else goes through `model.js`, so Undo is a list of older blocks, and a test can
press buttons at random and see that no text gets lost. The on-screen keyboard cannot write into such an area by itself. It gets a hidden field with
the paragraph, and `data-typing` tells it which one.

**Saving.** Each change says on which version it is based. If another device was faster, the server answers 409, and a person decides. Nobody's
text is replaced without a word.

**Files of others.** `.docx` and `.odt` are ZIP files with XML. Names inside of them are only texts, document types are refused, and the sizes are checked before
something is unpacked. Macros, fields, embedded programs and pictures at addresses are left out.

**PDFs.** The PDF is copied once and never changed. Veil remembers a list of pages and what lies on them, in points and as somebody sees the page. A new file is made in the
order fill in the form, join the pages, draw, turn, clean. The last step is the one of the addon PDF, so nothing hidden comes along. PDFium only sets one letter after
the other, so scripts whose letters change with their neighbours, such as Arabic, are drawn as pictures.

| Limit | Value |
|---|---|
| PDFs that somebody works on | 500, with 1,000 pages, 50 files and 5,000 things each |
| One PDF, all of them | 512 MB, 20 GB |
| Pages of a document as a PDF | 3,000 |
| Signatures | 20 |

## Folio

| Module | Task |
|---|---|
| `library.py`, `chapters.py`, `store.py` | Works, chapters, shelves, progress and marks; downloaded files and their room |
| `folders.py`, `taking.py`, `names.py` | Finding chapters in folders and files, and reading numbers from their names |
| `book_worker.py`, `books.py` | Opens CBZ and PDF files in a process of its own, and keeps small covers |
| `online.py` | One `Source` for everything that is not on this computer: list of chapters, pages, pictures |
| `opds.py`, `feeds.py` | Catalogues: reading them, and the ones that the owner added |
| `downloads.py`, `backup.py`, `backup_reader.py` | Jobs for chapters, and the library as a file |
| `packages.py`, `repositories.py`, `extensions.py`, `values.py` | Extensions: checking a package, reading lists, installing, settings and logins |
| `engine.py`, `visits.py`, `drawing.py`, `host/` | Extensions: running them, their requests and their pictures |
| `sites.py` | Works and pages of an extension as a `Source` |

A work belongs to an origin: `own` or `folder` for files, `feed:<id>` for a catalogue, `ext:<id>` for an extension. The reader and
the library do not know the difference. A page is saved a moment after it is turned, for all devices. The last one
that turns a page wins, and a chapter that was read once stays read.

**An extension** is a WebAssembly program for Aidoku. One question to it, such as a search, works like this:

1. `engine.py` starts Deno with `host/host.js` and without any permission: no files, no network, no programs, no
   variables, no code from outside. V8 limits the memory, `core/process.py` the time.
2. `host.js` loads the program and gives it the functions that Aidoku documents. For everything outside, it writes
   a question to its standard output and waits for the answer. There is no other way out.
3. `engine.py` knows five questions: fetch, measure, draw, script and sleep. `visits.py` sends requests through
   `security/outbound.py`. `drawing.py` puts pictures together in the process for books.
4. A script of a web page runs in one more process without permissions, `host/script.js`. It can only answer
   with a text, so whatever it prints never counts as a question.
5. The process ends with the answer. Nothing runs while nobody uses an extension.

`wasmtime` was the other choice. Deno won because Veil already sets it up for the Media Downloader, because scripts of
web pages need a JavaScript engine anyway, and because its isolation covers both. It costs one start of about
70 ms for each question.

The host is written for Veil after the public interface of Aidoku. `host/parse5.js` reads HTML like a browser.

## Media Downloader

yt-dlp works with whatever a website sends, so Veil trusts neither of them.

1. `check_address` refuses everything that is not a usual web address on the public internet.
2. `runner.py` starts as its own Python process, without installed packages, variables or a home
   folder. It gets its task as JSON, never as options.
3. Before yt-dlp is loaded, `lock()` adds an audit hook that Python cannot remove. From then on the
   process can only connect to `PublicProxy`, write into the folder of its job, read Python's
   own files and start Deno without rights.
4. yt-dlp only fetches the parts. `core/media/ffmpeg.py` joins them, with its own limits.
5. `fetch.py` treats every answer as if the website had written it.

6. `packing.py` puts names, chapters, subtitles and the cover into the file with FFmpeg, without encoding it again. `saved.py` offers the last files
   to other addons.

Formats with copy protection are never offered or loaded. Without the lock, yt-dlp would hand some
streams to FFmpeg, past the proxy. `tests/test_downloader.py` attacks each of these steps.

## Boards

| Part | Task |
|---|---|
| `adapters/` | One class for each kind of site: `listing.py` reads result pages, `dapi.py` the common post interface |
| `definition.py` | The addresses of a source, and which addresses belong to it |
| `client.py` | Pace, cache, identical requests, credentials and errors, the same for all kinds |
| `search.py` | One browser's search: loads the next pages, filters by tags and ratings |
| `discovery.py`, `adding.py` | Checking a new site and adding it |

An adapter only builds an address and turns an answer into a `Page` of posts. It has no
access to the network. The client checks every address in the answer again. To support
another kind of site, add an adapter and its name to `ADAPTERS`.

If filters hide whole pages, the search goes on by itself for up to 20 pages in a row and
then asks. A preview does not tell the ending of the original file. For keeping a file,
the client therefore tries up to 12 endings at the same place.

**Saving into a folder** is the job `keep`. `core/filing.py` writes each file in this order:
a temporary name in the same folder, a check of size and first bytes, taking the final name,
which fails if somebody else has it, and one rename. Files that exist count as "already
there" and are not loaded again. Unfinished files are removed, after a crash with the next
job once they are a day old. The Gallery then adds only the new files to its index.

## Addons by others

`core/community/library.py` keeps what is installed. All of it is off until the owner allows it.

```text
page in a frame  -- messages -->  shell/guest.js  -- POST -->  Guest (core/community/guest.py)
  /guests/<token>/                 dialogs of Veil                |            |
  own origin, own policy                                      services.py   runner.py -- stdin/stdout --> Deno, no permission
                                                              checks rights                 |
                                                                  ^------------ questions --+
```

```mermaid
sequenceDiagram
  participant P as Its page, in a frame
  participant S as Shell around the frame
  participant G as Guest, in Veil
  participant R as Its program, in Deno
  participant K as Core
  P->>S: message with one of the known questions
  S->>G: POST with login and CSRF token
  G->>G: is this in the confirmed permissions?
  alt it needs its program
    G->>R: start, with nothing but the question
    R->>G: ask for a file, a request or a value
    G->>K: do it, within the limits
    K-->>G: result
    G-->>R: result
    R-->>G: answer, and the process ends
  else a service of Veil
    G->>K: do it, within the limits
    K-->>G: result
  end
  G-->>S: answer
  S-->>P: answer
```

- **Finding.** `sources.py` turns the address of a repository into the one of its `addons.json` or `veil-addon.json`. Each entry is checked on
  its own, so a wrong one does not hide the others. Names and ids that look like a part of Veil are refused.
- **The community list** is one more source, `docs/community/addons.json` of the main branch, and it is off by default. Only its address decides whether an addon is called listed, never what an entry says. It cannot replace an addon that came from
  somewhere else. `core/community/catalog.py` has the rules for entries. The studio, `scripts/community.py` and the check on GitHub use the same ones. `.github/workflows/community.yml` reads the proposal with the rules of the main branch and never runs a file of it.
- **Installing** is a job. The package is loaded, compared with the SHA-256 that the owner saw, unpacked by `security/unpack.py` into a new folder, and
  its description compared with the list. Only when the addon started does the database point to the new folder, and the old one goes.
- **`Guest`** is the one class for all of them. It has the routes `ask`, `give`, `run`, `task` and `keep`, and the settings of its description.
  For the registry it is an addon like any other, so switching, settings, jobs and handing over files need nothing special.
- **The page.** `web/guard.py` answers `/guests/<token>/` with the files of the addon and the shared building blocks, each with the
  policy of the frame. The token changes with every start, because a frame has no login. `guest/frame.js` runs inside, `shell/guest.js` outside. They only share a
  `MessageChannel`, and the outside answers a fixed list of questions.
- **The program.** `runner.py` starts Deno like Folio does, with the options in `core/sandbox`. Each call is one process.
- **What they keep.** `shelf.py` has a database and a library of files for each addon. The SQL runs in `sql_worker.py`, a process of its own that may only
  open this one file. An addon names files with ids, never with paths. `extras.py` puts both together with services, FFmpeg, signs and summaries.
- **FFmpeg.** An addon sends a list of options. `core/media/checked.py` knows which options and filters there are and what their values may look like, and refuses the
  rest. Names of files are put in by Veil.
- **Rights and risks** are in one table in `core/manifest.py`. The question before the installation, the details in the settings, the check of the author's script and the studio read the same table.
- **Backups** contain the values, databases and libraries of these addons if the owner wants that, but not the addons. The data returns when an addon with the same id comes from
  the same address again.
- **Elsewhere in Veil.** Since SDK 2.0, an addon can have notifications, reminders, dates, search results, numbers and things to share. `told.py` keeps what it wrote down for that, in tables of Veil and within fixed limits. So no program of an addon runs
  when somebody opens the calendar, searches or looks at something shared. Only Veil's own dialog decides who gets something.
- **The studio.** `web/studio.py` checks a description and makes the first files from the templates in `core/community/starter`, for the page and for
  `scripts/addon.py` alike. The page in `static/studio` is only loaded when somebody opens it.
- **Files that changed** on the disk are noticed, because every file is compared with its SHA-256 when it is read.
- **Trouble.** Loading is wrapped for each addon. The reason goes into the database, and the settings show it with **Try again**.
- **Where.** The packages lie in `backups/addons` of the data folder, which every version of Veil removes when it is uninstalled. They are not in the copy before an
  update: if one is missing after a way back, Veil says so and offers to install it again.

## Encryption

**Between devices.** On first use, Veil creates its own certificate authority and a
certificate for this computer. The authority may only vouch for local names and private
addresses, so a stolen one is useless against real websites. When a connection arrives on a
new network address, Veil issues a new certificate for it. Devices trust the authority,
so they notice nothing. Certificates are renewed 30 days before they end. An own
certificate can be used for its own host names.

Plain HTTP is only answered on this computer. Other devices are redirected to HTTPS.

**On the disk.** API keys, private keys and secret settings are encrypted with
AES-256-GCM. The key is kept by the first of these that works: Windows DPAPI, the macOS
Keychain, the Linux Secret Service, or a file only the user can read. If a key store is
locked, Veil says so and never replaces the key. The user's media is never encrypted or
changed.

Python reads private keys only from files. Veil therefore writes the key encrypted with
a random password, loads it and deletes the file at once.

## Data and updates

The folders are listed in [docs/CONFIGURATION.md](docs/CONFIGURATION.md#folders). Before
a database update Veil makes a backup and keeps the newest five. An older Veil refuses
newer data instead of damaging it. `tests/test_update.py` starts with the database of a
released version, so a new version cannot break it. `legacy.py` imports the files of 0.10.0 once and
removes the passwords and keys from them.

## Page

The page is made of native modules in `web/static`, without a build step or framework.
`tests/types` checks their types.

| Folder | Content |
|---|---|
| `tokens.css`, `base.css` | Every colour and size for the two usual themes; shared components |
| `kit/controls.css` | How scrollbars and the controls of the browser look in every theme |
| `kit/` | Elements, requests, dialogs, forms, lists, grid, viewer. Knows no addon |
| `components/` | Larger parts that several addons use, such as choosing files or folders, sliders, tasks and the page for tools |
| `input/` | Touch, mouse, keyboard and gamepad, focus, on-screen keyboard |
| `guest/` | The inside of the frame for addons by others |
| `shell/` | Navigation, homepage, login, connecting devices, settings, tasks, addon pages |
| `studio/` | Help for people who write addons: a map, a plan with the first files, colours and parts |

**Input.** Every device ends up as the same actions, such as `down`, `confirm` or `back`. An
action is a `veil:action` event from the focused element upwards. A grid, the viewer or the
keyboard can handle it. Otherwise the focus moves to the next row or neighbour, a button is
pressed or the page goes back. Gamepads are only read while one is connected and the page is
visible.

**Gamepad.** `input/pad.js` knows which button does what, and turns whatever was saved into settings that work: every action always has a button, and the
directions cannot be changed. The choices belong to the device. With the pointer, `input/pointer.js` sends the page the events of a mouse. A browser gives such events
no effect of their own on sliders, fields and lists, so the file does that part, too. A pointer above the frame of an addon goes on inside of it by a message.

**Themes.** A theme is four colours, the roundness, the density and the contrast. `core/themes.py` checks and keeps them.
`kit/theme.js` works out all other colours in a space that matches the eye (OKLab), and moves each one until text has a
contrast of 4.5 and lines of 3, as WCAG 2.2 AA asks. The result only sets values of `tokens.css`.

**Navigation.** `core/navigation.py` keeps which addons are in the bar and their order. Only with "most used first" it counts how often an
addon is opened, at most once a minute, with a half-life of 14 days. At the bottom of a small window, all places have the same width and `shell/bar.js` shows as many
addons as fit. A long name has a `short_name` in its description. `tests/geometry.py` measures on every screen that rows are straight, that buttons of a row have one height, and that nothing
lies on top of something else. A change reaches all open pages as an `addons` event. An order that follows the use changes on the
homepage only, so that nothing moves under a finger.

**Homepage.** `core/home.py` keeps one row with all choices, the same for every device, and checks each of them. An addon names small summaries in its description
under `widgets` and answers `glance(id)` with a value and a short text, from what it knows already. Veil asks only those that are switched on, when a homepage opens or an event says that
something changed. If one fails, the others still appear. Space and corners are choices on top of the theme, and the page keeps them for the time before the login.

**Another port.** The new address is opened first. Veil tells all open pages, which hand over what they keep in the browser and
move. The old address only leads to the new one, and closes after ten minutes. `start.json` is read before
the database, because both choices in it count from the first moment.

**Easier to see.** `kit/prefs.js` keeps the choices of a device and puts them on the root of the page. The size of text changes the size of
the root, so that everything measured in `rem` grows with it. High contrast is worked out from the current theme. Without a choice, the
wishes of the device count, also when they change. Pages react to `data-motion="less"` and never ask the device themselves.

**As an app.** `worker.js` lets browsers install Veil. It keeps five files, which make one page for the time when Veil cannot be reached, and passes everything else on. It never sees or stores an answer of the API.

**Loading.** The homepage loads the shell and nothing of the addons. `import()` fetches the page of an addon, the viewer, the settings, the search and the keyboard on the screen when somebody needs them.

**Grid.** Only the tiles near the visible part exist, and four pictures load at a time.

**Live events** are only connected while the page is visible.

## The website

`scripts/build_site.py` puts the real pages into a folder that any web server can offer. `kit/api.js` can hand every request to
something else. In the frames of addons that is the page around them, and in the demo it is `docs/site/demo`, which answers from the storage of
the browser. The list of addons names a `demo` there, so the shell shows addons that need the program with a badge, and links to the
downloads. All addresses in the pages are relative, because the demo lives in a folder.

The demo has its own small version of what the server does for Cards, Kana, Math and themes. A test compares its learning plan with
`fsrs.py`. `notes.js` does the same for Notes, and `text.js` for the pins and recipes of Text. `scan.js` only keeps photos in the memory of the page. `meds.js`, `calendar.js` and `repeats.js` follow their Python files, and tests compare both with the same schedules, rules and changes. Calendars elsewhere are not part of the demo. The homepage can be arranged like in the program. The other addons work with files, videos or other servers. The Editor is one of them, because Pillow on the server makes its pictures.

`.github/workflows/pages.yml` always builds the newest published release, so the website shows what people can download. The addresses and sizes of the
files are written into the page then. The browser of a visitor asks no other site.

## Another device

1. A logged-in owner asks for a pairing. Veil keeps only hashes of a random token and a
   six-digit code, for two minutes. The QR code is drawn on this computer.
2. The QR code holds the address and the token behind a `#`. Browsers never send that part
   over the network, and the page removes it from the address at once.
3. The device sends the token or the code once and receives a normal session. Both then
   stop working. Five wrong guesses also end the pairing, and guesses are slowed down
   like passwords.

## Installed Veil

```text
launcher (Veil.exe, veil, Veil.app)      small, only replaced by an installer
  versions/0.18.0/veil-app               one complete folder for each version
  versions/0.20.0/veil-app
state.json                               current, previous, pending, failed_versions
```

The launcher picks the version and becomes it. With a desktop, that process shows the icon and starts
Veil itself as a child. Both talk in lines of JSON over the pipes between them, so there is
nothing to poll and no further port. Without a desktop, only Veil itself runs. One lock in the
data folder keeps a second copy from starting. That copy asks the first one to open the page.

**An update** passes these steps. Each one can stop it, and the running version is never changed:

1. Fetch the manifest and its signature. A trusted key must have signed the exact bytes for this
   purpose. Only then is it read. Its version and number must be higher than before, and today
   must lie between its two dates, with one day of tolerance for wrong clocks.
2. Check the free space, then fetch the archive from exactly the address in the manifest, with
   exactly its size and SHA-256.
3. Unpack into a new private folder. Links, paths that lead elsewhere and double names are refused.
   Start the new version once with `--warm-up`, which only loads its parts. macOS checks new files
   on their first use, and so does that while the old version still runs. The result does not matter.
   Windows is quick and does without: a damaged program would show a message there and wait.
   Rename the folder into place and note the version as `pending`.
4. At the next start, the launcher copies the database, settings and certificates, writes
   `trying` into the state and starts the new version.
5. The new version has 90 seconds to bring the database up to date and answer `/api/health` with
   the right version. Then it becomes `current`, and older ones than `previous` are deleted.
6. Otherwise the launcher ends it, puts the data back, adds the version to `failed_versions` and
   starts the old one, which shows a message. A state that still says `trying` at a start means that the try was cut
   off, for example by a power cut, and counts as failed. So no version is ever tried in a loop.

```mermaid
stateDiagram-v2
  state "Version A runs" as A
  state "B is unpacked and waits" as P
  state "B is tried, with a copy of the data" as T
  state "B runs, A is kept" as B
  state "A runs again, B is never tried again" as F
  [*] --> A
  A --> P: signature, size and checksum are right
  A --> A: anything is wrong, nothing changes
  P --> T: next start
  T --> B: it answers within 90 seconds
  T --> F: no answer, or cut off
  B --> [*]
  F --> [*]
```

[docs/SIGNING_AND_RELEASES.md](docs/SIGNING_AND_RELEASES.md) explains the key and the workflows.

| System | Versions of the installer | Updates and state |
|---|---|---|
| Windows | `%LOCALAPPDATA%\Programs\Veil\versions` | the same place |
| macOS | inside `Veil.app`, whose signature must not change | `app` in the data folder |
| Linux | `/usr/lib/veil/versions`, or inside the AppImage | `app` in the data folder |

**Removing Veil** ends it, takes back the start at login and deletes only files that Veil made. The
data goes only if the owner says so. The page offers this on the computer itself, never on a phone, with a backup first.

## Running in the background

`core/startup.py` registers the launcher, or `python -m veil` without one, with `--background` for this
user only. It is off by default.

| System | Registration |
|---|---|
| Linux | `~/.config/systemd/user/veil.service`, enabled with `systemctl --user` |
| macOS | `~/Library/LaunchAgents/io.github.lkotlarenko.veil.plist` |
| Windows | `Veil.lnk` in the Startup folder of the user, a normal shortcut |

Switching it off deletes the file. Without a window, messages go to `veil.log` in the log folder.

## Cost

Measured on the same Linux computer with Python 3.14, as the median of 24 alternating starts and 30 idle seconds:

| | 1.1.0 | 1.2.0 | 1.3.0 | 1.4.0 | 1.5.0 | 1.6.0 | 1.7.0 | Icon, measured with 0.16.0 |
|---|---|---|---|---|---|---|---|---|
| Start until the first answer | 251 ms | 266 ms | as 1.2.0 | a sixth more, see below | a tenth more, see below | a little more, see below | a third less, see below | 36 ms more, one start |
| Idle CPU time | 0 ms | 0 ms | 0 ms | 0 ms | 0 ms | 0 ms | 0 ms | 0 ms |
| Idle wake-ups | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Idle memory (RSS) | 48.2 MB | 49.9 MB | 50.0 MB | 53.4 MB | 55.1 MB | 55.9 MB | 44.6 MB | 27 MB more, 16 MB without shared parts |

The numbers of a Gallery with 50,000 files are in the part about the Gallery. They were measured again with 1.0.0, and nothing got slower.
1.3.0 was started in turns with 1.2.0 on a busy computer: 391 and 395 ms, so there is no difference.
1.4.0 was started in turns with 1.3.0 on a busier one: 593 and 509 ms. The difference is spread over 37 new parts of the program, and none takes more than 5 ms.
1.5.0 was started in turns with 1.4.0: 624 and 569 ms, for Meds, Calendar and Guide.
1.6.0 was started in turns with 1.5.0: 677 and 653 ms, for the household. Everybody who is logged in adds about 3 MB. With three people
logged in, Veil also rests with 0 ms and 0 wake-ups.
It also rests with 0 ms and 0 wake-ups while notifications are on and no reminder is waiting. The same goes for tools at rest.
1.7.0 was measured right after 1.6.0 on a quiet computer, with files that Python had prepared:

| | 1.6.0 | 1.7.0 |
|---|---|---|
| Start until the first answer, median of 11 | 349 ms | 237 ms |
| Memory (RSS) after the start | 55.6 MB | 44.6 MB |
| Of that, only for Veil | 40.2 MB | 29.7 MB |
| After 10 tools were open | 61.9 MB | 58.9 MB |
| After they went to rest | They never do | 57.5 MB |
| JavaScript of the homepage | 85 files, 647 KB | 30 files, 196 KB |
| Homepage ready in the browser | 684 ms | 302 ms |
| Idle for 60 seconds, before and after use | 0 ms, 0 wake-ups | 0 ms, 0 wake-ups |

2.0.0 was measured in the same way right after 1.7.0. It has five tools more (Tunes, Books, Docs, Finances and Health) and speaks three languages.

| | 1.7.0 | 2.0.0 |
|---|---|---|
| Start until the first answer, median of 21 | 257 ms | 282 ms |
| Memory (RSS) after the start | 47.3 MB | 49.9 MB |
| Of that, only for Veil | 29.6 MB | 31.7 MB |
| After 10 tools were open | 61.3 MB | 68.0 MB |
| After they went to rest | 60.6 MB | 66.9 MB |
| JavaScript of the homepage | 30 files, 196 KB | 32 files, 230 KB |
| Styles of the homepage | 6 files, 69 KB | 6 files, 78 KB |
| Answers for the homepage | 9 with 65 KB | 8 with 50 KB |
| Homepage ready in the browser | 307 ms | 89 ms |
| Idle for 60 seconds, before and after use | 0 ms, 0 wake-ups | 0 ms, 0 wake-ups |

The homepage is ready earlier because each answer once waited up to 40 ms for the system, and because nothing is loaded twice any more.

The starts of 1.4.0 to 1.6.0 were measured without files that Python had prepared, so they are slower than what people see. The differences are right.
All numbers are without automatic backups. With them, a timer wakes Veil a few times a day, see the part about backups.

The parts of Cards and Folio are only loaded when somebody opens them. With 30,000 notes and 90,000 answers, an import takes
8 seconds and an export 3. The next card, the decks and the search then answer within 25 ms.

A file of 96 MB goes in and out of Drop with less than 6 MB of additional memory for Python, which a test checks.

The encryption library and the ones for pictures are only loaded when they are needed, which adds
memory from then on. An installed Veil takes 111 MB on the disk on Linux, and an update 35 MB to download.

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
