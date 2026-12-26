# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Remove credentials from log lines and error messages."""

from __future__ import annotations

import logging
import re

log = logging.getLogger("veil")

# Matches "api_key=value" and the URL-encoded form "api_key%3Dvalue".
_CREDENTIAL = re.compile(
    r"""(?ix) (?<![a-z0-9]) (user_id|api_key|apikey|key|token|password|passwd|secret|login|auth|code|sid|session)
        (["']?\s*(?:=|:|%3D)\s*["']?) (?: (?!%26) [^&\s"',}] )+""",
)
# The headers "Authorization: Basic value" and "Bearer value".
_BEARER = re.compile(r"""(?i)(\bauthorization["']?\s*[:=]\s*["']?[a-z]+\s+|\bbearer\s+)[^\s"',}]+""")


def redact(value: object) -> str:
    return _CREDENTIAL.sub(r"\1\2***", _BEARER.sub(r"\1***", str(value)))


class RedactingFormatter(logging.Formatter):
    """Redacts the finished line, including tracebacks."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def configure_logging(debug: bool) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter("[%(levelname)s] %(message)s"))
    log.handlers[:] = [handler]
    log.propagate = False
    log.setLevel(logging.DEBUG if debug else logging.WARNING)
