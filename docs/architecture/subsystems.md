# Shared parts

*This describes Veil 2.9.1.* Larger parts that several tools use, and the website.
The overview is in [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [Moving pictures](#moving-pictures)
- [Language models](#language-models)
- [Searching the web](#searching-the-web)
- [Agents](#agents)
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

## Language models

`core/language` answers in words, for Chat and for addons by others.

| Part | Task |
|---|---|
| `center.py` | Which models there are, on this computer and at services, and which one fits |
| `hub.py`, `shelf.py` | Finds the files of a model, loads them in parts that survive a broken connection, and checks them |
| `gguf.py` | Reads the beginning of a model file within fixed limits: its size, its memory and its rules for a chat |
| `graphics.py` | Asks the program which graphics cards there are, and works out how many layers fit |
| `runner.py` | Starts llama.cpp on this computer with a random port and key, and ends it when its time is over |
| `speaking.py`, `calls.py` | Speaks with the program or a service, and puts words, thoughts and wishes for tools together as they arrive |

Nothing is started before somebody asks. After an answer, one timer ends the program. It also ends when the governor needs the memory for a game.

## Searching the web

`core/web` searches with the engines of one person, for Seek, Chat and agents. An addon needs the permission `web_search`, which addons by others cannot get.

| Part | Task |
|---|---|
| `search.py` | Asks all engines at the same time, keeps answers for five minutes, and lets an engine rest that refuses |
| `own_engines.py` | Engines by address: a page with results, a feed, or a wiki. They only need `{query}` in an address |
| `ranking.py` | Puts several lists together by reciprocal rank fusion, joins what is the same, and applies the rules for websites |
| `asking.py`, `links.py`, `tables.py` | A question and its results, addresses without the parts that follow people, and the tables |
| `fetching.py`, `articles.py` | A page as plain text, and a small picture |

Search services with a key are a kind of service in `core/services/search.py`. Everything else goes through `security/outbound.py`. Nothing runs between two searches.

## Voices

| Part | Task |
|---|---|
| `core/dictation.py`, `web/dictation.py` | Somebody speaks instead of typing, and this computer writes it down |
| `core/tts.py`, `web/speech.py` | Reads one sentence after the other, with a voice on this computer or at a service |
| `core/voice_catalog.py` | The voices and the program that Veil can fetch, with their checksums and licences |
| `components/hearing.js`, `listening.js`, `ears.js` | The microphone: shared parts, one sentence, and a whole conversation |
| `kit/sentences.js`, `components/reading.js`, `voice-picker.js` | Cuts a text into sentences, plays them without gaps, and lets people choose a voice |
| `addons/chat/ui/turns.js`, `live.js` | Live Mode. `turns.js` decides who speaks and knows neither sounds nor the page, so its tests need no clock |

The helper for voices ends 45 seconds after the last sentence, and the microphone closes with the page, so nothing runs while nobody speaks.

## Songs from web pages

`core/sounds.py` brings two kinds of addons together. One loads sound from web pages (`loads_sounds`), the other keeps a library (`keeps_sounds`). Neither knows the other one. The page of a library asks its own addon, which asks `context.sounds`.
A finished song goes to the library with its names (`SoundFacts`) and the place that somebody chose (`SoundPlace`), is copied there under a free name, and appears at once.

## Agents

`core/agent` lets a model work in steps. An addon offers tools with `agent_tools()` and a method `tool_<name>` for each. A tool says what it needs as JSON Schema, and whether it changes something.

```mermaid
flowchart TB
  ask["Ask the model"] --> wish{"Does it want a tool?"}
  wish -->|no| done["Answer"]
  wish -->|yes| check{"Known tool,<br>right values?"}
  check -->|no| tell["Tell the model what is wrong"]
  check -->|"only reads"| act["Do it"]
  check -->|"changes something,<br>or a new website"| wait["Ask the person.<br>Nothing runs meanwhile"]
  wait -->|allowed| act
  wait -->|refused| tell
  act --> ask
  tell --> ask
```

- **`graph.py`** is this loop. Its state is written down after every step, so a question to the person survives a restart. While it waits, there is no job, no timer and no thread.
- **`adapter.py`** makes it work with every model. If a service or the template of a model knows tools, it uses them. Otherwise, it explains them in words and reads the answer, and llama.cpp gets a grammar that only allows a readable wish.
  If a service refuses tools, it goes on in words by itself.
- **`schema.py`** checks the values. Its errors go to the model, which mostly does it right the second time.
- **`tools.py`** knows who offers tools. An addon that is off or has no permission is not in it.
- **`own.py`** has the tools of Veil: search, files, sums and dates, and web pages. `calc.py` never runs code.
- **`servers.py`** and `core/services/mcp.py` bring the tools of servers that speak MCP over HTTP. Programs are never started for that.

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
`fsrs.py`. `notes.js` does the same for Notes, and `text.js` for the pins and recipes of Text. `feeds.js` has a few articles that are a part of the website, prepared by the reader of Feeds when the website is built. Microphones and voices are those of the browser. `scan.js` only keeps photos in the memory of the page. `meds.js`, `calendar.js` and `repeats.js` follow their Python files, and tests compare both with the same schedules, rules and changes. Calendars elsewhere are not part of the demo. The homepage can be arranged like in the program. The other addons work with files, videos or other servers. The Editor is one of them, because Pillow on the server makes its pictures.

`.github/workflows/pages.yml` always builds the newest published release, so the website shows what people can download. The addresses and sizes of the
files are written into the page then. The browser of a visitor asks no other site.
