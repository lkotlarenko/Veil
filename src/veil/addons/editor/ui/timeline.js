/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Below the player: the whole video of the chosen part with two handles, and all parts in their order.

import { t } from '../../kit/i18n.js';
import { clamp, lengthOf, timeText } from './cuts.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Source} Source
 * @typedef {import('./cuts.js').Spot} Spot
 */

const SMALL = 160;
const PICTURES = 8;
const KEPT = 150;
const AT_ONCE = 2;

/** Small pictures of videos. The newest are kept, and only two are asked for at a time. @param {import('../../../web/static/shell/host.js').Host} host */
function createPictures(host) {
  /** @type {Map<string, ImageBitmap | null>} */
  const known = new Map();
  /** @type {{ key: string, canvas: HTMLCanvasElement }[]} */
  let waiting = [];
  let busy = 0;
  /** @param {HTMLCanvasElement} canvas @param {ImageBitmap | null} bitmap */
  const paint = (canvas, bitmap) => {
    if (!bitmap) return; // Its place stays empty.
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
  };
  const work = async () => {
    if (busy >= AT_ONCE) return;
    const next = waiting.shift();
    if (!next) return;
    const { key, canvas } = next;
    if (canvas.dataset.key !== key || !canvas.isConnected) { void work(); return; }
    busy += 1;
    try {
      if (!known.has(key)) known.set(key, await host.picture('films/frame', { ...JSON.parse(key), edge: SMALL }));
    } catch { known.set(key, null); }
    for (const [old, bitmap] of known) { if (known.size <= KEPT) break; bitmap?.close(); known.delete(old); }
    if (canvas.dataset.key === key) paint(canvas, known.get(key) || null);
    busy -= 1;
    void work();
  };
  /** @param {HTMLCanvasElement} canvas @param {string} file @param {number} at */
  return (canvas, file, at) => {
    const key = JSON.stringify({ file, at: Math.round(at * 1000) });
    if (canvas.dataset.key === key) return;
    canvas.dataset.key = key;
    const ready = known.get(key);
    if (ready) { paint(canvas, ready); return; }
    waiting = [...waiting.filter(item => item.canvas !== canvas), { key, canvas }];
    void work();
  };
}

/**
 * ``seek`` shows a time of the chosen video, ``choose`` another part. ``trim`` moves its beginning or end.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ source: (ref: string) => Source | undefined, name: (ref: string) => string, seek: (at: number) => void, choose: (index: number) => void, trim: (side: 'from' | 'to', at: number) => void, stepOf: (repeated: boolean) => number }} options
 */
export function createTimeline(host, { source, name, seek, choose, trim, stepOf }) {
  const { h } = host;
  const picture = createPictures(host);
  /** @type {Part | undefined} */
  let part;
  let seconds = 1;
  let position = 0;

  const canvases = Array.from({ length: PICTURES }, () => h('canvas', { class: 'private', width: 1, height: 1 }));
  /** @param {string} label @param {string} className */
  const slider = (label, className) => h('div', { class: className, role: 'slider', tabIndex: 0, 'aria-label': label, 'aria-valuemin': 0 });
  const handles = { from: slider(t('Beginning of this part'), 'ed-handle from'), to: slider(t('End of this part'), 'ed-handle to') };
  const head = slider(t('Position in the video'), 'ed-head-mark');
  const outside = { from: h('div', { class: 'ed-outside from' }), to: h('div', { class: 'ed-outside to' }) };
  const track = h('div', { class: 'ed-track' }, h('div', { class: 'ed-pictures' }, canvases), outside.from, outside.to, handles.from, handles.to, head);
  const bar = h('div', { class: 'ed-trim' }, track);
  const row = h('div', { class: 'ed-parts', role: 'group', 'aria-label': t('Parts') });

  /** @param {HTMLElement} item @param {number} at */
  const tell = (item, at) => { item.setAttribute('aria-valuemax', seconds.toFixed(1)); item.setAttribute('aria-valuenow', at.toFixed(1)); item.setAttribute('aria-valuetext', t`${timeText(at)} of ${timeText(seconds)}`); };
  const draw = () => {
    if (!part) return;
    const [from, to] = [part.from, part.to].map(at => `${(at / seconds) * 100}%`);
    handles.from.style.left = from;
    handles.to.style.left = to;
    outside.from.style.width = from;
    outside.to.style.left = to;
    tell(handles.from, part.from);
    tell(handles.to, part.to);
    head.style.left = `${(clamp(position, 0, seconds) / seconds) * 100}%`;
    tell(head, position);
  };
  /** @param {PointerEvent} event */
  const timeAt = event => { const box = track.getBoundingClientRect(); return ((event.clientX - box.left) / box.width) * seconds; };

  // Fingers and mouse: a handle moves its end, everything else moves the position.
  track.addEventListener('pointerdown', event => {
    if (event.button || !part) return;
    event.preventDefault();
    const side = event.target === handles.from ? 'from' : event.target === handles.to ? 'to' : null;
    const off = side ? part[side] - timeAt(event) : 0;
    const go = (/** @type {PointerEvent} */ now) => { const at = timeAt(now) + off; if (side) trim(side, at); else seek(at); };
    (side ? handles[side] : head).focus({ preventScroll: true });
    track.setPointerCapture(event.pointerId);
    if (!side) go(event);
    track.addEventListener('pointermove', go);
    track.addEventListener('lostpointercapture', () => track.removeEventListener('pointermove', go), { once: true });
  });
  for (const [item, change] of /** @type {[HTMLElement, (step: number) => void][]} */ ([
    [handles.from, step => { if (part) trim('from', part.from + step); }],
    [handles.to, step => { if (part) trim('to', part.to + step); }],
    [head, step => seek(position + step)],
  ])) {
    host.onAction(item, ({ action, repeated }) => {
      // Left and right move the handle, so a press goes on to the next one.
      if (action === 'confirm') { const all = /** @type {HTMLElement[]} */ ([handles.from, handles.to, head]); host.focusElement(all[(all.indexOf(item) + 1) % all.length]); return true; }
      if (action !== 'left' && action !== 'right') return false;
      change(stepOf(repeated) * (action === 'left' ? -1 : 1));
      return true;
    });
  }

  host.showPrompts(bar, [[['south'], t('Next handle')], [['east'], t('Back')], [['l1', 'r1'], t('Next cut')], [['l2', 'r2'], t('Go back or forward')], [['west'], t('Before')], [['north'], t('Undo')]]);

  /** @type {{ button: HTMLButtonElement, canvas: HTMLCanvasElement, time: HTMLElement }[]} */
  let tiles = [];
  /** @param {number} count */
  const setTiles = count => {
    while (tiles.length > count) tiles.pop()?.button.remove();
    while (tiles.length < count) {
      const index = tiles.length;
      const canvas = h('canvas', { class: 'private', width: 1, height: 1 });
      const time = h('span', { class: 'small' });
      const button = h('button', { type: 'button', class: 'ed-part', on: { click: () => choose(index) } }, h('span', { class: 'ed-part-picture' }, canvas), time);
      tiles.push({ button, canvas, time });
      row.append(button);
    }
  };

  return {
    bar, row,
    /** @param {Part[]} parts @param {Spot} spot */
    update: (parts, spot) => {
      part = parts[spot.index];
      if (!part) return;
      const changed = part.ref;
      seconds = source(changed)?.seconds || 1;
      position = spot.at;
      canvases.forEach((canvas, index) => picture(canvas, changed, ((index + 0.5) / PICTURES) * seconds));
      row.hidden = parts.length < 2;
      setTiles(parts.length);
      parts.forEach((item, index) => {
        const { button, canvas, time } = tiles[index];
        button.setAttribute('aria-pressed', String(index === spot.index));
        button.setAttribute('aria-label', t`Part ${index + 1}: ${name(item.ref)}, ${timeText(lengthOf(item))}`);
        time.textContent = timeText(lengthOf(item));
        if (!row.hidden) picture(canvas, item.ref, Math.round(item.from * 2) / 2);
      });
      draw();
    },
    /** Only the position has changed. @param {number} at */
    move: at => { position = at; draw(); },
    /** Scroll the row of parts, never the page. @param {number} index @param {boolean} [focus] */
    reveal: (index, focus = false) => {
      const button = tiles[index]?.button;
      if (!button) return;
      if (focus) button.focus({ preventScroll: true });
      row.scrollTo({ left: button.offsetLeft - (row.clientWidth - button.offsetWidth) / 2 });
    },
  };
}
