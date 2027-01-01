/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Takes a regular expression apart into blocks, puts blocks together again, and explains them in plain words.
// Nothing here runs a pattern, so nothing here can take long.

import { many, t } from '../../kit/i18n.js';
import { QUICK } from './quick.js';

/**
 * ``is``: text, set, one (one of some characters), group, or (what comes next is another way), start, end, edge, inner,
 * again (the same as a group), ready (a pattern from the list), sign (something else, as it is written).
 * ``max`` is null if there is no limit.
 * @typedef {{ is: string, value?: string, not?: boolean, kind?: string, name?: string, inside?: Piece[], min?: number, max?: number | null, lazy?: boolean }} Piece
 * @typedef {{ text: string, inside?: Step[] }} Step
 */

const MAX_DEEP = 20;
/** What a block for a kind of character can be. @type {[string, string, string][]} */
export const SETS = [
  ['digit', '\\d', t('Any digit')], ['word', '[\\p{L}\\p{N}_]', t('Any letter or digit')], ['letter', '\\p{L}', t('Any letter')], ['space', '\\s', t('Any space, tab or new line')], ['any', '.', t('Any character')],
  ['plain', '\\w', t('Any plain letter from a to z, digit or underscore')], ['upper', '\\p{Lu}', t('Any capital letter')], ['lower', '\\p{Ll}', t('Any small letter')],
  ['no-digit', '\\D', t('Anything but a digit')], ['no-space', '\\S', t('Anything but a space')], ['no-word', '\\W', t('Anything but a plain letter, digit or underscore')],
];
/** What a group can be. @type {[string, string, string][]} */
export const GROUPS = [
  ['catch', '(', t('Remember what it finds')], ['plain', '(?:', t('Only keep together')],
  ['ahead', '(?=', t('Must come next, but is not part of the match')], ['not-ahead', '(?!', t('Must not come next')],
  ['behind', '(?<=', t('Must stand before, but is not part of the match')], ['not-behind', '(?<!', t('Must not stand before')],
];
const PLACES = { start: '^', end: '$', edge: '\\b', inner: '\\B' };
const SIGNS = { '\n': '\\n', '\t': '\\t', '\r': '\\r', '\v': '\\v', '\f': '\\f', '\0': '\\0' };
const BACK = { n: '\n', t: '\t', r: '\r', v: '\v', f: '\f', 0: '\0' };
const WANTS_SIGN = /[\\^$.*+?()[\]{}|/]/;

/** @param {string} text */
const written = text => [...text].map(sign => /** @type {Record<string, string>} */ (SIGNS)[sign] || (WANTS_SIGN.test(sign) ? `\\${sign}` : sign)).join('');
/** What belongs between square brackets. A bracket that somebody typed is a bracket. @param {string} inside */
const between = inside => inside.replace(/\\[^]|\\$|[[\]]|^\^|\n|\t/g, found => (found.length > 1 ? found : found === '\n' ? '\\n' : found === '\t' ? '\\t' : `\\${found}`));

/** @param {Piece} piece */
function repeat({ min = 1, max = 1, lazy }) {
  if (min === 1 && max === 1) return '';
  const sign = max === null ? (min === 0 ? '*' : min === 1 ? '+' : `{${min},}`) : min === 0 && max === 1 ? '?' : min === max ? `{${min}}` : `{${min},${max}}`;
  return lazy && min !== max ? `${sign}?` : sign;
}
/** Places have no length, so they cannot come several times. @param {Piece} piece */
export const canRepeat = ({ is, kind = '' }) => is !== 'or' && !(is in PLACES) && !(is === 'group' && !['catch', 'plain'].includes(kind));

/** @param {Piece} piece @returns {string} */
function source(piece) {
  const { is, value = '', kind, name, inside = [] } = piece;
  const count = canRepeat(piece) ? repeat(piece) : '';
  if (is in PLACES) return /** @type {Record<string, string>} */ (PLACES)[is];
  if (is === 'or') return '|';
  if (is === 'text') return count && [...value].length > 1 ? `(?:${written(value)})${count}` : value ? written(value) + count : '';
  if (is === 'set') return (SETS.find(([id]) => id === value)?.[1] || '.') + count;
  if (is === 'one') return value ? `[${piece.not ? '^' : ''}${between(value)}]${count}` : '';
  if (is === 'again') return `${/^\d+$/.test(value) ? `\\${value}` : `\\k<${value}>`}${count}`;
  if (is === 'ready') return `(?:${QUICK.find(({ id }) => id === value)?.find || ''})${count}`;
  if (is === 'group') return `${kind === 'catch' && name ? `(?<${name}>` : GROUPS.find(([id]) => id === kind)?.[1] || '(?:'}${write(inside)})${count}`;
  return value + count;
}
/** @param {Piece[]} pieces */
export const write = pieces => pieces.map((piece, at) => {
  const now = source(piece);
  // A number right behind “\1” would belong to it.
  return piece.is === 'again' && /^\\\d+$/.test(now) && /^\d/.test(pieces[at + 1] ? source(pieces[at + 1]) : '') ? `(?:${now})` : now;
}).join('');

/**
 * Nothing if Veil cannot show this as blocks. Whether a browser understands it, is for the browser to say.
 * @param {string} text @returns {Piece[] | null}
 */
export function parse(text) {
  let at = 0;
  let deep = 0;
  /** @returns {Piece[] | null} */
  const list = () => {
    /** @type {Piece[]} */
    const found = [];
    const add = (/** @type {Piece} */ piece) => {
      const last = found[found.length - 1];
      if (piece.is === 'text' && last?.is === 'text' && last.min === undefined) last.value = `${last.value}${piece.value}`; else found.push(piece);
    };
    while (at < text.length && text[at] !== ')') {
      const piece = one();
      if (!piece) return null;
      const count = counted();
      if (count) {
        if (!canRepeat(piece)) return null;
        // “(?:abc)+” is a text that comes several times.
        const only = piece.is === 'group' && piece.kind === 'plain' && piece.inside?.length === 1 && piece.inside[0].is === 'text' && piece.inside[0].min === undefined ? piece.inside[0] : piece;
        found.push({ ...only, ...count });
      } else add(piece);
    }
    return found;
  };
  /** @returns {{ min: number, max: number | null, lazy?: boolean } | null} */
  const counted = () => {
    const sign = /^(?:([*+?])|\{(\d{1,6})(?:(,)(\d{0,6}))?\})(\??)/.exec(text.slice(at, at + 20));
    if (!sign) return null;
    at += sign[0].length;
    const [, short, min, comma, max, lazy] = sign;
    const range = short ? { min: short === '+' ? 1 : 0, max: short === '?' ? 1 : null } : { min: Number(min), max: comma ? (max ? Number(max) : null) : Number(min) };
    return lazy ? { ...range, lazy: true } : range;
  };
  /** @returns {Piece | null} */
  const one = () => {
    const rest = text.slice(at);
    for (const [is, sign] of Object.entries(PLACES)) if (rest.startsWith(sign)) { at += sign.length; return { is }; }
    if (rest[0] === '|') { at += 1; return { is: 'or' }; }
    if (rest[0] === '(') return group(rest);
    const set = SETS.find(([, sign]) => rest.startsWith(sign));
    if (set) { at += set[1].length; return { is: 'set', value: set[0] }; }
    if (rest[0] === '[') {
      const whole = /^\[(\^?)((?:\\[^]|[^\]\\])*)\]/.exec(rest);
      if (!whole) return null;
      at += whole[0].length;
      return whole[2] ? { is: 'one', value: whole[2], ...(whole[1] ? { not: true } : {}) } : { is: 'sign', value: whole[0] };
    }
    if (rest[0] === '\\') {
      const again = /^\\(?:([1-9]\d?)|k<([^>]{1,60})>)/.exec(rest);
      if (again) { at += again[0].length; return { is: 'again', value: again[1] || again[2] }; }
      const other = /^\\(?:[pP]\{[^}]{1,60}\}|x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{4}|c[a-zA-Z])/.exec(rest);
      if (other) { at += other[0].length; return { is: 'sign', value: other[0] }; }
      const sign = rest[1];
      if (!sign) return null;
      at += 2;
      if (sign in BACK) return { is: 'text', value: /** @type {Record<string, string>} */ (BACK)[sign] };
      return WANTS_SIGN.test(sign) ? { is: 'text', value: sign } : null;
    }
    if (/[*+?{}\])]/.test(rest[0])) return null;
    const sign = String.fromCodePoint(/** @type {number} */ (rest.codePointAt(0)));
    at += sign.length;
    return { is: 'text', value: sign };
  };
  /** @param {string} rest @returns {Piece | null} */
  const group = rest => {
    const ready = QUICK.find(({ find }) => rest.startsWith(`(?:${find})`));
    if (ready) { at += ready.find.length + 4; return { is: 'ready', value: ready.id }; }
    const named = /^\(\?<([^=!>][^>]{0,59})>/.exec(rest);
    const kind = named ? GROUPS[0] : GROUPS.slice(1).find(([, sign]) => rest.startsWith(sign)) || (rest[1] === '?' ? null : GROUPS[0]);
    if (!kind || deep >= MAX_DEEP) return null;
    at += named ? named[0].length : kind[1].length;
    deep += 1;
    const inside = list();
    deep -= 1;
    if (!inside || text[at] !== ')') return null;
    at += 1;
    return { is: 'group', kind: kind[0], inside, ...(named ? { name: named[1] } : {}) };
  };
  const all = list();
  return all && at === text.length ? all : null;
}

/** Spaces and line breaks would not be seen. @param {string} text */
const shown = text => text.replace(/\n/g, '\u21b5').replace(/\t/g, '\u21e5').replace(/^ | $|(?<= ) /g, '\u2423');

/** How often something comes. @param {Piece} piece */
export function often({ min = 1, max = 1, lazy }) {
  if (min === 1 && max === 1) return '';
  const count = max === null ? (min === 0 ? t('any number of times, or not at all') : min === 1 ? t('once or more often') : t`at least ${min} times`)
    : min === 0 && max === 1 ? t('once or not at all') : min === max ? many(min, 'exactly {n} time', 'exactly {n} times') : t`between ${min} and ${max} times`;
  return lazy && min !== max ? t`${count}, as few as possible` : count;
}

/** What one block means, without how often it comes. @param {Piece} piece @param {number} [number] of the group */
export function meaning({ is, value = '', not, kind, name }, number = 0) {
  if (is === 'start') return t('The beginning of a line');
  if (is === 'end') return t('The end of a line');
  if (is === 'edge') return t('The edge of a word');
  if (is === 'inner') return t('Not the edge of a word');
  if (is === 'or') return t('Or');
  if (is === 'text') return t`The text “${shown(value)}”`;
  if (is === 'set') return SETS.find(([id]) => id === value)?.[2] || value;
  if (is === 'one') return not ? t`Any character except “${shown(value)}”` : t`One of these characters: “${shown(value)}”`;
  if (is === 'again') return t`The same as group ${value} once more`;
  if (is === 'ready') return QUICK.find(({ id }) => id === value)?.name || value;
  if (is === 'group') return kind === 'catch' ? (name ? t`Group ${number || ''} “${name}”` : t`Group ${number || ''}`) : GROUPS.find(([id]) => id === kind)?.[2] || '';
  return t`The sign ${value}`;
}

/** Every step in plain words. @param {Piece[]} pieces @returns {Step[]} */
export function explain(pieces) {
  let number = 0;
  /** @param {Piece[]} list @returns {Step[]} */
  const steps = list => list.map(piece => {
    if (piece.is === 'group' && piece.kind === 'catch') number += 1;
    const [what, count] = [meaning(piece, number), often(piece)];
    return { text: count ? t`${what}: ${count}` : what, ...(piece.inside ? { inside: steps(piece.inside) } : {}) };
  });
  return steps(pieces);
}

/** Whether something without a limit holds something without a limit. That can take years with the wrong text. @param {Piece[]} pieces @param {boolean} [endless] @returns {boolean} */
export const risky = (pieces, endless = false) => pieces.some(({ max, min = 1, inside }) => {
  const own = max === null || (max ?? min) > 50;
  return (own && endless) || (!!inside && risky(inside, endless || own));
});
