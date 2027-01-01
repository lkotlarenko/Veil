/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// An arrow on top of a picture: both of its ends and its middle can be moved.

import { t } from '../../kit/i18n.js';
import { createHandles } from './box.js';

/** @typedef {import('./edits.js').Line} Line */

/** @type {Record<string, Record<string, string>>} */
const WAYS = { start: { right: 'all', down: 'all', left: 'all', up: 'all' }, all: { left: 'start', up: 'start', right: 'end', down: 'end' }, end: { left: 'all', up: 'all', right: 'all', down: 'all' } };

/** @param {number} value */
const inside = value => Math.round(Math.min(1, Math.max(0, value)) * 1e5) / 1e5;

/**
 * Move an end, or the whole arrow. It never leaves the picture.
 * @param {Line} line @param {string} part @param {number} dx @param {number} dy @returns {Line}
 */
export function moveLine([x, y, toX, toY], part, dx, dy) {
  if (part === 'start') return [inside(x + dx), inside(y + dy), toX, toY];
  if (part === 'end') return [x, y, inside(toX + dx), inside(toY + dy)];
  const room = (/** @type {number} */ way, /** @type {number} */ a, /** @type {number} */ b) => Math.max(-Math.min(a, b), Math.min(1 - Math.max(a, b), way));
  const [right, down] = [room(dx, x, toX), room(dy, y, toY)];
  return [inside(x + right), inside(y + down), inside(toX + right), inside(toY + down)];
}

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ layer: HTMLElement, moved: (line: Line) => void, taken: () => void }} options
 */
export function createLine(host, { layer, moved, taken }) {
  const { h } = host;
  /** @type {Line} */
  let line = [0, 0, 1, 1];
  const point = (/** @type {string} */ part, /** @type {string} */ name) => h('button', { type: 'button', class: `ed-point ${part}`, 'aria-label': name, data: { part } });
  const [start, surface, end] = [point('start', t('Start of the arrow')), point('all', ''), point('end', t('Tip of the arrow'))];
  const drawing = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  drawing.setAttribute('aria-hidden', 'true');
  const stroke = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  drawing.append(stroke);
  const element = h('div', { class: 'ed-line-area' }, start, surface, end);
  element.prepend(drawing);

  const draw = () => {
    const [x, y, toX, toY] = line;
    for (const [item, left, top] of /** @type {[HTMLElement, number, number][]} */ ([[start, x, y], [surface, (x + toX) / 2, (y + toY) / 2], [end, toX, toY]])) [item.style.left, item.style.top] = [`${left * 100}%`, `${top * 100}%`];
    for (const [name, value] of /** @type {[string, number][]} */ ([['x1', x], ['y1', y], ['x2', toX], ['y2', toY]])) stroke.setAttribute(name, `${value * 100}%`);
  };
  const handles = createHandles(host, { layer, element, parts: [start, surface, end], ways: WAYS, now: () => line, taken, moved: () => moved(line), move: (part, dx, dy, from = line) => { line = moveLine(from, part, dx, dy); draw(); } });

  return {
    element, surface,
    /** What arrives now must not take the arrow out of the hand. @param {Line} next */
    show: next => { if (!handles.dragged()) line = next; draw(); },
    release: handles.release,
  };
}
