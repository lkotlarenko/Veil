/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The large picture: preview, zoom, before and after, and the frame for cropping.

import { middleFrame, moveFrame, PLAIN } from './edits.js';

/**
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Frame} Frame
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ ref: string, name: string, recipe: Recipe, format: string }} Shown
 */

const EDGES = [800, 1600, 2400];
const KEPT = 6;
const SLOW = 250;
const KEY_STEP = 0.01;
/** @type {[string, string][]} */
const CORNERS = [['top-left', 'Top left corner'], ['top-right', 'Top right corner'], ['bottom-left', 'Bottom left corner'], ['bottom-right', 'Bottom right corner']];

/**
 * @param {Host} host
 * @param {{ cropped: (frame: Frame) => void }} options
 */
export function createStage(host, { cropped }) {
  const { h, icon } = host;
  const canvas = h('canvas', { class: 'private', hidden: true, width: 1, height: 1 });
  const badge = h('p', { class: 'ed-badge', hidden: true }, 'Before');
  const status = h('div', { class: 'ed-status', role: 'status' });
  const picture = h('div', { class: 'ed-picture' }, canvas);
  const element = h('div', { class: 'ed-stage', tabIndex: 0, role: 'group', 'aria-label': 'Preview' }, picture, badge, status);
  let tapped = 0;
  const zoom = host.createZoom({ area: element, target: () => picture, changed: () => refresh(), lifted: (event, { moved }) => {
    if (moved || event.timeStamp - tapped > 300) { tapped = moved ? 0 : event.timeStamp; return; }
    tapped = 0;
    if (zoom.scale() > 1) zoom.zoom(0); else zoom.zoom(2.5, event.clientX, event.clientY);
  } });
  /** @type {Shown | null} */
  let shown = null;
  let before = false;
  let cropping = false;

  // --- Pictures ---

  /** The newest pictures, so that switching between before and after is instant. @type {Map<string, ImageBitmap>} */
  const kept = new Map();
  let drawn = '';
  let wanted = '';
  let asking = false;

  const question = () => {
    if (!shown) return null;
    const { ref, recipe, format } = shown;
    // The size changes nothing that can be seen here.
    const seen = before ? PLAIN : { ...recipe, size: PLAIN.size, ...(cropping ? { crop: null, ratio: null } : {}) };
    const need = Math.max(element.clientWidth, element.clientHeight) * devicePixelRatio * Math.min(zoom.scale(), 3);
    return { file: ref, recipe: seen, edge: EDGES.find(edge => edge >= need) || EDGES[EDGES.length - 1], format };
  };

  /** @param {string} key @param {ImageBitmap} bitmap */
  const paint = (key, bitmap) => {
    drawn = key;
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
    canvas.hidden = false;
    host.fill(status);
    showFrame();
  };

  const load = async () => {
    asking = true;
    while (wanted && wanted !== drawn) {
      const key = wanted;
      const slow = setTimeout(() => host.fill(status, icon('loader-circle', 'spinner')), SLOW);
      try {
        const bitmap = await host.picture('preview', JSON.parse(key));
        kept.set(key, bitmap);
        for (const [old, item] of kept) { if (kept.size <= KEPT) break; item.close(); kept.delete(old); }
        // A picture on the way is better than none, unless it belongs to another file.
        if (key === wanted || JSON.parse(key).file === JSON.parse(wanted).file) paint(key, bitmap);
      } catch (error) {
        if (key !== wanted) continue;
        canvas.hidden = true;
        drawn = '';
        host.fill(status, icon('triangle-exclamation-point'), h('p', {}, host.explain(error)));
        break;
      } finally { clearTimeout(slow); }
    }
    asking = false;
  };

  const refresh = () => {
    const next = question();
    if (!next || !element.clientWidth) return;
    wanted = JSON.stringify(next);
    if (wanted === drawn) return;
    const ready = kept.get(wanted);
    if (ready) paint(wanted, ready);
    else if (!asking) void load();
  };

  // --- Cropping ---

  /** @type {Frame} */
  let frame = [0, 0, 1, 1];
  /** What the arrow keys move. */
  let held = '';
  let dragged = false;
  const surface = h('button', { type: 'button', class: 'ed-surface', 'aria-label': 'Move the frame', data: { part: 'all' } });
  const corners = CORNERS.map(([part, label]) => h('button', { type: 'button', class: `ed-corner ${part}`, 'aria-label': label, data: { part } }));
  const box = h('div', { class: 'ed-frame' }, surface, corners);
  const layer = h('div', { class: 'ed-crop', role: 'group', 'aria-label': 'Crop', hidden: true }, box);
  picture.append(layer);

  /** Where the picture is, inside of the stage. */
  const placeFrame = () => {
    if (!cropping) return;
    const scale = Math.min(picture.clientWidth / canvas.width, picture.clientHeight / canvas.height);
    layer.style.width = `${canvas.width * scale}px`;
    layer.style.height = `${canvas.height * scale}px`;
    [box.style.left, box.style.top, box.style.width, box.style.height] = frame.map(part => `${part * 100}%`);
  };
  const showFrame = () => {
    if (!shown || !cropping) return;
    if (dragged) { placeFrame(); return; } // A picture that arrives now must not take the frame out of the hand.
    const { crop, ratio } = shown.recipe;
    frame = crop || (ratio ? middleFrame(canvas.width / canvas.height, ratio) : [0, 0, 1, 1]);
    placeFrame();
  };
  /** @param {string} part @param {number} dx @param {number} dy @param {Frame} [from] */
  const move = (part, dx, dy, from = frame) => {
    const ratio = shown?.recipe.ratio;
    frame = moveFrame(from, part, dx, dy, ratio ? (canvas.width / canvas.height) * (ratio[1] / ratio[0]) : 0);
    placeFrame();
  };
  /** @param {string} part */
  const hold = part => {
    held = part;
    for (const item of [surface, ...corners]) item.setAttribute('aria-pressed', String(item.dataset.part === part));
  };
  for (const item of [surface, ...corners]) {
    const part = item.dataset.part || '';
    hold('');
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

  new ResizeObserver(() => { placeFrame(); refresh(); }).observe(element);

  return {
    element, zoom,
    /** @param {Shown} next */
    show: next => {
      if (next.ref !== shown?.ref) { zoom.reset(); canvas.hidden = true; drawn = ''; dragged = false; hold(''); }
      shown = next;
      canvas.setAttribute('aria-label', next.name);
      refresh();
      showFrame();
    },
    /** Show the original, or the result again. @param {boolean} on */
    compare: on => { before = on; badge.hidden = !on; layer.hidden = on || !cropping; refresh(); showFrame(); },
    /** @param {boolean} on */
    crop: on => { if (on === cropping) return; cropping = on; layer.hidden = before || !on; zoom.enable(!on); hold(''); refresh(); showFrame(); },
  };
}
