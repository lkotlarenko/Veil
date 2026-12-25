# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Attacks on the manifests of updates. All keys are made for one test and then forgotten."""

from __future__ import annotations

import base64
import json
import os
import re
import stat
import subprocess
import sys
import textwrap
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import keygen_signing
import pytest
import update_manifest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from tests.signing import BASE, FILE, NOW, Signer
from veil import __version__
from veil.core.i18n import languages
from veil.security import updates
from veil.security.trusted_keys import DOMAINS, RELEASES, TRUSTED_KEYS, YT_DLP, TrustedKey, key_id
from veil.security.updates import UpdateRefused, require_newer

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def signer() -> Signer:
    return Signer()


def refusal(action: Callable[[], object]) -> str:
    with pytest.raises(UpdateRefused) as caught:
        action()
    assert "\n" not in str(caught.value) and "key" not in str(caught.value).lower()
    return caught.value.code


def test_a_genuine_manifest_is_accepted(signer: Signer) -> None:
    manifest = signer.read(json.dumps(signer.content()).encode())
    assert (manifest.version, manifest.sequence, manifest.key_id) == ("0.17.0", 170000, signer.id)
    assert manifest.files["linux-x64"].size == 1000
    require_newer(manifest, "0.16.0", 160000)


def test_every_changed_byte_breaks_the_signature(signer: Signer) -> None:
    data = json.dumps(signer.content()).encode()
    signature = signer.sign(data)
    for position in range(0, len(data), 7):
        changed = bytearray(data)
        changed[position] ^= 1
        assert refusal(partial(signer.read, bytes(changed), signature)) == "signature"
    # The same content in another form is not what was signed either.
    assert (
        refusal(lambda: signer.read(json.dumps(signer.content(), indent=1).encode(), signature))
        == "signature"
    )


@pytest.mark.parametrize("signature", [b"", b"!!!", b"AAAA", base64.b64encode(bytes(64)), b"A" * 5000])
def test_nonsense_is_no_signature(signer: Signer, signature: bytes) -> None:
    data = json.dumps(signer.content()).encode()
    assert refusal(lambda: signer.read(data, signature)) in {"signature", "format"}


def test_an_unknown_key_is_refused_even_if_it_claims_a_trusted_name(signer: Signer) -> None:
    attacker = Signer()
    data = json.dumps(attacker.content(key_id=signer.id)).encode()
    assert refusal(lambda: signer.read(data, attacker.sign(data))) == "signature"
    # A trusted key cannot sign in the name of another one either.
    data = json.dumps(signer.content(key_id=attacker.id)).encode()
    assert refusal(lambda: signer.read(data, keys={**signer.keys, **attacker.keys})) == "domain"


def test_a_key_only_counts_under_its_own_name(signer: Signer) -> None:
    data = json.dumps(signer.content()).encode()
    assert refusal(lambda: signer.read(data, keys={"veil-0000000000000000": signer.trusted})) == "signature"


def test_without_trusted_keys_nothing_is_accepted(signer: Signer) -> None:
    assert refusal(lambda: signer.read(json.dumps(signer.content()).encode(), keys={})) == "signature"


def test_a_new_key_can_take_over_while_the_old_one_still_counts(signer: Signer) -> None:
    successor = Signer()
    both = {**signer.keys, **successor.keys}
    for key in (signer, successor):
        assert key.read(json.dumps(key.content()).encode(), keys=both).key_id == key.id


@pytest.mark.parametrize(("signed_for", "used_as"), [(YT_DLP, RELEASES), (RELEASES, YT_DLP)])
def test_a_signature_for_one_purpose_is_worthless_for_the_other(
    signer: Signer, signed_for: str, used_as: str
) -> None:
    for claimed in DOMAINS:
        data = json.dumps(signer.content(domain=claimed)).encode()
        assert refusal(partial(signer.read, data, signer.sign(data, signed_for), domain=used_as)) == "signature"  # fmt: skip


def test_the_domain_inside_must_match_too(signer: Signer) -> None:
    data = json.dumps(signer.content(domain=YT_DLP)).encode()
    assert refusal(lambda: signer.read(data)) == "domain"


def test_a_key_can_be_limited_to_one_purpose(signer: Signer) -> None:
    keys = {signer.id: TrustedKey(signer.trusted.public, (YT_DLP,))}
    data = json.dumps(signer.content()).encode()
    assert refusal(lambda: signer.read(data, keys=keys)) == "signature"


def test_old_information_expires_with_some_patience_for_wrong_clocks(signer: Signer) -> None:
    data = json.dumps(signer.content(expires_at="2027-01-15T00:00:00Z")).encode()
    signer.read(data)  # Twelve hours late.
    assert refusal(lambda: signer.read(data, now=NOW + timedelta(days=2))) == "expired"
    signer.read(data, now=None)  # A file that is already installed stays usable.
    data = json.dumps(signer.content()).encode()
    assert refusal(lambda: signer.read(data, now=NOW - timedelta(days=30))) == "future"


@pytest.mark.parametrize(
    ("version", "sequence"),
    [("0.17.0", 160000), ("0.18.0", 160000), ("0.16.0", 170000), ("0.16.0", 180000), ("0.17.1", 170001)],
)
def test_nothing_older_is_installed(signer: Signer, version: str, sequence: int) -> None:
    manifest = signer.read(json.dumps(signer.content()).encode())
    assert refusal(lambda: require_newer(manifest, version, sequence)) == "old"


def test_versions_are_compared_as_numbers(signer: Signer) -> None:
    address = BASE.replace("0.17.0", "0.100.0")
    entry = {**FILE, "url": f"{address}{FILE['name']}"}
    data = json.dumps(signer.content(version="0.100.0", files={"any": entry})).encode()
    require_newer(signer.read(data), "0.99.0", 1)


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/lkotlarenko/Veil/releases/download/v0.17.0/Veil-0.17.0-linux-x64-update.zip",
        "https://github.com.evil.example/lkotlarenko/Veil/releases/download/v0.17.0/Veil-0.17.0-linux-x64-update.zip",
        "https://github.com/someone/Veil/releases/download/v0.17.0/Veil-0.17.0-linux-x64-update.zip",
        "https://github.com/lkotlarenko/Veil/releases/download/v0.16.0/Veil-0.17.0-linux-x64-update.zip",
        "https://github.com/lkotlarenko/Veil/releases/download/v0.17.0/../v0.1.0/Veil-0.17.0-linux-x64-update.zip",
        "https://user@github.com/lkotlarenko/Veil/releases/download/v0.17.0/Veil-0.17.0-linux-x64-update.zip",
        "https://github.com/lkotlarenko/Veil/releases/download/v0.17.0/Veil-0.17.0-linux-x64-update.zip?x=1",
    ],
)
def test_files_only_come_from_the_page_of_their_release(signer: Signer, url: str) -> None:
    data = json.dumps(signer.content(files={"linux-x64": {**FILE, "url": url}})).encode()
    assert refusal(lambda: signer.read(data)) == "address"


def test_redirects_only_lead_to_the_storage_of_github() -> None:
    newest = "https://github.com/lkotlarenko/Veil/releases/latest/download/veil-release.json"
    storage = "https://release-assets.githubusercontent.com/github-production/1?sig=2"
    file = str(FILE["url"])
    assert all(updates.only(file)(url) for url in (file, storage))
    assert all(updates.newest_release(newest)(url) for url in (newest, f"{BASE}veil-release.json", storage))
    for url in (
        "https://evil.example/file",
        f"{file}.other",
        "https://github.com/someone/else/releases/download/v0.17.0/veil-release.json",
        "https://release-assets.githubusercontent.com.evil.example/file",
        "http://release-assets.githubusercontent.com/file",
        f"{BASE}other.json",
        "https://github.com/lkotlarenko/Veil/releases/download/ytdlp-5/veil-release.json",
    ):
        assert not updates.only(file)(url) and not updates.newest_release(newest)(url)


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": 2}, {"version": "0.17"}, {"version": "../0.17.0"}, {"version": 17}, {"sequence": "170000"},
        {"sequence": True}, {"sequence": 0}, {"sequence": 1.5}, {"expires_at": "soon"}, {"expires_at": None},
        {"expires_at": "2020-01-01T00:00:00Z"}, {"files": {}}, {"files": []}, {"files": {"../x": FILE}},
        {"files": {f"a{n}": FILE for n in range(20)}}, {"files": {"any": {**FILE, "size": 0}}},
        {"files": {"any": {**FILE, "size": 2**40}}}, {"files": {"any": {**FILE, "sha256": "AB" * 32}}},
        {"files": {"any": {**FILE, "name": "../../veil", "url": f"{BASE}../../veil"}}}, {"files": {"any": None}},
        {"launcher": "1"},
    ],
)  # fmt: skip
def test_signed_nonsense_is_refused_too(signer: Signer, changes: dict[str, Any]) -> None:
    data = json.dumps(signer.content(**changes)).encode()
    assert refusal(lambda: signer.read(data)) in {"format", "domain"}


@pytest.mark.parametrize("data", [b"", b"[]", b"null", b"\xff\xfe", b"{", b"[" * 60000, b"1" * 70000])
def test_signed_garbage_is_refused_too(signer: Signer, data: bytes) -> None:
    assert refusal(lambda: signer.read(data)) == "format"


def test_a_name_must_not_appear_twice(signer: Signer) -> None:
    data = json.dumps(signer.content()).encode().replace(b'"sequence"', b'"sequence": 999999, "sequence"')
    assert refusal(lambda: signer.read(data)) == "format"


def test_the_scripts_of_a_release_and_veil_understand_each_other(
    signer: Signer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_manifest, "TRUSTED_KEYS", signer.keys)
    (tmp_path / "Veil-0.17.0-linux-x64-update.zip").write_bytes(b"linux")
    (tmp_path / "Veil-0.17.0-windows-x64-update.zip").write_bytes(b"windows")
    (tmp_path / "Veil-0.17.0-windows-x64-setup.exe").write_bytes(b"no update")
    file = tmp_path / "veil-release.json"
    file.write_bytes(update_manifest.for_release(tmp_path, signer.id, "0.17.0"))
    (tmp_path / "veil-release.json.sig").write_bytes(signer.sign(file.read_bytes()))
    found = update_manifest.check(file)
    assert sorted(found.files) == ["linux-x64", "windows-x64"] and found.files["linux-x64"].size == 5

    (tmp_path / "yt-dlp").write_bytes(b"program")
    file = tmp_path / "veil-ytdlp.json"
    file.write_bytes(update_manifest.for_ytdlp(tmp_path / "yt-dlp", "2027.01.02", 3, signer.id))
    (tmp_path / "veil-ytdlp.json.sig").write_bytes(signer.sign(file.read_bytes(), YT_DLP))
    found = update_manifest.check(file)
    assert (found.version, found.sequence, list(found.files)) == ("2027.01.02", 3, ["any"])


def test_the_number_of_a_release_grows_with_its_version() -> None:
    versions = ["0.16.0", "0.16.1", "0.17.0", "0.100.0", "1.0.0", "1.0.1", "2.0.0"]
    numbers = [update_manifest.release_sequence(version) for version in versions]
    assert numbers == sorted(set(numbers))


def test_the_key_script_keeps_the_private_key_to_itself(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["keygen_signing.py", "--folder", str(tmp_path / "keys")])
    keygen_signing.main()
    printed = capsys.readouterr().out
    (file,) = (tmp_path / "keys").iterdir()
    secret = file.read_text()
    key = load_pem_private_key(secret.encode(), None)
    assert isinstance(key, Ed25519PrivateKey)
    public = key.public_key().public_bytes_raw()
    assert base64.b64encode(public).decode() in printed and key_id(public) in printed
    assert "PRIVATE" not in printed and secret.splitlines()[1] not in printed
    assert base64.b64encode(key.private_bytes_raw()).decode() not in printed
    if os.name == "posix":
        assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_the_key_script_refuses_every_git_folder(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    for folder in (tmp_path / "keys", keygen_signing.ROOT / "keys"):
        with pytest.raises(SystemExit, match="outside"):
            keygen_signing.create(folder)
        assert not folder.exists()


def test_the_built_in_keys_are_well_formed() -> None:
    for name, key in TRUSTED_KEYS.items():
        assert name == key_id(key.raw) and len(key.raw) == 32 and set(key.domains) <= set(DOMAINS)


@pytest.mark.skipif(sys.platform != "linux", reason="the workflows sign on Linux")
@pytest.mark.parametrize(
    ("workflow", "name"), [("release.yml", "veil-release.json"), ("ytdlp-manifest.yml", "veil-ytdlp.json")]
)
def test_the_commands_of_the_workflows_make_signatures_that_veil_accepts(
    workflow: str, name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runs exactly what is written in the job ``sign``, with a key that only this test has."""
    text = (ROOT / ".github" / "workflows" / workflow).read_text("utf-8")
    block = text.split("VEIL_SIGNING_KEY: ${{ secrets.VEIL_SIGNING_KEY }}\n        run: |\n", 1)[1]
    assert "        shell: bash\n" in block.split("- uses:", 1)[0], (
        "or a failure in the middle is not noticed"
    )
    commands = textwrap.dedent(re.match(r"(?: {10}.*\n)+", block)[0])  # type: ignore[index]
    file, identity, public = keygen_signing.create(tmp_path / "key")
    keys = {identity: TrustedKey(public)}
    monkeypatch.setattr(update_manifest, "TRUSTED_KEYS", keys)
    if workflow == "release.yml":
        (tmp_path / "Veil-0.17.0-linux-x64-update.zip").write_bytes(b"zip")
        content = update_manifest.for_release(tmp_path, update_manifest.newest_key(RELEASES, keys), "0.17.0")
    else:
        (tmp_path / "yt-dlp").write_bytes(b"zip")
        content = update_manifest.for_ytdlp(tmp_path / "yt-dlp", "2027.01.02", 3, identity)
    (tmp_path / name).write_bytes(content)
    environment = {**os.environ, "VEIL_SIGNING_KEY": file.read_text().strip(), "TMPDIR": str(tmp_path)}
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", commands],
        cwd=tmp_path, env=environment, capture_output=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0 and result.stdout == b"", result.stderr.decode()
    assert update_manifest.check(tmp_path / name).key_id in keys
    assert not list(tmp_path.glob("tmp.*")), "the key is deleted again"


@pytest.mark.skipif(sys.platform != "linux", reason="the workflow publishes on Linux")
@pytest.mark.parametrize(
    ("published", "tag", "latest"),
    [
        ("v0.15.0 v0.9.0", "v0.16.0", "true"),
        ("v0.15.0 v0.14.0", "v0.13.0", "false"),
        ("v0.9.0", "v0.10.0", "true"),
        ("v0.16.0 ytdlp-7", "v0.16.1", "true"),
        ("", "v0.16.0", "true"),
    ],
)
def test_only_the_highest_version_becomes_the_newest(
    published: str, tag: str, latest: str, tmp_path: Path
) -> None:
    """Veil finds updates through the newest release, so a late one of an old version must not become it."""
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
    block = text.split("- name: Create the release\n", 1)[1]
    commands = textwrap.dedent(re.search(r"        run: \|\n((?: {10}.*\n)+)", block)[1])  # type: ignore[index]
    assert "        shell: bash\n" in block, "or a failure in the middle is not noticed"
    program = tmp_path / "gh"
    program.write_text(
        '#!/bin/bash\nif [ "$2" = list ]; then tr " " "\\n" <<< "$PUBLISHED" | grep "^v" || true; else echo "$@" > "$SAID"; fi\n'
    )
    program.chmod(0o700)
    said = tmp_path / "said"
    environment = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "PUBLISHED": published,
        "SAID": str(said),
        "GITHUB_REF_NAME": tag,
    }
    subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", commands],
        cwd=tmp_path, env=environment, check=True,
    )  # fmt: skip
    assert said.read_text().startswith(f"release create {tag} ") and f"--latest={latest}" in said.read_text()


def test_without_a_trusted_key_nothing_can_be_released() -> None:
    with pytest.raises(SystemExit, match="no trusted key"):
        update_manifest.newest_key(RELEASES, {})
    keys = {
        "old": TrustedKey("", (RELEASES,)),
        "new": TrustedKey("", (RELEASES,)),
        "yt": TrustedKey("", (YT_DLP,)),
    }
    assert update_manifest.newest_key(RELEASES, keys) == "new"


@pytest.mark.parametrize(
    "notes",
    [
        ["not", "a", "dict"], {"en": "text"}, {"en": ["x" * 201]}, {"en": ["two\nlines"]}, {"en": [""]}, {"en": [7]},
        {"en": ["x"] * 11}, {"../en": ["x"]}, {"en": ["\u202eevil"]}, {f"{chr(97 + n // 26)}{chr(97 + n % 26)}": [] for n in range(41)},
    ],
)  # fmt: skip
def test_notes_are_short_plain_sentences_or_nothing_is_read(signer: Signer, notes: object) -> None:
    data = json.dumps(signer.content(notes=notes)).encode()
    assert refusal(lambda: signer.read(data)) == "format"


def test_notes_come_in_the_language_of_the_person(signer: Signer) -> None:
    notes = {"en": ["Hello"], "es": ["Hola"], "pt-BR": ["Olá"]}
    found = signer.read(json.dumps(signer.content(notes=notes)).encode()).notes
    assert [updates.notes_in(found, name) for name in ("es-MX", "pt-BR", "de")] == [
        ["Hola"],
        ["Olá"],
        ["Hello"],
    ]
    assert signer.read(json.dumps(signer.content()).encode()).notes == {}, "older releases have none"


def test_this_version_says_in_every_language_what_is_new() -> None:
    notes = update_manifest.highlights(__version__)
    assert set(notes) == set(languages())
    assert len({len(items) for items in notes.values()}) == 1 and len(notes["en"]) >= 3
