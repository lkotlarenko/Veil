# Configuration

## sources.json

Veil creates `sources.json` next to `app.py` on first start, readable only by you on
Linux and macOS. It may hold API keys. Never share or commit it.
Restart Veil after editing it by hand. The five newest backups are kept next to it.

### Local folder

| Field | Meaning |
|---|---|
| `alias` | Name shown in the app |
| `local_path` | Absolute path of the folder to show |

Windows paths need double backslashes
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

## Owner password

One password protects everything. Its scrypt hash is in `auth.json` in your user
settings folder:

| System | Folder |
|---|---|
| Linux | `~/.config/veil` |
| macOS | `~/Library/Application Support/Veil` |
| Windows | `%LOCALAPPDATA%\Veil` |

Set `VEIL_DATA_DIR` to use another folder. Changing the password with
`--set-password` needs a restart, which also logs out every device.

## Command line

| Option | Default | Meaning |
|---|---|---|
| `--lan` | off | Allow other devices in your network. Unencrypted, needs an owner password |
| `--host` | `127.0.0.1` | Address to listen on. With `--lan`: all addresses |
| `--port` | `8765` | Port to listen on |
| `--allow-host` | none | Accept one more host name, such as `my-pc.local`. Can be repeated |
| `--set-password` | – | Set a new owner password and exit |
| `--open`, `--no-open` | off | Open Veil in the browser. `run.bat` turns this on |
| `--debug` | off | Print requests and errors |
| `--version` | – | Print the version and exit |

## Limits

| What | Limit |
|---|---|
| Connections | 128, and 32 for each address |
| Sessions | 32. They end after 12 idle hours or 7 days |
| Files in one ZIP | 1000 files, 2 GiB each, 8 GiB together |
| Temporary downloads | 16 GiB together. 1 GiB of the disk always stays free |
| ZIP jobs | 3 at a time, 2 hours each. Finished ZIPs are kept for 6 hours |
| New sources | 32 addresses at a time |
