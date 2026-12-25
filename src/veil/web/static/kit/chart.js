/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small charts without a library. Each one has one kind of thing to show, says what is under the finger, the mouse or the
// focus, and has a table with the same numbers.

import { onAction } from '../input/actions.js';
import { fill, h, svg } from './dom.js';
import { t } from './i18n.js';

/** @typedef {{ name: string, value: number | null, text: string }} Mark ``name`` is what stands below it, ``text`` the value for people. */

const TALL = 9; // Letters.
const LOW = 3;
const GAP = 2;
const ROUND = 4;

const letter = () => parseFloat(getComputedStyle(document.documentElement).fontSize);

/** The numbers of a chart for people who would rather read them. @param {string} first @param {string} second @param {Mark[]} marks */
export const tableOf = (first, second, marks) => h('details', { class: 'chart-table' }, h('summary', {}, t('Show as a table')),
  h('div', { class: 'chart-scroll' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, first), h('th', { scope: 'col' }, second))),
    h('tbody', {}, marks.map(mark => h('tr', {}, h('th', { scope: 'row' }, mark.name), h('td', {}, mark.value === null ? '–' : mark.text)))))));

/**
 * The part that columns and lines share: a drawing that follows its width, and a label for what somebody points at.
 * @param {{ label: string, tall: number, draw: (room: { width: number, height: number }) => Element[], marks: () => Mark[], at: (part: number) => number, middle: (index: number) => number }} options
 */
function plot({ label, tall, draw, marks, at, middle }) {
  const drawing = svg('svg', { class: 'chart-drawing', 'aria-hidden': 'true' });
  const tip = h('div', { class: 'chart-tip', hidden: true, role: 'status' });
  const line = h('span', { class: 'chart-line', hidden: true, 'aria-hidden': 'true' });
  const element = h('div', { class: 'chart-plot', tabIndex: 0, role: 'group', 'aria-label': t`${label}. Left and right read the values.` }, drawing, line, tip);
  let shown = -1;
  const show = (/** @type {number} */ index) => {
    const mark = marks()[index];
    shown = mark ? index : -1;
    tip.hidden = line.hidden = !mark;
    if (!mark) return;
    fill(tip, h('strong', {}, mark.value === null ? t('Nothing') : mark.text), h('span', { class: 'soft' }, mark.name));
    const x = middle(index) * element.clientWidth;
    line.style.translate = `${x}px 0`;
    tip.style.translate = `${Math.max(0, Math.min(element.clientWidth - tip.offsetWidth, x - tip.offsetWidth / 2))}px 0`;
  };
  const redraw = () => {
    const width = element.clientWidth;
    if (!width) return;
    const height = Math.round(tall * letter());
    drawing.setAttribute('viewBox', `0 0 ${width} ${height}`);
    drawing.setAttribute('width', String(width));
    drawing.setAttribute('height', String(height));
    drawing.replaceChildren(...draw({ width, height }));
    if (shown >= 0) show(shown);
  };
  new ResizeObserver(redraw).observe(element);
  /** @param {PointerEvent} event */
  const point = event => { const box = element.getBoundingClientRect(); show(at((event.clientX - box.left) / box.width)); };
  element.addEventListener('pointermove', point);
  element.addEventListener('pointerdown', point);
  element.addEventListener('pointerleave', () => { if (document.activeElement !== element) show(-1); });
  element.addEventListener('focus', () => { if (shown < 0) show(marks().length - 1); });
  element.addEventListener('blur', () => show(-1));
  onAction(element, ({ action }) => {
    const step = action === 'left' ? -1 : action === 'right' ? 1 : 0;
    if (!step || !marks()[shown + step]) return false; // At the end, the focus goes on.
    show(shown + step);
    return true;
  });
  return { element, redraw };
}

/**
 * Columns over time. With ``most``, they are measured by it, otherwise by the highest one.
 * @param {{ label: string, marks: Mark[], names: [string, string], most?: number | null, scale: (value: number) => string }} options ``names`` are the heads of the table
 */
export function columnChart({ label, marks, names, most, scale }) {
  const top = most || Math.max(1, ...marks.map(mark => mark.value || 0));
  const { element } = plot({
    label, tall: TALL, marks: () => marks, middle: index => (index + 0.5) / marks.length,
    at: part => Math.max(0, Math.min(marks.length - 1, Math.floor(part * marks.length))),
    draw: ({ width, height }) => {
      const each = width / marks.length;
      const wide = Math.max(1, Math.min(each - GAP, 2 * letter()));
      return [svg('line', { class: 'chart-grid', x1: '0', x2: String(width), y1: '0.5', y2: '0.5' }),
        ...marks.flatMap((mark, index) => {
          if (!mark.value) return [];
          const tall = Math.max(2, (Math.min(mark.value, top) / top) * (height - 1));
          const round = Math.min(ROUND, wide / 2, tall);
          const [left, over] = [(index + 0.5) * each - wide / 2, height - tall];
          return [svg('path', { class: 'chart-mark', d: `M${left} ${height}V${over + round}Q${left} ${over} ${left + round} ${over}H${left + wide - round}Q${left + wide} ${over} ${left + wide} ${over + round}V${height}Z` })];
        }),
        svg('line', { class: 'chart-base', x1: '0', x2: String(width), y1: String(height - 0.5), y2: String(height - 0.5) })];
    },
  });
  return h('figure', { class: 'chart' }, h('figcaption', { class: 'row row-apart' }, h('span', {}, label), h('span', { class: 'soft small' }, scale(top))), element,
    h('div', { class: 'row row-apart soft small', 'aria-hidden': 'true' }, h('span', {}, marks[0]?.name), h('span', {}, marks.at(-1)?.name)), tableOf(...names, marks));
}

/**
 * Bars next to their names. The names and values are texts, so this is its own table.
 * @param {{ label: string, rows: { name: string, text: string, part: number, note?: string, sign?: Element, href?: string }[] }} options ``part`` is from 0 to 1
 */
export function barList({ label, rows }) {
  return h('ul', { class: 'bars', 'aria-label': label }, rows.map(({ name, text, part, note, sign, href }) => {
    const bar = h('span', {});
    bar.style.setProperty('--part', String(Math.max(0, Math.min(1, part))));
    const inside = [h('span', { class: 'bars-head' }, sign, h('span', { class: 'grow' }, name), h('strong', {}, text)), h('span', { class: 'bars-track', 'aria-hidden': 'true' }, bar), note && h('span', { class: 'soft small' }, note)];
    return h('li', {}, href ? h('a', { href }, inside) : inside);
  }));
}

/**
 * One number that changes while somebody looks, with a line of the last moments.
 * @param {{ label: string, most?: number, points: number }} options without ``most``, the highest value reaches the top
 */
export function liveLine({ label, most, points }) {
  /** @type {Mark[]} */
  let marks = [];
  const now = h('strong', { class: 'chart-now' }, '–');
  const note = h('span', { class: 'soft small' });
  const place = (/** @type {number} */ index) => (points - marks.length + index + 0.5) / points;
  const { element, redraw } = plot({
    label, tall: LOW, marks: () => marks, middle: place,
    at: part => Math.max(0, Math.min(marks.length - 1, Math.floor(part * points) - points + marks.length)),
    draw: ({ width, height }) => {
      const values = marks.map(mark => mark.value ?? 0);
      const top = most || Math.max(1, ...values) * 1.15;
      const spots = values.map((value, index) => `${place(index) * width} ${height - 1 - (Math.min(value, top) / top) * (height - ROUND)}`);
      const base = svg('line', { class: 'chart-base', x1: '0', x2: String(width), y1: String(height - 0.5), y2: String(height - 0.5) });
      if (spots.length < 2) return [base];
      return [svg('path', { class: 'chart-wash', d: `M${place(0) * width} ${height}L${spots.join('L')}L${place(spots.length - 1) * width} ${height}Z` }), svg('path', { class: 'chart-stroke', d: `M${spots.join('L')}` }), base];
    },
  });
  return {
    element: h('figure', { class: 'chart live' }, h('figcaption', {}, h('span', { class: 'small' }, label), now, note), element),
    /** @param {Mark} mark @param {string} [more] */
    push: (mark, more = '') => {
      marks = [...marks, mark].slice(-points);
      now.textContent = mark.value === null ? t('Not known') : mark.text;
      note.textContent = more;
      redraw();
    },
    label, marks: () => marks,
  };
}
