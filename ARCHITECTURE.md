# Architecture

This describes Veil 0.10.0. The planned structure and its rules are in
[CLAUDE.md](CLAUDE.md), all settings and limits in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Overview

```text
Browser (static/)
   │  same origin only, session cookie + CSRF token
   ▼
web.py ── security/requests.py, security/auth.py
   │
   ▼
application.py
   ├── search.py ─────────┬── source.py ── security/outbound.py ── internet
   ├── source_jobs.py ────┤   discovery.py
   ├── batch_download.py ─┤
   │                      └── local_media.py ── security/paths.py ── your folder
   └── config.py ── security/files.py ── sources.json
```

Veil uses only the Python standard library. Imports point downwards.

## Backend modules

| Module | Task |
|---|---|
| `app.py` | Command line, first start, password migration |
| `veil_media/web.py` | HTTP server, routes, request checks, headers, media proxy |
| `veil_media/application.py` | Creates and connects the parts |
| `veil_media/config.py` | Reads and writes `sources.json`, with backups |
| `veil_media/source.py` | Source definitions, listing and post API parsers, page cache |
| `veil_media/discovery.py` | Checks a new site and works out its settings |
| `veil_media/source_jobs.py` | Adds sources in the background |
| `veil_media/search.py` | One search per session: results, paging, local index |
| `veil_media/local_media.py` | Walks the local folder without changing it |
| `veil_media/batch_download.py` | Builds ZIP files in the background |
| `veil_media/media_types.py` | The image and video types that may pass |
| `veil_media/security/auth.py` | Password hash, setup code, login limits, sessions |
| `veil_media/security/requests.py` | Allowed `Host` and `Origin` values |
| `veil_media/security/outbound.py` | The only way to the internet |
| `veil_media/security/paths.py` | The only way to files in the local folder |
| `veil_media/security/files.py` | Private files and folders |
| `veil_media/security/redact.py` | Removes secrets from log lines |

`web.py`, `search.py` and `source.py` are over the 500-line limit of the
constitution. The next milestone splits them.

## Life of a request

1. The connection counts against the total and per-address limits. Headers and body
   must arrive within 20 seconds.
2. `Host` must be an address or name Veil listens on.
3. A `POST` must come from the same origin and be JSON.
4. Every route except the page, login, setup, session info and health check needs a
   session cookie. A `POST` also needs the session's CSRF token.
5. The route runs. Errors return a short text without internal details.

Requests without a session create no state on the server.

## Search

`SearchState` belongs to a session. Each new search increases a generation number,
and answers for an older generation are dropped:

```text
search A starts ── request A still running
search B starts ── generation increases
request A returns ── generation differs → dropped
```

The browser asks `/api/state?position=N`. The server loads more results only when the
position nears the end of the queue. The local folder is read in batches, so
`local_has_more` means more files exist, while `loading` means a batch is being read.

## Media

- **Remote:** the browser asks `/api/media` with a source and an address. The address
  must belong to that source. Veil streams the answer in small pieces and supports
  `Range`, so videos can seek.
- **Local:** the browser gets `/api/local/media/<token>`. Tokens are random and belong
  to one session. The path is never sent for viewing.

## Outbound connections

`OutboundClient` resolves the name, refuses the request if any address is not public,
connects to a checked address and verifies the certificate for the name. It repeats
this for every redirect. Size limits count unpacked bytes, and a deadline covers the
whole exchange, including slow headers.

## Background work

Threads exist only while there is work. ZIP jobs check the disk, write to a private
folder and finish with a rename. Leftovers of a crash are deleted at the first start
after eight hours, so a second running Veil keeps its files.

## Frontend

`static/session.js` holds the login, the device list and `apiFetch`, the one function
that talks to the API. If the session has ended, it asks for the password, repeats the
request and starts the last search again. `static/app.js` holds everything else.
Remote media addresses always pass through `mediaSrc`.

## Tests

`tests/test_exploits.py` attacks a running server from outside and knows nothing about
the code. All tests use fake servers on this computer. The test setup blocks every
other connection.
