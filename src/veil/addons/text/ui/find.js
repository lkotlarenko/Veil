/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Searches and replaces. This runs in a worker that is stopped if a pattern takes too long.

import { LOCALE, t } from '../../kit/i18n.js';
import { MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';

export const MAX_PATTERN = 1000;
const MAX_SHOWN = 200;
const AROUND = 40;

/** With ``dot``, a dot in a pattern also means a new line, and ``places`` tells where the groups are. @typedef {{ find: string, replace: string, pattern: boolean, exact: boolean, words: boolean, dot?: boolean, places?: boolean }} Search */

/** @param {string} text */
const escape = text => text.replace(/[\\^$.*+?()[\]{}|/]/g, '\\$&');

/** @param {Search} search */
export function expression({ find, pattern, exact, words, dot = false, places = false }) {
  if (find.length > MAX_PATTERN) throw new TextProblem(t`What you look for can have up to ${MAX_PATTERN.toLocaleString(LOCALE)} characters.`);
  const source = pattern ? find : escape(find);
  const flags = `gmu${exact ? '' : 'i'}${dot ? 's' : ''}${places ? 'd' : ''}`;
  try { return new RegExp(words ? `(?<![\\p{L}\\p{N}_])(?:${source})(?![\\p{L}\\p{N}_])` : source, flags); } catch {
    throw new TextProblem(t('Veil does not understand this pattern. Check that every bracket is closed. A sign such as “?” or “(” needs a “\\” before it if you mean the sign itself.'));
  }
}

/** What takes the place of a match: “$1”, “$<name>”, “$&”, “\n” and “\t” work in patterns. @param {string} text @param {RegExpExecArray} match */
const filled = (text, match) => text.replace(/\$(?:(\$)|(&)|<([^>]{1,50})>|(\d{1,2}))|\\([nt\\])/g, (all, dollar, whole, name, number, sign) => {
  if (dollar) return '$';
  if (whole) return match[0];
  if (name !== undefined) return match.groups && Object.hasOwn(match.groups, name) ? match.groups[name] ?? '' : all;
  if (number !== undefined) return Number(number) > 0 && Number(number) < match.length ? match[Number(number)] ?? '' : all;
  return sign === 'n' ? '\n' : sign === 't' ? '\t' : '\\';
});

/** Go through all matches. An empty one never stands still. @param {string} text @param {Search} search @param {(match: RegExpExecArray) => void} each */
export function matches(text, search, each) {
  const wanted = expression(search);
  let count = 0;
  for (let match = wanted.exec(text); match; match = wanted.exec(text)) {
    count += 1;
    each(match);
    if (!match[0]) wanted.lastIndex += (text.codePointAt(wanted.lastIndex) || 0) > 0xffff ? 2 : 1;
  }
  return count;
}

/**
 * Count the matches, and return the first ones with some text around them.
 * @param {string} text @param {Search} search
 */
export function look(text, search) {
  if (!search.find) return { count: 0, shown: [] };
  /** @type {{ at: number, line: number, before: string, match: string, after: string }[]} */
  const shown = [];
  let line = 1;
  let from = 0;
  const count = matches(text, search, ({ 0: match, index }) => {
    if (shown.length >= MAX_SHOWN) return;
    for (let next = text.indexOf('\n', from); next >= 0 && next < index; next = text.indexOf('\n', from)) { line += 1; from = next + 1; }
    const end = index + match.length;
    const stop = text.indexOf('\n', end);
    shown.push({ at: index, line, before: text.slice(Math.max(from, index - AROUND), index), match: match.slice(0, 200), after: text.slice(end, Math.min(stop < 0 ? text.length : stop, end + AROUND)) });
  });
  return { count, shown };
}

/** @param {string} text @param {Search} search */
export function replaceAll(text, search) {
  if (!search.find) return { text, count: 0 };
  /** @type {string[]} */
  const parts = [];
  let from = 0;
  let size = 0;
  const add = (/** @type {string} */ part) => { size += part.length; if (size > MAX_TEXT) throw new TextProblem(TOO_LONG); parts.push(part); };
  const count = matches(text, search, match => {
    add(text.slice(from, match.index));
    add(search.pattern ? filled(search.replace, match) : search.replace);
    from = match.index + match[0].length;
  });
  add(text.slice(from));
  return { text: parts.join(''), count };
}
