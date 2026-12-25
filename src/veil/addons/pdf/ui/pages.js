/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The pages of all chosen files together, and what can be done to them. Nothing here changes a file:
// a list says which page comes where, and how far it is turned.

import { t } from '../../kit/i18n.js';

/**
 * ``file`` is a reference, ``at`` the place of the page in its file.
 * @typedef {{ file: string, at: number, turn: number }} Page
 * @typedef {{ pages: Page[], chosen: Set<Page> }} State
 */

const MOST_STEPS = 50;

/** Name a page in a way that stays the same. @param {Page} page */
export const keyOf = page => `${page.file} ${page.at}`;

/**
 * Move the chosen pages together, so that the first of them gets the place ``to``.
 * @param {Page[]} pages @param {Set<Page>} chosen @param {number} to
 */
export function movePages(pages, chosen, to) {
  const moved = pages.filter(page => chosen.has(page));
  const rest = pages.filter(page => !chosen.has(page));
  const place = Math.max(0, Math.min(to, rest.length));
  return [...rest.slice(0, place), ...moved, ...rest.slice(place)];
}

/**
 * Read parts such as ``1-3, 5, 8-``. Return the places, which begin with 0, or a text that says what is wrong.
 * @param {string} text @param {number} count @returns {number[][] | string}
 */
export function readParts(text, count) {
  const parts = text.split(/[,;\n]/).map(part => part.trim()).filter(Boolean);
  if (!parts.length) return t('Write which pages belong together, such as 1-3, 4-6.');
  const found = [];
  for (const part of parts) {
    const match = /^(\d{1,5})?\s*(?:([-–—])\s*(\d{1,5})?)?$/.exec(part);
    if (!match || (!match[1] && !match[3])) return t`“${part.slice(0, 40)}” is no range of pages. Write it like 1-3 or 5.`;
    const from = Number(match[1] || 1);
    const to = match[2] ? Number(match[3] || count) : from;
    if (from < 1 || to > count || from > to) return t`“${part.slice(0, 40)}” does not fit. There are ${count} pages.`;
    found.push(Array.from({ length: to - from + 1 }, (_, index) => from - 1 + index));
  }
  return found;
}

/** @param {() => void} changed */
export function createPages(changed) {
  /** @type {State} */
  let now = { pages: [], chosen: new Set() };
  /** @type {Page[][]} */
  let undo = [];
  /** @param {Page[]} pages @param {Iterable<Page>} chosen */
  const set = (pages, chosen) => {
    undo = [...undo.slice(-MOST_STEPS + 1), now.pages];
    now = { pages, chosen: new Set(chosen) };
    changed();
  };
  /** Pages to work with: the chosen ones, or all if there are none. */
  const meant = () => (now.chosen.size ? now.chosen : new Set(now.pages));
  return {
    pages: () => now.pages,
    chosen: () => now.chosen,
    canUndo: () => undo.length > 0,
    /** Use these files, in this order. Pages of files that stay keep their turn. @param {{ ref: string, pages: number }[]} files */
    use: files => {
      const known = new Map(now.pages.map(page => [keyOf(page), page]));
      const pages = files.flatMap(({ ref, pages: count }) => Array.from({ length: count }, (_, at) => known.get(`${ref} ${at}`) || { file: ref, at, turn: 0 }));
      now = { pages, chosen: new Set(pages.filter(page => now.chosen.has(page))) };
      undo = [];
      changed();
    },
    /** @param {number} index */
    toggle: index => { const page = now.pages[index]; if (!now.chosen.delete(page)) now.chosen.add(page); changed(); },
    /** @param {boolean} all */
    choose: all => { now.chosen = new Set(all ? now.pages : []); changed(); },
    /** @param {number} way */
    turn: way => {
      const who = meant();
      /** @type {Page[]} */
      const chosen = [];
      const pages = now.pages.map(page => {
        if (!who.has(page)) return page;
        const next = { ...page, turn: (page.turn + way + 360) % 360 };
        if (now.chosen.has(page)) chosen.push(next);
        return next;
      });
      set(pages, chosen);
    },
    remove: () => set(now.pages.filter(page => !now.chosen.has(page)), []),
    /** Move the chosen pages by one place. @param {number} way */
    step: way => {
      const first = now.pages.findIndex(page => now.chosen.has(page));
      set(movePages(now.pages, now.chosen, first + way), now.chosen);
    },
    /** @param {number} place */
    moveTo: place => set(movePages(now.pages, now.chosen, place), now.chosen),
    /** Drop one page, or all chosen ones if it is one of them, at the place of another. @param {number} from @param {number} to */
    drag: (from, to) => {
      const page = now.pages[from];
      const who = now.chosen.has(page) ? now.chosen : new Set([page]);
      if (who.has(now.pages[to])) return;
      const before = now.pages.slice(0, to).filter(item => !who.has(item)).length;
      set(movePages(now.pages, who, before + (to > from ? 1 : 0)), now.chosen);
    },
    undo: () => { const last = undo.pop(); if (last) { now = { pages: last, chosen: new Set() }; changed(); } },
  };
}
