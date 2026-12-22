# GitHub repository setup

These settings protect the public repository. Workflow rules live in the files
under `.github/` and are checked by `tests/test_workflow_security.py`.

## Front page

- **About:** one sentence, and topics that people search for.
- **Settings → General → Features:** Issues on, Wiki and Projects off. The documents in this
  repository take their place.

## Rulesets

**Settings → Rules → Rulesets**

| Ruleset | Target | Rules | Bypass |
|---|---|---|---|
| Protect main | Default branch | No deletion or force push. Pull request with one approval. Required check `CI passed` | Repository admin |
| Protect release tags | `v*` tags | No update or deletion | Nobody |

## Actions

**Settings → Actions → General**

- Require actions to be pinned to a full-length commit SHA.
- Require approval for all external contributors.
- Workflow permissions: read repository contents only.
- Do not allow Actions to create or approve pull requests.

## Security

**Settings → Advanced Security**

- Private vulnerability reporting
- Dependabot alerts and security updates
- Secret scanning and push protection

## Releases

**Settings → General → Releases:** enable release immutability.

`.github/workflows/release.yml` publishes a release for every tag `v*`. It stops if the tag,
the version in `src/veil/__init__.py` and the notes in `CHANGELOG.md` do not agree. A
published release and its tag cannot be changed, so tag a commit only when CI has passed.
Start the workflow by hand on `main` to test it without publishing.

## Your account

- Use two-factor authentication or a passkey.
- **Settings → Emails:** keep your address private and block pushes that expose it.
