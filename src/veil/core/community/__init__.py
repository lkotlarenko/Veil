# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Addons by other people: finding, checking, installing and running them. docs/ADDON_SDK.md explains the rules.

Nothing of such an addon ever runs inside Veil. Its page is a frame with an origin of its own (``web/pages.py`` and
``shell/guest.js``), and its program is a process without permissions (``backend.js``). Both can only ask for what is in ``services.py``.
"""
