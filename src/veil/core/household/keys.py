# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Takes keys out of the key store of the system before the data that they open is deleted."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from veil.core.database import Database, DatabaseError
from veil.core.folders import Folders
from veil.security.secrets import KeyKeeper, SecretStore

log = logging.getLogger(__name__)

Keepers = Callable[[Path], list[KeyKeeper]]


def forget_key(data: Path, keepers: Keepers) -> None:
    """Forget the key of one person. Nothing here may stop the deletion: without its database, a key opens nothing."""
    if not (data / "veil.db").is_file():
        return
    try:
        database = Database(data / "veil.db")
    except (DatabaseError, OSError):
        return
    try:
        SecretStore(database, keepers(data)).destroy_key()
    except Exception as exc:
        log.debug("A key could not be deleted: %s", type(exc).__name__)
    finally:
        database.close()


def forget_all_keys(folders: Folders, keepers: Keepers) -> None:
    """Forget the keys of the whole household, because Veil is removed with all data."""
    members = folders.household / "profiles"
    people = sorted(members.iterdir()) if members.is_dir() else []
    for data in (folders.data, *(place for place in people if place.is_dir() and not place.is_symlink())):
        forget_key(data, keepers)
