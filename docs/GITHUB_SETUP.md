# GitHub repository setup

These settings protect the public repository. Workflow rules live in the files
under `.github/` and are checked by `tests/test_workflow_security.py`.

## Front page

- **About:** one sentence, the address of the website, and topics that people search for.
- **Settings → General → Features:** Issues and Discussions on, Wiki and Projects off. The documents in this
  repository take their place.
- **Settings → General → Social preview:** upload [social-preview.png](assets/social-preview.png). Links to the repository then
  show it.
- **Labels:** the forms for issues use `bug`, `enhancement` and `addon`. The others name a topic (`security`, `accessibility`, `gamepad`,
  `documentation`), a system (`windows`, `macos`, `linux`) or an invitation (`good first issue`, `help wanted`).

## Rulesets

**Settings → Rules → Rulesets**

| Ruleset | Target | Rules | Bypass |
|---|---|---|---|
| Protect main | Default branch | No deletion or force push. Pull request with one approval. Required check `CI passed` | Repository admin |
| Protect release tags | `v*` tags | No update or deletion | Nobody |

## Environments

**Settings → Environments**

| Environment | Protection | Secret |
|---|---|---|
| `release-signing` | Approval by the owner. Only `main` and `v*` tags. No bypass for administrators | `VEIL_SIGNING_KEY` |
| `installer-signing`, optional | The same | Those of SignPath and Apple |

[SIGNING_AND_RELEASES.md](SIGNING_AND_RELEASES.md) explains both.

## Actions

**Settings → Actions → General**

- Require actions to be pinned to a full-length commit SHA.
- Require approval for all external contributors.
- Workflow permissions: read repository contents only.
- Do not allow Actions to create or approve pull requests.

## Website

**Settings → Pages → Source:** GitHub Actions. This one click switches the website on.
From then on, every release renews it by itself. **Actions → Website → Run workflow** does it by hand. While Pages is off, the workflow only says so and changes nothing.

- **Settings → Environments → `github-pages`:** only the branch `main` may publish. GitHub sets this up by itself.
- **About:** choose **Use your GitHub Pages website**.

## Security

**Settings → Advanced Security**

- Private vulnerability reporting
- Dependabot alerts and security updates
- Secret scanning and push protection

## Releases

**Settings → General → Releases:** enable release immutability.

`.github/workflows/release.yml` publishes a release for every tag `v*`. It stops if the tag,
the version in `src/veil/__init__.py` and the notes in `CHANGELOG.md` do not agree, if an installer
fails its test, or if nobody approves the signature. A
published release and its tag cannot be changed, so tag a commit only when CI has passed.
Start the workflow by hand on `main` to test it without publishing.

## Your account

- Use two-factor authentication or a passkey.
- **Settings → Emails:** keep your address private and block pushes that expose it.
