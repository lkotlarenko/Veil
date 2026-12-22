# Veil Constitution

Veil is a lightweight, self-hosted toolbox that runs on a personal computer and
is used from browsers on the local network. If a request conflicts with a law
below, stop and ask.

Some laws describe the target. `SECURITY.md` and `ARCHITECTURE.md` say what the
current version really does. New and changed code must follow the laws.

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
   byte limits applied after decompression.
7. Subprocesses go through `core/process.py`: argument lists, never a shell,
   absolute binary paths, timeouts, process-tree kill. User values can never
   become options.
8. Secrets live outside the repo with owner-only permissions. Hash passwords
   with scrypt or Argon2id.
9. Secrets, API keys, personal data and local machine paths may never be
   committed, printed, logged, returned by the API or packaged in a release.
   Scan tracked files and Git history before every push.
10. HTML responses carry a strict CSP with no inline script.
11. Never weaken a check to make a test pass.

## 2. Lightweight and robust
1. Stream media. Never load a whole video or unbounded response into memory.
2. Every cache, queue, list and response has a documented limit.
3. Work over about 1 second is a job with progress, cancel, timeout, disk
   pre-check and cleanup.
4. Idle means no polling loops. Report idle CPU and RAM when changing the core.
5. Write to a temp file, verify, then rename. Never overwrite originals.

## 3. Architecture
Dependencies point inward: `web -> tools -> core/security`. Core never imports
a tool. Tools never import each other.
- A tool declares: id, name, icon, settings schema, routes, job handlers, and
  capabilities (folders, network hosts, binaries).
- No tool-specific branches in core or the UI shell.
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
- Read before editing. Keep changes inside the milestone.
- Never push, publish or change GitHub settings without approval.
- Finish by reporting: what changed, test output, what was not verified.
