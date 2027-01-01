/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A box on top of a picture that can be moved and has four corners: with a finger, a mouse, keys or a gamepad.

import { t } from '../../kit/i18n.js';
import { moveFrame } from './edits.js';

/** @typedef {import('./edits.js').Frame} Frame */

const KEY_STEP = 0.01;
/** @type {[string, string][]} */
const CORNERS = [['top-left', t('Top left corner')], ['top-right', t('Top right corner')], ['bottom-left', t('Bottom left corner')], ['bottom-right', t('Bottom right corner')]];
/** Where the arrows go while nothing is held: the box lies between its corners. @type {Record<string, Record<string, string>>} */
const WAYS = {
  'top-left': { right: 'top-right', down: 'all' }, 'top-right': { left: 'top-left', down: 'all' }, all: { up: 'top-left', down: 'bottom-left' },
  'bottom-left': { right: 'bottom-right', up: 'all' }, 'bottom-right': { left: 'bottom-left', up: 'all' },
};

/**
 * What can be taken and moved: with a finger, a mouse, keys or a gamepad. Each of ``parts`` has its name in ``data-part``.
 * ``ways`` tells where the arrows go while nothing is held. ``move`` changes what ``now`` returns, by parts of the layer.
 * @template T
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ layer: HTMLElement, element: HTMLElement, parts: HTMLElement[], ways: Record<string, Record<string, string>>, now: () => T,
 *   move: (part: string, dx: number, dy: number, from?: T) => void, moved: () => void, taken: () => void }} options
 */
export function createHandles(host, { layer, element, parts, ways, now, move, moved, taken }) {
  /** What the arrow keys move. */
  let held = '';
  let dragged = false;
  /** @param {string} part */
  const hold = part => {
    held = part;
    for (const item of parts) item.setAttribute('aria-pressed', String(item.dataset.part === part));
  };
  hold('');
  for (const item of parts) {
    const part = item.dataset.part || '';
    item.addEventListener('focus', () => taken());
    item.addEventListener('pointerdown', event => {
      if (event.button) return;
      event.stopPropagation();
      taken();
      item.setPointerCapture(event.pointerId);
      const from = now();
      dragged = true;
      const start = { x: event.clientX, y: event.clientY };
      const slide = (/** @type {PointerEvent} */ next) => {
        const { width, height } = layer.getBoundingClientRect(); // As it is seen, also when it is zoomed.
        move(part, (next.clientX - start.x) / width, (next.clientY - start.y) / height, from);
      };
      const end = () => { dragged = false; item.removeEventListener('pointermove', slide); if (now() !== from) moved(); };
      item.addEventListener('pointermove', slide);
      item.addEventListener('lostpointercapture', end, { once: true });
    });
    // A press of a key or a gamepad button takes the part, another one lets it go.
    item.addEventListener('click', event => { if (!event.detail) hold(held === part ? '' : part); });
    item.addEventListener('blur', () => hold(''));
  }
  host.onAction(element, ({ action, repeated }) => {
    if (!held) {
      const from = /** @type {HTMLElement} */ (document.activeElement).dataset.part || '';
      const to = parts.find(item => item.dataset.part === ways[from]?.[action]);
      to?.focus({ preventScroll: true });
      return !!to;
    }
    const step = repeated ? KEY_STEP * 2 : KEY_STEP;
    const way = /** @type {Record<string, [number, number]>} */ ({ left: [-step, 0], right: [step, 0], up: [0, -step], down: [0, step] })[action];
    if (way) { move(held, ...way); moved(); return true; }
    if (action !== 'back') return false;
    hold('');
    return true;
  });
  return { dragged: () => dragged, release: () => { dragged = false; hold(''); } };
}

/**
 * ``layer`` is as large as the picture. ``ratio`` tells the height for each width, or 0. ``moved`` learns every
 * new place once it is certain, ``taken`` that somebody uses the box.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ layer: HTMLElement, label: string, moved: (frame: Frame) => void, ratio?: () => number, smallest?: number, taken?: () => void }} options
 */
export function createBox(host, { layer, label, moved, ratio = () => 0, smallest, taken = () => {} }) {
  const { h } = host;
  /** @type {Frame} */
  let frame = [0, 0, 1, 1];
  const surface = h('button', { type: 'button', class: 'ed-surface', 'aria-label': label, data: { part: 'all' } });
  const corners = CORNERS.map(([part, name]) => h('button', { type: 'button', class: `ed-corner ${part}`, 'aria-label': name, data: { part } }));
  const element = h('div', { class: 'ed-frame' }, surface, corners);

  const draw = () => { [element.style.left, element.style.top, element.style.width, element.style.height] = frame.map(part => `${part * 100}%`); };
  /** @param {string} part @param {number} dx @param {number} dy @param {Frame} [from] */
  const move = (part, dx, dy, from = frame) => { frame = moveFrame(from, part, dx, dy, ratio(), smallest); draw(); };
  const handles = createHandles(host, { layer, element, parts: [surface, ...corners], ways: WAYS, now: () => frame, move, moved: () => moved(frame), taken });

  return {
    element, surface,
    /** What arrives now must not take the box out of the hand. @param {Frame} next */
    show: next => { if (!handles.dragged()) frame = next; draw(); },
    release: handles.release,
  };
}
