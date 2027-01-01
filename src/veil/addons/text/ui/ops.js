/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything that changes a text by itself, with the choices it needs. A recipe is a list of these.

import { t } from '../../kit/i18n.js';
import { CODES } from './codes.js';
import { CONVERSIONS, MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';
import { MAX_PATTERN, replaceAll } from './find.js';
import { clean, OPTIONAL } from './hidden.js';
import { filtered, join, numbered, repeated, shuffled, split, surround, unnumbered, unwrapped, wrapped } from './lines.js';
import { extractQuick } from './patterns.js';
import { QUICK } from './quick.js';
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
const EMPTY = { name: 'empty', label: t('Empty lines too'), value: false };

/** @type {Field} */
const WAY = { name: 'way', label: t('Direction'), value: 'there', options: [['there', t('Encode')], ['back', t('Decode')]] };

/** @type {Record<string, Op>} */
export const OPS = Object.fromEntries(/** @type {[string, Op][]} */ ([
  ['hidden', { name: t('Remove hidden characters'), group: t('Clean up'), run: text => clean(text, OPTIONAL).text }],
  ...plain(t('Clean up'), ACTIONS, [['trim', t('Trim every line')], ['spaces', t('Single spaces')], ['empty', t('Remove empty lines')], ['twice', t('Remove repeated lines')], ['tags', t('Remove HTML')], ['straight', t('Straight quotes')], ['curly', t('Curly quotes')]]),
  ['replace', { name: t('Find and replace'), group: t('Clean up'), run: (text, options) => replaceAll(text, { words: false, ...options }).text, fields: [
    { name: 'find', label: t('Find'), value: '' }, { name: 'replace', label: t('Replace with'), value: '' },
    { name: 'exact', label: t('Same capital letters'), value: false }, { name: 'pattern', label: t('Pattern'), value: false, help: t('A regular expression, for people who know them.') }] }],
  ['surround', { name: t('Add a beginning or an end'), group: t('Lines'), run: surround, fields: [
    { name: 'before', label: t('Before every line'), value: '' }, { name: 'after', label: t('After every line'), value: '' }, EMPTY] }],
  ['number', { name: t('Number the lines'), group: t('Lines'), run: numbered, fields: [
    { name: 'start', label: t('Begin with'), value: 1, min: 0, max: 1_000_000 }, { name: 'after', label: t('After the number'), value: '. ' }, EMPTY] }],
  ['unnumber', { name: t('Remove numbers and list signs'), group: t('Lines'), run: unnumbered }],
  ['wrap', { name: t('Break long lines'), group: t('Lines'), run: (text, { columns }) => wrapped(text, columns), fields: [{ name: 'columns', label: t('Characters in a line'), value: 80, min: 10, max: 1000 }] }],
  ['unwrap', { name: t('Join broken lines'), group: t('Lines'), run: unwrapped }],
  ['filter', { name: t('Keep or remove lines'), group: t('Lines'), run: filtered, fields: [
    { name: 'find', label: t('Lines with'), value: '' }, { name: 'how', label: t('What to do with them'), value: 'keep', options: [['keep', t('Keep only these')], ['remove', t('Remove these')]] },
    { name: 'exact', label: t('Same capital letters'), value: false }, { name: 'pattern', label: t('Pattern'), value: false, help: t('A regular expression, for people who know them.') }] }],
  ['split', { name: t('Split into lines'), group: t('Lines'), run: split, fields: [
    { name: 'at', label: t('Split at'), value: ',', help: t('\\t is a tab.') }, { name: 'trim', label: t('Without spaces around'), value: true }] }],
  ['join', { name: t('Join all lines'), group: t('Lines'), run: join, fields: [{ name: 'between', label: t('Between the lines'), value: ', ', help: t('\\t is a tab, and \\n a new line.') }, EMPTY] }],
  ['shuffle', { name: t('Shuffle lines'), group: t('Lines'), run: shuffled }],
  ['repeated', { name: t('List repeated lines'), group: t('Lines'), run: repeated }],
  ...plain(t('Sort the lines'), ACTIONS, [['a-z', t('A to Z')], ['z-a', t('Z to A')], ['natural', t('By number')], ['length', t('By length')]]),
  ...QUICK.map(({ id, name }) => /** @type {[string, Op]} */ ([`list-${id}`, { name, group: t('Find and list'), run: (text, { once }) => extractQuick(text, id, once), fields: [{ name: 'once', label: t('Remove duplicates'), value: true }] }])),
  ...plain(t('Letters'), ACTIONS, [['lower', t('all small')], ['upper', t('ALL CAPITALS')], ['sentence', t('Like in a sentence')], ['title', t('Every Word Capital')], ['camel', 'camelCase'], ['snake', 'snake_case'], ['kebab', 'kebab-case'], ['slug', 'web-address']]),
  ...plain(t('Convert'), CONVERSIONS, [['base64', t('Text to Base64')], ['from-base64', t('Base64 to text')], ['address', t('Encode for web addresses')], ['from-address', t('Decode web addresses')], ['html', t('Write as HTML signs')], ['from-html', t('Read HTML signs')], ['json', t('Tidy up JSON')], ['json-short', t('Shorten JSON')]]),
  ...plain(t('Convert'), CODES, [['base32', t('Text to Base32')], ['from-base32', t('Base32 to text')], ['base58', t('Text to Base58')], ['from-base58', t('Base58 to text')], ['hex', t('Text to Hex')], ['from-hex', t('Hex to text')], ['binary', t('Text to binary numbers')], ['from-binary', t('Binary numbers to text')], ['morse', t('Text to Morse code')], ['from-morse', t('Morse code to text')]]),
  ...plain(t('Old ciphers'), CODES, [['rot13', 'ROT13'], ['atbash', 'Atbash']]),
  ['caesar', { name: t('Caesar'), group: t('Old ciphers'), run: CODES.caesar, fields: [{ name: 'shift', label: t('Letters further'), value: 3, min: 1, max: 25 }, WAY] }],
  ['vigenere', { name: 'Vigenère', group: t('Old ciphers'), run: CODES.vigenere, fields: [{ name: 'key', label: t('Word as the key'), value: '' }, WAY] }],
  ['xor', { name: t('XOR as Hex'), group: t('Old ciphers'), run: CODES.xor, fields: [{ name: 'key', label: t('Key'), value: '' }, WAY] }],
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
  if (!isKnown(steps) || steps.length > MAX_STEPS) throw new TextProblem(t('Veil does not know a step of this recipe.'));
  for (const [index, step] of steps.entries()) {
    try { text = OPS[step.do].run(text, optionsOf(step)); } catch (error) {
      if (error instanceof TextProblem && steps.length > 1) throw new TextProblem(t`Step ${index + 1}, “${OPS[step.do].name}”: ${error.message}`);
      throw error;
    }
    if (text.length > MAX_TEXT) throw new TextProblem(TOO_LONG);
  }
  return { text };
}
