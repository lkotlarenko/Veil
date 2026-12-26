/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows a document on pages of paper, and works out how many pages it has.

/** Points, as in formats/common.py. */
const PAPERS = /** @type {Record<string, [number, number]>} */ ({ a4: [595.28, 841.89], letter: [612, 792], a5: [419.53, 595.28] });
const MARGINS = /** @type {Record<string, number>} */ ({ narrow: 36, normal: 68, wide: 96 });
const PIXELS = 96 / 72;
const BETWEEN = 24; // Between two pages.

/** @typedef {{ paper: string, margin: string, face: string, size: number, numbers: boolean }} Look */

/**
 * @param {import('../../../web/static/shell/host.js').Host} host @param {HTMLElement} text the element with one child for each block
 * @param {() => void} counted
 */
export function createSheets(host, text, counted) {
  const { h } = host;
  const back = h('div', { class: 'docs-papers', 'aria-hidden': 'true' });
  const desk = h('div', { class: 'docs-desk' }, back, text);
  const element = h('div', { class: 'docs-room' }, desk);
  /** @type {Look} */
  let look = { paper: 'a4', margin: 'normal', face: 'sans', size: 11, numbers: false };
  let paged = false;
  let pages = 1;
  let asked = 0;

  const layout = () => {
    asked = 0;
    if (!text.isConnected) return;
    const [wide, high] = PAPERS[look.paper].map(side => side * PIXELS);
    const edge = MARGINS[look.margin] * PIXELS;
    const room = high - 2 * edge;
    const parts = /** @type {HTMLElement[]} */ ([...text.children]);
    const before = pages;
    if (!paged) {
      desk.style.zoom = '';
      parts.forEach(part => { if (part.style.marginBlockStart) part.style.marginBlockStart = ''; });
      // The same letters need less height where the lines are longer, and less where they are smaller.
      const now = parseFloat(getComputedStyle(text).fontSize);
      const scale = (text.clientWidth / (wide - 2 * edge)) * ((look.size * PIXELS) / now) ** 2;
      let used = 0;
      let breaks = 0;
      for (const part of parts) if (part.classList.contains('rt-page')) { breaks += Math.ceil(used / room) || 1; used = 0; } else used += (part.offsetHeight + parseFloat(getComputedStyle(part).marginBlockEnd)) * scale;
      pages = breaks + Math.max(1, Math.ceil(used / room - 0.02));
      if (pages !== before) counted();
      return;
    }
    desk.style.width = `${wide}px`;
    text.style.padding = `${edge}px`;
    desk.style.zoom = String(Math.min(1, element.clientWidth / wide));
    parts.forEach(part => { part.style.marginBlockStart = ''; });
    // First everything is measured, then everything is moved. Otherwise, the browser would work out all places each time.
    const top = text.offsetTop;
    const boxes = parts.map(part => ({ part, top: part.offsetTop - top, height: part.offsetHeight, gap: parseFloat(getComputedStyle(part).marginBlockStart) || 0, title: part.classList.contains('rt-title'), breaks: part.classList.contains('rt-page') }));
    let moved = 0;
    let page = 0;
    let next = false;
    /** @type {[HTMLElement, number][]} */
    const changes = [];
    boxes.forEach((box, at) => {
      const start = page * (high + BETWEEN) + edge;
      const place = box.top + moved;
      const follows = box.title && boxes[at + 1] && !boxes[at + 1].breaks ? boxes[at + 1].top + Math.min(boxes[at + 1].height, 40) - box.top : box.height; // A heading never stands alone at the end.
      if (next || (place + follows > start + room + 1 && place > start + 1 && follows <= room)) {
        page += 1;
        const wanted = page * (high + BETWEEN) + edge;
        changes.push([box.part, box.gap + wanted - place]);
        moved += wanted - place;
      }
      next = box.breaks;
      while (box.top + moved + box.height > page * (high + BETWEEN) + edge + room + 1) page += 1; // Longer than a page.
    });
    changes.forEach(([part, gap]) => { part.style.marginBlockStart = `${gap}px`; });
    pages = page + 1;
    host.fill(back, Array.from({ length: Math.min(pages, 3000) }, (_, at) => {
      const sheet = h('div', { class: 'docs-paper' }, look.numbers && h('span', { class: 'docs-number' }, String(at + 1)));
      sheet.style.height = `${high}px`;
      sheet.style.marginBlockEnd = `${BETWEEN}px`;
      return sheet;
    }));
    text.style.minHeight = `${pages * (high + BETWEEN) - BETWEEN}px`;
    if (pages !== before) counted();
  };
  const plan = () => { if (!asked) asked = requestAnimationFrame(layout); };
  let width = 0;
  const watcher = new ResizeObserver(() => { if (element.clientWidth !== width) { width = element.clientWidth; plan(); } });
  watcher.observe(element);
  host.signal.addEventListener('abort', () => { watcher.disconnect(); cancelAnimationFrame(asked); });
  text.addEventListener('load', plan, true); // Pictures have their height only now.

  return {
    element, plan,
    pages: () => pages,
    /** @param {Look} next @param {boolean} on whether the pages are shown */
    use: (next, on) => {
      look = next;
      paged = on;
      element.classList.toggle('paged', on);
      element.dataset.face = look.face;
      element.dataset.size = String(look.size);
      text.style.fontSize = on ? `${look.size * PIXELS}px` : '';
      if (!on) { text.style.padding = ''; text.style.minHeight = ''; desk.style.width = ''; host.fill(back); }
      plan();
    },
  };
}
