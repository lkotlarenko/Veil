# Architecture

This describes Veil 0.9.25. The planned structure is set out in
[CLAUDE.md](CLAUDE.md), and all settings are in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## System overview

```text
Browser
  │
  ├── static HTML/CSS/JS
  │
  ├── /api/bootstrap
  │       │
  │       └── source metadata + process token
  │
  ├── /api/search ───────────────┐
  │                              │
  ├── /api/state ────────────────┤── SearchState
  │                              │      ├── remote page queue
  ├── /api/media ────────────────┤      ├── Local incremental index
  │                              │      └── per-client generation
  ├── /api/local/* ──────────────┤
  │                              │
  └── /api/batch/*               │
                                 ▼
                           Python HTTP server
                                 │
             ┌───────────────────┼──────────────────┐
             ▼                   ▼                  ▼
       SourceRegistry       Local filesystem    BatchManager
             │                   │                  │
       SourceClient         read-only scan     bounded ZIP jobs
             │
       remote source/CDN
```

## Runtime components

### `app.py`

Owns the HTTP server, per-browser search state, authentication/session cookies, endpoint routing, response headers, local-session lifecycle, and server-level memory cleanup.

`SearchState` is created per client cookie. A state contains the active source, result queue, current position, pagination state, Local index state, and search generation. A stale remote request cannot install results into a newer search generation.

### `veil_media/source.py`

Contains the remote-source registry and shared source adapter.

The adapter is responsible for:

- validating HTTPS source configuration;
- normalizing search tags;
- building listing and DAPI requests;
- parsing booru-style listing HTML;
- resolving original-media URLs from thumbnail URLs;
- enforcing source-specific media host allow-lists;
- maintaining bounded listing caches and request pacing.

### `veil_media/local_media.py`

Provides the Local filesystem boundary. `iter_media()` walks the configured root incrementally and yields supported files without writing to the directory. Symlinks and paths that resolve outside the root are rejected.

### `veil_media/batch_download.py`

Runs saved-media exports as owner-scoped background jobs. Jobs write to a restricted temporary directory, enforce per-file and aggregate size limits, and are removed after their retention period.

### `static/app.js`

Contains the browser application state machine, search UI, viewer, local index polling, media cache, prefetch scheduler, saved-media state, dialogs, keyboard shortcuts, and touch interaction model.

### `static/app.css`

Contains the visual system. Desktop and touch layouts share the same components but the touch layout is isolated behind a coarse-pointer media query so mobile changes do not accidentally distort mouse layouts.

## Request flow

### Remote search

1. The browser sends `/api/search` with a source id, tags, avoid tags, and optional random mode.
2. `SearchState` creates a new generation and fetches the first listing page.
3. Additional remote pages are fetched in bounded batches when the browser approaches the end of the current queue.
4. `/api/state?position=N` returns the current snapshot and can trigger another bounded fill.
5. The browser renders the current item and schedules a small nearby-image prefetch.

### Local browsing

1. The browser authenticates with `/api/local/auth`.
2. `/api/search` starts Local mode.
3. The server consumes an initial bounded batch from `iter_media()`.
4. `/api/state` calls `maybe_fill(position)` only when more Local items are needed.
5. The Local worker consumes one bounded batch and then stops. It does not run a permanent indexing loop.
6. The browser polls only while that bounded worker is actually active.
7. Filename searches use `/api/local/query` and continue scanning while the directory may still contain matching files.

The distinction between `loading`, `local_has_more`, and `exhausted` is important: **more files exist** does not mean **a scan is currently running**.

## Media loading

The browser loads remote media directly from the source. If an image fails, it tries the allow-listed `/api/media` proxy instead. Videos and thumbnails have no proxy fallback. The browser keeps a bounded media cache for nearby navigation.

Local media is served only after the browser has an authenticated Local session and presents an opaque server-issued media token. The browser receives a virtual `/api/local/media/<token>` URL rather than a filesystem path.

Video loading uses the actual viewer `<video>` element. A bounded startup timeout prevents a failed media load from leaving the viewer permanently busy.

## Browser cache model

The browser cache is intentionally separate from the server listing cache.

- **Listing cache:** server-side, bounded, source-scoped, short-lived.
- **Media cache:** browser-side, bounded, keyed by media URL.
- **API responses:** `no-store`.
- **Local files:** never copied into a persistent application cache.

When the current media changes, entries no longer needed by the nearby navigation window can be released.

## Client isolation

The API uses a client cookie to associate browser requests with an in-memory `SearchState`. Local mode additionally uses a separate HttpOnly Local session cookie.

Search generations protect against a common asynchronous race:

```text
search A starts
  └── network request A still running

search B starts
  └── generation increments

request A returns
  └── generation mismatch → discard
```

## Static frontend hosting

The frontend can be served by Veil itself or by another static host. When hosted separately, `static/config.js` can set `window.VEIL_MEDIA_API_BASE` to the API origin, and the Python process must be started with the exact frontend origin in `--cors-origin`.

## Change boundaries

Prefer the smallest layer that owns a behavior:

- source parsing → `source.py`;
- filesystem traversal → `local_media.py`;
- HTTP/session policy → `app.py`;
- saved ZIP jobs → `batch_download.py`;
- viewer behavior → `app.js`;
- responsive presentation → `app.css`;
- public setup/configuration → documentation and launcher scripts.

When a change crosses these boundaries, add or update a regression contract before release.


## Source management

The landing page can add compatible booru sources without restarting the process. The server validates the submitted URL, probes representative listing/post/media responses, writes `sources.json` atomically after creating a timestamped backup, and reloads the `SourceRegistry` in place. Existing clients whose definitions are unchanged are retained so active searches are not needlessly disrupted. Source removal is equally serialized and reloads the registry; the default source and Local configuration are protected from browser removal.
