/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The text of a book: page by page, or as one long page. Only a few parts of the book are on the screen at once.

/**
 * @typedef {{ section: number, letter: number }} Place
 * @typedef {{ element: HTMLElement, places: import('../../../web/static/kit/places.js').Places }} Part one section of the book, or one page of a PDF
 * ``at`` and ``to`` are the first and the last place that somebody sees. ``page`` counts within this part of the book.
 * @typedef {{ at: Place, to: Place, page: number, pages: number }} Seen
 * @typedef {{
 *   host: import('./parts.js').Host, area: HTMLElement, look: import('./look.js').Look, count: number, rtl: boolean,
 *   make: (section: number) => Promise<Part>, moved: (seen: Seen) => void, edge: (step: number) => void, failed: (error: unknown) => void,
 * }} Context
 * ``area`` shows ``place``. ``turn`` goes one screen further. ``find`` returns the part of a section if it is on the screen.
 * @typedef {{ show: (place: Place | { section: number, end: true }) => Promise<void>, turn: (step: number) => void, layout: () => void, find: (section: number) => Part | null, reveal: (section: number, start: number) => Promise<void>, seen: () => Seen | null, clear: () => void, jump: (where: 'start' | 'end') => void }} Way
 */

const KEEP = 5; // Parts of the book on one long page.

/** @param {Context} context @returns {Way} */
export function createPages({ host, area, look, count, rtl, make, moved, edge, failed }) {
  const { h, fill } = host;
  /** @type {Part | null} */
  let part = null;
  let section = 0;
  let page = 0;
  let pages = 1;
  let step = 1;
  let letter = 0;
  let run = 0;
  const window_ = h('div', { class: 'bk-window' });
  const back = rtl ? -1 : 1;

  /** On which page a letter is. @param {number} at */
  const pageOf = at => {
    const box = part?.places.box(at);
    if (!box || !part) return 0;
    const flow = part.element.getBoundingClientRect();
    return Math.max(0, Math.min(pages - 1, Math.floor(((rtl ? flow.right - box.right : box.left - flow.left) + 2) / step)));
  };
  /** The first letter of a page. @param {number} wanted */
  const firstOf = wanted => {
    if (!part || wanted <= 0) return 0;
    let [low, high] = [0, part.places.length()];
    while (low < high) { const middle = (low + high) >> 1; if (pageOf(middle) >= wanted) high = middle; else low = middle + 1; }
    return pageOf(low) > wanted && low > 0 ? low - 1 : low; // A page with only a picture has no letter of its own.
  };
  const measure = () => {
    if (!part) return;
    const style = getComputedStyle(part.element);
    const gap = parseFloat(style.columnGap) || 0;
    step = part.element.clientWidth + gap;
    pages = Math.max(1, Math.ceil((part.element.scrollWidth + gap - 4) / step));
  };
  /** @returns {Seen} */
  const seen = () => ({ at: { section, letter }, to: { section, letter: page >= pages - 1 ? part?.places.length() || 0 : firstOf(page + 1) }, page, pages });
  const place = () => {
    if (!part) return;
    part.element.style.transform = `translateX(${-back * page * step}px)`;
    window_.scrollLeft = 0;
    moved(seen());
  };
  /** @param {number} wanted */
  const go = wanted => { page = Math.max(0, Math.min(pages - 1, wanted)); letter = firstOf(page); place(); };

  /** @type {Way['show']} */
  const show = async wanted => {
    const mine = run += 1;
    try {
      if (!part || section !== wanted.section) {
        const next = await make(wanted.section);
        if (mine !== run) return;
        part = next;
        section = wanted.section;
        next.element.classList.add('bk-columns');
        fill(window_, next.element);
        if (window_.parentElement !== area) fill(area, window_);
      }
      part.element.classList.add('bk-still');
      measure();
      if ('end' in wanted) go(pages - 1); else { page = pageOf(wanted.letter); letter = wanted.letter ? Math.min(wanted.letter, part.places.length()) : 0; place(); }
      part.element.getBoundingClientRect(); // The page is there at once. Only turning it moves something.
      part.element.classList.remove('bk-still');
    } catch (error) { if (mine === run) failed(error); }
  };
  // The browser moves something into view by itself, such as a link that gets the focus.
  window_.addEventListener('scroll', () => { window_.scrollLeft = 0; window_.scrollTop = 0; });
  window_.addEventListener('focusin', event => {
    const box = /** @type {Element} */ (event.target).getClientRects()[0];
    if (!part || !box || event.target === window_) return;
    const flow = part.element.getBoundingClientRect();
    const wanted = Math.floor(((rtl ? flow.right - box.right : box.left - flow.left) + 2) / step);
    if (wanted !== page) go(wanted);
  });
  return {
    show, seen: () => (part ? seen() : null), find: wanted => (wanted === section ? part : null),
    turn: by => {
      if (!part) return;
      const next = page + by;
      if (next >= 0 && next < pages) go(next);
      else if (section + by >= 0 && section + by < count) void show(by > 0 ? { section: section + 1, letter: 0 } : { section: section - 1, end: true });
      else edge(by);
    },
    layout: () => { if (part) void show({ section, letter }); },
    reveal: async (wanted, start) => { if (wanted !== section || !part) await show({ section: wanted, letter: start }); else if (pageOf(start) !== page) go(pageOf(start)); },
    clear: () => { run += 1; part = null; window_.remove(); },
    jump: where => { if (where === 'start') void show({ section: 0, letter: 0 }); else void show({ section: count - 1, end: true }); },
  };
}

/** @param {Context} context @returns {Way} */
export function createScroll({ host, area, count, make, moved, edge, failed }) {
  const { h, fill } = host;
  /** What is on the page, in the order of the book. @type {(Part & { section: number })[]} */
  let parts = [];
  const strip = h('div', { class: 'bk-strip' });
  let run = 0;
  let busy = false;
  let timer = 0;
  /** @type {Seen | null} */
  let last = null;

  const top = () => area.getBoundingClientRect().top + parseFloat(getComputedStyle(area).scrollPaddingTop || '0') + 2;
  /** The first letter of a part that is below a line. @param {Part} part @param {number} line */
  const letterAt = (part, line) => {
    let [low, high] = [0, part.places.length()];
    while (low < high) { const middle = (low + high) >> 1; const box = part.places.box(middle); if (!box || box.bottom > line) high = middle; else low = middle + 1; }
    return low;
  };
  const look = () => {
    if (!parts.length) return;
    const line = top();
    const bottom = area.getBoundingClientRect().bottom;
    const first = parts.find(part => part.element.getBoundingClientRect().bottom > line) || parts[parts.length - 1];
    const end = parts.findLast(part => part.element.getBoundingClientRect().top < bottom) || first;
    const height = Math.max(1, area.clientHeight);
    const box = first.element.getBoundingClientRect();
    last = { at: { section: first.section, letter: letterAt(first, line) }, to: { section: end.section, letter: letterAt(end, bottom) }, page: Math.max(0, Math.floor((line - box.top) / height)), pages: Math.max(1, Math.ceil(box.height / height)) };
    moved(last);
  };
  /** @param {number} section */
  const add = async section => {
    const mine = run;
    const made = await make(section);
    if (mine !== run) return false;
    const part = { ...made, section };
    if (!parts.length || section > parts[0].section) { parts.push(part); strip.append(made.element); } else {
      const before = strip.scrollHeight;
      parts.unshift(part);
      strip.prepend(made.element);
      area.scrollTop += strip.scrollHeight - before; // What somebody reads stays where it is.
    }
    return true;
  };
  /** Load what comes next, and let go of what is far away. */
  const near = async () => {
    if (busy || !parts.length) return;
    busy = true;
    const mine = run;
    try {
      while (parts.length) {
        const room = area.clientHeight * 1.5;
        const [first, end] = [parts[0], parts[parts.length - 1]];
        if (end.section < count - 1 && area.scrollHeight - area.scrollTop - area.clientHeight < room) {
          if (!await add(end.section + 1)) return;
          while (parts.length > KEEP && parts[0].element.offsetHeight < area.scrollTop - room) { const height = strip.scrollHeight; parts.shift()?.element.remove(); area.scrollTop -= height - strip.scrollHeight; }
        } else if (first.section > 0 && area.scrollTop < room) {
          if (!await add(first.section - 1)) return;
          while (parts.length > KEEP && area.scrollHeight - parts[parts.length - 1].element.offsetHeight > area.scrollTop + area.clientHeight + room) parts.pop()?.element.remove();
        } else return;
      }
    } catch (error) { failed(error); } finally {
      busy = false;
      if (mine !== run) void near(); // Meanwhile, somebody went somewhere else.
    }
  };
  const scrolled = () => { clearTimeout(timer); timer = window.setTimeout(() => { look(); void near(); }, 120); };

  /** @type {Way['show']} */
  const show = async wanted => {
    const mine = run += 1;
    try {
      parts = [];
      strip.replaceChildren();
      if (strip.parentElement !== area) fill(area, strip);
      area.removeEventListener('scroll', scrolled);
      if (!await add(wanted.section)) return;
      area.scrollTop = 0;
      const [part] = parts;
      if (part.section + 1 < count) await add(part.section + 1); // So that there is room to scroll.
      if (mine !== run) return;
      const box = 'end' in wanted ? null : wanted.letter ? part.places.box(wanted.letter) : part.element.getBoundingClientRect();
      if ('end' in wanted) area.scrollTop = part.element.offsetTop + part.element.offsetHeight - area.clientHeight;
      else if (box) area.scrollTop += box.top - top();
      area.addEventListener('scroll', scrolled, { passive: true });
      look();
      void near();
    } catch (error) { if (mine === run) failed(error); }
  };
  return {
    show, seen: () => last, find: section => parts.find(part => part.section === section) || null,
    turn: by => {
      const before = area.scrollTop;
      const most = area.scrollHeight - area.clientHeight;
      if ((by > 0 && before >= most - 2 && parts.at(-1)?.section === count - 1) || (by < 0 && before <= 0 && parts[0]?.section === 0)) { edge(by); return; }
      area.scrollBy({ top: by * area.clientHeight * 0.86, behavior: document.documentElement.dataset.motion === 'less' ? 'instant' : 'smooth' });
    },
    layout: () => { if (last) void show(last.at); },
    reveal: async (section, start) => {
      const part = parts.find(one => one.section === section);
      const box = part?.places.box(start);
      if (!box) { await show({ section, letter: start }); return; }
      const view = area.getBoundingClientRect();
      if (box.top < top() || box.bottom > view.bottom - 40) area.scrollTop += box.top - view.top - view.height / 3;
    },
    clear: () => { run += 1; clearTimeout(timer); area.removeEventListener('scroll', scrolled); parts = []; last = null; strip.remove(); },
    jump: where => { void show(where === 'start' ? { section: 0, letter: 0 } : { section: count - 1, end: true }); },
  };
}
