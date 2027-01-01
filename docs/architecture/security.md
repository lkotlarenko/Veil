# How the protection is built

*This describes Veil 2.9.0.* Which part does what. [SECURITY.md](../../SECURITY.md) says what Veil protects against, and what it does not.
The overview is in [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [Encryption](#encryption)
- [Another device](#another-device)
- [Other programs](#other-programs)
- [Services](#services)
- [Addons by others](#addons-by-others)
- [Which websites are trusted](#which-websites-are-trusted)
- [Helpers in an installed Veil](#helpers-in-an-installed-veil)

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

## Another device

1. A logged-in owner asks for a pairing. Veil keeps only hashes of a random token and a
   six-digit code, for two minutes. The QR code is drawn on this computer.
2. The QR code holds the address and the token behind a `#`. Browsers never send that part
   over the network, and the page removes it from the address at once.
3. The device sends the token or the code once and receives a normal session. Both then
   stop working. Five wrong guesses also end the pairing, and guesses are slowed down
   like passwords.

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

**Speaking instead of typing.** `core/dictation.py` uses the same helper for a page. The page makes plain samples of the recording, so nothing has to open a file from a browser. The task is in no list, and the words are given out once to the
person who spoke. A page of an addon by others has no microphone at all: `host.listen` opens a window of the shell, and only the words go back.

**Reading aloud.** `core/tts.py` starts `core/media/voice_worker.py`, which loads sherpa-onnx with `ctypes` and gets one sentence after the other. On Linux and macOS it cannot write files once the voice is loaded, and on Linux it cannot start anything. Sounds are in the memory only, belong to
one person and are given out once, as an answer to a POST, so no address of them exists. `core/services/speech.py` asks services through `security/outbound.py` or `security/service_client.py`. Only what begins like a sound reaches a page, with a fixed type and at most 12 MB.

**Describing pictures.** `core/captions` is for every addon that declares the capability `captions`. An addon makes a `CaptionDesk`, gives it a function that finds a file for an id, and adds its routes and its job handler. The page then gets the
panel, the text for a viewer and the question for many pictures from `host.captions()`.

| Part | Task |
|---|---|
| `words.py` | The kinds of texts, the questions for the model, and cleaning its answer |
| `store.py` | The texts in the database of a person, by the checksum of a file. `caption_files` says which file of which addon has which checksum, so nobody reads a file twice |
| `engine.py` | `llama-mtmd-cli` for one picture, or a service of the owner |
| `center.py` | `Captions`: what an addon gets, and what somebody chose |
| `desk.py` | `CaptionDesk`: routes and the job, also for thousands of pictures |

The whole Veil looks at one picture at a time (`core/turns.py`), so two people never load two models. More than one picture is a background job, which steps back for games like all others: it puts the rest into the queue again and frees the memory.
The model is loaded for each picture. That takes about a second of the six to eleven, and nothing stays in memory between two of them. A text that somebody wrote or locked is never replaced: `CaptionStore.write` checks this in the same transaction.
With the Vulkan part of llama.cpp, the model uses the graphics card as far as it fits (`core/captions/asking.py`, `core/language/graphics.py`). The governor ends it before a game needs the card.

## Services

| Part | Task |
|---|---|
| `base.py` | `Service`: the fields and presets of its form, and what it is for. `StorageService`: what every service for files can do |
| `s3.py`, `webdav.py` | One kind of storage each |
| `vision.py` | `VisionService`: a program or a cloud that describes pictures. It can never be chosen as a place for files |
| `chat.py` | A program or a cloud with language models, which answers as it writes |
| `mcp.py` | A server with tools for the agent in Chat |
| `folder.py` | `ScopedFolder`: the only way for the rest of Veil to files at a service |
| `registry.py` | The services of the owner, their secrets, and who uses them |

To add a kind of storage, write a class with `config_schema`, `presets` and the methods of `StorageService`, and name it in `TYPES`. The page builds its form from that.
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
- **The rest of Veil.** Since SDK 3.0, an addon can reach language models, folders, dates, numbers, captions, speech, text in pictures and other tools. `models.py`, `folders.py` and `reading.py` have one way for each, and each way has a permission. The choice of a model or folder
  is made in the shell, outside of the frame. `link_finders.py` lets an addon find files behind links for a downloader, and the addresses that it names go through `outbound.py` like all others.
- **Taking rights away.** `rights.py` keeps what the owner switched off, and what was refused. `Guest` asks it for each question, so a change counts at once. `web/community.py` has the page for the owner, and only the owner can change something there.
- **Quarantine** is a stop with a fixed reason, kept in the database. So it also holds after a restart and an update.
- **The studio.** `web/studio.py` checks a description and makes the first files from the templates in `core/community/starter`, for the page and for
  `scripts/addon.py` alike. The page in `static/studio` is only loaded when somebody opens it.
- **Drafts.** `community/workshop.py` checks files that somebody is writing, and starts them for a try. They go through the same `read_package` and the same `Guest` as an installed addon, with the fixed id `x--try`, which no package can have.
  A draft is in no list, so no other addon finds it. It has a database of its own, which ends with it. `begin` refuses a draft with permissions that nobody confirmed: the page has to send back a checksum of exactly these permissions.
  Only an addon of Veil with the permission `make_addons` gets the workshop, and no manifest by somebody else can ask for it.
- **Files that changed** on the disk are noticed, because every file is compared with its SHA-256 when it is read.
- **Trouble.** Loading is wrapped for each addon. The reason goes into the database, and the settings show it with **Try again**.
- **Where.** The packages lie in `backups/addons` of the data folder, which every version of Veil removes when it is uninstalled. They are not in the copy before an
  update: if one is missing after a way back, Veil says so and offers to install it again.

## Which websites are trusted

`security/trust.py` decides this in one place, for `security/outbound.py`, the storage services, the search for updates and the helper that runs yt-dlp. The system decides who is trusted. An installed Veil brings its own OpenSSL, which only looks into the
folder of the computer it was built on, and that folder does not exist on every Linux. So Veil also looks where other systems keep their list, and only then takes the list of Mozilla that comes with it. Windows and macOS always get this list in addition.
A list only adds authorities. Name, date and signature of a certificate are checked in every case, and the connection stays pinned to the checked address. `security/trust_check.py` lets `tests/installed.py` try exactly this in a finished package:
a right certificate works, and a wrong name and an unknown authority are refused.

## Helpers in an installed Veil

`core/packaged.py` lists every Python file that runs as a process of its own. In a package, these files are inside the program, so `part_folder()` never takes the folder of a script as the place to start in: it may not exist. `without_window()` ends a program after an
error that nobody caught, because Windows would otherwise show a box and wait for a click. `tests/installed.py` starts every helper of the finished package.
