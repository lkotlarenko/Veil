# Architecture

This describes Veil 0.11.0. The rules are in [CLAUDE.md](CLAUDE.md), all settings and
limits in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Overview

```text
bootstrap.py ─ sets up the packages, then starts app.py
src/veil/
  __main__.py   command line            app.py      puts everything together
  legacy.py     imports 0.10.0 data
  web/          HTTP and HTTPS, request checks, the page
  tools/        gallery/   booru/       each knows nothing of the other
  core/         database, settings, jobs, events, programs, tool contract
  security/     login, secrets, certificates, files, internet access
```

Imports point inward: `web -> tools -> core and security`. The core never imports a
tool, tools never import each other, and there are no import cycles.
`tests/test_layers.py` checks this. The one exception is `web/compat.py`, which keeps
the addresses of the old page alive. Milestone 2 deletes it.

| Part | Task |
|---|---|
| `web/server.py` | Uvicorn with one port for HTTP and HTTPS and without idle wake-ups |
| `web/guard.py` | Every check before a request reaches a handler, and all headers |
| `web/account.py`, `web/system.py` | Login and devices; tools, settings, network, certificate, jobs, events |
| `core/contract.py` | What a tool is and what it may use |
| `core/jobs.py`, `core/zipping.py` | Background jobs, ZIP files |
| `core/events.py`, `core/paging.py` | Live events, lists that are never sent twice |
| `core/database.py`, `core/settings.py` | SQLite with numbered updates, typed settings |
| `core/process.py` | The only way to start another program |
| `security/requests.py`, `security/auth.py` | Allowed `Host` and `Origin`, password, sessions |
| `security/outbound.py` | The only way to the internet |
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
6. The handler runs in a thread, so it never blocks the server. A `Problem` becomes a
   short message for the user. Any other error is logged and shown without details.

## How to add a tool

1. Create `src/veil/tools/<id>/tool.py` with a subclass of `Tool`.
2. Add the class to `TOOLS` in `src/veil/app.py`. Nothing else changes.

```python
class NotesTool(Tool):
    id = "notes"
    name = "Notes"
    icon = "notebook"  # A Lucide icon.
    settings_schema = (Setting("folder", "folder", "Folder with your notes", default=""),)
    capabilities = Capabilities(folders=("folder",))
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

- **Routes** appear below `/api/tools/<id>/` and are always behind the login.
- **Settings** appear in the settings dialog by themselves. The kinds are `text`,
  `number`, `switch`, `choice`, `folder` and `secret`.
- **Capabilities** list folders, internet access and programs. `ToolContext` refuses
  everything that is not listed. This prevents mistakes. It is not a sandbox against
  hostile code, so only add tools you trust.
- **State** from `new_state()` belongs to one logged-in browser.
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
last event it saw and receives what it missed, or is told to load everything again.

## Lists

A list has an identity, and a page keeps a cursor into it. The server only sends what
comes after the cursor. A new search makes a new list, so an old cursor receives
`reset` and starts over.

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
newer data instead of damaging it. `legacy.py` imports the files of 0.10.0 once and
removes the passwords and keys from them.

## Page

`static/session.js` holds setup, login, devices and `apiFetch`, the one function that
talks to the API. `static/settings.js` builds the settings dialog from the tools.
`static/app.js` holds everything else until milestone 2 replaces the page.

## Cost

Measured on Linux with Python 3.14, as the median of 5 starts and 30 idle seconds:

| | 0.10.0 | 0.11.0 |
|---|---|---|
| Start until the first answer | 127 ms | 379 ms |
| Idle CPU time | 0 ms | 0 ms |
| Idle wake-ups | 6 | 0 |
| Idle memory (RSS) | 31 MB | 49 MB |

The extra start time and memory come from Starlette, Uvicorn and SQLite. The encryption
library is only loaded when it is needed, which adds memory from then on.

## Tests

`tests/test_exploits.py` attacks a running server from outside and knows nothing about
the code. All tests use fake servers on this computer. The test setup blocks every
other connection and never touches the real key store.
