# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guide: explains Veil and all of its tools.

It knows nothing about the tools itself. Each of them says in its ``veil-addon.json`` what it does and has some
tips, also those by other people, and the shell passes that on to the page. What is done already is only
remembered by the browser.
"""

from __future__ import annotations

from veil.addons.guide.about import AboutGuide
from veil.core.contract import Addon


class GuideAddon(AboutGuide, Addon):
    pass
