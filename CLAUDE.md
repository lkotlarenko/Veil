# Veil Constitution

Veil is a lightweight, self-hosted toolbox that runs on a personal computer and
is used from browsers on the local network. If a request conflicts with a law
below, stop and ask.

Some laws describe the target. `SECURITY.md` and `ARCHITECTURE.md` say what the
current version really does. New and changed code must follow the laws.

## 0. For everyone
Assume the user is not technical. These laws come first.
1. Nobody needs a terminal, a command-line option or a code from a console to
   install, set up, run, pair a phone, change settings, update or uninstall Veil.
   Command-line options may exist for experts, never as the only way.
2. All text a user sees is calm, professional and in plain language: what happened
   and what to do next. No jargon, internal names or raw error output.
3. Phones and browsers are paired visually. One switch allows devices in the network,
   a locally made QR code or a short code logs a device in, and a guide shows only the
   steps that this device needs to trust the certificate. Pairing codes work once, for two
   minutes, only when somebody who is logged in asked for them, only for the own profile, and guesses are limited.
4. Install, start, stop, restart, network access, update and uninstall are clicks
   on Windows, macOS and Linux. Uninstalling removes Veil and its background
   service, and asks whether to keep or delete the user's data.
5. Installers contain everything Veil needs. Users never install Python or run
   `pip`. Optional programs such as ffmpeg are set up inside the app with one click.
6. Running in the background is a choice in the settings, off by default, for this user
   only: `systemd --user`, a macOS LaunchAgent or a shortcut in the Windows Startup folder.
   No hidden scripts, registry changes or administrator rights. Turning it off removes
   every trace.
7. Installers are friendly to virus scanners: folder-based builds, never
   self-extracting single files. Releases carry `SHA256SUMS.txt` and build
   provenance, and the build is ready for code signing and notarization.

## 1. Security
1. Bind to loopback by default. LAN access is an explicit opt-in.
2. Every route requires an authenticated session, except static login assets,
   pairing/login, and a health check that returns only `{"ok": true}`.
3. Validate Host on every request. Validate Origin and a CSRF token on every
   state-changing request. Login and first-time setup have no session yet, so
   they validate Origin and require a JSON body.
4. Rate-limit logins globally and per address. Never rely on a cookie for this.
5. File access goes through `security/paths.py`. Clients send opaque IDs, not
   paths. Reject absolute, drive and UNC paths before touching the filesystem.
6. Outbound HTTP goes through `security/outbound.py`: public IPs only, the
   connection pinned to the checked IP, every redirect rechecked, and streamed
   byte limits applied after decompression. Programs that Veil starts only reach the
   internet through `security/proxy.py`, which follows the same rules. One exception, ordered by the owner:
   a storage service or a calendar server may be in the home network if its owner allows that for this one service. Those requests
   go through `security/service_client.py`, which never follows redirects and never reaches link-local addresses,
   cloud metadata or this computer. Only a program for artificial intelligence may be on this computer, if the owner of Veil
   switches that on for this one service: exactly `127.0.0.1` and `::1`, never a port of Veil itself.
7. Subprocesses go through `core/process.py`: argument lists, never a shell,
   absolute binary paths, timeouts, process-tree kill. User values can never
   become options.
8. Secrets live outside the repo with owner-only permissions. Hash passwords
   with scrypt or Argon2id. API keys, private keys and session secrets are stored
   only through `security/secrets.py`: encrypted, with the key kept by Windows
   DPAPI, the macOS Keychain or the Linux Secret Service, or in an owner-only file
   where none of them exists. Never encrypt or change the user's own media.
9. Secrets, API keys, personal data and local machine paths may never be
   committed, printed, logged, returned by the API or packaged in a release.
   Scan tracked files and Git history before every push.
10. HTML responses carry a strict CSP with no inline script.
11. Never weaken a check to make a test pass.
12. Traffic to other devices is always HTTPS. Veil creates its own certificates
    through `security/tls.py` and renews them without asking. Private keys never
    leave the computer and are never stored unencrypted. Plain HTTP is answered only
    on this computer, until its browser trusts Veil's certificate. One exception, ordered by the owner: Veil may
    talk to a storage service in the home network without encryption, if its owner allows that for this one service.

## 2. Lightweight and robust
1. Stream media. Never load a whole video or unbounded response into memory.
2. Every cache, queue, list and response has a documented limit.
3. Work over about 1 second is a job with progress, cancel, timeout, disk
   pre-check and cleanup.
4. Idle means no polling loops. Report idle CPU and RAM when changing the core.
5. Write to a temp file, verify, then rename. Never overwrite originals. One exception, ordered by the owner: the
   Compressor may put a smaller file in the place of an original after somebody confirmed it, but only once the original
   lies in Veil's recycle bin, from where it can be brought back.

## 3. Architecture
Everything a user can do is an addon: Gallery, Boards and every later utility.
Dependencies point inward: `web -> addons -> core/security`. Core never imports
an addon. Addons never import each other. No import cycles. `tests/test_layers.py`
enforces this.
- An addon declares: id, name, description, icon, settings schema, routes, job
  handlers, category, what files it accepts, and capabilities (folders, shared folders, input
  files, network, required binaries).
- An addon owns its page in its `ui` folder. The shell gives it navigation, design tokens,
  settings, jobs, messages and input. It loads addons only from the registry.
- No addon-specific branches in core or the UI shell.
- Show groups on the homepage only when addons use more than one category.
- Files over 500 lines need a reason. No mutable module-level state.
- New runtime dependencies need a stated reason, license check and size check.

## 4. Quality
- Python 3.11+, full type hints, Ruff, strict mypy, pytest.
- Frontend: native ES modules, JSDoc types checked by `tsc --checkJs`.
- Every bug fix starts with a failing test. Tests check behaviour, never
  whether source code contains some text.
- Tests never contact real external services.
- CI passes on Linux, macOS and Windows before merge.
- Documentation describes what exists now.

## 5. Frontend and gamepad
- Use design tokens only; no raw colours or sizes in components.
- Light and dark themes, WCAG 2.2 AA, 44px touch targets, 12px minimum text.
- Every action works by touch, mouse, keyboard and gamepad. Hold and
  right-click are shortcuts, never the only way.
- Every screen has a visible focus ring, a logical first focus and a Back path.
- Every text field works with the on-screen keyboard.
- Remote media goes through the proxy unless the user turns that off.

## 6. Legal
- AGPL-3.0-or-later, SPDX headers, DCO sign-off, no CLA.
- Record every dependency, icon, font and binary in THIRD_PARTY_NOTICES.md.
- Ship no default online sources and no third-party brand names.
- No DRM circumvention.

## 7. GitHub Actions
- Pin every action to a full 40-character commit SHA that was looked up in its
  official repository, with the version in a comment. Never guess a SHA.
- `permissions: contents: read` at the top of every workflow. Never use
  `pull_request_target`. Set `persist-credentials: false` and a job timeout.
- `tests/test_workflow_security.py` enforces these rules.

## 8. Working rules
- Keep the root folder clean. It holds only the standard documents, the licence,
  `pyproject.toml`, the locked requirements and Git files. Scripts go to `scripts/`, and every
  script needs a present use. `tests/test_docs.py` enforces this.
- Every tag `v*` becomes a GitHub release through `.github/workflows/release.yml`, with the
  notes of its version from `CHANGELOG.md`. Finish the notes before tagging.
- Read before editing. Keep changes inside the milestone.
- Never push, publish or change GitHub settings without approval.
- Finish by reporting: what changed, test output, what was not verified.
