# Contributing

Read [CLAUDE.md](CLAUDE.md) first. It holds the project's rules for security,
architecture and quality, for people and AI tools alike.

## Set up

You need Python 3.11 or newer. Node.js is optional and only checks the
types of the page.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
```

On Windows, activate with `.venv\Scripts\activate`.

To start your working copy, use `python scripts/start.py`. To add an addon, read
[How to add an addon](docs/architecture/addons.md#how-to-add-an-addon). You can also help without writing code: see
[Help with testing](docs/TESTER_GUIDE.md) and [Translating Veil](docs/TRANSLATING.md).

## Check your change

`python scripts/check.py` runs what CI runs, but leaves out what is not installed. [For maintainers](docs/MAINTAINERS.md#check-everything) says how to run
all of it. The single steps are:

```bash
ruff check . && ruff format --check .
python scripts/i18n_check.py
mypy
pytest
npm --prefix tests/types ci --ignore-scripts && npm --prefix tests/types run check
```

The tests in a real browser are skipped until you install one:

```bash
pip install --require-hashes -r requirements-ui.txt
playwright install --only-shell chromium
```

To see the [website](docs/architecture/subsystems.md#the-website) with your change, build it and open it through any web server:

```bash
python scripts/build_site.py dist/site
python -m http.server --directory dist/site --bind 127.0.0.1 8000
```

To build an installer, use a separate environment with `requirements-build.txt`:

```bash
python scripts/build_app.py dist
python scripts/build_installer.py dist update deb appimage
```

On Windows, the last words are `update setup`, on macOS `update dmg`. The setup needs
[Inno Setup 6](https://jrsoftware.org/isinfo.php). `python -m tests.installed` then tries the result. Making a
release is explained in [docs/SIGNING_AND_RELEASES.md](docs/SIGNING_AND_RELEASES.md).

- Start a bug fix with a test that fails.
- Test behaviour, not the text of the source code.
- Mark every new text, and add it in English, Portuguese and Spanish. [Translating Veil](docs/TRANSLATING.md#texts-in-the-code) says how.
- Tests may not contact other machines. The test setup blocks it.
- Never include real sources, API keys, passwords, file names or local paths.

## Credits and libraries

- **You belong on the Credits page.** Add yourself to [`credits.json`](src/veil/web/static/shell/credits.json) in your pull request: the name you want to be known by, what you did
  (`code`, `design`, `translation`, `addons`), and a link if you like. No e-mail addresses.
- **A new library, font, icon or program** gets a section in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) with the lines `Licence:` and `Used for:`. Then run `python scripts/credit_list.py`,
  which writes the list on the Credits page.

## Sign your work

Veil has no contributor licence agreement. You keep your copyright and license
your work under AGPL-3.0-or-later. Add a sign-off to each commit to confirm the
[Developer Certificate of Origin](https://developercertificate.org/):

```bash
git commit --signoff
```

GitHub's private `noreply` email address is fine.

## Report a security problem

Do not open an issue. Follow [SECURITY.md](SECURITY.md).
