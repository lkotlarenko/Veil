# Security policy

## Report a vulnerability

Please report privately with
[GitHub private vulnerability reporting](https://github.com/lkotlarenko/Veil/security/advisories/new).
Do not open a public issue. Include the version, the steps to reproduce the
problem and its effect. Leave out real passwords, API keys and private file names.

Only the newest release receives security fixes. **Do not use 0.9.25 or older on a
network:** those versions have no real login for network devices.

## Network use is not encrypted

By default only your own computer can reach Veil. With `--lan`, other devices in
your network can reach it too, through plain HTTP.

> [!WARNING]
> **Anyone who can watch your network traffic can read it.** That includes your
> owner password when you log in, your session, your searches and your media. Someone
> who can change the traffic can take over your session.

- Use `--lan` only in a network where you trust every device and the Wi-Fi password
  is private. Never use it in a café, hotel, school or shared flat.
- Do not reuse a password that protects something else.
- Never forward Veil's port to the internet.
- For more safety, connect through a VPN such as WireGuard or an SSH tunnel.

Optional HTTPS for the local network is planned.

## What Veil protects against

| Threat | Protection |
|---|---|
| Other devices use Veil without permission | Every request needs a login, except the page itself, the login and a health check. `--lan` needs an owner password |
| Password guessing | Waiting times per address and for all addresses together. They end by themselves, so nobody can lock you out for good |
| Stolen data files | Passwords are stored as salted scrypt hashes, session cookies as SHA-256 hashes in memory |
| Hostile websites in your browser | Checks of `Host` and `Origin`, a CSRF token, and `HttpOnly`, `SameSite=Strict` cookies. This also stops DNS rebinding |
| Sources that point Veil at your private network | Only public addresses are contacted, every redirect is checked again, and the connection goes to the checked address |
| Oversized or endless answers | Limits on size after unpacking, on time, on connections and on disk use |
| Harmful files from sources | Only known image and video types pass. SVG is refused. Pages run no inline scripts |
| Access to files outside your folder | Clients never send paths for viewing. Saved paths are checked, and links that leave the folder are refused |
| Secrets in logs | Passwords, keys and tokens are removed from log lines and error messages |

## What Veil does not protect against

- Someone who can read or change your network traffic while you use `--lan`.
- Someone with access to your user account on this computer. API keys in
  `sources.json` are not encrypted, only readable by you.
- On Windows, files rely on the access rules of your user folder. If you put Veil in
  a folder that others can read, they can read `sources.json`.
- Faults in the browser's own image and video decoders.
- Sources see your IP address and what you search for. Veil is not a VPN.
