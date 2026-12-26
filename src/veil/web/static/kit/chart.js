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
export const tableOf = (first, second, marks) => numbersOf([first, second], marks.map(mark => [mark.name, mark.value === null ? '–' : mark.text]));

/** @param {string[]} heads @param {string[][]} rows */
const numbersOf = (heads, rows) => h('details', { class: 'chart-table' }, h('summary', {}, t('Show as a table')),
  h('div', { class: 'chart-scroll' }, h('table', {}, h('thead', {}, h('tr', {}, heads.map(head => h('th', { scope: 'col' }, head)))),
    h('tbody', {}, rows.map(([name, ...cells]) => h('tr', {}, h('th', { scope: 'row' }, name), cells.map(cell => h('td', {}, cell))))))));

/** What a colour or a line means. @param {[string, string][]} parts class and name */
const legend = parts => h('div', { class: 'chart-legend' }, parts.map(([kind, name]) => h('span', {}, h('span', { class: `chart-key ${kind}`, 'aria-hidden': 'true' }), name)));

/** @param {number} left @param {number} wide @param {number} tall @param {number} height @param {string} kind */
function column(left, wide, tall, height, kind) {
  const round = Math.min(ROUND, wide / 2, tall);
  const over = height - tall;
  return svg('path', { class: kind, d: `M${left} ${height}V${over + round}Q${left} ${over} ${left + round} ${over}H${left + wide - round}Q${left + wide} ${over} ${left + wide} ${over + round}V${height}Z` });
}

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
          return [column((index + 0.5) * each - wide / 2, wide, tall, height, 'chart-mark')];
        }),
        svg('line', { class: 'chart-base', x1: '0', x2: String(width), y1: String(height - 0.5), y2: String(height - 0.5) })];
    },
  });
  return h('figure', { class: 'chart' }, h('figcaption', { class: 'row row-apart' }, h('span', {}, label), h('span', { class: 'soft small' }, scale(top))), element,
    h('div', { class: 'row row-apart soft small', 'aria-hidden': 'true' }, h('span', {}, marks[0]?.name), h('span', {}, marks.at(-1)?.name)), tableOf(...names, marks));
}

/**
 * Two columns for each moment, such as what came in and what went out.
 * @param {{ label: string, series: [string, string], marks: { name: string, values: [number, number], texts: [string, string] }[], head: string, scale: (value: number) => string }} options
 */
export function pairChart({ label, series, marks, head, scale }) {
  const top = Math.max(1, ...marks.flatMap(mark => mark.values));
  const said = marks.map(({ name, texts }) => ({ name, value: 1, text: texts.map((text, index) => `${series[index]}: ${text}`).join(' · ') }));
  const { element } = plot({
    label, tall: TALL, marks: () => said, middle: index => (index + 0.5) / marks.length,
    at: part => Math.max(0, Math.min(marks.length - 1, Math.floor(part * marks.length))),
    draw: ({ width, height }) => {
      const each = width / marks.length;
      const wide = Math.max(1, Math.min(each / 2 - 2 * GAP, 1.25 * letter()));
      return [svg('line', { class: 'chart-grid', x1: '0', x2: String(width), y1: '0.5', y2: '0.5' }),
        ...marks.flatMap(({ values }, index) => values.flatMap((value, one) => (value ? [column((index + 0.5) * each + (one ? GAP / 2 : -GAP / 2 - wide), wide, Math.max(2, (value / top) * (height - 1)), height, one ? 'chart-second' : 'chart-first')] : []))),
        svg('line', { class: 'chart-base', x1: '0', x2: String(width), y1: String(height - 0.5), y2: String(height - 0.5) })];
    },
  });
  return h('figure', { class: 'chart' }, h('figcaption', { class: 'row row-apart' }, h('span', {}, label), h('span', { class: 'soft small' }, scale(top))), legend([['first', series[0]], ['second', series[1]]]), element,
    h('div', { class: 'row row-apart soft small', 'aria-hidden': 'true' }, h('span', {}, marks[0]?.name), h('span', {}, marks.at(-1)?.name)), numbersOf([head, ...series], marks.map(({ name, texts }) => [name, ...texts])));
}

/**
 * How something changed. The line need not begin at nothing, so the chart says what its top and its bottom are.
 * ``limits`` are the least and the most that a value can be, such as 1 and 5.
 * With ``smooth``, such as an average of seven days, the marks are only dots. ``band`` is a range to stay in.
 * @param {{ label: string, marks: Mark[], names: [string, string], scale: (value: number) => string, smooth?: { name: string, values: (number | null)[], text: (value: number) => string }, band?: { name: string, from: number, to: number }, limits?: [number, number] }} options
 */
export function lineChart({ label, marks, names, scale, smooth, band, limits }) {
  const values = [...marks.map(mark => mark.value), ...(smooth?.values || [])].filter(value => value !== null);
  let [low, top] = [Math.min(...values), Math.max(...values)];
  if (band) [low, top] = [Math.min(low, band.from), Math.max(top, band.to)];
  const air = (top - low) * 0.08 || Math.abs(top) * 0.05 || 1;
  // An amount that never fell below nothing is not drawn as if it did.
  [low, top] = [low >= 0 ? Math.max(0, low - air) : low - air, top + air];
  if (limits) [low, top] = [Math.max(limits[0], low), Math.min(limits[1], top)];
  if (low === top) [low, top] = [low - 1, top + 1];
  const said = marks.map((mark, index) => {
    const average = smooth?.values[index];
    return { ...mark, text: smooth && typeof average === 'number' ? `${mark.value === null ? '–' : mark.text} · ${smooth.name}: ${smooth.text(average)}` : mark.text, value: mark.value ?? average ?? null };
  });
  const { element } = plot({
    label, tall: TALL, marks: () => said, middle: index => (index + 0.5) / marks.length,
    at: part => Math.max(0, Math.min(marks.length - 1, Math.floor(part * marks.length))),
    draw: ({ width, height }) => {
      const at = (/** @type {number} */ index) => ((index + 0.5) / marks.length) * width;
      const up = (/** @type {number} */ value) => height - ((value - low) / (top - low)) * height;
      const line = (/** @type {(number | null)[]} */ list) => list.flatMap((value, index) => (value === null ? [] : [`${at(index)} ${up(value)}`]));
      const spots = line(smooth ? smooth.values : marks.map(mark => mark.value));
      const across = (/** @type {number} */ y, /** @type {string} */ kind) => svg('line', { class: kind, x1: '0', x2: String(width), y1: String(y), y2: String(y) });
      const dots = smooth || spots.length === 1 ? marks : [];
      return [...(band ? [svg('rect', { class: 'chart-band', x: '0', width: String(width), y: String(up(band.to)), height: String(Math.max(1, up(band.from) - up(band.to))) })] : []),
        across(0.5, 'chart-grid'), across(height - 0.5, 'chart-grid'), ...(low < 0 && top > 0 ? [across(up(0), 'chart-base')] : []),
        ...dots.flatMap((mark, index) => (mark.value === null ? [] : [svg('circle', { class: 'chart-dot', cx: String(at(index)), cy: String(up(mark.value)), r: '4' })])),
        ...(spots.length > 1 ? [svg('path', { class: 'chart-stroke', d: `M${spots.join('L')}` })] : [])];
    },
  });
  /** @type {[string, string][]} */
  const parts = [...(smooth ? /** @type {[string, string][]} */ ([['dot', names[1]], ['line', smooth.name]]) : []), ...(band ? /** @type {[string, string][]} */ ([['band', band.name]]) : [])];
  return h('figure', { class: 'chart' }, h('figcaption', { class: 'row row-apart' }, h('span', {}, label), h('span', { class: 'soft small' }, scale(top))), parts.length > 0 && legend(parts), element,
    h('div', { class: 'row row-apart soft small', 'aria-hidden': 'true' }, h('span', {}, marks[0]?.name), h('span', {}, t`Below: ${scale(low)}`), h('span', {}, marks.at(-1)?.name)),
    numbersOf(smooth ? [...names, smooth.name] : names, marks.map((mark, index) => { const average = smooth?.values[index]; return [mark.name, mark.value === null ? '–' : mark.text, ...(smooth ? [typeof average === 'number' ? smooth.text(average) : '–'] : [])]; })));
}

/**
 * Bars next to their names. The names and values are texts, so this is its own table.
 * @param {{ label: string, rows: { name: string, text: string, part: number, note?: string, sign?: Element, href?: string, over?: boolean }[] }} options ``part`` is from 0 to 1, and ``over`` more than it should be
 */
export function barList({ label, rows }) {
  return h('ul', { class: 'bars', 'aria-label': label }, rows.map(({ name, text, part, note, sign, href, over }) => {
    const bar = h('span', {});
    bar.style.setProperty('--part', String(Math.max(0, Math.min(1, part))));
    const inside = [h('span', { class: 'bars-head' }, sign, h('span', { class: 'grow' }, name), h('strong', {}, text)), h('span', { class: over ? 'bars-track over' : 'bars-track', 'aria-hidden': 'true' }, bar), note && h('span', { class: 'soft small' }, note)];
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
