# Configuration

## sources.json

Veil creates `sources.json` next to `app.py` on first start, readable only by you on
Linux and macOS. It may hold passwords and API keys. Never share or commit it.
Restart Veil after editing it by hand.

### Local folder

| Field | Meaning |
|---|---|
| `alias` | Name shown in the app |
| `local_path` | Absolute path of the folder to show |
| `local_password` | Password asked before the folder opens |

Both the path and the password are needed. Windows paths need double backslashes
or forward slashes: `C:/Users/You/Pictures`.

### Online sources

Every other entry is a source. Its key is 1–32 lowercase letters, digits, `-` or `_`.

| Field | Meaning |
|---|---|
| `alias` | Name shown in the app |
| `source_url` | HTTPS address of the post list |
| `source_img_path` | HTTPS folder of the original images |
| `enabled` | Optional. `false` hides the source |
| `api` | Optional. `"dapi"` uses the site's post API instead of its web page |
| `api_host` | Optional. API host, which must belong to the source's domain |
| `user_id`, `api_key` | Optional. API credentials. Setting them also selects the post API |

With credentials, `api_host` defaults to `api.<domain>`. Without them it defaults
to the source's own host.

The environment variables `VEIL_<ID>_USER_ID` and `VEIL_<ID>_API_KEY` replace the
values in the file. `<ID>` is the source key in capitals.

## Command line

| Option | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | Address to listen on |
| `--port` | `8765` | Port to listen on |
| `--open` | off | Open Veil in the browser. `run.bat` turns this on |
| `--debug` | off | Print requests and errors |
| `--cors-origin` | none | Origin of a separately hosted page. Unsafe, removed in 0.10.0 |
