# The tools

*This describes Veil 2.9.1.* How a tool is made, and how each built-in one works. Tools never know each other.
The overview is in [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [How to add an addon](#how-to-add-an-addon)
- [Gallery](#gallery)
- [Compressor and Converter](#compressor-and-converter)
- [Drop](#drop)
- [Editor](#editor)
- [Fetch](#fetch)
- [PDF](#pdf)
- [Notes](#notes)
- [Scan](#scan)
- [Chat](#chat)
- [Caption](#caption)
- [Meds](#meds)
- [Calendar](#calendar)
- [Guide](#guide)
- [Text](#text)
- [Cards](#cards)
- [Feeds](#feeds)
- [Seek](#seek)
- [Kana](#kana)
- [Math](#math)
- [Tunes](#tunes)
- [Books](#books)
- [Finances](#finances)
- [Health](#health)
- [Docs](#docs)
- [Folio](#folio)
- [Media Downloader](#media-downloader)
- [Boards](#boards)

## How to add an addon

This is about addons that are a part of Veil. [Write an addon](../ADDON_SDK.md) explains those by other people, and the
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
  returns a card with one button if one is missing, or nothing. See [Other programs](security.md#other-programs).
- **Subtitles.** An addon that offers videos can offer files of the kind `subtitle`, too. `core/subtitles.py` finds the ones next to
  a video and turns them into times and plain text. The viewer asks for them if an item has a `ref`.
- **Loading and resting.** `about.py` imports nothing heavy, and `tests/test_rest.py` watches over that. Whoever needs an addon goes through its `Stand`, see [Cold, warm and at rest](core.md#cold-warm-and-at-rest). An addon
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

## Gallery

| Part | Task |
|---|---|
| `index.py` | The list of all files, and finding in it |
| `marks.py`, `library.py` | Tags, stars, albums and saved files; facts about one file |
| `changes.py`, `desk.py` | Rename, move, copy and delete |
| `links.py` | Files from the web, saved or kept as a link |
| `places.py`, `explorer.py` | The folders inside of the chosen ones, and going through them |
| `disk.py` | Compares the folders on the disk with the index, and reads only what changed |
| `motion.py` | Which pictures move, and small previews that move |
| `overviews.py` | Moving previews of videos, made when somebody points at one, with a limit for all of them |
| `drawing.py` | Small pictures, made while the computer has nothing else to do |

The page opens from the table `gallery_media`, before anything is read from the disk. Then a short job compares the folders with it
(`disk.py`) and only writes differences. `gallery_places.stamp` holds the time of change and the number of a folder on the disk from when it was last
read. A quick look only asks for these, once per folder, and reads the ones that differ. A folder that changed less than two seconds
ago gets no stamp, because some disks count time roughly. A file that a program writes into without replacing it does not change its folder. So once a day, a complete
look goes through everything in the background, and **Refresh folder** does it at once for the open folder and everything inside of it.

A request makes a list of matching numbers, and the page asks for the hundred files around the
visible part. Previews are made on first sight by `core/media/picture_worker.py`, at most four at a time,
and kept in the cache folder under a name that changes with the file. After a look at the folders, the job `later` makes the missing ones, one after the other
and newest first. It is a job in the background, so it waits while somebody needs the computer. `Job.has_to_step_back` ends it between two
pictures when that changes, and it queues itself again. `gallery_media.drawn` says for which files this is done, so nothing starts when nothing is
missing. It stops at 80 % of the space for previews, so that it never pushes out what somebody has looked at. The page can also prepare all of them at once.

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

How long this takes with 50,000 files is in [Measurements](../BENCHMARKS.md). The page never has more than about 60 tiles, so it scrolls through all of them at the same speed.

## Compressor and Converter

Both run through `FileTool`, one file after another, in the folder of the job. A finished file
is copied to the chosen folder under a temporary name, then gets a free name, and the owner of
the folder hears about it at once. A damaged file is reported and the others go on.

- **Videos and sound** go through `core/media/ffmpeg.py`. FFmpeg only reads the containers
  listed there, only from the disk, and never decides from a file's content what else to open.
  Stopping a job ends FFmpeg and everything it started.
- **Pictures** are written by `core/media/picture_worker.py` in a separate process.
- **Compressor.** FFmpeg is stopped as soon as the result is larger than the original, which then stays as it is.

| Part | Task |
|---|---|
| `plan.py` | `Wishes`: everything that somebody chose. The presets, and a guess of the size |
| `formats.py` | The options for each format, and which encoders this computer has |
| `filming.py` | Writes a video. A certain size takes two passes on the processor, with the bitrate worked out from the length |
| `checking.py` | The job of the quality check |
| `judging.py` | Reads the measurements, and turns them into a rating and a suggestion |
| `whole.py`, `runs.py` | A whole folder: the job, and what became of each file. The smaller files wait in a private folder for a decision |
| `ui/settings.js`, `ui/check.js` | The settings, and the check with its result |

The quality is always the CRF of H.264, from 14 to 38. `formats.py` translates it for the others, so a change of the format keeps the quality. FFmpeg also lists encoders for cards that are not there. So each one writes a
small video first, which is compared with what it should show: one driver wrote HEVC that nobody could read, without any error. The answers are kept for a day. Nothing is tried before somebody opens the page or starts a job.
If a card fails with a real video, the processor writes it, and the card is not offered until the next try.

**Replacing originals.** The Compressor never touches an original. It asks the addon that owns the folder, through `swap_file` in `core/inputs.py`, and says which size and time the original had when it was read. `gallery/swapping.py` copies the smaller file next to the original, reads it once more, moves the
original into the recycle bin, and only then gives the new one its name. If anything is different from what was said, or the last step fails, the original comes back.

A check gives FFmpeg the compressed part first and the original second, both in the size of the original. All pictures get new times by their number, because containers round times differently, and a comparison with
the picture before would look terrible. Long videos are checked in three parts of 5 seconds. Of a whole video, at most about 3,000 pictures are compared. The parts are deleted, and up to four small pictures stay for an hour.

**Converter.** If the new format can hold the video as it is, it is copied without loss.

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

`notes.py` draws arrows, boxes and texts after everything else and before the watermark. Their places belong to the original, so they stay where they are when it is turned or cropped.

| Part | Task |
|---|---|
| `recipe.py` | What an edit may contain. Checks everything that comes from a page or the database |
| `shape.py` | Which part of a picture is used, and how large the result gets |
| `draw.py`, `fonts.py` | Follow a recipe: turn, straighten, crop, resize, colours, sharpen, watermark |
| `hues.py`, `effects.py`, `hiding.py` | Single ranges of colours, clarity to film grain strip by strip, and places that nobody should see |
| `edit_worker.py`, `engine.py` | The separate process that draws, and how Veil talks to it |
| `presets.py` | Presets of Veil and of the user |
| `ui/edits.js` | Shared and own edits, undo. Knows nothing about the page |
| `ui/shown.js`, `ui/box.js` | The newest preview, and a box with four corners. The line between before and after comes from the shell (`createSplit`) |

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
| `services.py` | Finds the file behind a page: shapes of addresses that many services share, and what pages say about their videos |
| `accounts.py` | Logins of one person for one site |
| `known.py` | Which files are there already |
| `store.py` | The list in the database: groups, files, and which parts of each file are there |
| `loader.py` | One file over several connections, with pauses, new attempts and limits for the speed |
| `runner.py` | The one job that works through the list, then checks, moves and unpacks |
| `addon.py` | The routes |
| `core/unpacking.py` | Takes plain files out of ZIP and TAR archives |

The first connection asks for the whole file as a range. If the server answers with one, others take the second half of the largest part that is left, down to
2 MB. Every answer must name exactly the wanted bytes, the same size, and the same version by `ETag` or `Last-Modified`. If not, the file starts again. A
server that refuses more connections keeps one. What arrived is written to an unfinished file with a hidden name in the folder where it will stay, and the database
only learns about bytes that are safely on the disk. At the end the checksum is compared, and the file gets a name that is still free.

**Pages.** `services.py` first looks at the shape of an address, whatever the site is called, and then reads the page: its described video, its players, links to files, and one frame further down. It never runs a script. The address of the page is kept
with the file. If the address of the file expires, the runner looks it up again instead of giving up.

**Logins.** A server that answers with 401 or 403, or leads to a page for logging in, makes Fetch offer **Sign in to site**. `security/window.py` opens a browser of this computer with an empty profile, and deletes that at the end. The person signs in there, and Fetch takes the cookies
of this site only. They lie in `security/secrets.py`, for one person, and go along only with encrypted requests to the same site, never to another one after a redirect. `core/site_session.py` checks cookies and names of browsers for Fetch and Folio.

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

Markdown is shown by [`kit/markdown.js`](../../src/veil/web/static/kit/markdown.js), which only creates elements of a fixed list. It never uses a text as HTML. Pictures from the web become links,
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

The browser does the work, because it has the photo already and the computer may be a small one. [`ui/find.js`](../../src/veil/addons/scan/ui/find.js) looks for the paper:
the edges of a small copy vote for straight lines, and of all shapes that four lines make, the one with the most edge along its sides wins.
[`ui/flatten.js`](../../src/veil/addons/scan/ui/flatten.js) works out the form of the sheet, straightens it, and divides each part by the colour of the empty paper around it, which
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

## Chat

| Part | Task |
|---|---|
| `store.py`, `schema.py` | Chats as a tree: a changed question is a new branch, and nothing is lost. Folders, instructions, files |
| `answers.py` | Writes an answer as a job, tells the page what is new, and keeps an unfinished one every 5 seconds |
| `agent.py`, `steps.py` | Which tools a chat may use, what was decided, and the steps that the page shows |
| `files.py` | Words and small pictures of attached files. The files themselves are not kept |
| `looking.py` | Looks something up on the web before an answer: finds the words, searches, reads three pages, and frames what strangers wrote |
| `cards.py` | Finds questions and answers in a text, for the addon that keeps cards |
| `characters.py`, `charcards.py`, `people.py` | Characters, the cards that come from strangers, and what the page asks about both |
| `ui/workspace.js` | The chat in the middle and a panel on each side, which become drawers without enough room |

The models are the work of [`core/language`](subsystems.md#language-models), and the steps of an agent that of [`core/agent`](subsystems.md#agents). Chat does not know which addons offer tools.

Instructions belong to one chat. A copy of the chosen ones is stored with it, so a change in the library never changes an old chat. A character card is a PNG picture or a JSON file by a stranger: `charcards.py` reads both within fixed limits and takes only the
texts that it knows. The portrait is written anew by the process for pictures.

## Caption

The work is done by [`core/captions`](security.md#other-programs), which the Gallery uses in the same way without knowing Caption. This page is for pictures from anywhere else. `store.py` keeps a small copy of each picture, so that people recognise it, and
links the copy with the checksum of the original. So a text that is written here is also there in the Gallery if it has the same file, and the other way round. Removing a picture from the page leaves its texts alone.

| Limit | Value |
|---|---|
| Pictures on the page | 2,000 with up to 768 pixels on the longer side |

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
| `countdowns.py` | Pinned days |
| `ui/dates.js`, `ui/counting.js` | The date calculators. They only count with calendar days, so no time zone and no summer time changes a result |

**Repeats.** `rules.between` jumps to the first period that matters, so a month costs the same for a rule that began in 1950. A rule with a number of repeats gets its last day once, when it is saved. A repeat that differs from the others is an
event of its own with the time that it replaces.

**Files.** What Veil does not understand in an event stays with it and is written again, so a program that knows more loses nothing.

**Servers.** Changes go first, then Veil fetches what is new. Each change names the version that Veil knows (`If-Match`). If the server has another one by then, its version stays and the one from here is added next to it. Every request, also after a redirect,
goes through `security/service_client.py`, and is always encrypted. The address and the password lie in `security/secrets.py`, because the address alone often opens a calendar. A failed update is tried again after 15 minutes or later,
and never after a wrong password.

**Google** is an address in the iCal format with its own explanation, and nothing more. Its interface for both directions needs a registered program with a secret of its own. In a program whose source everybody can read, that is no secret, and asking people to register one
themselves is too much. So this way is read-only, and files go the other way.

| Limit | Value |
|---|---|
| Countdowns | 50 |
| Calendars | 100 with up to 30,000 events each, 5 reminders for an event, 20 connections |
| A file or an answer of a server | 20 MB |
| Shown at once | 5,000 events within 400 days |
| Updates | Every 15 minutes at most. Off at first. The thread for them only exists while a calendar is updated by itself |

## Guide

Guide has no program on the server. Its page reads the list of addons with their `description`, `shortcuts` and `tips`, so it explains every tool that is there, also those by others, and knows none of them by name. Only the ways through several
tools name addons. If one is missing or off, the page says so. The pictures of keys and buttons in `components/controls.js` are the same as in the settings.

## Text

The server only opens and saves files, and `memory.py` keeps the pinned tools, the recipes and the patterns. Everything else is JavaScript in `ui`, in modules without any
page, such as `hidden.js`, `lines.js`, `patterns.js`, `yaml.js`, `hash.js` or `words.js`. `catalog.js` lists all tools. The page of a tool, `…-tool.js`, is
only loaded when somebody opens it.

`ops.js` names every step that a recipe can have, with its choices. A page never sends a function, only such a name and plain values, and a step that this
version does not know stops the recipe. The readers for YAML and TOML are written for Veil. They are compared with those of Python in the tests. YAML
is a large language, so Veil refuses its types, anchors, merging and several documents instead of guessing.

`cipher.js` encrypts in the worker. AES-256-GCM and PBKDF2 come from the browser. ChaCha20-Poly1305 is written after RFC 8439, because browsers do not have it, and the tests compare it with the library `cryptography` in both directions. The text that comes out begins with the version,
the method, the salt and the nonce, and all of that is protected against changes. A password takes 600,000 rounds. Fewer than 100,000 or more than 5,000,000 are refused when decrypting, so a prepared text can neither weaken a key nor keep the browser busy. `codes.js` has the encodings and old
ciphers, which are also steps of recipes. `token.js` only reads.

`markup.js` needs the browser's own reader for HTML, so it runs in the page and has smaller limits: 400,000 characters and 200 elements inside each other.

**The compressor.** `squeeze.js` guesses every bit with nine models: the last one to six bytes, the word, the word before it, and the last place where the same words stood. A small network
weighs the guesses, and an arithmetic coder writes down what was not expected. It first reads `words/primer.js`, a text with common words of several languages, so it is good with a single
sentence, too. It uses whole numbers only, so every browser computes the same. `pack.js` also tries `deflate-raw` of the browser and the plain bytes, and takes the smallest. Brotli is not used,
because not every browser can open it, and it was larger with every text of the comparison. `dense.js` writes the bytes with 65,536, 32,768, 2,048, 1,024 or 91 different characters. None of them joins with its
neighbour, runs from right to left or changes in Unicode's normal forms. The first character names the way and the list, and eight bits tell whether something was changed. These modules are the
format: a test opens results that were made when it was new, and a better way gets a new first character.

**Patterns.** `regex.js` takes a pattern apart into blocks, puts blocks together and explains them. It never runs one. `patterns.js` does that, in the worker that is stopped after two seconds. Saved patterns are in the table `text_patterns`.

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
   database of Veil, which takes 0.3 seconds for 30,000 notes on the computer in [Measurements](../BENCHMARKS.md). Until then, stopping leaves nothing behind.

Newer packages are compressed with zstd. Python has it since 3.14, which all installers contain. An older Python says
how to export the package in a way that it can read. No new package was needed.

**Cards of other addons** come through `receiving.py`. The table `cards_received` knows for each one the text and the deck that it
came with. If the owner rewrote the note, its text stays. If they moved it, its deck stays. A deleted card is made again
only when somebody sends it again.

## Feeds

| Module | Task |
|---|---|
| `reading.py` | RSS, Atom and JSON Feed, and web pages that name a feed. It refuses entities and everything that is too large or too deep |
| `asking.py`, `refreshing.py` | Every request, through `security/outbound.py` and with `ETag` and `Last-Modified`, and when the next one is due |
| `store.py`, `schema.py`, `opml.py` | Feeds, folders, articles and the search, and lists of other readers |
| `tools.py` | What an agent in Chat may do: look at new articles, find some, and read one |

Veil sleeps until the next feed is due. Feeds whose turn comes within five minutes go together. A server that asks for a rest gets it, and one that fails is asked less and less often. HTML of an article never reaches the page as it came:
it becomes a short list of allowed parts, and the page builds its own elements from them.

## Seek

| Module | Task |
|---|---|
| `store.py`, `schema.py` | Lenses, saved searches, collections, shortcuts and the history of one person |
| `answers.py` | Sums, units and colours, without the internet |
| `ui/results.js`, `ui/reader.js`, `ui/kept.js`, `ui/engines.js` | The results, a page as plain text, what was kept, and who is asked |

The search itself is [`core/web`](subsystems.md#searching-the-web), because Chat and agents use it, too. Pictures and texts of results are files of this addon, so every tool that accepts them can take them.

## Kana

| Module | Task |
|---|---|
| `path.py`, `walked.py` | The units and lessons of the path, how far somebody is, and what comes back |
| `vocabulary.py`, `grammar.py`, `conjugation.py` | Words, kanji, grammar, short texts, and the forms of verbs by rule. All of it was written for Veil |
| `ui/path.js`, `ui/lesson.js`, `ui/questions.js` | The path, and a lesson with its kinds of questions |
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

## Tunes

| Module | Task |
|---|---|
| `library.py`, `playlists.py`, `listening.py` | Songs, lists, and what somebody heard |
| `tags.py`, `tag_worker.py`, `lyrics.py` | Reads names, covers and lyrics in a process of its own, with mutagen |
| `podcasts.py`, `rss.py` | Follows podcasts: reads their feeds, plays and downloads episodes |
| `arriving.py` | Gives songs from web pages their folder, name and playlist, see [Songs from web pages](subsystems.md#songs-from-web-pages) |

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
| `advice.py` | Tips, only for those who switched them on. Every number has its source at the top of the file, and whatever could be an illness leads to a doctor |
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
| `checks.py`, `ui/session.js` | Cookies of a site for one person, and browser checks that a person passes |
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
70 ms for each question, on the computer in [Measurements](../BENCHMARKS.md).

**Browser checks.** `visits.py` recognises a check only by what the site says itself, such as the header `cf-mitigated: challenge`, and never by a status alone. Folio then stops asking that site and shows what happened. A person can open
a window with the browser of this computer, which `security/window.py` starts and watches, pass the check, and Folio takes the one cookie that says that the check was passed, and the name of that browser, which it sends along from then on. It tries once. If the site still refuses, it says so
and does not open another window by itself. Veil never answers a check, and never makes its connections look like those of a browser. Cookies are in `security/secrets.py`, for one person and one site, are never shown again and are left out of
backups without encryption.

**Older extensions**, which lists for Rakuyomi still offer, have another interface: values stay with the host and are built step
by step. `host/older.js` gives them that interface on top of the newer one, so they reach nothing more. It is chosen by what a program
exports. `older.py` brings their descriptions, filters and settings into the newer form before `packages.py` checks them.
`repositories.py` reads both kinds of lists and refuses lists for programs in Kotlin, Dart or JavaScript, which would need another sandbox.

The host is written for Veil after the public interface of Aidoku. `host/parse5.js` reads HTML like a browser.

## Addon Creator

A project is the files of one addon, kept in the database. There is no second format, so the builder and the code are always the same project.

| Part | Task |
|---|---|
| `formulas.py` | Checks the small formulas of computed fields and rules against a list of signs and functions. They are never run as code, neither here nor in the frame |
| `starts.py`, `blueprints.py`, `pieces.py` | The templates: eleven beginnings, and ten designs that are modelled on tools of Veil. They are plain designs without any code or data of those tools, and every one gets an id of its own |
| `design.py` | The rules for a design: pages with parts, tables with fields, and what buttons do. It reads and writes `ui/design.js`, which only has plain values, and never runs it |
| `weaving.py` | Turns a design into the other files: the steps of the database, the permissions, the texts to translate. What somebody wrote stays |
| `templates/` | `builder.js` shows a design inside the frame, with nothing but the SDK. It is a part of each addon that the Creator makes, together with its styles in `ui/` |
| `store.py` | Projects and their files, with a number that grows with each change, so that two devices do not overwrite each other |
| `ui/` | The pages, the data, the facts, the translations, the editor for code, the preview. `inspector.js` shows what a draft keeps, through the draft's own questions, so it sees nothing that the draft could not see |

**Steps of the database.** As long as nobody has the addon, there is one step that is written again with every change. Saving or installing a package locks its steps. After that, a new field or table becomes a new step. A field that is taken out stays in the table.

**Permissions** are worked out from the parts, and from what the own code of somebody seems to use. So they shrink again when a part goes.

**Try, check and pack** are the work of `core/community/workshop.py`, see [security](security.md#addons-by-others). `tests/test_creator.py` tries to get out of a draft.

**Aside.** The manifest says `"aside": true`. Such an addon is switched on but not in the bar and not on the homepage, until somebody wants that. The settings under **Advanced** show it.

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

**Favorites as files** (`favorites.py`) is the job `favorites`, which writes in the same way into `Board Favorites/<id of the source>`. A file begins with the number of its post, so a post is found again under another name.

**Small pictures** (`thumbs.py`) stay in memory for 10 minutes, up to 32 MB. Nobody asks for the same one twice at once, and no more than 8 load at the same time. One timer forgets them, and there is none while nothing is kept.
`polite.py` waits between two questions to a site. If a site answers 429, or 503 with a time, it gets that rest, up to an hour, and is not asked meanwhile.
