# Configuration

*This describes Veil 2.9.0.*

Everything you need is in the app, mostly under **Settings**. This page is for people who
want the details. The settings have these parts:

| Part | What is there |
|---|---|
| **General** | Your language, how the time is written, the first day of the week. Start at login, the icons on the desktop and next to the clock, Veil as an app, updates |
| **Appearance** | Themes, your own themes, corners, spacing, cards and animations. For this device: size of text, contrast, motion and blurred pictures |
| **Home & Navigation** | Look, order and summaries of the homepage, and the bar with your tools. The same on all devices |
| **Addons** | Switch each addon on or off, its own settings, and addons by other people |
| **Notifications** | What Veil may tell you, where, and when it stays quiet |
| **Users** | Your own name, colour, picture and greeting. For the owner also the people who use this Veil, the folders that are open for them, and the shared Drop |
| **Services & Cloud** | Clouds and network drives that Veil may use |
| **Backup & Restore** | Make, plan and restore backups |
| **Gamepad & Input** | Buttons, sticks, pointer and a test for your gamepad, for this device. All keys of the keyboard |
| **Phone & Remote Access** | Devices in your network, logged-in devices, private access from outside |
| **Privacy & Security** | Password, certificate, security activity |
| **Server health** | How busy the computer is, tools at rest, tasks, helper programs, and a history of problems |
| **Advanced** | Performance, the network port, helper programs, bug reports and safe mode, help to build an addon, removing Veil |

Only the owner of Veil sees **Services & Cloud**, **Server health**, the other people under **Users** and what belongs to the computer, such as the network, updates and helper programs.

The search above the list finds every choice by its name or another word for it. The search on the homepage finds them, too.

An addon that is off has no page, answers nothing and does no work. Its tasks end, and its data stays. While Drop is
off, its files also stay longer than 24 hours or 7 days.

## Folders

| System | Data (keep and back up) | Cache (can be deleted) |
|---|---|---|
| Linux | `~/.local/share/veil` | `~/.cache/veil` |
| macOS | `~/Library/Application Support/Veil` | `~/Library/Caches/Veil` |
| Windows | `%LOCALAPPDATA%\Veil\data` | `%LOCALAPPDATA%\Veil\cache` |

The data folder holds `veil.db` with sources, saved items, settings, jobs and encrypted secrets,
`auth.json` with the hash of your password, `start.json` with the port and the icon, and `backups` with the five newest copies of
the database from before an update. `backups/files` holds the files in Drop and the pictures and sounds of cards, under random names. `backups/restore` holds
the data from before a restored backup, for 14 days. `backups/household` holds `server.db` with everything about this computer: people, hashes of their passwords, open folders, the network, certificates and
services. Next to it, `profiles` has a folder with an own `veil.db` for each other person, and `shared` the shared Drop. `vault.key` only exists where the system has no key
store. Without the key store or that file, saved API keys cannot be read from a copy of
the database and must be entered again. `programs` holds the programs that you set up under
**Helper programs**, such as FFmpeg. You can remove them there. `app` holds what updates need: which
version runs, a copy of the data from before the last update, and on macOS and Linux the updates
themselves. On Windows, they are next to the program in `%LOCALAPPDATA%\Programs\Veil`.

Set `VEIL_DATA_DIR` to keep everything in another folder. Set `VEIL_KEY_STORE=file` to
use `vault.key` instead of the key store of the system.

## Port and icon

Veil uses port 8765, or the next free one. Under **Settings**, **Advanced** you can choose another one from 1024 to 49151.
Open pages follow by themselves and stay logged in. For ten minutes, or until Veil ends, the old address leads to the
new one. Afterwards, bookmarks and the start page of a phone need the new address.

The icon next to the clock can be hidden. Veil then goes on without it, and you end it in the settings.

## The Gallery and your files

- Albums, tags, stars and links are in the database of Veil. Other programs do not see them.
- They follow a file that you rename or move in Veil. If you do that in another program, they stay with the old place.
- A folder can be typed or pasted as an address when you choose it. Addresses in a network such as `\\server`, hidden
  folders and folders of the system are refused. A network drive that your system shows as a normal folder works.
- A deleted file moves into the hidden folder `.veil-deleted` of the folder that you chose, so it still needs space. After 30
  days it is deleted for good, the next time that the Gallery looks for files. If you remove the folder from the
  Gallery before that, its deleted files stay in `.veil-deleted`.
- Folders in the Gallery are the folders on your disk. Hidden ones are not shown. The name of a new folder has to work on Windows, macOS and Linux, so signs such
  as `?` and `:`, names such as `CON`, and two names that differ only in capital letters are refused.
- A move can be undone until Veil ends, for the last 10 moves. A new folder can be taken back while it is empty.

## Online sources

**Add a source** works out all settings of a site. A user ID and an API key can be entered
under **Sources**. The environment variables `VEIL_<ID>_USER_ID` and
`VEIL_<ID>_API_KEY` replace the saved values of the owner. `<ID>` is the source's id in capitals.

A `sources.json` from 0.10.0 or older is imported once, at the first start. Put it next
to the folders `src` and `scripts`. Its fields were:

| Field | Meaning |
|---|---|
| `alias` | Name shown in the app |
| `source_url` | HTTPS address of the post list |
| `source_img_path` | HTTPS folder of the original images |
| `enabled` | Optional. `false` hides the source |
| `api` | Optional. `"dapi"` uses the site's post API instead of its web page |
| `api_host` | Optional. API host, which must belong to the source's domain |
| `user_id`, `api_key` | Optional. Removed from the file after the import |

## Your own certificate

Veil makes its own certificate. If you have one for your own domain, enter it under
**Settings**, **Privacy & Security**, **Own certificate**. It is used for the names it contains.

## Command line

All options are optional. Add them to `veil`, `Veil.exe` or `python scripts/start.py`.

| Option | Default | Meaning |
|---|---|---|
| `--open`, `--no-open` | on with a desktop | Open Veil in the browser. With `--no-open`, the first start prints a setup code |
| `--background` | off | Run without a window. The switch in the settings uses this |
| `--headless` | off | For servers without a desktop: no icon and no browser |
| `--tray`, `--no-tray` | on for an installed Veil with a desktop | The icon next to the clock |
| `--quit` | – | End the Veil that runs. Only for an installed Veil |
| `--data-dir` | – | Keep all data in this folder, like `VEIL_DATA_DIR` |
| `--port` | the one from the settings, else `8765` or the next free one | Port to listen on |
| `--lan` | off | Allow other devices, whatever the switch in the settings says. Needs an owner password |
| `--host` | – | Listen on this address only. Other than this computer: add `--lan` |
| `--allow-host` | none | Accept one more host name. Can be repeated |
| `--set-password` | – | Set a new owner password and exit |
| `--debug` | off | Print requests and errors |
| `--version` | – | Print the version and exit |

`python -m veil` takes the same options, but does not open the browser unless you add `--open`.

## Limits

| What | Limit |
|---|---|
| Connections | 128, and 32 for each other device |
| Pages with live events | 32 |
| People | 12 with the owner, with 64 open folders each. A code for a new password works for a day and ends after 10 wrong guesses |
| Sessions | 32 for each person. They end after 12 idle hours or 7 days |
| Items in one answer | 500 |
| Jobs | 6 at a time, 32 waiting, the newest 64 finished |
| ZIP jobs | 2 at a time for each addon, 2 hours each. Finished ZIPs are kept for 6 hours |
| Files in one ZIP | 1000 files, 2 GiB each, 8 GiB together |
| Saving to a Gallery folder | 1000 posts at once, 2 GiB each, 8 GiB together, 2 hours |
| Compressor and Converter | 100 files and 12 hours for each task. A certain size can be 1 to 4,000 MB. Downloads are kept for 6 hours |
| Compressor with a whole folder | 5,000 files and 48 hours. The results of the last 3 folders wait for a week |
| Editor | 100 pictures, 100 parts of videos or 500 parts of sounds at once. 12 hours for each export. Videos have up to 60 pictures per second. A sound can be a day long |
| Pictures in the Editor | 20 hidden places and 30 arrows, boxes or texts for each. Details with 200 characters, and 2,000 for the description. Up to 200 MB for changing details without a loss |
| Moving pictures | 200 MB, 5,000 frames, 16.8 megapixels, 16,383 pixels for a side, an hour, and 1.5 billion pixels in all frames together. Working on one ends after an hour, with up to 1.5 GB of memory and 4 GB on the disk |
| Moving pictures from videos | 60 seconds, 30 pictures per second, 1,920 pixels |
| Frames for playing on a page | 24 frames and 4 megapixels in one answer, 256 MB in the cache |
| Speech to text | One sound at a time, 4 hours each and 12 hours of work. Half of the processors, at most 8. Needs 500 to 1,300 MB of free memory, depending on the model, and never takes more than 3 GB. 400,000 characters. The Editor keeps the text of 20 files until Veil ends |
| Speaking instead of typing | A minute for each recording, and 2 recordings of one person that wait. Words are forgotten after a minute |
| Reading aloud | 600 characters at once, 8 sentences of one person that wait. One voice at a time, with up to 3 GB of memory, which ends after 45 seconds of silence. A sound is given out once and forgotten after a minute |
| Live Mode | The microphone closes after 2 minutes in which nobody speaks |
| Text recognition in Scan | One task at a time, for up to 6 hours. Up to 5 languages at once. 4 minutes, 20,000 words and 400,000 characters for each page. 500 MB of text together with the places of the words. 1,000 cards at once |
| Descriptions of pictures | One picture at a time in the whole Veil, up to 15 minutes each and 20,000 in one task. The model sees a copy with up to 768 pixels. Half of the processors, at most 8. Needs about 1.5 or 3 GB of free memory, depending on the model. 500,000 texts with 2,000 characters each, 12 words to search for. 5 failures in a row end a task |
| Services that describe pictures | 5 minutes for a picture, an answer up to 1 MB |
| Chat | 20,000 chats with 5,000 messages each, 200 folders and 200 instructions. 400,000 characters in a question, 1,000,000 in an answer. 10 files with each question, with 400,000 characters each. An answer has an hour, and 5 minutes without a word |
| Characters in Chat | 2,000, and 50 descriptions of yourself. 100,000 characters in one text, 50 first messages and 50 tags. A card can have 30 MB |
| Language models | 50 files of your own, up to 400 GB each. One works at a time. It stays in the memory for 0 to 60 minutes after an answer, 5 at first |
| Agent | 1 to 50 steps for an answer, up to 16 tools in one step and 40 from each addon. A tool gives back up to 20,000 characters. A web page can have 3 MB. The same step is refused after two times |
| Servers with tools (MCP) | 100 tools for each. The list is asked for again after 10 minutes |
| Addon Creator | 100 projects for each person, with 200 files and 40 MB each. 1,000,000 characters in a text file, 5 MB for a picture. 20 pages, 300 parts, 20 tables with 30 fields, and 12 steps for a button. **Look inside** shows 50 rows of each table |
| Caption | 2,000 pictures on its page, each kept as a copy with up to 768 pixels |
| Fetch | 2,000 files in the list, 500 links at once, 4 TB each. 1 to 6 files at the same time with 1 to 8 connections each. An archive can have 20,000 files and unpack to 200 GB. Logins for 50 sites. Up to 200 files of one page, found with at most 60 requests |
| Notes | 10,000 notes with 400,000 characters each, 100 shared texts. 5,000 pictures, 4 GB together, 60 MB each, and 30 MB if they move. 2,000 sounds, 4 GB together, 300 MB and 4 hours each, 100 in one note |
| Meds | 200 medicines, 24 times in a day, 500,000 doses. A summary covers up to 5 years |
| Calendar | 100 calendars with 30,000 events each, 20 connections, 5 reminders for each event, 50 countdowns. A file with events can have 20 MB |
| Finances | 100 accounts, 500,000 entries, 200 categories, 300 bills, and 100 budgets, goals and debts each |
| Health | 500,000 values, 200 of one kind on a day, 30 trackers of your own, 50 habits. An export of a phone can have 16 GB and 20 minutes to be read |
| Tunes | 200,000 songs, 500 playlists with 5,000 songs each, 300 podcasts with 3,000 episodes each. An episode can have 4 GB. 512 MB for covers |
| Books | 50,000 books, 200 shelves, 5,000 marks in one book. 1 GB for books that are ready to be read and 256 MB for covers |
| Docs | 5,000 documents with 1,500,000 characters each, and 50 older versions with a name and 12 without one for each. 5,000 pictures, 4 GB together. 500 PDFs with 1,000 pages each, 20 GB together. 20 signatures |
| Scan | 2,000 documents with 200 pages each |
| PDF | 3,000 pages and 300 files as the result of one task |
| Text | 2,000,000 characters or 8 MB, and 400,000 for HTML. With tens of thousands of lines, browsers such as Chrome need some seconds to show the field. Patterns are stopped after 2 seconds, everything else after 8. 50 recipes with 20 steps each. An encrypted text may ask for 100,000 to 5,000,000 rounds. 500 patterns of your own with 1,000 characters each. The best way to compress works up to 500,000 bytes, longer texts use the one of the browser, and it all ends after 3 minutes |
| Media Downloader | 2 at a time, 8 GB and 6 hours each. The newest 1,000 downloads in the history |
| Uploads to Veil | 4 GiB each, 200 files and 8 GiB together. They are removed after a day |
| Cards | 500,000 notes, 5,000 decks, 65,536 characters in a field. Pictures and sounds: 100 MB each, 2 GB together, or what you choose. A package can have 500,000 notes and 100,000 files, and unpack to 12 GB. An import ends after an hour |
| Cards from other addons | 1,000 at once, with 5,000 characters and a picture of 64 KB each |
| Kana | 50 answers and 40 characters for Cards in one request. The page sends more in parts |
| Feeds | 500 feeds, 50 folders, 60,000 articles and 5,000 with a star. A feed can have 16 MB and 1,000 articles, a web page 8 MB, a picture 16 MB. 300 MB for pictures. 4 at the same time, and the same one at most once a minute |
| Moving previews of videos in the Gallery | 2 GB, or what you choose. 2 at the same time. They stop before the last free gigabyte of the drive |
| Math | 1,000 characters, 100 brackets in each other and about 12,000 digits. A calculation is stopped after 0.4 seconds. The last 100 calculations and 50 names are kept. Lists have up to 10,000 numbers |
| Folio | 50,000 works, 200,000 chapters, 10,000 in one work, 5,000 pages in one chapter. 100 shelves and 10,000 bookmarks. 10 GB for downloads and added files, or what you choose. 1 GB for pages from the internet and 512 MB for small pictures |
| Catalogues in Folio | 50. One page of a catalogue up to 8 MB, a book up to 2 GB |
| Extensions in Folio | 30 repositories and 300 extensions. A package up to 40 MB, and 80 MB unpacked. Each question: 256 MB for the program and 256 MB for its values, 15 seconds without news, 90 seconds together or 5 minutes in a job, 300 requests with up to 24 MB each and 64 MB together. Scripts 10 seconds. 4 questions at a time |
| Addons by other people | 30 repositories with 200 addons each. 50 installed, 400 MB together. A package up to 20 MB, 500 files and 40 MB unpacked |
| What such an addon can reach in Veil | 20 language models with 32,768 tokens in an answer, 5,000 entries of a folder at once, 400 days of dates and numbers at once, 20 tools of its own. The last 50 kinds of blocked attempts are kept |
| What such an addon may do | 5 MB of values, a database of 500 MB, 20,000 files with 10 GB together. 4 requests at a time with up to 10 MB each. Its page has 10 seconds to open, its program 256 MB of memory and 60 seconds, or 5 minutes without news in a task that can last 6 hours. Its files have up to 2 GB. See the [guide](ADDON_SDK.md#limits) |
| Drop | 500 files. 2 GB together, or what you choose between 1 and 10,000 GB. 1 GB of the disk always stays free. The shared Drop has its own limit, 5 GB at first. Parts of 8 MB. An upload ends after 5 minutes without news |
| Files of all jobs | 16 GiB together. 1 GiB of the disk always stays free |
| Updates | 512 MB each, one at a time. Veil keeps the version before the running one |
| Trying a new version | 90 seconds until it has to answer |
| Codes for another device | One at a time for each person, for 2 minutes and 5 wrong guesses |
| Gallery | 32 folders and 200,000 files. 1 GB of previews. 120 megapixels for each picture |
| Albums, tags and links in the Gallery | 500 albums with 20,000 files each, 50 tags for each file, 5,000 links |
| Folders in the Gallery | 50,000 in all, 4 pictures for each card. Names of up to 100 characters. The last 10 moves can be undone |
| Changes in the Gallery | 1000 files at once. 12 hours for moving or copying |
| Files from the web in the Gallery | 50 addresses at once, 2 GiB each, an hour for each |
| Subtitles | 8 MB and 20,000 lines for each file, 50 files next to a video |
| Themes | 50 of your own |
| Homepage | A greeting of 60 characters and a line of 140 below it. Summaries have up to 160 characters |
| Search over everything | 100 characters and 8 words. 6 results from each tool. After 2 seconds, the tools that were not asked yet are left out |
| Statistics | One number for each day, tool and kind, for ten years. Up to 6 numbers and 6 lists with 12 lines for each tool. Up to 100,000 files or 2 seconds for the size of pictures and videos |
| Tools at rest | After 3, 10 or 30 minutes, or never. Up to 4 hours for a tool that you often come back to |
| Programs that need the whole computer | 10 names |
| Subtitles next to a video | 8 MB for each file |
| Notifications | 200 in the list, 50 from each tool, for 30 days. 12 notifications and 30 reminders from each tool in an hour. More of them become a single one that counts. 2,000 planned reminders for each tool |
| Small pictures in Boards | 32 MB in memory for 10 minutes, 8 at the same time |
| Search in Boards | 2 pages ahead, 10,000 pages in total, 20 pages in a row that your filters hide |
| Saved items | 1000 files, and 1000 posts of each source |
| Pinned searches | 50 for each source |
| New sources | 32 addresses at a time |
