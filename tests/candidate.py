# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Puts one certain yt-dlp into the folder of tests/fetch_tools.py: ``python -m tests.candidate FOLDER FILE VERSION``.

The tests of the downloader then run with exactly this file, before anybody signs it for others. Here
it is signed with a key that is thrown away at once, so it comes in the same way as at home.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from tests.signing import Signer
from veil.core.signed_programs import MANIFEST, SIGNATURE
from veil.security.trusted_keys import YT_DLP

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_manifest  # noqa: E402 - needs the path above

KEY = "candidate.json"


def main(folder: Path, file: Path, version: str) -> None:
    signer, target = Signer(), folder / "yt-dlp"
    ((identity, key),) = signer.keys.items()
    data = update_manifest.for_ytdlp(file, version, 1, identity)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    shutil.copy(file, target / "yt-dlp")
    (target / "veil.json").write_text(json.dumps({"version": version}))
    (target / MANIFEST).write_bytes(data)
    (target / SIGNATURE).write_bytes(signer.sign(data, YT_DLP))
    (folder / KEY).write_text(json.dumps({"id": identity, "public": key.public}))
    print(f"The tests now use yt-dlp {version}, put there at {datetime.now(UTC):%H:%M:%S}.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
