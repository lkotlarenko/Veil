/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A list in a dialog with a search above it. Only a part of a long list is drawn, and the rest while somebody scrolls.

import { h, icon } from './dom.js';
import { growingList } from './growing.js';
import { t } from './i18n.js';

/** With more entries than this, a list has a search. */
export const MANY = 12;
const PAGE = 100;

/** Compare letters without their accents. @param {string} text */
const plain = text => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

/** A search field that waits until somebody stops typing. ``down`` moves on into the list. @param {{ label: string, search: () => void, down: () => void }} options */
export function searchField({ label, search, down }) {
  let pause = 0;
  const input = h('input', { class: 'input', type: 'search', placeholder: label, 'aria-label': label, autocomplete: 'off', spellcheck: false, enterKeyHint: 'search', on: {
    input: () => { clearTimeout(pause); pause = window.setTimeout(search, 200); },
    keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter') { event.preventDefault(); down(); } },
  } });
  return { input, element: h('div', { class: 'search' }, icon('search'), input) };
}

/**
 * @template T
 * @param {{ items: T[], text: (item: T) => string, row: (item: T, index: number) => HTMLElement, first?: number }} options
 *   ``text`` is what the search looks through, and ``first`` is the entry that must be there at the beginning
 */
export function longList({ items, text, row, first = 0 }) {
  const life = new AbortController();
  const list = h('div', { class: 'folder-list short' });
  const focusFirst = () => /** @type {HTMLElement | null} */ (list.querySelector('button, input'))?.focus();
  const search = items.length > MANY ? searchField({ label: t('Search'), search: () => { void rows.start(); }, down: focusFirst }) : null;
  const rows = growingList({
    signal: life.signal, list,
    load: async from => {
      const words = plain(search?.input.value || '').split(/\s+/).filter(Boolean);
      const found = words.length ? items.filter(item => { const name = plain(text(item)); return words.every(word => name.includes(word)); }) : items;
      return { items: found.slice(from, Math.max(from + PAGE, words.length ? 0 : first + 1)), total: found.length };
    },
    draw: item => row(item, items.indexOf(item)),
    empty: () => h('p', { class: 'soft', role: 'status' }, t('Nothing matches.')),
  });
  return { element: rows.element, search: search?.element, start: rows.start, end: () => life.abort() };
}
