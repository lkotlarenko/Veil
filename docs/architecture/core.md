# The core and the shell

*This describes Veil 2.5.0.* What every tool builds on: people, jobs, texts, messages, data, the page, and how an installed Veil runs.
The overview is in [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [Users](#users)
- [Cold, warm and at rest](#cold-warm-and-at-rest)
- [Stepping back](#stepping-back)
- [Languages](#languages)
- [When something goes wrong](#when-something-goes-wrong)
- [Statistics and server health](#statistics-and-server-health)
- [Jobs](#jobs)
- [Lists](#lists)
- [Search over everything](#search-over-everything)
- [Notifications](#notifications)
- [One number for each day](#one-number-for-each-day)
- [Dates for the calendar](#dates-for-the-calendar)
- [Backup and restore](#backup-and-restore)
- [Data and updates](#data-and-updates)
- [Page](#page)
- [Installed Veil](#installed-veil)
- [Running in the background](#running-in-the-background)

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
- **What it brings.** Resting closes databases, helpers and lists. Python keeps the parts of a program that it has loaded once, so most of the gain is in what is never loaded, see [Cost](../BENCHMARKS.md).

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

`scripts/i18n_check.py` reads the code without running it and compares every marked text with every catalog. [docs/TRANSLATING.md](../TRANSLATING.md) explains the files.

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

## Lists

A list has an identity, and a page keeps a cursor into it. The server only sends what
comes after the cursor. A new search makes a new list, so an old cursor receives
`reset` and starts over.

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

- `Topic.outside` holds calm words such as "Medicine reminder". Screens outside of Veil then show only these, without the name of the tool, until somebody
  switches **Hide sensitive details** off for it. Meds, Health and Finances have them. The server chooses these words for its own screen and for browsers alike.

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

## Data and updates

The folders are listed in [docs/CONFIGURATION.md](../CONFIGURATION.md#folders). Before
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
something changed. If one fails, the others still appear. Space, corners, the style of cards, animations, and how times and weeks are written are in the same row. Space and corners are choices on top of the theme, and the page keeps them for the time before the login.

**Another port.** The new address is opened first. Veil tells all open pages, which hand over what they keep in the browser and
move. The old address only leads to the new one, and closes after ten minutes. `start.json` is read before
the database, because both choices in it count from the first moment.

**Accessibility.** `kit/prefs.js` keeps the choices of a device and puts them on the root of the page. The size of text changes the size of
the root, so that everything measured in `rem` grows with it. High contrast is worked out from the current theme. Without a choice, the
wishes of the device count, also when they change. Pages react to `data-motion="less"` and never ask the device themselves.

**Settings.** `shell/settings-map.js` names every part once: its group, its line of text, its cards and the words that find it. The list, the search and the search of the homepage read it from there. It also knows the old
addresses of cards that moved. Each part is a file of its own, which is only loaded when somebody opens it.

**As an app.** `worker.js` lets browsers install Veil. It keeps five files, which make one page for the time when Veil cannot be reached, and passes everything else on. It never sees or stores an answer of the API.

**Loading.** The homepage loads the shell and nothing of the addons. `import()` fetches the page of an addon, the viewer, the settings, the search and the keyboard on the screen when somebody needs them.

**Grid.** Only the tiles near the visible part exist, and four pictures load at a time.

**Live events** are only connected while the page is visible.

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

[docs/SIGNING_AND_RELEASES.md](../SIGNING_AND_RELEASES.md) explains the key and the workflows.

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
