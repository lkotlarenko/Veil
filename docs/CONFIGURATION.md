# Configuration

Everything you need is in the app, under **settings**, **Add Booru** and
**devices & logout** on the start page. This page is for people who want the details.

## Folders

| System | Data (keep and back up) | Cache (can be deleted) |
|---|---|---|
| Linux | `~/.local/share/veil` | `~/.cache/veil` |
| macOS | `~/Library/Application Support/Veil` | `~/Library/Caches/Veil` |
| Windows | `%LOCALAPPDATA%\Veil\data` | `%LOCALAPPDATA%\Veil\cache` |

The data folder holds `veil.db` with sources, settings, jobs and encrypted secrets,
`auth.json` with the hash of your password, and `backups` with the five newest copies of
the database from before an update. `vault.key` only exists where the system has no key
store. Without the key store or that file, saved API keys cannot be read from a copy of
the database and must be entered again.

Set `VEIL_DATA_DIR` to keep everything in another folder. Set `VEIL_KEY_STORE=file` to
use `vault.key` instead of the key store of the system.

## Online sources

**Add Booru** works out all settings of a site. A user ID and an API key can be entered
under **settings**. The environment variables `VEIL_<ID>_USER_ID` and
`VEIL_<ID>_API_KEY` replace the saved values. `<ID>` is the source's id in capitals.

A `sources.json` from 0.10.0 or older is imported once, at the first start. Put it next
to `app.py`. Its fields were:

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

Veil makes its own certificate. If you have one for your own domain, send it as JSON with
`certificate` and `key` in PEM format to `POST /api/certificate/own`, with a logged-in
session. It is used for the names it contains. A form for this comes in 0.12.0.

## Command line

All options are optional. `run.sh` and `run.bat` pass them on.

| Option | Default | Meaning |
|---|---|---|
| `--open`, `--no-open` | on with a desktop | Open Veil in the browser. With `--no-open`, the first start prints a setup code |
| `--port` | `8765`, or the next free one | Port to listen on |
| `--lan` | off | Allow other devices, whatever the switch in the settings says. Needs an owner password |
| `--host` | – | Listen on this address only. Other than this computer: add `--lan` |
| `--allow-host` | none | Accept one more host name. Can be repeated |
| `--set-password` | – | Set a new owner password and exit |
| `--debug` | off | Print requests and errors |
| `--version` | – | Print the version and exit |

`app.py` takes the same options but does not open the browser unless you add `--open`.

## Limits

| What | Limit |
|---|---|
| Connections | 128, and 32 for each other device |
| Pages with live events | 32 |
| Sessions | 32. They end after 12 idle hours or 7 days |
| Items in one answer | 500 |
| Jobs | 6 at a time, 32 waiting, the newest 64 finished |
| ZIP jobs | 2 at a time for each tool, 2 hours each. Finished ZIPs are kept for 6 hours |
| Files in one ZIP | 1000 files, 2 GiB each, 8 GiB together |
| Files of all jobs | 16 GiB together. 1 GiB of the disk always stays free |
| New sources | 32 addresses at a time |
