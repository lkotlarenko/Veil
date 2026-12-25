/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Works with the lines of a text: numbers, beginnings and ends, columns, filters, lists, and finding what repeats.

import { t } from '../../kit/i18n.js';
import { MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';
import { expression } from './find.js';
import { below } from './random.js';

/** @typedef {import('./find.js').Search} Search */

/** The last line break is not a line of its own. @param {string} text @param {(lines: string[]) => string[]} step */
export const lines = (text, step) => {
  const end = text.endsWith('\n');
  return step((end ? text.slice(0, -1) : text).split('\n')).join('\n') + (end ? '\n' : '');
};

/** Put pieces together, but never more than fits. @param {Iterable<string>} parts @param {string} [between] */
export function joined(parts, between = '') {
  /** @type {string[]} */
  const all = [];
  let size = 0;
  for (const part of parts) {
    size += part.length + between.length;
    if (size - between.length > MAX_TEXT) throw new TextProblem(TOO_LONG);
    all.push(part);
  }
  return all.join(between);
}

/** What somebody writes for a sign that no key makes. @param {string} text */
export const signs = text => text.replace(/\\([nt\\])/g, (_, sign) => (sign === 'n' ? '\n' : sign === 't' ? '\t' : '\\'));

/** @param {string} text @param {{ before: string, after: string, empty: boolean }} options */
export const surround = (text, { before, after, empty }) => {
  const [start, end] = [signs(before), signs(after)];
  const count = text.split('\n').length;
  if (text.length + count * (start.length + end.length) > MAX_TEXT) throw new TextProblem(TOO_LONG);
  return lines(text, all => all.map(line => (line.trim() || empty ? start + line + end : line)));
};

/** @param {string} text @param {{ start: number, after: string, empty: boolean }} options */
export const numbered = (text, { start, after, empty }) => {
  const sign = signs(after);
  if (text.length + text.split('\n').length * (sign.length + 9) > MAX_TEXT) throw new TextProblem(TOO_LONG);
  let next = start - 1;
  return lines(text, all => {
    const size = String(start + all.length - 1).length;
    return all.map(line => (line.trim() || empty ? `${String(next += 1).padStart(size)}${sign}${line}` : line));
  });
};

/** Take away numbers and signs of a list. @param {string} text */
export const unnumbered = text => lines(text, all => all.map(line => line.replace(/^(\s*)(?:\d{1,9}[.):]|[-*+\u2022\u2013])(?:\s+|$)/, '$1')));

const LISTED = /^\s*(?:[-*+\u2022>#|]|\d{1,9}[.)])(?:\s|$)/;

/** Break lines between words. A longer word keeps a line of its own. @param {string} text @param {number} columns */
export const wrapped = (text, columns) => lines(text, all => all.flatMap(line => {
  if ([...line].length <= columns) return [line];
  const indent = /^\s*/.exec(line.slice(0, columns))?.[0] || '';
  /** @type {string[]} */
  const rows = [];
  let row = '';
  let size = 0;
  for (const word of line.trim().split(/\s+/)) {
    const length = [...word].length;
    if (row && size + 1 + length > columns) { rows.push(row); row = ''; }
    if (row) { row += ` ${word}`; size += 1 + length; } else { row = indent + word; size = indent.length + length; }
  }
  return [...rows, row];
}));

/** Join the lines of every paragraph. Empty lines and lists stay. @param {string} text */
export const unwrapped = text => lines(text, all => {
  /** @type {string[][]} */
  const rows = [];
  let open = false;
  for (const line of all) {
    if (!line.trim()) { rows.push(['']); open = false; } else if (open && !LISTED.test(line)) rows[rows.length - 1].push(line.trim());
    else { rows.push([line.trimEnd()]); open = !/^\s*[#|]/.test(line); }
  }
  return rows.map(row => row.join(' '));
});

/** Keep or remove the lines in which something is. @param {string} text @param {{ find: string, how: string, pattern: boolean, exact: boolean }} options */
export function filtered(text, { find, how, pattern, exact }) {
  if (!find) throw new TextProblem(t('Write what the lines should contain.'));
  const wanted = new RegExp(expression({ find, pattern, exact, words: false, replace: '' }).source, exact ? 'u' : 'iu');
  return lines(text, all => all.filter(line => wanted.test(line) === (how === 'keep')));
}

/** @param {string} text */
export const shuffled = text => lines(text, all => {
  for (let last = all.length - 1; last > 0; last -= 1) { const other = below(last + 1); [all[last], all[other]] = [all[other], all[last]]; }
  return all;
});

/** @param {string} text @param {{ at: string, trim: boolean }} options */
export const split = (text, { at, trim }) => {
  if (!at) throw new TextProblem(t('Write the sign at which the text should be split.'));
  const parts = text.split(signs(at));
  return joined(trim ? parts.map(part => part.trim()).filter(Boolean) : parts, '\n');
};

/** @param {string} text @param {{ between: string, empty: boolean }} options */
export const join = (text, { between, empty }) => {
  const all = (text.endsWith('\n') ? text.slice(0, -1) : text).split('\n');
  return joined(empty ? all : all.filter(line => line.trim()), signs(between));
};

/** Which lines are there more than once, and how often. @param {string} text */
export function repeated(text) {
  /** @type {Map<string, number>} */
  const seen = new Map();
  for (const line of text.split('\n')) if (line.trim()) seen.set(line, (seen.get(line) || 0) + 1);
  return joined([...seen].filter(([, count]) => count > 1).sort((a, b) => b[1] - a[1]).map(([line, count]) => `${count}\u00d7 ${line}`), '\n');
}
