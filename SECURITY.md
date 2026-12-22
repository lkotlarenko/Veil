# Security policy

> [!WARNING]
> **Do not use Veil on a network before version 0.10.0.** Version 0.9.25 and older
> have no real login for network devices. Keep the default address, `127.0.0.1`.

## Report a vulnerability

Please report privately with
[GitHub private vulnerability reporting](https://github.com/lkotlarenko/Veil/security/advisories/new).
Do not open a public issue. Include the version, the steps to reproduce the
problem and its effect. Leave out real passwords, API keys and private file names.

Only the newest release receives security fixes.

## Known problems in 0.9.25

These are fixed in 0.10.0:

- Any device that can reach the port gets full API access.
- Local password attempts are limited per cookie, which an attacker can discard.
- Hostile websites can reach the local server through DNS rebinding.
- Redirects can lead source requests to addresses on the private network.
- Downloads can fill the disk, and failed downloads block later ones.
- The Local password is stored as plain text in `sources.json`.
- The browser loads remote media directly, so media hosts see your IP address.
