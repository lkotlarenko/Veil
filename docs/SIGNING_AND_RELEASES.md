# Signing and releases

For the maintainer of Veil. It explains the key that makes updates trustworthy, how a release is
made, and how the signatures of Windows and Apple can be added later.

## How an update proves that it is genuine

Every release has a small file `veil-release.json`, the manifest. It names the update of each
system with its address, size and SHA-256. Next to it lies `veil-release.json.sig`, an Ed25519
signature. Veil knows the public key and refuses everything that the key has not signed.

| Step | Where | What it can do |
|---|---|---|
| Build the installers | GitHub, without secrets | Nothing beyond its own files |
| Write the manifest | GitHub, without secrets | Nothing beyond its own files |
| **Sign** | Environment `release-signing`, after your approval | Read the key. It has no other rights and only runs OpenSSL |
| Check the signature with Veil's own code | GitHub, without secrets | Stop the release |
| Publish | GitHub | Create the release. It never sees the key |

What is signed are the exact bytes of the manifest after a first line with its purpose,
`veil-release-manifest-v1` or `veil-ytdlp-manifest-v1`. A signature for one purpose is therefore
worthless for the other. A manifest also has a number that only goes up and a date on which it ends:
one year for a release, 120 days for yt-dlp.

## Make the key, once

The private key is made on your own computer. Never put it into the repository, a chat, an issue or
an email. Whoever has it can offer updates to everybody who uses Veil.

1. In the folder of Veil, prepare Python and make the key:

   ```bash
   python3 -m venv ~/veil-tools
   ```

   ```bash
   ~/veil-tools/bin/pip install --require-hashes -r requirements.txt
   ```

   ```bash
   ~/veil-tools/bin/python scripts/keygen_signing.py
   ```

   The script writes the private key to `~/veil-signing`, readable only by you. It prints the
   name of the key and the **public** key, which is not secret.
2. Copy the file `veil-….private.pem` to two places that are not on this computer, for example an
   encrypted USB stick in a drawer and your password manager. Nobody can restore a lost key.
3. Check each copy. This prints the public key again, and it must be the same:

   ```bash
   openssl pkey -in COPY.pem -pubout -outform DER | tail -c 32 | base64
   ```

4. Give the key to the protected environment of GitHub, either on the page
   **Settings → Environments → release-signing → Add environment secret** with the name
   `VEIL_SIGNING_KEY`, or with this command:

   ```bash
   gh secret set VEIL_SIGNING_KEY --repo lkotlarenko/Veil --env release-signing < ~/veil-signing/veil-NAME.private.pem
   ```

5. Put the printed line with the public key into `src/veil/security/trusted_keys.py`.
6. Delete the file from the computer once both copies are checked.

Git ignores files that look like keys, `tests/test_no_keys.py` finds keys in files with any other
name, and GitHub refuses pushes with known secrets. The key still never belongs into the folder of Veil.

Without a key in `trusted_keys.py`, Veil installs no updates by itself, and the release workflow
stops before it publishes anything.

## The environment `release-signing`

It exists already. These commands made it, and make it again if needed:

```bash
gh api -X PUT repos/lkotlarenko/Veil/environments/release-signing --input - <<JSON
{"prevent_self_review": false,
 "reviewers": [{"type": "User", "id": $(gh api users/lkotlarenko --jq .id)}],
 "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
```

```bash
gh api -X POST repos/lkotlarenko/Veil/environments/release-signing/deployment-branch-policies -f name=main -f type=branch
```

```bash
gh api -X POST repos/lkotlarenko/Veil/environments/release-signing/deployment-branch-policies -f name='v*' -f type=tag
```

On the page of the environment, also switch off **Allow administrators to bypass configured
protection rules**. GitHub offers no command for that.

## Make a release

1. Raise the version in `src/veil/__init__.py`. Finish its notes in `CHANGELOG.md`, and the short ones for the homepage in
   `src/veil/whats_new.json`, in every language.
2. Push to `main`. **CI** starts by itself. Start **Release** by hand at the same time, on `main`:

   ```bash
   gh workflow run release.yml --repo lkotlarenko/Veil --ref main
   ```

   It builds the archive and all four installers once and tries each of them, and never signs or publishes anything. Wait until both are green for this commit.
3. Tag the commit with `v` and the version, and push the tag. It can never be moved.
4. The workflow takes the finished files of exactly this commit, and builds them only if there are none. Then it asks you to approve
   `release-signing`. Before you do, open the job **Describe the updates** and compare the version.
5. The release appears with the installers, `SHA256SUMS.txt`, the signed manifest and a proof of
   where each file was built. Anybody can check that proof:

   ```bash
   gh attestation verify FILE --repo lkotlarenko/Veil
   ```

The workflow then renews the [website](GITHUB_SETUP.md#website), if GitHub Pages is on.

If something fails, fix it and use the next version number.

## Review a new yt-dlp

Websites change often, and yt-dlp follows them. Users get a newer one without a new Veil:

1. **Actions → Review yt-dlp → Run workflow**. Leave the version empty for the newest one.
   With **Only test it**, the workflow stops after the tests.
2. The workflow fetches the file from the yt-dlp project, compares it with the checksums published
   there, and runs all downloader and attack tests of Veil with exactly this file on Linux, Windows and
   macOS.
3. Read what changed on the release page of yt-dlp. Then approve `release-signing`.
4. A release `ytdlp-N` with the signed manifest appears. In Veil, **Settings → Helper programs** offers
   the new version, and one click goes back to the one before.

The manifest can only name a file in the releases of yt-dlp, never another program or place.
If yt-dlp has a serious fault, review an even newer version. An older one cannot be offered.

## If the key is lost or stolen, or to change it

Veil accepts several keys, and the scripts sign with the last one in the list.

- **To change it:** make a second key, add its line below the first one, and publish that version signed with the
  old key. Put the new key into the environment afterwards. Remove the old line some
  versions later.
- **Lost:** users have to fetch the next installer from the release page once. Put a new key into that
  version and say so in its notes.
- **Stolen:** delete the secret in the environment first. Publish a version that only trusts a new
  key, signed with the old one for the last time, and a security advisory that asks everybody to
  update.

## Signature for Windows

Without it, Windows shows a warning for programs it does not know yet. The
[SignPath Foundation](https://signpath.org) signs open source projects for free.

1. Apply on their page with this repository. They check the licence and how it is built.
2. In SignPath, make the project `Veil`, the policy `release-signing`, and two configurations:
   `programs` for a ZIP with the folder of Veil, in which `Veil.exe` and `veil-app.exe` are
   signed, and `setup` for a ZIP with the installer.
3. Make a GitHub environment `installer-signing` like the one above, for `main` and `v*` tags and
   with your approval. Give it the secret `SIGNPATH_API_TOKEN`.
4. Set the variable `SIGNPATH_ORGANIZATION_ID` under **Settings → Secrets and variables →
   Actions → Variables**.

As soon as that variable exists, releases are signed, and so are runs that you start by hand.

## Signature for macOS

Without it, macOS asks the user to allow Veil in the system settings once. It needs
a membership in the Apple Developer Program, which costs money every year.

1. Make a certificate of the kind **Developer ID Application** and export it as a `.p12` file with a password.
2. In App Store Connect, make a key for the API with the role **Developer**.
3. In the environment `installer-signing`, add the secrets `APPLE_CERTIFICATE` (the `.p12` file
   as base64), `APPLE_CERTIFICATE_PASSWORD` and `APPLE_API_KEY` (the text of the `.p8` file).
4. Set the variables `APPLE_API_KEY_ID`, `APPLE_API_ISSUER` and, last, `APPLE_TEAM_ID`.

The app is then signed with the hardened runtime and checked by Apple. `packaging/macos/entitlements.plist`
holds the only exception it needs.

Neither signature has been tried with a real account yet. Start the workflow **Release** by hand on
`main` first. It builds, signs and tries the installers, and publishes nothing.
