# For maintainers

*This describes Veil 2.1.0.* Everything that you need to look after Veil, in one place.

## How Veil is built

| Document | About |
|---|---|
| [Architecture](../ARCHITECTURE.md) | The overview. Begin here |
| [The core and the shell](architecture/core.md) | People, jobs, languages, messages, backups, data, the page, the installed program |
| [How the protection is built](architecture/security.md) | Encryption, trusted websites, pairing, other programs, services, addons by others |
| [The tools](architecture/addons.md) | How to add one, and how each built-in one works |
| [Shared parts](architecture/subsystems.md) | Moving pictures, formatted texts, tables, the website |
| [The rules](../CLAUDE.md), [what protects Veil](../SECURITY.md) | What every change has to keep |
| [Settings, folders and limits](CONFIGURATION.md), [measurements](BENCHMARKS.md) | Every limit, and what Veil needs |
| [Guide for addons by others](ADDON_SDK.md) | What is promised to people outside. Never take anything of it away |
| [How GitHub is set up](GITHUB_SETUP.md), [signing and releases](SIGNING_AND_RELEASES.md) | Everything outside of the code |

## Check everything

**`python scripts/check.py` leaves out what it cannot run.** Without Node.js and its packages it skips the types of the page, and without a browser, FFmpeg or Deno, pytest skips the tests that need them. It says so, but it still ends
with "Everything passed". For a complete check, set up all of it once:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
pip install --require-hashes -r requirements-ui.txt
playwright install --only-shell chromium
npm --prefix tests/types ci --ignore-scripts
python -m tests.fetch_tools ~/veil-test-tools
```

Then this runs everything on this system. Nothing may be reported as skipped because of a missing tool:

```bash
VEIL_TEST_TOOLS=~/veil-test-tools python scripts/check.py
```

What only GitHub can tell: Windows and macOS (workflow **CI**), and finished installers on all four kinds of computers (workflow **Installers**).

## Where the tests begin

| Look at | For |
|---|---|
| `tests/conftest.py`, `tests/helpers.py`, `tests/browser.py` | How a test gets a Veil of its own, a client and a browser |
| `tests/test_contract.py` | The smallest complete addon |
| `tests/test_layers.py`, `tests/test_docs.py`, `tests/test_workflow_security.py` | Rules about imports, file sizes, documents and workflows |
| `tests/test_exploits.py`, `tests/test_household_attacks.py`, `tests/test_community.py` | Attacks from the network, from other people and from addons |
| `tests/test_no_keys.py`, `scripts/release_pack.py` | No secret gets into the project or a release |
| `tests/test_ui_screens.py` | Every screen in 24 looks, see `tests/looks.py` |
| `tests/test_ui_pickers.py`, `tests/test_ui_player.py` | Long lists of folders, the player, and rings around what is selected |
| `tests/test_update.py` | Data of every released version |
| `tests/installed.py`, `tests/installed_parts.py` | A finished installer: helpers, certificates, phone, update, removal |
| `tests/benchmark.py` | What Veil needs, see [Measurements](BENCHMARKS.md) |

A new check of the security needs a test that fails without it. Take the check out once, run the test, and put it back.

## Change the database

Each part of Veil has a list of migrations, for example in `src/veil/addons/gallery/tables.py`. `Database.migrate` runs the new ones in one transaction, after a copy of the database.

1. **Never change a released migration.** Add a new one at the end of the list. A released one has already run on other computers.
2. Give new columns a value (`NOT NULL DEFAULT …`), so that the rows that are there stay valid.
3. For an addon, raise the number of steps in `Later(…)` in its `about.py`. Veil loads the addon at the start only if this number is new.
4. If a table holds something that only makes sense on this computer, name it in `stays_here`. If it holds a secret, keep it in `security/secrets.py` instead: a backup contains the tables, but never secrets.
5. Add the layout of the version before to `tests/test_update.py`, and check that nothing is lost.
6. An older Veil refuses newer data. If the new version does not start, the launcher puts the copy back by itself.

## Make a release

[Signing and releases](SIGNING_AND_RELEASES.md#make-a-release) has every step. In short:

1. Raise the version in `src/veil/__init__.py`. The line at the top of the main documents has to name it, too, and `tests/test_docs.py` reminds you. Before you change that line, read whether the document is still right.
2. Finish the notes in `CHANGELOG.md` and `src/veil/whats_new.json`.
3. Push, and wait until **CI** and **Installers** are green for exactly this commit. Do not push anything else meanwhile, because that ends the running checks.
4. Tag this commit with `v` and the version. A tag can never be moved.
5. The workflow builds everything again and stops at the environment `release-signing`. Compare the version, the sizes and the checksums in **Describe the updates**, and only then approve it. Nobody but the owner can.
6. Look at the release and at the website afterwards. If something failed, fix it and use the next number.
