/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reading downwards. The next chapter simply follows, and only pictures near the visible part are loaded.

import { createFrame } from './frames.js';
import { known } from './pages.js';
import { chapterName } from './parts.js';

/** So many chapters are on the page at once. */
const CHAPTERS = 3;
/** A strip as wide as a large screen would be hard to read. */
const USUAL_WIDTH = 800;

/** @typedef {import('./frames.js').Book} Book @typedef {import('./frames.js').Frame} Frame */

/** @param {import('./paged.js').Context} context @returns {import('./paged.js').Way} */
export function createStrip({ host, area, look, moved, measured, finished, fetchBook, border }) {
  const { h, fill } = host;
  const column = h('div', { class: 'fo-strip' });
  /** @type {{ book: Book, element: HTMLElement, frames: Frame[] }[]} */
  let parts = [];
  /** @type {Frame | null} */
  let current = null;
  let scale = 1;
  let frame = 0;
  let adding = false;
  let active = false;

  /** @type {Map<Element, Frame>} */
  const byElement = new Map();
  const watcher = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) { const item = byElement.get(target); if (isIntersecting) item?.load(); else item?.unload(); }
  }, { root: area, rootMargin: '150% 0px' });

  const width = (/** @type {Frame} */ item) => {
    const room = area.clientWidth;
    const [own] = known(item.book.sizes[item.at]);
    const wide = look.fit === 'width' ? room : look.fit === 'original' ? own / devicePixelRatio : look.fit === 'custom' ? (room * look.zoom) / 100 : Math.min(room, USUAL_WIDTH);
    return Math.max(80, wide * scale);
  };
  const place = () => {
    for (const { frames } of parts) for (const item of frames) { const [w, h2] = known(item.book.sizes[item.at]); const wide = width(item); item.resize(wide, (wide * h2) / w); }
  };
  const load = () => { for (const item of byElement.values()) { const box = item.element.getBoundingClientRect(); if (box.bottom > -innerHeight && box.top < innerHeight * 2) item.load(); } };

  /** @param {Book} book */
  const append = book => {
    const frames = book.sizes.map((_, at) => createFrame(host, book, at, () => look.original, measured));
    const element = h('section', { 'aria-label': chapterName(book) }, parts.length > 0 && h('p', { class: 'fo-between' }, chapterName(book)), frames.map(item => item.element));
    end.before(element);
    parts.push({ book, element, frames });
    place();
    for (const item of frames) { byElement.set(item.element, item); watcher.observe(item.element); }
    if (parts.length > CHAPTERS) keepPlace(() => {
      const old = /** @type {typeof parts[0]} */ (parts.shift());
      for (const item of old.frames) { watcher.unobserve(item.element); byElement.delete(item.element); item.unload(); }
      old.element.remove();
    });
  };
  /** Change something without moving what somebody sees. @param {() => void} change */
  const keepPlace = change => {
    const anchor = current?.element;
    const before = anchor?.getBoundingClientRect();
    const share = before?.height ? (area.clientHeight / 2 - before.top) / before.height : 0;
    change();
    const after = anchor?.isConnected ? anchor.getBoundingClientRect() : null;
    if (after) area.scrollTop += after.top + share * after.height - area.clientHeight / 2;
  };
  const end = h('div', { class: 'fo-end' });

  const look2 = () => {
    frame = 0;
    if (!active || !parts.length) return;
    const last = parts[parts.length - 1];
    const bottom = area.scrollTop + area.clientHeight >= area.scrollHeight - 4;
    const middle = area.getBoundingClientRect().top + area.clientHeight / 2;
    const all = parts.flatMap(part => part.frames);
    let low = 0;
    let high = all.length - 1;
    while (low < high) { const at = Math.ceil((low + high) / 2); if (all[at].element.getBoundingClientRect().top <= middle) low = at; else high = at - 1; }
    // The last page may be too short to reach the middle.
    const next = bottom && !last.book.next ? all[all.length - 1] : all[low];
    if (next !== current) {
      if (current && current.book !== next.book && parts.findIndex(part => part.book === current?.book) < parts.findIndex(part => part.book === next.book)) finished(current.book);
      current = next;
      moved(next.book, next.at, next.at);
    }
    if (area.scrollHeight - area.scrollTop < area.clientHeight * 4) void follow(last.book);
  };
  /** @param {Book} book the last one that is there */
  const follow = async book => {
    if (adding || !active) return;
    if (!book.next) { if (!end.childElementCount) fill(end, border(book, 1)); return; }
    adding = true;
    try {
      const next = await fetchBook(book.next.id);
      if (active && parts[parts.length - 1]?.book === book) append(next);
    } catch { if (active) fill(end, border(book, 1)); } finally { adding = false; }
  };
  const later = () => { if (active) frame ||= requestAnimationFrame(look2); };
  area.addEventListener('scroll', later, { passive: true });

  /** @param {Frame} item */
  const goTo = item => { area.scrollTop += item.element.getBoundingClientRect().top - area.getBoundingClientRect().top; };
  const clear = () => { active = false; watcher.disconnect(); byElement.clear(); parts.forEach(part => part.frames.forEach(item => item.unload())); parts = []; current = null; };

  return {
    show: (book, page) => {
      clear();
      active = true;
      scale = 1;
      fill(end);
      fill(column, book.previous && border(book, -1), end);
      fill(area, column);
      append(book);
      current = parts[0].frames[page] || parts[0].frames[0];
      goTo(current);
      moved(book, current.at, current.at);
      later();
    },
    turn: step => area.scrollBy({ top: step * area.clientHeight * 0.85, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }),
    go: page => { const part = parts.find(item => item.book === current?.book); const item = part?.frames[page]; if (item) { goTo(item); later(); } },
    zoom: factor => { const next = factor ? Math.max(0.4, Math.min(3, scale * factor)) : 1; if (next !== scale) { keepPlace(() => { scale = next; place(); }); load(); } },
    zoomed: () => scale !== 1,
    layout: () => { keepPlace(place); load(); later(); },
    clear,
  };
}
