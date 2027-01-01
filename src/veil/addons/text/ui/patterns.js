/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows everything that a pattern finds. This runs in a worker that is stopped if a pattern takes too long.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { matches, replaceAll } from './find.js';
import { joined } from './lines.js';
import { QUICK } from './quick.js';

/** @typedef {import('./find.js').Search} Search */

const MAX_SHOWN = 100;
const MAX_GROUPS = 20;
const MAX_PIECE = 300;
/** So much of the text is shown with its marks. */
const SEEN = 6000;

/** The names of the groups in the order of their numbers, or nothing for one without a name. @param {string} source */
function groupNames(source) {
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

/**
 * The parts of a match, each with the number of the innermost group that it belongs to.
 * @param {RegExpExecArray} match @returns {[number, number, number][]}
 */
function parts(match) {
  const ranges = [.../** @type {([number, number] | undefined)[]} */ (match.indices || [])].slice(0, MAX_GROUPS + 1).map((range, group) => ({ from: range?.[0] ?? -1, to: range?.[1] ?? -1, group }));
  const [{ from, to }] = ranges;
  const cuts = [...new Set(ranges.flatMap(range => [range.from, range.to]))].filter(at => at >= from && at <= to).sort((a, b) => a - b);
  return cuts.length < 2 ? [[from, to, 0]] : cuts.slice(1).map((end, at) => [cuts[at], end, Math.max(...ranges.filter(range => range.from <= cuts[at] && range.to >= end).map(range => range.group))]);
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
  /** From, to, the group, and which match it is. @type {[number, number, number, number][]} */
  const marks = [];
  let last = 0;
  /** @type {string[]} */
  const instead = [];
  const names = groupNames(search.pattern ? search.find : '');
  let line = 1;
  let from = 0;
  let groups = 0;
  let number = 0;
  const count = search.find ? matches(text, { ...search, places: true }, match => {
    const { index, 0: whole } = match;
    groups = match.length - 1;
    if (index < SEEN) {
      last = index + whole.length;
      marks.push(...parts(match).filter(([start]) => start < SEEN).map(([start, end, group]) => /** @type {[number, number, number, number]} */ ([start, Math.min(end, SEEN), group, number])));
      number += 1;
    }
    if (shown.length >= MAX_SHOWN) return;
    for (let next = text.indexOf('\n', from); next >= 0 && next < index; next = text.indexOf('\n', from)) { line += 1; from = next + 1; }
    shown.push({ at: index, line, match: short(whole), groups: match.slice(1, MAX_GROUPS + 1).map((part, place) => ({ name: names[place] || String(place + 1), text: part === undefined ? null : short(part) })) });
  }) : 0;
  const seen = text.slice(0, SEEN);
  if (count) {
    // Only what the preview shows, so that this is quick.
    const first = text.slice(0, Math.max(SEEN, last));
    try { instead.push(replaceAll(first, search).text.slice(0, SEEN)); } catch (error) { if (!(error instanceof TextProblem)) throw error; }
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
