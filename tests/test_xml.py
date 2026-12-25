# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""XML from strangers: nothing may be defined in it, and its size is limited."""

from __future__ import annotations

import pytest

from veil.core import xml
from veil.core.xml import BadXml, read_xml


@pytest.mark.parametrize("start", ["<!DOCTYPE a>", '<!DOCTYPE a [<!ENTITY b "c">]>', '<!DOCTYPE a SYSTEM "file:///etc/hostname">', '<!DOCTYPE a [<!ENTITY b SYSTEM "file:///etc/hostname">]>'])  # fmt: skip
def test_nothing_can_be_defined(start: str) -> None:
    with pytest.raises(BadXml, match="document type"):
        read_xml(f"{start}<a>text</a>".encode())
    assert read_xml(b"<a>text</a>").text == "text"


def test_depth_and_number_of_parts_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(BadXml, match="too large"):
        read_xml(b"<a>" * (xml.MAX_DEPTH + 1) + b"</a>" * (xml.MAX_DEPTH + 1))
    monkeypatch.setattr(xml, "MAX_PARTS", 10)
    assert len(read_xml(b"<a>" + b"<b/>" * 9 + b"</a>")) == 9
    with pytest.raises(BadXml, match="too large"):
        read_xml(b"<a>" + b"<b/>" * 10 + b"</a>")
