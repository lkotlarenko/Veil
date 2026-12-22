# Contributing

Read [CLAUDE.md](CLAUDE.md) first. It holds the project's rules for security,
architecture and quality, for people and AI tools alike.

## Set up

You need Python 3.11 or newer. Node.js is optional and only checks JavaScript syntax.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
```

On Windows, activate with `.venv\Scripts\activate`.

To start your working copy, use `python app.py`. To add a tool, read
[How to add a tool](ARCHITECTURE.md#how-to-add-a-tool).

## Check your change

`./doctor.sh` runs everything CI runs. The single steps are:

```bash
ruff check . && ruff format --check .
mypy
pytest
for file in src/veil/web/static/*.js; do node --input-type=module --check < "$file"; done
```

- Start a bug fix with a test that fails.
- Test behaviour, not the text of the source code.
- Tests may not contact other machines. The test setup blocks it.
- Never include real sources, API keys, passwords, file names or local paths.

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
