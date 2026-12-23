/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reading page by page, from left to right or from right to left.

import { createFrame, pageUrl, wantedEdge } from './frames.js';
import { fitted, spreads } from './pages.js';

/** So many pages are loaded before somebody turns to them, and so many pictures are kept. */
const AHEAD = 4;
const KEPT = 8;
const MAX_ZOOM = 6;

/**
 * @typedef {import('./frames.js').Book} Book
 * @typedef {{ fit: string, zoom: number, spread: string, alone: boolean, paper: string, original: boolean }} Look
 * @typedef {{ host: import('./parts.js').Host, area: HTMLElement, look: Look, moved: (book: Book, page: number, last: number) => void, measured: (book: Book, page: number, image: HTMLImageElement) => void, finished: (book: Book) => void,
 *   fetchBook: (id: number) => Promise<Book>, border: (book: Book, step: number) => HTMLElement, open: (id: number, page: number) => void }} Context ``open`` with the page -2 starts at the end
 * @typedef {{ show: (book: Book, page: number) => void, turn: (step: number) => void, go: (page: number) => void, zoom: (factor: number, x?: number, y?: number) => void, zoomed: () => boolean, layout: () => void, clear: () => void }} Way
 */

/** @param {Context} context @param {() => boolean} fromRight @returns {Way} */
export function createPaged({ host, area, look, moved, measured, fetchBook, border, open }, fromRight) {
  const { h, fill } = host;
  const sheet = h('div', { class: 'fo-sheet' });
  /** @type {Book | null} */
  let book = null;
  /** @type {number[][]} */
  let units = [];
  let unit = 0;
  /** @type {import('./frames.js').Frame[]} */
  let frames = [];
  /** Whether somebody turned beyond the first (-1) or the last page (1). */
  let between = 0;
  let scale = 1;
  let later = 0;
  /** Pictures that are ready before they are shown. @type {Map<string, HTMLImageElement>} */
  const kept = new Map();

  const two = () => look.spread === 'two' || (look.spread === 'auto' && area.clientWidth > area.clientHeight * 1.2);
  /** @param {number[]} pages */
  const sizes = pages => fitted(pages.map(at => /** @type {Book} */ (book).sizes[at]), [area.clientWidth, area.clientHeight], look.fit, look.zoom, devicePixelRatio);

  const place = () => {
    if (!book || !frames.length) return;
    sizes(units[unit]).forEach(([width, height], index) => frames[index].resize(width * scale, height * scale));
    clearTimeout(later);
    // While somebody zooms, the picture that is there is good enough.
    later = window.setTimeout(() => frames.forEach(frame => frame.load()), 200);
  };

  const prepare = () => {
    if (!book) return;
    const now = book;
    const near = [...units.slice(unit + 1).flat().slice(0, AHEAD), ...(units[unit - 1] || [])].filter(at => !(at in now.texts));
    for (const at of near) {
      const own = units.find(pages => pages.includes(at)) || [at];
      const width = sizes(own)[own.indexOf(at)][0];
      const url = pageUrl(host, now, at, wantedEdge(now, at, width, look.original));
      if (kept.has(url)) continue;
      const image = new Image();
      image.onload = () => measured(now, at, image);
      image.src = url;
      kept.set(url, image);
    }
    while (kept.size > KEPT) kept.delete(/** @type {string} */ (kept.keys().next().value));
    if (unit >= units.length - 2 && now.next) fetchBook(now.next.id).catch(() => {});
  };

  /** @param {boolean} [fromEnd] whether somebody came from the next page */
  const draw = (fromEnd = false) => {
    if (!book) return;
    const now = book;
    scale = 1;
    sheet.dir = fromRight() ? 'rtl' : 'ltr';
    if (between) { frames = []; fill(sheet, border(now, between)); fill(area, sheet); return; }
    frames = units[unit].map(at => createFrame(host, now, at, () => look.original, measured));
    fill(sheet, frames.map(frame => frame.element));
    fill(area, sheet);
    place();
    clearTimeout(later);
    frames.forEach(frame => frame.load());
    area.scrollTop = fromEnd ? area.scrollHeight : 0;
    area.scrollLeft = fromRight() === !fromEnd ? area.scrollWidth : 0;
    moved(now, units[unit][0], units[unit][units[unit].length - 1]);
    prepare();
  };

  /** @param {number} page */
  const arrange = page => {
    if (!book) return;
    units = spreads(book.sizes, two(), look.alone);
    unit = Math.max(0, units.findIndex(pages => pages.includes(page)));
  };

  return {
    show: (next, page) => { book = next; between = 0; arrange(page); draw(); },
    turn: step => {
      if (!book) return;
      if (between) {
        const other = step > 0 ? book.next : book.previous;
        if (step === between) { if (other) open(other.id, step > 0 ? 0 : -2); return; }
        between = 0;
        draw(step < 0);
        return;
      }
      if (unit + step < 0 || unit + step >= units.length) between = step; else unit += step;
      draw(step < 0);
    },
    go: page => { between = 0; const before = unit; unit = Math.max(0, units.findIndex(pages => pages.includes(page))); if (before !== unit || !frames.length) draw(); },
    zoom: (factor, x = area.clientWidth / 2, y = area.clientHeight / 2) => {
      const next = factor ? Math.max(1, Math.min(MAX_ZOOM, scale * factor)) : 1;
      if (next === scale || !frames.length) return;
      const acrossX = (area.scrollLeft + x) / area.scrollWidth;
      const acrossY = (area.scrollTop + y) / area.scrollHeight;
      scale = next < 1.02 ? 1 : next;
      place();
      area.scrollLeft = acrossX * area.scrollWidth - x;
      area.scrollTop = acrossY * area.scrollHeight - y;
    },
    zoomed: () => scale > 1,
    layout: () => {
      if (!book) return;
      const page = units[unit]?.[0] ?? 0;
      const before = JSON.stringify(units[unit]);
      arrange(page);
      if (!between && JSON.stringify(units[unit]) !== before) draw(); else place();
    },
    clear: () => { clearTimeout(later); book = null; frames = []; kept.clear(); },
  };
}
