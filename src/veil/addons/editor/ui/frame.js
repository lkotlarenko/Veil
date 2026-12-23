/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The frame for cropping, on top of a picture or a video.

import { middleFrame, moveFrame } from './edits.js';

/** @typedef {import('./edits.js').Frame} Frame */

const KEY_STEP = 0.01;
/** @type {[string, string][]} */
const CORNERS = [['top-left', 'Top left corner'], ['top-right', 'Top right corner'], ['bottom-left', 'Bottom left corner'], ['bottom-right', 'Bottom right corner']];

/**
 * ``aspect`` is the width by the height of the whole picture. ``cropped`` learns every new frame.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ cropped: (frame: Frame) => void, aspect: () => number }} options
 */
export function createFrame(host, { cropped, aspect }) {
  const { h } = host;
  /** @type {Frame} */
  let frame = [0, 0, 1, 1];
  /** @type {[number, number] | null} */
  let ratio = null;
  /** What the arrow keys move. */
  let held = '';
  let dragged = false;
  const surface = h('button', { type: 'button', class: 'ed-surface', 'aria-label': 'Move the frame', data: { part: 'all' } });
  const corners = CORNERS.map(([part, label]) => h('button', { type: 'button', class: `ed-corner ${part}`, 'aria-label': label, data: { part } }));
  const box = h('div', { class: 'ed-frame' }, surface, corners);
  const layer = h('div', { class: 'ed-crop', role: 'group', 'aria-label': 'Crop', hidden: true }, box);

  const draw = () => { [box.style.left, box.style.top, box.style.width, box.style.height] = frame.map(part => `${part * 100}%`); };
  /** @param {string} part @param {number} dx @param {number} dy @param {Frame} [from] */
  const move = (part, dx, dy, from = frame) => { frame = moveFrame(from, part, dx, dy, ratio ? aspect() * (ratio[1] / ratio[0]) : 0); draw(); };
  /** @param {string} part */
  const hold = part => {
    held = part;
    for (const item of [surface, ...corners]) item.setAttribute('aria-pressed', String(item.dataset.part === part));
  };
  hold('');
  for (const item of [surface, ...corners]) {
    const part = item.dataset.part || '';
    item.addEventListener('pointerdown', event => {
      if (event.button) return;
      event.stopPropagation();
      item.setPointerCapture(event.pointerId);
      const from = frame;
      dragged = true;
      const start = { x: event.clientX, y: event.clientY };
      const slide = (/** @type {PointerEvent} */ now) => move(part, (now.clientX - start.x) / layer.clientWidth, (now.clientY - start.y) / layer.clientHeight, from);
      const end = () => { dragged = false; item.removeEventListener('pointermove', slide); if (frame !== from) cropped(frame); };
      item.addEventListener('pointermove', slide);
      item.addEventListener('lostpointercapture', end, { once: true });
    });
    // A press of a key or a gamepad button takes the corner, another one lets it go.
    item.addEventListener('click', event => { if (!event.detail) hold(held === part ? '' : part); });
    item.addEventListener('blur', () => hold(''));
  }
  host.onAction(layer, ({ action, repeated }) => {
    if (!held) return false;
    const step = repeated ? KEY_STEP * 2 : KEY_STEP;
    const way = /** @type {Record<string, [number, number]>} */ ({ left: [-step, 0], right: [step, 0], up: [0, -step], down: [0, step] })[action];
    if (way) { move(held, ...way); cropped(frame); return true; }
    if (action !== 'back') return false;
    hold('');
    return true;
  });

  return {
    element: layer,
    /** The size of the picture on the page. @param {number} width @param {number} height */
    place: (width, height) => { layer.style.width = `${width}px`; layer.style.height = `${height}px`; },
    /** @param {{ crop: Frame | null, ratio: [number, number] | null }} recipe */
    show: recipe => {
      ratio = recipe.ratio;
      // What arrives now must not take the frame out of the hand.
      if (!dragged) frame = recipe.crop || (ratio ? middleFrame(aspect(), ratio) : [0, 0, 1, 1]);
      draw();
    },
    release: () => { dragged = false; hold(''); },
  };
}
