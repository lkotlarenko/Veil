# Shared parts

*This describes Veil 2.1.0.* Larger parts that several tools use, and the website.
The overview is in [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [Moving pictures](#moving-pictures)
- [Formatted texts](#formatted-texts)
- [Tables](#tables)
- [The website](#the-website)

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

## Formatted texts

Books and Docs show texts of strangers. Neither ever sends markup to a page. `core/text/` turns HTML and Markdown into **blocks**: small
dictionaries that say "a heading with these words" or "a table with these cells". `blocks.py` lists all of them. A reader only takes over what
it knows, so a script or a handler has no way into the result. `checked.py` does the same with what a browser sends. In the page, `kit/rich-text.js`
builds elements out of the blocks, one by one, and never uses `innerHTML`. Colours are names, so every theme shows them in a way people can read.

## Tables

`core/sheets/` reads and writes CSV and `.xlsx` for every addon. `xlsx_reader.py` runs in a process of its own with 1 GB of memory and one minute, and only takes
over the values of cells: formulas, macros, links and pictures are left out. `values.py` finds out how a file writes days and amounts.

A text that begins with `=`, `+`, `-`, `@`, a tab or a line break can become a formula in the program that opens a table. `cells.py` puts an
apostrophe before such a text in CSV, and `.xlsx` files name every text as a text. Numbers stay numbers. Every addon that exports tables has to use these functions.

| Limit | Value |
|---|---|
| A file | 16 MB, 20 tables, 50,000 rows, 100 columns, 2,000 characters in a cell |

## The website

`scripts/build_site.py` puts the real pages into a folder that any web server can offer. `kit/api.js` can hand every request to
something else. In the frames of addons that is the page around them, and in the demo it is `docs/site/demo`, which answers from the storage of
the browser. The list of addons names a `demo` there, so the shell shows addons that need the program with a badge, and links to the
downloads. All addresses in the pages are relative, because the demo lives in a folder.

The demo has its own small version of what the server does for Cards, Kana, Math and themes. A test compares its learning plan with
`fsrs.py`. `notes.js` does the same for Notes, and `text.js` for the pins and recipes of Text. `scan.js` only keeps photos in the memory of the page. `meds.js`, `calendar.js` and `repeats.js` follow their Python files, and tests compare both with the same schedules, rules and changes. Calendars elsewhere are not part of the demo. The homepage can be arranged like in the program. The other addons work with files, videos or other servers. The Editor is one of them, because Pillow on the server makes its pictures.

`.github/workflows/pages.yml` always builds the newest published release, so the website shows what people can download. The addresses and sizes of the
files are written into the page then. The browser of a visitor asks no other site.
