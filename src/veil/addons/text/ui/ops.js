/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything that changes a text by itself, with the choices it needs. A recipe is a list of these.

import { CONVERSIONS, MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';
import { MAX_PATTERN, replaceAll } from './find.js';
import { clean, OPTIONAL } from './hidden.js';
import { filtered, join, numbered, repeated, shuffled, split, surround, unnumbered, unwrapped, wrapped } from './lines.js';
import { extractQuick, QUICK } from './patterns.js';
import { ACTIONS } from './tidy.js';

/**
 * @typedef {string | number | boolean} Option
 * @typedef {{ name: string, label: string, value: Option, help?: string, min?: number, max?: number, options?: [string, string][] }} Field
 * @typedef {{ name: string, group: string, fields?: Field[], run: (text: string, options: any) => string }} Op
 * @typedef {{ do: string, with?: Record<string, Option> }} Step
 */

export const MAX_STEPS = 20;
export const MAX_OPTION = 1000;

/** @param {string} group @param {Record<string, (text: string) => string>} all @param {[string, string][]} names @returns {[string, Op][]} */
const plain = (group, all, names) => names.map(([id, name]) => [id, { name, group, run: all[id] }]);
/** @type {Field} */
const EMPTY = { name: 'empty', label: 'Empty lines too', value: false };

/** @type {Record<string, Op>} */
export const OPS = Object.fromEntries(/** @type {[string, Op][]} */ ([
  ['hidden', { name: 'Remove hidden characters', group: 'Clean up', run: text => clean(text, OPTIONAL).text }],
  ...plain('Clean up', ACTIONS, [['trim', 'Trim every line'], ['spaces', 'Single spaces'], ['empty', 'Remove empty lines'], ['twice', 'Remove repeated lines'], ['tags', 'Remove HTML'], ['straight', 'Straight quotes'], ['curly', 'Curly quotes']]),
  ['replace', { name: 'Find and replace', group: 'Clean up', run: (text, options) => replaceAll(text, { words: false, ...options }).text, fields: [
    { name: 'find', label: 'Find', value: '' }, { name: 'replace', label: 'Replace with', value: '' },
    { name: 'exact', label: 'Same capital letters', value: false }, { name: 'pattern', label: 'Pattern', value: false, help: 'A regular expression, for people who know them.' }] }],
  ['surround', { name: 'Add a beginning or an end', group: 'Lines', run: surround, fields: [
    { name: 'before', label: 'Before every line', value: '' }, { name: 'after', label: 'After every line', value: '' }, EMPTY] }],
  ['number', { name: 'Number the lines', group: 'Lines', run: numbered, fields: [
    { name: 'start', label: 'Begin with', value: 1, min: 0, max: 1_000_000 }, { name: 'after', label: 'After the number', value: '. ' }, EMPTY] }],
  ['unnumber', { name: 'Remove numbers and list signs', group: 'Lines', run: unnumbered }],
  ['wrap', { name: 'Break long lines', group: 'Lines', run: (text, { columns }) => wrapped(text, columns), fields: [{ name: 'columns', label: 'Characters in a line', value: 80, min: 10, max: 1000 }] }],
  ['unwrap', { name: 'Join broken lines', group: 'Lines', run: unwrapped }],
  ['filter', { name: 'Keep or remove lines', group: 'Lines', run: filtered, fields: [
    { name: 'find', label: 'Lines with', value: '' }, { name: 'how', label: 'What to do with them', value: 'keep', options: [['keep', 'Keep only these'], ['remove', 'Remove these']] },
    { name: 'exact', label: 'Same capital letters', value: false }, { name: 'pattern', label: 'Pattern', value: false, help: 'A regular expression, for people who know them.' }] }],
  ['split', { name: 'Split into lines', group: 'Lines', run: split, fields: [
    { name: 'at', label: 'Split at', value: ',', help: '\\t is a tab.' }, { name: 'trim', label: 'Without spaces around', value: true }] }],
  ['join', { name: 'Join all lines', group: 'Lines', run: join, fields: [{ name: 'between', label: 'Between the lines', value: ', ', help: '\\t is a tab, and \\n a new line.' }, EMPTY] }],
  ['shuffle', { name: 'Mix the lines', group: 'Lines', run: shuffled }],
  ['repeated', { name: 'List repeated lines', group: 'Lines', run: repeated }],
  ...plain('Sort the lines', ACTIONS, [['a-z', 'A to Z'], ['z-a', 'Z to A'], ['natural', 'By number'], ['length', 'By length']]),
  ...QUICK.map(({ id, name }) => /** @type {[string, Op]} */ ([`list-${id}`, { name, group: 'Find and list', run: (text, { once }) => extractQuick(text, id, once), fields: [{ name: 'once', label: 'Everything only once', value: true }] }])),
  ...plain('Letters', ACTIONS, [['lower', 'all small'], ['upper', 'ALL CAPITALS'], ['sentence', 'Like in a sentence'], ['title', 'Every Word Capital'], ['camel', 'camelCase'], ['snake', 'snake_case'], ['kebab', 'kebab-case'], ['slug', 'web-address']]),
  ...plain('Convert', CONVERSIONS, [['base64', 'Text to Base64'], ['from-base64', 'Base64 to text'], ['address', 'Encode for web addresses'], ['from-address', 'Decode web addresses'], ['html', 'Write as HTML signs'], ['from-html', 'Read HTML signs'], ['json', 'Tidy up JSON'], ['json-short', 'Shorten JSON']]),
]));

/** The choices of a step: what somebody chose, as far as it fits, and the usual ones for the rest. @param {Step} step @returns {Record<string, Option>} */
export const optionsOf = step => Object.fromEntries((OPS[step.do].fields || []).map(({ name, value, min, max, options }) => {
  const given = step.with && Object.hasOwn(step.with, name) ? step.with[name] : value;
  if (typeof given !== typeof value) return [name, value];
  if (typeof given === 'number') return [name, Number.isFinite(given) ? Math.min(max ?? Infinity, Math.max(min ?? -Infinity, Math.round(given))) : value];
  if (options) return [name, options.some(([key]) => key === given) ? given : value];
  return [name, typeof given === 'string' ? given.slice(0, MAX_PATTERN) : given];
}));

/** Whether Veil knows every step. One from a newer version may be missing. @param {Step[]} steps */
export const isKnown = steps => steps.every(step => Object.hasOwn(OPS, step.do));

/** Do one step after the other. @param {string} text @param {Step[]} steps */
export function apply(text, steps) {
  if (!isKnown(steps) || steps.length > MAX_STEPS) throw new TextProblem('Veil does not know a step of this recipe.');
  for (const [index, step] of steps.entries()) {
    try { text = OPS[step.do].run(text, optionsOf(step)); } catch (error) {
      if (error instanceof TextProblem && steps.length > 1) throw new TextProblem(`Step ${index + 1}, “${OPS[step.do].name}”: ${error.message}`);
      throw error;
    }
    if (text.length > MAX_TEXT) throw new TextProblem(TOO_LONG);
  }
  return { text };
}
