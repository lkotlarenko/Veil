/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Turns data from one way of writing it into another one, and shows it as a table.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { asTable, readTable, separator, writeTable } from './tables.js';
import { readToml, writeToml } from './toml.js';
import { readJson, writeJson } from './values.js';
import { readYaml, writeYaml } from './yaml.js';

/** @typedef {import('./values.js').Value} Value */
/** @typedef {{ from: string, to: string, names: boolean, numbers: boolean }} Wish */

/** @type {[string, string][]} */
export const FORMATS = [['json', 'JSON'], ['yaml', 'YAML'], ['toml', 'TOML'], ['csv', 'CSV'], ['tsv', 'TSV']];
const SHOWN_ROWS = 50;
const SHOWN_COLUMNS = 20;
const SHOWN_TEXT = 200;

/** @param {string} text */
export function guess(text) {
  const lines = text.split('\n', 400).map(line => line.trimEnd()).filter(line => line.trim() && !/^\s*(?:#|---$)/.test(line));
  const first = lines[0]?.trim() || '';
  if (/^(?:\{|\[(?!\[?[\w."' -]+\]\]?$))/.test(first)) return 'json';
  if (/^\[\[?[\w."' -]+\]\]?$/.test(first) || /^(?:[\w.-]+|"[^"]*")\s*=/.test(first)) return 'toml';
  const sign = separator(text);
  const columns = lines.slice(0, 5).map(line => line.replace(/"(?:[^"]|"")*"/g, '').split(sign).length);
  if (columns[0] > 1 && columns.every(count => count === columns[0]) && !/^(?:- |[^\s:,;]+:\s)/.test(first)) return sign === '\t' ? 'tsv' : 'csv';
  return /^(?:- |-$|[^:]+:(?:\s|$))/.test(first) ? 'yaml' : /^(?:"|-?\d|true$|false$|null$)/.test(first) ? 'json' : 'yaml';
}

/** @param {string} text @param {Wish} wish @returns {{ from: string, value: Value }} */
function read(text, { from, names, numbers }) {
  if (!text.trim()) throw new TextProblem(t('There is no text yet.'));
  const format = from === 'auto' ? guess(text) : from;
  try {
    const value = format === 'json' ? readJson(text) : format === 'yaml' ? readYaml(text) : format === 'toml' ? readToml(text) : readTable(text, { names, numbers, sign: format === 'tsv' ? '\t' : undefined });
    return { from: format, value };
  } catch (error) {
    if (!(error instanceof TextProblem) || from !== 'auto') throw error;
    throw new TextProblem(t`Veil read this as ${format.toUpperCase()}. ${error.message}`);
  }
}

/** @param {string} text @param {Wish} wish */
export function convertData(text, wish) {
  const { from, value } = read(text, wish);
  const { to } = wish;
  return { from, text: to === 'json' ? `${writeJson(value)}\n` : to === 'yaml' ? writeYaml(value) : to === 'toml' ? writeToml(value) : writeTable(value, to === 'tsv' ? '\t' : ',') };
}

/** The first rows of the data. @param {string} text @param {Wish} wish */
export function previewData(text, wish) {
  const { from, value } = read(text, wish);
  const { head, rows } = asTable(value);
  const width = Math.max(head?.length || 0, ...rows.slice(0, SHOWN_ROWS).map(row => row.length));
  const cut = (/** @type {string[]} */ row) => row.slice(0, SHOWN_COLUMNS).map(cell => (cell.length > SHOWN_TEXT ? `${cell.slice(0, SHOWN_TEXT)}\u2026` : cell));
  return { from, head: head && cut(head), rows: rows.slice(0, SHOWN_ROWS).map(cut), count: rows.length, columns: width, more: rows.length > SHOWN_ROWS || width > SHOWN_COLUMNS };
}
