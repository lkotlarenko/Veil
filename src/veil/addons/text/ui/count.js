/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Counts what is in a text, and describes single characters.

import { t } from '../../kit/i18n.js';
import { codeText } from './hidden.js';

/** Above this, only simple counting is quick enough. */
const EXACT = 200_000;
const WORDS_PER_MINUTE = 230;

/** @param {string} text */
export function count(text) {
  let characters = 0;
  let words = 0;
  if (text.length <= EXACT && typeof Intl.Segmenter === 'function') {
    for (const _ of new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(text)) characters += 1;
    for (const { isWordLike } of new Intl.Segmenter(undefined, { granularity: 'word' }).segment(text)) if (isWordLike) words += 1;
  } else {
    for (const _ of text) characters += 1;
    for (const _ of text.matchAll(/[\p{L}\p{N}][\p{L}\p{M}\p{N}'\u2019]*/gu)) words += 1;
  }
  let lines = text ? 1 : 0;
  for (let at = text.indexOf('\n'); at >= 0; at = text.indexOf('\n', at + 1)) lines += 1;
  return { characters, words, lines, bytes: new TextEncoder().encode(text).length, minutes: words / WORDS_PER_MINUTE };
}

/** @type {[RegExp, string][]} */
const KINDS = [[/\p{Lu}/u, t('Capital letter')], [/\p{Ll}/u, t('Small letter')], [/\p{L}/u, t('Other letter')], [/\p{M}/u, t('Accent or mark')], [/\p{N}/u, t('Number')], [/\p{P}/u, t('Punctuation')], [/\p{Emoji_Presentation}/u, t('Emoji')], [/\p{S}/u, t('Sign')], [/\p{Z}/u, t('Space')], [/[\n\r]/, t('Line break')], [/\t/, 'Tab']];

/** The first characters of a text, one by one. @param {string} text @param {number} most */
export function characters(text, most) {
  const list = [];
  for (const char of text) {
    if (list.length >= most) break;
    const code = /** @type {number} */ (char.codePointAt(0));
    const bytes = [...new TextEncoder().encode(char)].map(byte => byte.toString(16).toUpperCase().padStart(2, '0')).join(' ');
    list.push({ char: /[\p{C}\p{Z}]/u.test(char) ? '' : /\p{M}/u.test(char) ? `\u25cc${char}` : char, code: codeText(code), kind: KINDS.find(([test]) => test.test(char))?.[1] || t('Hidden'), bytes });
  }
  return list;
}
