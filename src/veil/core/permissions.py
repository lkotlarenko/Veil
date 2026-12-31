# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Says in plain words what an addon may do, before somebody installs it."""

from __future__ import annotations

from typing import Any

from veil.core.capabilities import EVERYWHERE, GUEST_PROGRAMS, Capabilities, Manifest
from veil.core.i18n import N, t

RISKS = {"low": N("Low risk"), "some": N("Some risk"), "high": N("High risk")}


def describe(manifest: Manifest, known: Capabilities | None = None) -> list[dict[str, Any]]:
    """Say in plain words what an addon wants. With ``known``, mark what an older version did not have."""
    wants, before = manifest.capabilities, known or manifest.capabilities
    found: list[dict[str, Any]] = []

    def add(risk: str, icon: str, title: str, text: str, *, new: bool) -> None:
        found.append(
            {"icon": icon, "title": title, "text": text, "new": known is not None and new, "strong": risk == "high",
             "risk": risk, "risk_name": RISKS[risk]}
        )  # fmt: skip

    if wants.network:
        fresh = not all(before.reaches(host) for host in wants.network)
        if EVERYWHERE in wants.network:
            add("high", "globe", t("Use the whole internet"), t("It can ask every public website, and send there what you type into it or hand to it."), new=fresh)  # fmt: skip
        else:
            add("some", "globe", t("Use the internet"), t("It can talk with {join}, and send there what you type into it or hand to it.", join=', '.join(wants.network)), new=fresh)  # fmt: skip
    if wants.services:
        add("some", "cloud", t("Keep files at a service of yours"), t("Only if you choose one in its settings. It gets one folder there, “veil-addon-{id}”, and never sees your password or other files.", id=manifest.id), new=not before.services)  # fmt: skip
    if wants.input_files:
        add("some", "folder-open", t("Read files that you hand to it"), t("Only those that you choose for it. It cannot look for others."), new=not before.input_files)  # fmt: skip
    if wants.keep_files:
        add("some", "inbox", t("Take files from other tools"), t("You can send files from other tools to it, and it can read those."), new=not before.keep_files)  # fmt: skip
    if wants.offer_files:
        add("some", "share-2", t("Offer files to other tools"), t("Files that it made can be chosen in other tools, such as the Gallery. Nothing goes there automatically."), new=bool(set(wants.offer_files) - set(before.offer_files)))  # fmt: skip
    for program in wants.required_binaries:
        if program in GUEST_PROGRAMS:
            add("some", "clapperboard", t("Work with {guest_programs}", guest_programs=GUEST_PROGRAMS[program]), t("It can convert videos, music and pictures that it may read. Veil checks every step, and nothing else can be started."), new=program not in before.required_binaries)  # fmt: skip
    if wants.study_cards:
        add("low", "layers", t("Make cards for learning"), t("It can add cards to an addon such as Cards, and change those that it made."), new=not before.study_cards)  # fmt: skip
    if wants.library:
        add("low", "folder", t("Keep files of its own"), t("It can keep up to 10 GB in a folder of its own on this computer. It cannot see other files."), new=not before.library)  # fmt: skip
    if wants.database:
        add("low", "database", t("Keep a list of its own"), t("It can keep up to 500 MB of its own entries on this computer, apart from everything else."), new=not before.database)  # fmt: skip
    if wants.storage:
        add("low", "hard-drive", t("Remember things"), t("It can keep up to 5 MB of its own data on this computer."), new=not before.storage)  # fmt: skip
    if wants.sharing:
        add("some", "users", t("Share with other people here"), t("You choose what it shares, and with whom. The others have to accept it first."), new=not before.sharing)  # fmt: skip
    if wants.notifications:
        add("low", "bell", t("Send you notifications"), t("Also as a reminder at a certain time. You can switch off each kind in the settings."), new=not before.notifications)  # fmt: skip
    if wants.dates:
        add("low", "calendar", t("Show dates in your calendar"), t("Only its own. It cannot read what else is in there."), new=not before.dates)  # fmt: skip
    if wants.search:
        add("low", "search", t("Be found by the search"), t("What it writes down for the search appears among the results. It does not learn what you look for."), new=not before.search)  # fmt: skip
    if wants.measures:
        add("low", "chart-column", t("Have numbers in the statistics"), t("Only you see them. It cannot read the numbers of other tools."), new=not before.measures)  # fmt: skip
    if wants.stay_awake:
        add("low", "clock", t("Stay ready for a while"), t("It may ask Veil not to put it to rest for up to an hour, which needs some memory."), new=not before.stay_awake)  # fmt: skip
    if wants.badge or manifest.widgets:
        add("low", "bell", t("Show you something outside of its page"), t("A small number next to its name, and short texts on the homepage if you switch them on."), new=wants.badge and not before.badge)  # fmt: skip
    return found
