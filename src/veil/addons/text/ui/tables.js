/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads and writes tables with commas, semicolons or tabs, and shows data of every kind as a table.

import { LOCALE, t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { Num, Stamp, writeJson, writer } from './values.js';

/** @typedef {import('./values.js').Value} Value */

const NUMBER = /^-?(?:0|[1-9]\d{0,14})(?:\.\d{1,15})?$/;
const MOST_COLUMNS = 1000;

/** The sign between the columns: what the first lines have most often outside of quotes. @param {string} text */
export function separator(text) {
  const head = text.slice(0, 5000).replace(/"(?:[^"]|"")*"/g, '').split('\n').slice(0, 5).join('\n');
  const counts = [',', ';', '\t'].map(sign => ({ sign, count: head.split(sign).length }));
  return counts.reduce((best, item) => (item.count > best.count ? item : best)).sign;
}

/** @param {string} text @param {string} [sign] @returns {string[][]} */
export function readRows(text, sign = separator(text)) {
  if (text[0] === '\ufeff') text = text.slice(1);
  /** @type {string[][]} */
  const rows = [];
  let row = /** @type {string[]} */ ([]);
  let at = 0;
  let line = 1;
  const wide = () => { if (row.length > MOST_COLUMNS) throw new TextProblem(t`A table can have up to ${MOST_COLUMNS.toLocaleString(LOCALE)} columns here.`); };
  while (at <= text.length) {
    if (text[at] === '"') {
      const from = line;
      let cell = '';
      at += 1;
      for (;;) {
        const end = text.indexOf('"', at);
        if (end < 0) throw new TextProblem(t`A quote is not closed. It begins in line ${from}.`);
        const part = text.slice(at, end);
        cell += part;
        for (let next = part.indexOf('\n'); next >= 0; next = part.indexOf('\n', next + 1)) line += 1;
        at = end + 1;
        if (text[at] !== '"') break;
        cell += '"';
        at += 1;
      }
      row.push(cell);
      if (at < text.length && text[at] !== sign && text[at] !== '\n') throw new TextProblem(t`There is something after a closed quote in line ${line}.`);
    } else {
      let end = at;
      while (end < text.length && text[end] !== sign && text[end] !== '\n') end += 1;
      row.push(text.slice(at, end));
      at = end;
    }
    wide();
    if (text[at] === sign && at < text.length) { at += 1; continue; }
    if (row.length > 1 || row[0] !== '') rows.push(row); // Empty lines are no rows.
    row = [];
    line += 1;
    at += 1;
  }
  return rows;
}

/** @param {string} text @param {{ names: boolean, numbers: boolean, sign?: string }} options @returns {Value} */
export function readTable(text, { names, numbers, sign }) {
  const rows = readRows(text, sign);
  if (!rows.length) throw new TextProblem(t('There is no table yet.'));
  const cell = (/** @type {string} */ value) => (numbers && NUMBER.test(value) ? new Num(value) : value);
  if (!names) return rows.map(row => row.map(cell));
  /** @type {string[]} */
  const head = [];
  const known = new Set();
  for (const [index, name] of rows[0].entries()) {
    let unique = name.trim() || t`column ${index + 1}`;
    for (let number = 2; known.has(unique); number += 1) unique = `${name.trim() || t`column ${index + 1}`} ${number}`;
    known.add(unique);
    head.push(unique);
  }
  return rows.slice(1).map((row, index) => {
    if (row.length > head.length) throw new TextProblem(t`Row ${index + 2} has more columns than the first line has names.`);
    return new Map(head.map((name, at) => /** @type {[string, any]} */ ([name, cell(row[at] ?? '')])));
  });
}

/** What a cell shows. @param {Value | undefined} value */
const cellText = value => (value === null || value === undefined ? '' : typeof value === 'string' ? value : value instanceof Num || value instanceof Stamp ? value.text : typeof value === 'boolean' ? String(value) : writeJson(value, ''));

/** Any data as rows and columns. @param {Value} value @returns {{ head: string[] | null, rows: string[][] }} */
export function asTable(value) {
  if (value instanceof Map) {
    // A single list under a name is what people mean by a table.
    const [only] = value.size === 1 ? value.values() : [];
    if (Array.isArray(only) && only.length && only.every(item => item instanceof Map)) return asTable(only);
    return { head: ['name', 'value'], rows: [...value].map(([name, item]) => [name, cellText(item)]) };
  }
  if (!Array.isArray(value)) return { head: null, rows: [[cellText(value)]] };
  if (value.length && value.every(item => item instanceof Map)) {
    /** @type {Set<string>} */
    const head = new Set();
    for (const item of value) for (const name of /** @type {Map<string, any>} */ (item).keys()) head.add(name);
    if (head.size > MOST_COLUMNS) throw new TextProblem(t`A table can have up to ${MOST_COLUMNS.toLocaleString(LOCALE)} columns here.`);
    return { head: [...head], rows: value.map(item => [...head].map(name => cellText(/** @type {Map<string, any>} */ (item).get(name)))) };
  }
  return { head: null, rows: value.map(item => (Array.isArray(item) ? item.map(cellText) : [cellText(item)])) };
}

/** @param {Value} value @param {string} sign */
export function writeTable(value, sign) {
  const { head, rows } = asTable(value);
  const out = writer();
  const cell = (/** @type {string} */ text) => (text.includes(sign) || /["\n\r]|^\s|\s$/.test(text) ? `"${text.replace(/"/g, '""')}"` : text);
  for (const row of head ? [head, ...rows] : rows) out.put(`${row.length === 1 && row[0] === '' ? '""' : row.map(cell).join(sign)}\n`);
  return out.text();
}
