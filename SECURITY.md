# Security policy

## Report a vulnerability

Please report privately with
[GitHub private vulnerability reporting](https://github.com/lkotlarenko/Veil/security/advisories/new).
Do not open a public issue. Include the version, the steps to reproduce the
problem and its effect. Leave out real passwords, API keys and private file names.

Only the newest release receives security fixes. **Do not use 0.10.0 or older on
a network:** 0.10.0 does not encrypt its traffic, and older versions have no real login
for network devices.

## Use in your network

By default only your own computer can reach Veil. You can allow other devices under
**settings**, once you have an owner password.

Traffic to other devices is always encrypted with a certificate that Veil makes itself.
Until a device trusts that certificate, its browser shows a warning.

> [!IMPORTANT]
> A browser warning means the device cannot tell your Veil from someone who pretends to
> be it. Install the certificate from **settings** on your other devices, and copy it
> over in a safe way, such as a USB cable. A guided setup with a QR code comes in 0.12.0.

- Never forward Veil's port to the internet. Use a VPN such as WireGuard instead.
- Do not reuse a password that protects something else.

## What Veil protects against

| Threat | Protection |
|---|---|
| Other devices use Veil without permission | Every request needs a login, except the page itself, the login and a health check. Network access needs an owner password |
| Devices that listen in on your network | HTTPS for every other device. Plain HTTP is only answered on this computer |
| A stolen certificate authority | It can only vouch for local names and private addresses, never for public websites |
| Someone else choosing the password first | Setup needs a one-time code that only this computer shows |
| Password guessing | Waiting times per address and for all addresses together. They end by themselves, so nobody can lock you out for good |
| Stolen data files | API keys and private keys are encrypted, see below. Passwords are stored as salted scrypt hashes, session cookies as SHA-256 hashes in memory |
| Hostile websites in your browser | Checks of `Host` and `Origin`, a CSRF token, and `HttpOnly`, `SameSite=Strict` cookies. This also stops DNS rebinding |
| Sources that point Veil at your private network | Only public addresses are contacted, every redirect is checked again, and the connection goes to the checked address |
| Oversized or endless answers | Limits on size after unpacking, on time, on connections and on disk use |
| Harmful files from sources | Only known image and video types pass. SVG is refused. Pages run no inline scripts |
| Access to files outside your folder | Clients never send paths for viewing. Saved paths are checked, and links that leave the folder are refused |
| Secrets in logs | Passwords, keys and tokens are removed from log lines and error messages |

## What Veil does not protect against

- Someone who can change your network traffic, if you skip the browser warning on a
  device that does not trust the certificate yet.
- Someone with access to your user account on this computer. Programs that run as you
  can ask for the same keys as Veil.
- Where no system key store exists, the key lies in `vault.key` next to the database,
  readable only by you. Whoever copies the whole folder can then read the secrets.
- Names of sources, folders and settings are not encrypted.
- Another person who uses the same Veil: there is one owner and one password.
- Faults in the browser's own image and video decoders.
- Sources see your IP address and what you search for. Veil is not a VPN.
