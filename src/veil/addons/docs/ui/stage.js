/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One page on which things can be moved, made larger and turned: with a finger, a mouse, keys or a gamepad.

import { t } from '../../kit/i18n.js';
import { inked, isLine, moved, pulled, seen, sized, thinned, towards, turned } from './geometry.js';
import { createThings } from './things.js';

/** @typedef {import('./geometry.js').Item} Item @typedef {import('./geometry.js').Point} Point */

const STEP = 4; // Points for one press of an arrow.
const ANGLE = 5;
const LARGEST = 4;
const ZOOMS = [1, 1.5, 2, 3, LARGEST];
/** @type {[string, string][]} */
const CORNERS = [['top-left', t('Top left corner')], ['top-right', t('Top right corner')], ['bottom-left', t('Bottom left corner')], ['bottom-right', t('Bottom right corner')], ['turn', t('Turn')]];
/** @type {[string, string][]} */
const ENDS = [['start', t('Start of the line')], ['end', t('End of the line')]];
/** Where the arrows go between the parts of a thing while nothing is held. @type {Record<string, Record<string, string>>} */
const WAYS = {
  all: { up: 'turn', left: 'top-left', right: 'top-right', down: 'bottom-right' }, turn: { down: 'all', left: 'top-left', right: 'top-right' },
  'top-left': { right: 'all', up: 'turn', down: 'bottom-left' }, 'top-right': { left: 'all', up: 'turn', down: 'bottom-right' },
  'bottom-left': { right: 'bottom-right', up: 'top-left' }, 'bottom-right': { left: 'bottom-left', up: 'top-right' }, start: { right: 'all' }, end: { left: 'all' },
};
const LINE_WAYS = /** @type {Record<string, string>} */ ({ left: 'start', right: 'end' });

/**
 * ``change`` learns every new place of a thing, with ``done`` once it is certain. ``choose`` learns which thing somebody uses.
 * ``drawn`` gets what was drawn in one go, ``marked`` a box that was pulled up.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ nameOf: (item: Item) => string, change: (at: number, item: Item, done: boolean) => void, choose: (at: number) => void, write: () => void, drawn: (item: Item) => void, marked: (box: { x: number, y: number, w: number, h: number }) => void }} options
 */
export function createStage(host, { nameOf, change, choose, write, drawn, marked }) {
  const { h, fill, svg } = host;
  const things = createThings(host);
  const picture = h('img', { class: 'docs-sheet', alt: '', draggable: false });
  const under = h('div', { class: 'docs-fields', 'aria-hidden': 'true' });
  const layer = h('div', { class: 'docs-things' });
  const sketch = svg('svg', { class: 'docs-sketch', 'aria-hidden': 'true' });
  const inner = h('div', { class: 'docs-inner' }, picture, under, layer, sketch);
  const page = h('div', { class: 'docs-canvas' }, inner);
  const element = h('div', { class: 'docs-stage' }, page);

  /** @type {Point} */
  let size = [595, 842];
  let turn = 0;
  let zoom = 1;
  let scale = 1;
  /** @type {Item[]} */
  let items = [];
  let chosen = -1;
  /** What the arrows move, see WAYS. */
  let held = '';
  let dragging = false;
  /** @type {'' | 'ink' | 'mark'} */
  let mode = '';
  let pen = { c: '1c1f1e', width: 2 };
  /** @type {HTMLElement[]} */
  let boxes = [];
  /** @type {HTMLElement[]} */
  let handles = [];

  const fit = () => {
    const [wide, high] = seen(size, turn);
    const room = element.clientWidth;
    if (!room) return;
    scale = (room / wide) * zoom;
    if (zoom === 1) scale = Math.min(scale, 2);
    page.style.width = `${wide * scale}px`;
    page.style.height = `${high * scale}px`;
    const place = /** @type {Record<number, string>} */ ({ 0: '', 90: `translate(${wide * scale}px, 0)`, 180: `translate(${wide * scale}px, ${high * scale}px)`, 270: `translate(0, ${high * scale}px)` })[turn];
    inner.style.width = `${size[0]}px`;
    inner.style.height = `${size[1]}px`;
    inner.style.transform = `${place} rotate(${turn}deg) scale(${scale})`;
    page.style.setProperty('--un', String(1 / scale));
    sketch.setAttribute('viewBox', `0 0 ${size[0]} ${size[1]}`);
  };
  /** A way on the screen as a way on the page. @param {number} dx @param {number} dy @returns {Point} */
  const way = (dx, dy) => turned(dx / scale, dy / scale, -turn);
  /** @param {PointerEvent} event @returns {Point} */
  const place = event => {
    const box = page.getBoundingClientRect();
    const [x, y] = way(event.clientX - box.left - box.width / 2, event.clientY - box.top - box.height / 2);
    return [x + size[0] / 2, y + size[1] / 2];
  };

  /** @param {string} part */
  const hold = part => {
    held = part;
    for (const handle of [boxes[chosen], ...handles]) handle?.classList.toggle('held', !!part && handle.dataset.part === part);
  };
  /** @param {Item} item @param {string} part @param {number} dx @param {number} dy on the page @returns {Item} */
  const altered = (item, part, dx, dy) => (part === 'all' ? moved(item, dx, dy, size) : part === 'start' || part === 'end' ? pulled(item, part, dx, dy) : sized(item, part, dx, dy));
  /** @param {HTMLElement} box @param {Item} item */
  const lay = (box, item) => { things.lay(box, item); box.style.setProperty('--back', `${-(item.r || 0) - turn}deg`); };
  /** @param {number} at @param {Item} item @param {boolean} done */
  const set = (at, item, done) => {
    const before = items[at];
    items = items.map((old, index) => (index === at ? item : old));
    if (item.k !== 'text' && (item.w !== before.w || item.h !== before.h)) boxes[at].firstElementChild?.replaceWith(things.draw(item));
    lay(boxes[at], item);
    if (item.k === 'text' && item.w !== before.w) item = tall(at, item);
    change(at, item, done);
  };
  /** A text is as high as its lines need. @param {number} at @param {Item} item @returns {Item} */
  const tall = (at, item) => {
    const box = boxes[at];
    box.style.minHeight = '0';
    const high = Math.max(1, /** @type {HTMLElement} */ (box.firstElementChild).offsetHeight);
    // The upper left corner stays, also when the text is turned.
    const [dx, dy] = turned(0, (high - item.h) / 2, item.r || 0);
    const next = { ...item, h: high, x: Math.round((item.x + dx) * 100) / 100, y: Math.round((item.y + (item.h - high) / 2 + dy) * 100) / 100 };
    items = items.map((old, index) => (index === at ? next : old));
    lay(box, next);
    return next;
  };

  /** @param {HTMLElement} grip @param {number} at */
  const grab = (grip, at) => {
    grip.addEventListener('pointerdown', event => {
      if (event.button || mode) return;
      event.stopPropagation();
      event.preventDefault(); // Otherwise, the browser marks text or drags the picture.
      const part = grip.dataset.part || 'all';
      if (chosen !== at) pick(at);
      boxes[at]?.focus({ preventScroll: true });
      const from = items[at];
      const start = { x: event.clientX, y: event.clientY };
      let changed = false;
      dragging = true;
      grip.setPointerCapture(event.pointerId);
      const slide = (/** @type {PointerEvent} */ now) => {
        if (!changed && Math.hypot(now.clientX - start.x, now.clientY - start.y) < 4) return;
        changed = true;
        set(at, part === 'turn' ? towards(from, place(now)) : altered(from, part, ...way(now.clientX - start.x, now.clientY - start.y)), false);
      };
      const end = () => { dragging = false; grip.removeEventListener('pointermove', slide); if (changed && items[at]) change(at, items[at], true); };
      grip.addEventListener('pointermove', slide);
      grip.addEventListener('lostpointercapture', end, { once: true });
    });
    // A press of a key or a gamepad button takes it, another one lets it go.
    grip.addEventListener('click', event => {
      event.stopPropagation();
      if (event.detail || mode) return;
      if (chosen !== at) { pick(at); boxes[at].focus({ preventScroll: true }); }
      const part = grip.dataset.part || 'all';
      hold(held === part ? '' : part);
    });
    grip.addEventListener('blur', () => { if (!dragging) hold(''); });
  };
  /** @param {number} at */
  const box = at => {
    const item = items[at];
    const made = h('div', { class: `docs-thing docs-${item.k}`, role: 'button', tabIndex: 0, 'aria-label': nameOf(item), 'aria-pressed': 'false', data: { part: 'all' }, on: {
      dblclick: () => { if (items[at]?.k === 'text') write(); }, keydown: (/** @type {KeyboardEvent} */ event) => { if ((event.key === 'Enter' || event.key === ' ') && event.target === made) { event.preventDefault(); made.click(); } },
    } }, things.draw(item));
    if (item.o) /** @type {HTMLElement} */ (made.firstElementChild).style.opacity = String(item.o);
    lay(made, item);
    grab(made, at);
    return made;
  };
  /** @param {number} at -1 is none @param {boolean} [silent] */
  const pick = (at, silent) => {
    boxes[chosen]?.classList.remove('chosen');
    boxes[chosen]?.setAttribute('aria-pressed', 'false');
    handles.forEach(handle => handle.remove());
    handles = [];
    held = '';
    chosen = items[at] ? at : -1;
    if (chosen >= 0) {
      handles = (isLine(items[at]) ? ENDS : CORNERS).map(([part, label]) => h('button', { type: 'button', class: `docs-grip ${part}`, 'aria-label': label, data: { part } }, h('span', {})));
      handles.forEach(handle => grab(handle, at));
      boxes[at].classList.add('chosen');
      boxes[at].setAttribute('aria-pressed', 'true');
      boxes[at].append(...handles);
    }
    if (!silent) choose(chosen);
  };

  host.onAction(element, ({ action, repeated }) => {
    if (action === 'zoomIn' || action === 'zoomOut') { closer(action === 'zoomIn' ? 1 : -1); return true; }
    const at = boxes.findIndex(item => item.contains(document.activeElement));
    if (at < 0) return false;
    const from = /** @type {HTMLElement} */ (document.activeElement).dataset.part || 'all';
    if (!held) {
      if (action === 'back' && chosen >= 0) { pick(-1); return true; }
      if (chosen !== at) return false;
      const goal = isLine(items[at]) && from === 'all' ? LINE_WAYS[action] : WAYS[from]?.[action];
      const next = goal === 'all' ? boxes[at] : handles.find(handle => handle.dataset.part === goal);
      next?.focus({ preventScroll: true });
      return !!next;
    }
    if (action === 'back') { hold(''); return true; }
    const step = repeated ? STEP * 2 : STEP;
    const arrow = /** @type {Record<string, Point>} */ ({ left: [-step, 0], right: [step, 0], up: [0, -step], down: [0, step] })[action];
    if (!arrow) return false;
    if (held === 'turn') set(at, { ...items[at], r: ((items[at].r || 0) + (action === 'left' || action === 'up' ? 360 - ANGLE : ANGLE)) % 360 }, true);
    else set(at, altered(items[at], held, ...turned(...arrow, -turn)), true);
    const focused = document.activeElement;
    if (focused instanceof HTMLElement) focused.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    return true;
  });

  // --- Drawing and marking ---

  page.addEventListener('pointerdown', event => {
    if (event.button) return;
    if (!mode) { if (chosen >= 0) pick(-1); return; }
    event.preventDefault();
    const kind = mode;
    /** @type {Point[]} */
    const points = [place(event)];
    page.setPointerCapture(event.pointerId);
    const line = svg('path', { fill: 'none', stroke: `#${pen.c}`, 'stroke-width': String(pen.width), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    const area = svg('rect', { fill: `#${pen.c}`, opacity: '0.6' });
    sketch.append(kind === 'ink' ? line : area);
    const from = points[0];
    const boxOf = () => { const [x, y] = points[points.length - 1]; return { x: Math.min(from[0], x), y: Math.min(from[1], y), w: Math.abs(x - from[0]), h: Math.abs(y - from[1]) }; };
    const slide = (/** @type {PointerEvent} */ now) => {
      const all = now.getCoalescedEvents?.() || [];
      for (const one of all.length ? all : [now]) points.push(place(one));
      if (kind === 'ink') line.setAttribute('d', `M${points.map(point => point.map(value => value.toFixed(1)).join(' ')).join('L')}`);
      else { const now = boxOf(); Object.entries({ x: now.x, y: now.y, width: now.w, height: now.h }).forEach(([key, value]) => area.setAttribute(key, String(value))); }
    };
    let ended = false;
    const end = (/** @type {Event} */ now) => {
      if (ended) return;
      ended = true;
      page.removeEventListener('pointermove', slide);
      line.remove();
      area.remove();
      if (now.type === 'pointercancel') return;
      if (kind === 'ink') { const item = inked([thinned(points, 0.8 / Math.max(1, scale))], pen.c, pen.width); if (item) drawn(item); }
      else if (boxOf().w > 3 && boxOf().h > 3) marked(boxOf());
    };
    page.addEventListener('pointermove', slide);
    page.addEventListener('pointercancel', end, { once: true });
    page.addEventListener('lostpointercapture', end, { once: true });
  });

  /** @param {number} step */
  const closer = step => {
    const middle = [(element.scrollLeft + element.clientWidth / 2) / (element.scrollWidth || 1), (element.scrollTop + element.clientHeight / 2) / (element.scrollHeight || 1)];
    zoom = ZOOMS[Math.max(0, Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + step))];
    fit();
    element.scrollLeft = middle[0] * element.scrollWidth - element.clientWidth / 2;
    element.scrollTop = middle[1] * element.scrollHeight - element.clientHeight / 2;
  };
  let width = 0;
  const watcher = new ResizeObserver(() => { if (element.clientWidth !== width) { width = element.clientWidth; fit(); } });
  watcher.observe(element);
  host.signal.addEventListener('abort', () => watcher.disconnect());

  return {
    element, fields: under, closer,
    /** Show a page. @param {{ picture: string, name: string, size: Point, turn: number, items: Item[] }} next @param {number} at which thing is chosen */
    show: (next, at) => {
      if (dragging) return;
      const focused = boxes.findIndex(item => item.contains(document.activeElement));
      ({ size, turn, items } = next);
      if (picture.getAttribute('src') !== next.picture) { if (next.picture) picture.src = next.picture; else picture.removeAttribute('src'); }
      picture.hidden = !next.picture;
      picture.alt = next.name;
      fit();
      boxes = items.map((_, index) => box(index));
      fill(layer, boxes);
      chosen = -1;
      handles = [];
      pick(at, true);
      if (focused >= 0) (boxes[at] || boxes[Math.min(focused, boxes.length - 1)])?.focus({ preventScroll: true });
    },
    /** The height that the text of a thing needs. @param {number} at */
    tall: at => tall(at, items[at]),
    /** @param {number} at */
    focus: at => { boxes[at]?.focus({ preventScroll: true }); boxes[at]?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); },
    /** @param {'' | 'ink' | 'mark'} next @param {{ c: string, width: number }} [with_] */
    use: (next, with_ = pen) => { mode = next; pen = with_; page.classList.toggle('drawing', !!next); if (next) pick(-1); },
    /** The middle of what somebody sees now. @returns {Point} */
    middle: () => {
      const [a, b] = [element.getBoundingClientRect(), page.getBoundingClientRect()];
      const top = Math.max(a.top, b.top, 0);
      const low = Math.max(top + 1, Math.min(a.bottom, b.bottom, innerHeight));
      const [x, y] = way((Math.max(a.left, b.left) + Math.min(a.right, b.right)) / 2 - b.left - b.width / 2, (top + low) / 2 - b.top - b.height / 2);
      return [Math.max(0, Math.min(size[0], x + size[0] / 2)), Math.max(0, Math.min(size[1], y + size[1] / 2))];
    },
  };
}
