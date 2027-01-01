# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Says in plain words what an addon may do, before somebody installs it."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from veil.core.capabilities import EVERYWHERE, GUEST_PROGRAMS, Capabilities, Manifest
from veil.core.community.rights import LINKS, OPTIONAL
from veil.core.i18n import N, t

RISKS = {"low": N("Low risk"), "some": N("Some risk"), "high": N("High risk")}


def describe(
    manifest: Manifest, known: Capabilities | None = None, off: Collection[str] = ()
) -> list[dict[str, Any]]:
    """Say in plain words what an addon wants. With ``known``, mark what an older version did not have. ``off`` was taken away."""
    wants, before = manifest.capabilities, known or manifest.capabilities
    found: list[dict[str, Any]] = []

    def add(right: str, risk: str, icon: str, title: str, text: str, *, new: bool) -> None:
        found.append(
            {"permission": right, "optional": right in OPTIONAL, "off": right in off, "icon": icon, "title": title, "text": text, "new": known is not None and new, "strong": risk == "high",
             "risk": risk, "risk_name": RISKS[risk]}
        )  # fmt: skip

    if wants.network:
        fresh = not all(before.reaches(host) for host in wants.network)
        if EVERYWHERE in wants.network:
            add("network", "high", "globe", t("Use the whole internet"), t("It can ask every public website, and send there what you type into it or hand to it."), new=fresh)  # fmt: skip
        else:
            add("network", "some", "globe", t("Use the internet"), t("It can talk with {join}, and send there what you type into it or hand to it.", join=', '.join(wants.network)), new=fresh)  # fmt: skip
    if wants.resolve_links:
        add("resolve_links", "some", "link", t("Find files behind links"), t("For links to {join} that you give to a tool for downloads. It learns these links.", join=", ".join(wants.resolve_links)), new=not before.resolve_links)  # fmt: skip
    if wants.language_models:
        add("language_models", "some", "brain", t("Use a language model"), t("Only one that you choose for it. Before anything goes to another computer or to the internet, Veil asks you."), new=not before.language_models)  # fmt: skip
    if wants.agent_tools:
        add("agent_tools", "high", "wrench", t("Ask to use your other tools"), t("Each time, Veil shows you exactly what it wants to do, and nothing happens before you allow it. It never gets to health, medicines or money."), new=not before.agent_tools)  # fmt: skip
    if wants.tools:
        add("tools", "some", "bot", t("Work for a chat with an agent"), t("You switch this on in a chat, and allow each use: {join}.", join=", ".join(tool.title for tool in manifest.tools)), new=not before.tools)  # fmt: skip
    if wants.folders:
        add("folders", "high", "folder-open", t("Look into folders"), t("It can read all pictures, videos, music and texts in the folders that you choose in its settings. It cannot change or delete them."), new=not before.folders)  # fmt: skip
    if wants.calendar_feeds:
        add("calendar_feeds", "high", "calendar", t("Read your calendar"), t("It sees the dates of your other tools, also appointments and medicines."), new=not before.calendar_feeds)  # fmt: skip
    if wants.other_measures:
        add("other_measures", "some", "chart-column", t("Read your statistics"), t("It sees the numbers of your other tools for each day. Those about health, medicines and money stay hidden."), new=not before.other_measures)  # fmt: skip
    if wants.captions:
        add("captions", "some", "captions", t("Read descriptions and subtitles"), t("Only those of pictures and videos that it may read."), new=not before.captions)  # fmt: skip
    if wants.speech:
        add("speech", "low", "mic", t("Write down speech"), t("Veil does this on this computer, and only with files that the addon may read."), new=not before.speech)  # fmt: skip
    if wants.read_text:
        add("read_text", "low", "scan-text", t("Read the text in pictures"), t("Veil does this on this computer, and only with files that the addon may read."), new=not before.read_text)  # fmt: skip
    if wants.voice_input:
        add("voice_input", "low", "mic", t("Let you speak instead of typing"), t("Veil only listens after you pressed Start. The addon gets the words, and never your voice."), new=not before.voice_input)  # fmt: skip
    if wants.own_times:
        add("own_times", "some", "clock", t("Do something by itself"), t("It can start its program at certain times, also while nobody uses it. At most four times in an hour."), new=not before.own_times)  # fmt: skip
    if manifest.accepts_links:
        add(
            LINKS,
            "low",
            "link",
            t("Take addresses from other tools"),
            t("You can send the address of a website to it."),
            new=False,
        )
    if wants.services:
        add("services", "some", "cloud", t("Keep files at a service of yours"), t("Only if you choose one in its settings. It gets one folder there, “veil-addon-{id}”, and never sees your password or other files.", id=manifest.id), new=not before.services)  # fmt: skip
    if wants.input_files:
        add("input_files", "some", "folder-open", t("Read files that you hand to it"), t("Only those that you choose for it. It cannot look for others."), new=not before.input_files)  # fmt: skip
    if wants.keep_files:
        add("keep_files", "some", "inbox", t("Take files from other tools"), t("You can send files from other tools to it, and it can read those."), new=not before.keep_files)  # fmt: skip
    if wants.offer_files:
        add("offer_files", "some", "share-2", t("Offer files to other tools"), t("Files that it made can be chosen in other tools, such as the Gallery. Nothing goes there automatically."), new=bool(set(wants.offer_files) - set(before.offer_files)))  # fmt: skip
    for program in wants.required_binaries:
        if program in GUEST_PROGRAMS:
            add("required_binaries", "some", "clapperboard", t("Work with {guest_programs}", guest_programs=GUEST_PROGRAMS[program]), t("It can convert videos, music and pictures that it may read. Veil checks every step, and nothing else can be started."), new=program not in before.required_binaries)  # fmt: skip
    if wants.study_cards:
        add("study_cards", "low", "layers", t("Make cards for learning"), t("It can add cards to an addon such as Cards, and change those that it made."), new=not before.study_cards)  # fmt: skip
    if wants.library:
        add("library", "low", "folder", t("Keep files of its own"), t("It can keep up to 10 GB in a folder of its own on this computer. It cannot see other files."), new=not before.library)  # fmt: skip
    if wants.database:
        add("database", "low", "database", t("Keep a list of its own"), t("It can keep up to 500 MB of its own entries on this computer, apart from everything else."), new=not before.database)  # fmt: skip
    if wants.storage:
        add("storage", "low", "hard-drive", t("Remember things"), t("It can keep up to 5 MB of its own data on this computer."), new=not before.storage)  # fmt: skip
    if wants.sharing:
        add("sharing", "some", "users", t("Share with other people here"), t("You choose what it shares, and with whom. The others have to accept it first."), new=not before.sharing)  # fmt: skip
    if wants.notifications:
        add("notifications", "low", "bell", t("Send you notifications"), t("Also as a reminder at a certain time. You can switch off each kind in the settings."), new=not before.notifications)  # fmt: skip
    if wants.dates:
        add("dates", "low", "calendar", t("Show dates in your calendar"), t("Only its own. It cannot read what else is in there."), new=not before.dates)  # fmt: skip
    if wants.search:
        add("search", "low", "search", t("Be found by the search"), t("What it writes down for the search appears among the results. It does not learn what you look for."), new=not before.search)  # fmt: skip
    if wants.measures:
        add("measures", "low", "chart-column", t("Have numbers in the statistics"), t("Only you see them. It cannot read the numbers of other tools."), new=not before.measures)  # fmt: skip
    if wants.stay_awake:
        add("stay_awake", "low", "clock", t("Stay ready for a while"), t("It may ask Veil not to put it to rest for up to an hour, which needs some memory."), new=not before.stay_awake)  # fmt: skip
    if wants.badge or manifest.widgets:
        add("badge", "low", "bell", t("Show you something outside of its page"), t("A small number next to its name, and short texts on the homepage if you switch them on."), new=wants.badge and not before.badge)  # fmt: skip
    return found
