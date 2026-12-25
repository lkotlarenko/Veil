/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All frames in a row. Only those near the visible part exist, so thousands are as quick as a few.

import { t } from '../../kit/i18n.js';
import { clamp, secondsText } from './frames.js';
import { paint } from './sheets.js';

/** @typedef {import('./frames.js').Step} Step */

const EXTRA = 3;

/**
 * ``choose`` learns which frame was pressed, and whether everything up to it is meant.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ sheets: ReturnType<typeof import('./sheets.js').createSheets>, choose: (place: number, upTo: boolean) => void, go: (place: number) => void }} options
 */
export function createReel(host, { sheets, choose, go }) {
  const { h } = host;
  const long = h('div', { class: 'ed-reel-long' });
  const element = h('div', { class: 'ed-reel', role: 'group', 'aria-label': t('Frames') }, long);
  /** @type {Map<number, { button: HTMLButtonElement, canvas: HTMLCanvasElement, number: HTMLElement, time: HTMLElement, drawn: string }>} */
  const cells = new Map();
  /** @type {Step[]} */
  let steps = [];
  let at = 0;
  /** @type {Set<number>} */
  let chosen = new Set();
  let several = false;
  let width = 0;
  let frame = 0;

  /** @param {number} place */
  const cell = place => {
    const canvas = h('canvas', { class: 'private', width: 1, height: 1 });
    const [number, time] = [h('span', { class: 'small' }), h('span', { class: 'small soft' })];
    const button = h('button', { type: 'button', class: 'ed-cell-frame', on: { click: (/** @type {MouseEvent} */ event) => choose(place, event.shiftKey) } }, h('span', { class: 'ed-cell-picture' }, canvas), h('span', { class: 'ed-cell-text' }, number, time));
    button.style.insetInlineStart = `${place * width}px`;
    const made = { button, canvas, number, time, drawn: '' };
    cells.set(place, made);
    // Next to its neighbours, so that Tab goes through them in their order.
    const after = [...cells.keys()].filter(other => other > place).sort((one, two) => one - two)[0];
    long.insertBefore(button, after === undefined ? null : cells.get(after)?.button || null);
    return made;
  };
  const draw = () => {
    frame = 0;
    if (!element.clientWidth) return;
    width = 4.75 * parseFloat(getComputedStyle(document.documentElement).fontSize);
    long.style.width = `${steps.length * width}px`;
    const first = Math.max(0, Math.floor(element.scrollLeft / width) - EXTRA);
    const last = Math.min(steps.length, Math.ceil((element.scrollLeft + element.clientWidth) / width) + EXTRA);
    for (const [place, { button }] of cells) {
      if (place >= steps.length || ((place < first || place >= last) && button !== document.activeElement)) { button.remove(); cells.delete(place); }
    }
    for (let place = first; place < last; place += 1) if (!cells.has(place)) cell(place);
    for (const [place, item] of cells) {
      const [ref, number, delay] = steps[place];
      item.button.setAttribute('aria-pressed', String(several ? chosen.has(place) : place === at));
      item.button.classList.toggle('now', place === at);
      item.button.setAttribute('aria-label', t`Frame ${place + 1}, ${secondsText(delay)}${several && place === at ? t(', shown') : ''}`);
      item.number.textContent = String(place + 1);
      item.time.textContent = secondsText(delay);
      const key = `${number} ${ref}`;
      if (item.drawn === key) continue;
      item.drawn = key;
      sheets.get(ref, number).then(picture => { if (item.drawn === key) paint(item.canvas, picture); }, () => { if (item.drawn === key) item.drawn = ''; });
    }
  };
  const later = () => { frame ||= requestAnimationFrame(draw); };
  element.addEventListener('scroll', later, { passive: true });
  new ResizeObserver(later).observe(element);
  /** Scroll the row only, never the page. @param {number} place @param {boolean} [focus] */
  const reveal = (place, focus = false) => {
    if (!element.clientWidth) return;
    if (!width) draw();
    const left = place * width;
    if (left < element.scrollLeft || left + width > element.scrollLeft + element.clientWidth) element.scrollLeft = left - (element.clientWidth - width) / 2;
    if (focus) { draw(); (cells.get(place) || cell(place)).button.focus({ preventScroll: true }); draw(); }
  };
  host.onAction(element, ({ action }) => {
    if (action !== 'left' && action !== 'right') return false;
    const now = [...cells].find(([, { button }]) => button === document.activeElement)?.[0];
    if (now === undefined) return false;
    const next = clamp(now + (action === 'left' ? -1 : 1), 0, steps.length - 1);
    if (next === now) return false;
    reveal(next, true);
    go(next);
    return true;
  });

  return {
    element, reveal,
    /** @param {{ steps: Step[], at: number, chosen: Set<number>, several: boolean }} state */
    update: state => { ({ steps, at, chosen, several } = state); later(); },
    holds: () => element.contains(document.activeElement),
  };
}
