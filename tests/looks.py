# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every size, theme and language in which the screens are checked, and what a page needs for everybody."""

from __future__ import annotations

from typing import Any

# What a page needs for people who listen to it instead of looking at it.
CHECK_STRUCTURE = """() => {
  const problems = [];
  const visible = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 1;
  const all = kind => [...document.querySelectorAll(kind)].filter(visible);
  const name = e => (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(' ').map(id => document.getElementById(id)?.textContent || '').join('')
    || e.labels?.[0]?.textContent || e.textContent || e.title || e.alt || '').trim();
  // A heading may be only for people who listen.
  const headings = [...document.querySelectorAll('h1, h2, h3, h4')].filter(e => visible(e) || (e.checkVisibility() && e.classList.contains('hidden-label')));
  const main = headings.filter(e => e.tagName === 'H1' && !e.closest('dialog')); // What opens above a page has its own.
  if (main.length !== 1) problems.push(`${main.length} main headings`);
  let before = 0;
  for (const heading of headings) { const level = Number(heading.tagName[1]); if (level > before + 1) problems.push(`heading ${level} after ${before}: ${heading.textContent}`); before = level; }
  for (const item of all('button, a[href], input, textarea, select, summary, [role=button], [role=slider], [role=switch], [tabindex="0"], iframe, progress, [role=progressbar], [role=group], [role=region], nav')) if (!name(item)) problems.push(`no name: ${item.outerHTML.slice(0, 120)}`);
  for (const image of all('img')) if (!image.hasAttribute('alt')) problems.push(`picture without a text: ${image.outerHTML.slice(0, 120)}`);
  for (const drawing of all('svg')) if (!drawing.closest('[aria-hidden=true]') && !drawing.getAttribute('aria-label') && drawing.getAttribute('role') !== 'img') problems.push(`drawing without a text: ${drawing.outerHTML.slice(0, 120)}`);
  for (const choice of all('select:not([multiple], [size])')) if (getComputedStyle(choice).backgroundImage === 'none') problems.push('a choice without its arrow');
  for (const field of all('main textarea')) { const wide = field.getBoundingClientRect().width; if (wide < 200) problems.push(`narrow field: ${Math.round(wide)}`); }
  const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
  for (const id of new Set(ids.filter((id, at) => ids.indexOf(id) !== at))) problems.push(`the id ${id} exists twice`);
  if (all('main').length !== 1) problems.push(`${all('main').length} main areas`);
  if (!document.querySelector('[aria-live], [role=status], [role=log]')) problems.push('nothing tells news to a screen reader');
  // Nothing is pushed out of the screen, except in a place that can be scrolled sideways.
  const scrolls = e => { for (let p = e.parentElement; p; p = p.parentElement) if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(p).overflowX) && p !== document.body && p !== document.documentElement) return true; return false; };
  for (const e of all('main *')) { const box = e.getBoundingClientRect(); if ((box.right > Math.min(innerWidth, screen.width) + 1 || box.left < -1) && !scrolls(e)) { problems.push(`outside of the screen: ${e.className || e.tagName} ${e.textContent.slice(0, 40)}`); break; } }
  // Words are not broken in the middle, and nothing covers its neighbour.
  for (const e of all('button, .nav-item, .choice > *, .pill, .chip, .badge, .switch > .text > :first-child')) {
    const range = document.createRange();
    for (const node of e.childNodes) if (node.nodeType === 3 || node.nodeName === 'SPAN') {
      const text = node.nodeType === 3 ? node : node.firstChild; if (!text || text.nodeType !== 3) continue;
      for (const word of text.textContent.matchAll(/[^\\s\\u00ad-]{2,}/gu)) {
        range.setStart(text, word.index); range.setEnd(text, word.index + word[0].length);
        const lines = new Set([...range.getClientRects()].map(box => Math.round(box.top))); if (lines.size > 1 && word[0].length < 16) { problems.push(`word broken: ${word[0]}`); break; }
      }
    }
  }
  return problems;
}"""

SCREENS = [
    "", "settings", "settings/general", "settings/appearance", "settings/navigation", "settings/addons", "settings/notifications", "settings/users", "settings/services", "settings/backup", "settings/gamepad", "settings/remote", "settings/security", "settings/advanced",
    "settings/permissions", "settings/studio", "settings/studio/build", "settings/studio/look",
    "gallery", "gallery/albums", "gallery/saved", "gallery/folders", "gallery/folder/2", "gallery/all/2", "booru", "drop", "drop/everybody", "text",
    "folio", "folio/discover", "folio/history", "folio/marks", "cards", "cards/browse", "cards/stats", "cards/add", "cards/study/1",
    "settings/statistics", "settings/statistics/tool/cards", "settings/statistics/tool/meds", "kana", "kana/training", "kana/library", "kana/grammar", "kana/texts", "kana/texts/morning", "kana/lesson/h-a", "kana/chart", "kana/words", "kana/learn/h-a", "kana/practise/read", "kana/practise/marks", "kana/practise/joined", "kana/practise/length", "kana/practise/loan", "kana/reading", "kana/speed", "math", "math/calculator", "math/three", "math/percent", "math/statistics", "math/units",
    "meds", "meds/medicines", "meds/medicine/1", "meds/edit/new", "meds/edit/1", "meds/history", "calendar", "calendar/week", "calendar/day", "calendar/agenda", "calendar/calendars",
    "calendar/new", "calendar/event/1", "guide", "guide/start", "guide/phone", "guide/together", "guide/gamepad", "guide/keyboard", "guide/privacy",
    "tunes", "tunes/songs", "tunes/albums", "tunes/artists", "tunes/genres", "tunes/places", "tunes/album/1", "tunes/artist/1", "tunes/song/1", "tunes/mix/new", "tunes/playlists", "tunes/playlists/1",
    "tunes/podcasts", "tunes/podcasts/1", "tunes/podcasts/1/1", "tunes/statistics", "tunes/now",
    "health", "health/body", "health/habits", "health/habit/1", "health/habit/2", "health/trends/weight", "health/trends/water", "health/trends/mood", "health/import",
    "finances", "finances/entries", "finances/entry/1", "finances/plans", "finances/insights", "finances/account/1", "finances/categories", "finances/import", "finances/new/out",
    "books", "books/library", "books/book/1", "books/marks", "books/statistics", "books/read/1", "docs", "docs/document/1", "docs/paper/1", "settings/credits",
    "notes", "scan", "scan/document/1", "scan/page/1", "chat", "chat/chat/1", "chat/models", "creator", *(f"creator/p/PROJECT/{part}" for part in ("pages", "data", "about", "words", "code", "share", "preview")), "pdf", "caption", "caption/picture/1", "fetch", "feeds", "feeds/all", "feeds/feed/1", "feeds/article/25", "seek", "seek/kept", "seek/engines", "compressor", "converter", "editor", "downloader", "x-hello", "nowhere",
]  # fmt: skip
DESKTOP, FULL, WINDOW = [{"viewport": {"width": w, "height": h}} for w, h in ((1366, 768), (1920, 1080), (1024, 768))]  # fmt: skip
PHONE, SMALL = [{"viewport": {"width": w, "height": 740}, "has_touch": True, "is_mobile": True} for w in (390, 320)]  # fmt: skip
# Zooming to 200 percent halves the room that a page has.
ZOOMED: dict[str, Any] = {"viewport": {"width": 683, "height": 384}, "device_scale_factor": 2}
DARK: dict[str, Any] = {"color_scheme": "dark"}
OWN = {"name": "Own", "accent": "#c026d3", "surface": "#fff7ed", "raised": "#fffbeb", "text": "#1c1917", "roundness": 200, "density": "compact", "contrast": "normal"}  # fmt: skip
WIDE = '"DejaVu Sans", Verdana, sans-serif'
LOOKS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "desktop-light": (DESKTOP, {}), "desktop-dark": ({**DESKTOP, **DARK}, {}), "full-light": (FULL, {}), "full-dark": ({**FULL, **DARK}, {}),
    "window-own": (WINDOW, {"theme": "own:1", "look": OWN}), "phone-light": (PHONE, {}), "phone-dark": ({**PHONE, **DARK}, {}),
    "phone-large": (PHONE, {"textSize": 130}), "small-light": (SMALL, {}), "small-contrast": ({**SMALL, **DARK}, {"contrast": "high"}),
    "small-largest": (SMALL, {"textSize": 150}), "window-largest": (WINDOW, {"textSize": 150, "contrast": "high"}),
    "desktop-contrast": (DESKTOP, {"contrast": "high"}), "desktop-largest": (DESKTOP, {"textSize": 150, "strongFocus": True}),
    # Some systems have much wider letters.
    "desktop-wide-letters": (DESKTOP, {"font": WIDE}), "phone-wide-letters": (SMALL, {"font": WIDE, "textSize": 150}),
    "zoomed": (ZOOMED, {}), "wide-menu": ({**DESKTOP, **DARK}, {"wideRail": True}),
    # Other languages need more room.
    "small-spanish": ({**SMALL, "locale": "es-MX"}, {}), "small-portuguese": ({**SMALL, **DARK, "locale": "pt-BR"}, {}),
    "small-largest-spanish": ({**SMALL, "locale": "es-ES"}, {"textSize": 150, "contrast": "high"}), "phone-wide-letters-portuguese": ({**SMALL, "locale": "pt-BR"}, {"font": WIDE, "textSize": 130}),
    "desktop-spanish": ({**DESKTOP, "locale": "es-ES"}, {"wideRail": True}), "zoomed-portuguese": ({**ZOOMED, "locale": "pt-BR"}, {}),
}  # fmt: skip
