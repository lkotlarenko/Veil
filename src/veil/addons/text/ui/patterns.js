/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows everything that a pattern finds. This runs in a worker that is stopped if a pattern takes too long.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { matches, replaceAll } from './find.js';
import { joined } from './lines.js';

/** @typedef {import('./find.js').Search} Search */

const MAX_SHOWN = 100;
const MAX_GROUPS = 20;
const MAX_PIECE = 300;
/** So much of the text is shown with its marks. */
const SEEN = 6000;

/** Patterns for what people look for most. Each has a limit for every part, so none of them can take long. @type {{ id: string, name: string, find: string }[]} */
export const QUICK = [
  { id: 'links', name: t('Web addresses'), find: String.raw`https?:\/\/[^\s<>"'\u201c\u201d]{1,2000}[^\s<>"'\u201c\u201d.,;:!?)\]]` },
  { id: 'emails', name: t('E-mail addresses'), find: String.raw`[\p{L}\p{N}._%+\-]{1,64}@(?:[\p{L}\p{N}\-]{1,63}\.){1,8}\p{L}{2,24}` },
  { id: 'ips', name: t('IP addresses'), find: String.raw`(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])|(?<![\p{L}\p{N}:])(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}(?![\p{L}\p{N}:])|(?<![\p{L}\p{N}:])(?:[0-9a-f]{1,4}:){1,6}(?::[0-9a-f]{1,4}){1,6}(?![\p{L}\p{N}:])` },
  { id: 'dates', name: t('Dates'), find: String.raw`(?<!\d)(?:\d{4}-(?:0?[1-9]|1[0-2])-(?:3[01]|[12]\d|0?[1-9])|(?:3[01]|[12]\d|0?[1-9])[.\/](?:3[01]|[12]\d|0?[1-9])[.\/](?:\d{4}|\d{2}))(?!\d)` },
  { id: 'numbers', name: t('Numbers'), find: String.raw`(?<![\p{L}\p{N}_.,])[+\-\u2212]?(?:\d{1,3}(?:[ ,.\u00a0\u202f]\d{3}){1,8}(?:[.,]\d{1,15})?|\d{1,30}(?:[.,]\d{1,15})?)(?![\p{L}\p{N}_])` },
  { id: 'times', name: t('Times of day'), find: String.raw`(?<![\d:])(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?![\d:])` },
];

/** The names of the groups in the order of their numbers, or nothing for one without a name. @param {string} source */
export function groupNames(source) {
  /** @type {string[]} */
  const names = [];
  let inside = false;
  for (let at = 0; at < source.length; at += 1) {
    const sign = source[at];
    if (sign === '\\') at += 1;
    else if (inside) inside = sign !== ']';
    else if (sign === '[') inside = true;
    else if (sign === '(') {
      if (source[at + 1] !== '?') names.push('');
      else { const name = /^\(\?<([^=!>][^>]*)>/.exec(source.slice(at, at + 100)); if (name) names.push(name[1]); }
    }
  }
  return names;
}

/** @param {string} text */
const short = text => (text.length > MAX_PIECE ? `${text.slice(0, MAX_PIECE)}\u2026` : text);

/**
 * Everything about the first matches, where to put marks at the beginning of the text, and what replacing would do.
 * @param {string} text @param {Search} search
 */
export function test(text, search) {
  /** @type {{ at: number, line: number, match: string, groups: { name: string, text: string | null }[] }[]} */
  const shown = [];
  /** @type {[number, number][]} */
  const marks = [];
  /** @type {string[]} */
  const instead = [];
  const names = groupNames(search.pattern ? search.find : '');
  let line = 1;
  let from = 0;
  let groups = 0;
  const count = search.find ? matches(text, search, match => {
    const { index, 0: whole } = match;
    groups = match.length - 1;
    if (index < SEEN) marks.push([index, Math.min(index + whole.length, SEEN)]);
    if (shown.length >= MAX_SHOWN) return;
    for (let next = text.indexOf('\n', from); next >= 0 && next < index; next = text.indexOf('\n', from)) { line += 1; from = next + 1; }
    shown.push({ at: index, line, match: short(whole), groups: match.slice(1, MAX_GROUPS + 1).map((part, number) => ({ name: names[number] || String(number + 1), text: part === undefined ? null : short(part) })) });
  }) : 0;
  const seen = text.slice(0, SEEN);
  if (count) {
    // Only what the preview shows, so that this is quick.
    const last = marks.length ? text.slice(0, Math.max(SEEN, marks[marks.length - 1][1])) : seen;
    try { instead.push(replaceAll(last, search).text.slice(0, SEEN)); } catch (error) { if (!(error instanceof TextProblem)) throw error; }
  }
  return { count, groups: Math.min(groups, MAX_GROUPS), shown, seen, more: text.length > SEEN, marks, after: instead[0] || '' };
}

/** All matches, one in every line. @param {string} text @param {Search} search @param {{ group: number, once: boolean }} options */
export function extract(text, search, { group, once }) {
  if (!search.find) return { text: '', count: 0 };
  /** @type {string[]} */
  const all = [];
  /** @type {Set<string>} */
  const known = new Set();
  matches(text, search, match => {
    const part = match[group];
    if (!part || (once && known.has(part))) return;
    known.add(part);
    all.push(part);
  });
  return { text: joined(all, '\n'), count: all.length };
}

/** Find what one of the usual patterns describes. @param {string} text @param {string} id @param {boolean} once */
export const extractQuick = (text, id, once) => {
  const quick = QUICK.find(item => item.id === id);
  if (!quick) throw new TextProblem(t('Veil does not know this.'));
  return extract(text, { find: quick.find, replace: '', pattern: true, exact: false, words: false }, { group: 0, once }).text;
};
