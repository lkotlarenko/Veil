# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Words of a language that only exists in tests. They take the place of Spanish."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from veil.core import i18n

Catalog = Mapping[str, Mapping[str, Any]]


def _forget() -> None:
    i18n.page_words.cache_clear()
    i18n._program_words.cache_clear()


@contextmanager
def spanish(folder: Path, veil: Catalog, **addons: Catalog) -> Iterator[None]:
    """Let Veil speak these words as Spanish. ``addons`` have catalogs of their own, by their ids."""
    names = {"en": "English", "es": "Español", "pt-BR": "Português (Brasil)"}
    for place, words in {folder / "locales": veil, **{folder / "addons" / name / "locales": own for name, own in addons.items()}}.items():  # fmt: skip
        place.mkdir(parents=True)
        (place / "es.json").write_text(json.dumps(words), "utf-8")
    (folder / "locales" / "languages.json").write_text(json.dumps(names), "utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(i18n, "VEIL", folder)
        patch.setattr(i18n, "LOCALES", folder / "locales")
        _forget()
        try:
            yield
        finally:
            _forget()
