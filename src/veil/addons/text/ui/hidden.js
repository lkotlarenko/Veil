/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Finds characters that cannot be seen, or that only look like normal ones, and removes them.
//
// Some of them are needed: emoji are often several characters joined by a hidden one, and some
// scripts use hidden characters to shape their letters. Those are never reported or removed.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {'marker' | 'zero' | 'space' | 'direction' | 'tag' | 'variation' | 'control' | 'line' | 'accent' | 'private'} Group
 * @typedef {{ at: number, length: number, count: number, group: Group, code: string, name: string }} Find ``count`` equal characters in a row
 * @typedef {{ id: Group, name: string, count: number, codes: { code: string, name: string, count: number }[] }} Found
 */

/** What the groups are called, and what happens to them. @type {Record<Group, [string, string]>} */
export const GROUPS = {
  marker: [t('Leftover markers of AI chats'), t('Removed')],
  zero: [t('Characters without a width'), t('Removed')],
  space: [t('Unusual spaces'), t('Become normal spaces')],
  direction: [t('Characters that change the direction'), t('Removed')],
  tag: [t('Hidden tag letters'), t('Removed')],
  variation: [t('Stray style selectors'), t('Removed')],
  control: [t('Control characters'), t('Removed')],
  line: [t('Unusual line breaks'), t('Become normal line breaks')],
  accent: [t('Split accents'), t('Become one character')],
  private: [t('Characters without a fixed meaning'), t('Removed')],
};
/** Some fonts put their logos there, so these only go if somebody wants that. @type {Group[]} */
export const OPTIONAL = ['private'];

/** @type {Record<number, string>} */
const NAMES = {
  0xad: t('Soft hyphen'), 0x34f: t('Combining grapheme joiner'), 0x61c: t('Arabic letter mark'), 0x115f: t('Hangul filler'), 0x1160: t('Hangul filler'), 0x17b4: t('Khmer inherent vowel'), 0x17b5: t('Khmer inherent vowel'),
  0x180e: t('Mongolian vowel separator'), 0x200b: t('Zero width space'), 0x200c: t('Zero width non-joiner'), 0x200d: t('Zero width joiner'), 0x2060: t('Word joiner'), 0x2061: t('Invisible function sign'), 0x2062: t('Invisible times'), 0x2063: t('Invisible separator'), 0x2064: t('Invisible plus'),
  0x3164: t('Hangul filler'), 0xfeff: t('Byte order mark'), 0xffa0: t('Hangul filler'), 0xfff9: t('Annotation mark'), 0xfffa: t('Annotation mark'), 0xfffb: t('Annotation mark'),
  0xa0: t('No-break space'), 0x1680: t('Ogham space'), 0x2000: t('En quad'), 0x2001: t('Em quad'), 0x2002: t('En space'), 0x2003: t('Em space'), 0x2004: t('Three-per-em space'), 0x2005: t('Four-per-em space'), 0x2006: t('Six-per-em space'),
  0x2007: t('Figure space'), 0x2008: t('Punctuation space'), 0x2009: t('Thin space'), 0x200a: t('Hair space'), 0x202f: t('Narrow no-break space'), 0x205f: t('Mathematical space'), 0x3000: t('Ideographic space'),
  0x200e: t('Left-to-right mark'), 0x200f: t('Right-to-left mark'), 0x202a: t('Left-to-right embedding'), 0x202b: t('Right-to-left embedding'), 0x202c: t('End of direction'), 0x202d: t('Left-to-right override'), 0x202e: t('Right-to-left override'),
  0x2066: t('Left-to-right isolate'), 0x2067: t('Right-to-left isolate'), 0x2068: t('First strong isolate'), 0x2069: t('End of isolate'),
  0x0b: t('Vertical tab'), 0x0c: t('Form feed'), 0x85: t('Next line'), 0x2028: t('Line separator'), 0x2029: t('Paragraph separator'), 0x00: t('Null'), 0x7f: t('Delete'), 0x1b: 'Escape',
};
const ZERO = new Set([0xad, 0x34f, 0x115f, 0x1160, 0x17b4, 0x17b5, 0x180e, 0x200b, 0x200c, 0x200d, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0x3164, 0xfeff, 0xffa0, 0xfff9, 0xfffa, 0xfffb]);
const SPACES = new Set([0xa0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a, 0x202f, 0x205f, 0x3000]);
const LINES = new Set([0x0b, 0x0c, 0x85, 0x2028, 0x2029]);
const MARKS = new Set([0x200e, 0x200f, 0x61c]);

/** Everything that could be of interest. The rest of a text is skipped quickly. */
const SUSPECT = /[\0-\x08\v\f\x0e-\x1f\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u1680\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u2064\u2066-\u206f\u3000\u3164\ue000-\uf8ff\ufdd0-\ufdef\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb\ufffe\uffff]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]|\udb40[\udc00-\uddef]|[\udb80-\udbff][\udc00-\udfff]/g;
/** ChatGPT marks its sources like this. When copied, only the letters between can be seen. */
const MARKER = /\ue200[^\ue200\ue201\n]{1,200}\ue201/g;
/** Letters whose shape depends on hidden joiners. */
const JOINING = /[\p{Script=Arabic}\p{Script=Syriac}\p{Script=Nko}\p{Script=Mongolian}\p{Script=Devanagari}\p{Script=Bengali}\p{Script=Gurmukhi}\p{Script=Gujarati}\p{Script=Oriya}\p{Script=Tamil}\p{Script=Telugu}\p{Script=Kannada}\p{Script=Malayalam}\p{Script=Sinhala}\p{Script=Khmer}\p{Script=Myanmar}\p{Script=Tibetan}]/u;
const FROM_THE_RIGHT = /[\p{Script=Arabic}\p{Script=Hebrew}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Nko}]/u;
const PICTURE = /^\p{Extended_Pictographic}$/u;
const EAST_ASIAN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}\u3001-\u303f\uff00-\uffef]/u;

/** @param {number} code */
export const codeText = code => `U+${code.toString(16).toUpperCase().padStart(4, '0')}`;

/** The character before a place. @param {string} text @param {number} at */
function before(text, at) {
  if (at <= 0) return '';
  const low = text.charCodeAt(at - 1);
  return low >= 0xdc00 && low <= 0xdfff && at > 1 ? text.slice(at - 2, at) : text[at - 1];
}
/** @param {string} text @param {number} at */
const after = (text, at) => (at < text.length ? String.fromCodePoint(/** @type {number} */ (text.codePointAt(at))) : '');

/** The picture that a joiner belongs to, without its skin tone or style. @param {string} text @param {number} at */
function pictureBefore(text, at) {
  let place = at;
  for (let step = 0; step < 3; step += 1) {
    const last = before(text, place);
    if (last !== '\ufe0f' && !/^[\u{1f3fb}-\u{1f3ff}]$/u.test(last)) return PICTURE.test(last);
    place -= last.length;
  }
  return false;
}

/** The only flags that are written with hidden letters: England, Scotland and Wales. */
const FLAGS = ['gbeng', 'gbsct', 'gbwls'].map(place => `${[...place].map(letter => String.fromCodePoint(0xe0000 + letter.charCodeAt(0))).join('')}\u{e007f}`);
/** Whether a hidden letter belongs to such a flag. @param {string} text @param {number} at */
function inFlag(text, at) {
  let start = at;
  for (let step = 0; step < 6 && text.charCodeAt(start - 2) === 0xdb40; step += 1) start -= 2;
  return at < start + 12 && before(text, start) === '\u{1f3f4}' && FLAGS.includes(text.slice(start, start + 12));
}

/** @param {string} text @param {number} at @param {number} code */
function styleBelongs(text, at, code) {
  const last = before(text, at);
  if (code >= 0xe0100) return /^\p{Script=Han}$/u.test(last);
  if (code >= 0x180b && code <= 0x180f) return /^\p{Script=Mongolian}$/u.test(last);
  if (code >= 0xfe0e) return /^[0-9#*]$/.test(last) ? after(text, at + 1) === '\u20e3' : /^\p{Emoji}$/u.test(last);
  return code <= 0xfe02 && /^[\p{Script=Han}\p{Sm}\p{Script=Myanmar}\u3001\u3002\uff01\uff0c\uff0e\uff1a\uff1b\uff1f]$/u.test(last);
}

/**
 * Tell what a suspect is, or null if it belongs where it is.
 * @param {string} text @param {number} at @param {number} code @param {(at: number) => boolean} rightToLeft whether its line has letters from the right
 * @returns {Group | null}
 */
function judge(text, at, code, rightToLeft) {
  if (code === 0x200c || code === 0x200d) {
    if (JOINING.test(before(text, at))) return null;
    return code === 0x200d && pictureBefore(text, at) && PICTURE.test(after(text, at + 1)) ? null : 'zero';
  }
  if (ZERO.has(code)) return 'zero';
  if (SPACES.has(code)) return code === 0x3000 && (EAST_ASIAN.test(before(text, at)) || EAST_ASIAN.test(after(text, at + 1))) ? null : 'space';
  if (MARKS.has(code)) return rightToLeft(at) ? null : 'direction';
  if (code >= 0x202a && code <= 0x206f) return 'direction';
  if (LINES.has(code)) return 'line';
  if ((code >= 0xfe00 && code <= 0xfe0f) || (code >= 0xe0100 && code <= 0xe01ef) || (code >= 0x180b && code <= 0x180f)) return styleBelongs(text, at, code) ? null : 'variation';
  if (code >= 0xe0000 && code <= 0xe00ff) return inFlag(text, at) ? null : 'tag';
  if ((code >= 0xe000 && code <= 0xf8ff) || code >= 0xf0000) return 'private';
  return 'control'; // Also halves of characters, and places that no character may have.
}

/** @param {number} code @param {Group} group */
function nameOf(code, group) {
  if (NAMES[code]) return NAMES[code];
  if (group === 'tag') return code > 0xe0020 && code < 0xe007f ? t`Hidden letter “${String.fromCharCode(code - 0xe0000)}”` : t('Hidden tag');
  if (group === 'variation') return t`Style selector ${code >= 0xe0100 ? code - 0xe0100 + 17 : code >= 0xfe00 ? code - 0xfe00 + 1 : code - 0x180a}`;
  if (group === 'private') return t('Private character');
  return code >= 0xd800 && code <= 0xdfff ? t('Half a character') : t('Control character');
}

/** Letters whose accents are characters of their own, and Korean letters in parts. */
const SPLIT = /[^\p{M}\p{C}\p{Z}]\p{M}+|[\u1100-\u1112][\u1161-\u1175][\u11a8-\u11c2]?/gu;

/**
 * Find everything that is hidden, in the order of the text.
 * @param {string} text @returns {Find[]}
 */
export function scan(text) {
  /** @type {Find[]} */
  const finds = [];
  /** @type {[number, number][]} */
  const markers = [];
  for (const { 0: found, index } of text.matchAll(MARKER)) {
    markers.push([index, index + found.length]);
    finds.push({ at: index, length: found.length, count: 1, group: 'marker', code: 'U+E200', name: t('Source marker') });
  }
  let line = { from: 0, to: -1, right: false };
  const rightToLeft = (/** @type {number} */ at) => {
    if (at > line.to || at < line.from) {
      const from = text.lastIndexOf('\n', at - 1) + 1;
      const end = text.indexOf('\n', at);
      const to = end < 0 ? text.length : end;
      line = { from, to, right: FROM_THE_RIGHT.test(text.slice(from, to)) };
    }
    return line.right;
  };
  let next = 0;
  let lastCode = -1;
  for (const { index, 0: found } of text.matchAll(SUSPECT)) {
    while (next < markers.length && markers[next][1] <= index) next += 1;
    if (next < markers.length && index >= markers[next][0]) continue;
    const code = /** @type {number} */ (found.codePointAt(0));
    const group = judge(text, index, code, rightToLeft);
    if (!group) continue;
    const last = finds.at(-1);
    if (last && code === lastCode && last.group === group && last.at + last.length === index) { last.length += found.length; last.count += 1; continue; }
    lastCode = code;
    finds.push({ at: index, length: found.length, count: 1, group, code: codeText(code), name: nameOf(code, group) });
  }
  for (const { index, 0: found } of text.matchAll(SPLIT)) {
    const whole = found.normalize('NFC');
    if (whole === found || whole.length >= found.length) continue;
    finds.push({ at: index, length: found.length, count: 1, group: 'accent', code: [...found].map(char => codeText(/** @type {number} */ (char.codePointAt(0)))).join(' '), name: t`“${whole}” in ${[...found].length} parts` });
  }
  return finds.sort((a, b) => a.at - b.at);
}

/** @param {Find[]} finds @returns {Found[]} */
export function sum(finds) {
  /** @type {Map<Group, Map<string, { code: string, name: string, count: number }>>} */
  const groups = new Map();
  for (const { group, code, name, count } of finds) {
    const codes = groups.get(group) || new Map();
    groups.set(group, codes);
    const entry = codes.get(code) || { code, name, count: 0 };
    entry.count += count;
    codes.set(code, entry);
  }
  return /** @type {Group[]} */ (Object.keys(GROUPS)).filter(id => groups.has(id)).map(id => {
    const codes = [...(groups.get(id) || new Map()).values()].sort((a, b) => b.count - a.count);
    return { id, name: GROUPS[id][0], count: codes.reduce((all, item) => all + item.count, 0), codes };
  });
}

/** What takes the place of a find. @param {string} text @param {Find} find */
function instead(text, { group, at, length, count }) {
  if (group === 'space') return ' '.repeat(count);
  if (group === 'line') return '\n'.repeat(count);
  return group === 'accent' ? text.slice(at, at + length).normalize('NFC') : '';
}

/**
 * Remove what was found. Removing something can bring two characters together that then are a new find,
 * so this goes on until nothing is left.
 * @param {string} text @param {Group[]} [keep] groups that stay as they are
 * @returns {{ text: string, removed: Found[] }}
 */
export function clean(text, keep = OPTIONAL) {
  /** @type {Find[]} */
  const removed = [];
  let now = text;
  for (let round = 0; round < 10; round += 1) {
    const finds = scan(now).filter(({ group }) => !keep.includes(group));
    if (!finds.length) break;
    /** @type {string[]} */
    const parts = [];
    let from = 0;
    for (const find of finds) {
      if (find.at < from) continue; // Inside of the last one. The next round looks again.
      parts.push(now.slice(from, find.at), instead(now, find));
      from = find.at + find.length;
      removed.push(find);
    }
    now = parts.join('') + now.slice(from);
  }
  return { text: now, removed: sum(removed) };
}
