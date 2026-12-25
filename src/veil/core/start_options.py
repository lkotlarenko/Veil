# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The two choices that count before the database is open: the port and the icon next to the clock."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from veil.core.errors import Problem
from veil.core.i18n import t
from veil.security.files import write_private

DEFAULT_PORT = 8765
FIRST_PORT, LAST_PORT = 1024, 49151  # Lower ones need an administrator, higher ones are lent to programs.
# Every browser refuses to open these, because other services once used them.
REFUSED_BY_BROWSERS = frozenset(
    {1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, *range(6665, 6670), 6679, 6697, 10080}
)
FILE = "start.json"
MAX_SIZE = 4096


def check_port(value: object) -> int:
    """Return a port that Veil may use, or raise a Problem."""
    if not isinstance(value, int) or isinstance(value, bool) or not FIRST_PORT <= value <= LAST_PORT:
        raise Problem(
            t("Enter a number from {first_port} to {last_port}.", first_port=FIRST_PORT, last_port=LAST_PORT)
        )
    if value in REFUSED_BY_BROWSERS:
        raise Problem("Browsers refuse to open this number. Choose another one.")
    return value


@dataclass(frozen=True)
class StartOptions:
    port: int = 0  # 0 is the usual one.
    icon: bool = True

    @property
    def usual_port(self) -> int:
        return self.port or DEFAULT_PORT

    @classmethod
    def read(cls, data: Path) -> StartOptions:
        """Veil has to start in any case, so a damaged file only means the usual choices."""
        try:
            with (data / FILE).open("rb") as file:
                found: Any = json.loads(file.read(MAX_SIZE))
            port, icon = found.get("port"), found.get("icon")
        except (OSError, ValueError, AttributeError, RecursionError):
            return cls()
        try:
            port = check_port(port)
        except Problem:
            port = 0
        return cls(port, icon is not False)

    def write(self, data: Path, **changes: Any) -> StartOptions:
        new = replace(self, **changes)
        write_private(data / FILE, json.dumps(asdict(new)).encode())
        return new
