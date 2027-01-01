# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the catalogues of free programs describe what Veil can fetch."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ANY = "any"


@dataclass(frozen=True)
class Source:
    """One file to download. ``members`` maps paths in the archive to file names.

    Without members, the file itself is kept.
    """

    url: str
    size: int
    sha256: str
    members: Mapping[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Package:
    """Programs that belong together. ``sources`` has an entry for each kind of computer.

    ``version_options`` and ``version_pattern`` ask a program for its version. A program
    of the system counts only if it is new enough and ``needs`` appear in the answer to
    ``probe``. A package without ``programs`` in the system is only used from Veil's copy.
    """

    id: str
    name: str
    purpose: str
    version: str
    licence: str
    homepage: str
    programs: tuple[str, ...]
    sources: Mapping[str, tuple[Source, ...]]
    from_system: bool = True
    signed_updates: bool = False  # A signed manifest may name a newer version.
    version_options: tuple[str, ...] = ()
    version_pattern: str = ""
    minimum: tuple[int, ...] = ()
    probe: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    # A library is loaded by a helper process of Veil and never started. ``tried_by`` is that helper, a file below
    # veil/core. With ``--try`` and the path of the library, it loads it once and says its version.
    library: bool = False
    tried_by: str = ""
    # The oldest macOS, or the oldest glibc on Linux, that can use the files. A key such as "linux-arm64" is more exact.
    systems: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    # Optional parts, such as languages or models, are packages with ``part_of``. ``parts_name`` is what people call
    # all of them together. With ``one_part``, a single one is enough and people choose one instead of several.
    part_of: str = ""
    parts_name: str = ""
    one_part: bool = False
    suits: tuple[str, ...] = ()  # The languages of a browser, such as "pt", for which this part is suggested.
    memory: int = 0  # How much memory the work with it takes, for a check before the start.
    # What a part is for, if it is not what the whole program is usually there for. It is only offered for that.
    task: str = ""
    unrestricted: bool = False  # A model that refuses nothing. Whoever downloads it has to know that before.
