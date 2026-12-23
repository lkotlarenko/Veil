/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tidies up text: spaces, lines, quotes, HTML, capital letters and names for files or code.

import { decodeEntities } from './convert.js';

/** @param {string} text @param {(lines: string[]) => string[]} step */
const lines = (text, step) => {
  const end = text.endsWith('\n'); // The last line break is not an empty line.
  return step((end ? text.slice(0, -1) : text).split('\n')).join('\n') + (end ? '\n' : '');
};

/** @param {string} text @param {(a: string, b: string) => number} compare */
const sorted = (text, compare) => lines(text, all => all.sort(compare));
const plain = new Intl.Collator();
const natural = new Intl.Collator(undefined, { numeric: true });

const BLOCKS = /^\/?(?:address|article|blockquote|br|dd|div|dl|dt|footer|h[1-6]|header|hr|li|main|ol|p|pre|section|table|tr|ul)\b/i;

/** Remove HTML in one pass from left to right. The result is only ever shown as text. @param {string} text */
export function stripTags(text) {
  /** @type {string[]} */
  const parts = [];
  let from = 0;
  while (from < text.length) {
    const open = text.indexOf('<', from);
    if (open < 0) break;
    parts.push(text.slice(from, open));
    if (!/[a-z/!?]/i.test(text[open + 1] || '')) { parts.push('<'); from = open + 1; continue; } // Such as “a < b”.
    if (text.startsWith('<!--', open)) { const end = text.indexOf('-->', open + 4); from = end < 0 ? text.length : end + 3; continue; }
    let end = open + 1;
    let quote = '';
    while (end < text.length && (quote || text[end] !== '>')) {
      if (quote) { if (text[end] === quote) quote = ''; } else if ((text[end] === '"' || text[end] === "'") && text[end - 1] === '=') quote = text[end];
      end += 1;
    }
    if (end >= text.length) { parts.push(text.slice(open)); from = text.length; break; } // It never ends, so it was none.
    const tag = text.slice(open + 1, open + 20);
    from = end + 1;
    const hidden = /^(script|style)\b/i.exec(tag)?.[1].toLowerCase();
    if (hidden) {
      const close = new RegExp(`</${hidden}[^>]*>`, 'ig');
      close.lastIndex = from;
      from = close.exec(text) ? close.lastIndex : text.length;
    } else if (BLOCKS.test(tag) && !/^\/?(?:ul|ol|table|dl|section|article|main)\b/i.test(tag) && (tag[0] === '/' || /^(br|hr)\b/i.test(tag))) parts.push('\n');
  }
  parts.push(text.slice(from));
  return lines(decodeEntities(parts.join('')), all => all.map(line => line.trimEnd())).replace(/\n{3,}/g, '\n\n').trim();
}

/** Opening quotes come at the beginning and after spaces or brackets. @param {string} text */
const curly = text => text
  .replace(/(^|[\s([{\u2013\u2014\u201c\u2018])"/gm, '$1\u201c').replace(/"/g, '\u201d')
  .replace(/(^|[\s([{\u2013\u2014\u201c])'(?!\d\ds?\b)/gm, '$1\u2018').replace(/'/g, '\u2019');
/** @param {string} text */
const straight = text => text.replace(/[\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033]/g, '"').replace(/[\u2018\u2019\u201a\u201b\u2039\u203a\u2032]/g, "'");

const WORD = /[\p{L}\p{N}][\p{L}\p{M}\p{N}'\u2019]*/gu;
/** @param {string} text */
const capital = text => { const first = String.fromCodePoint(text.codePointAt(0) || 0); return first.toLocaleUpperCase() + text.slice(first.length); };

/** A capital letter at the beginning of every sentence and line. @param {string} text */
function sentence(text) {
  let begins = true;
  let ended = false;
  return text.toLocaleLowerCase().replace(/[\p{L}\p{N}]+|[^\p{L}\p{N}]/gu, part => {
    if (/[\p{L}\p{N}]/u.test(part)) {
      const now = begins ? capital(part) : part;
      begins = ended = false;
      return now;
    }
    if (part === '\n' || (ended && /\s/.test(part))) begins = true;
    else if (/[.!?\u2026]/.test(part)) ended = true;
    else if (!/["')\u201d\u2019\u00bb]/.test(part)) ended = false;
    return part;
  });
}

/** @type {Record<string, string>} */
const LETTERS = { ß: 'ss', æ: 'ae', œ: 'oe', ø: 'o', đ: 'd', ð: 'd', þ: 'th', ł: 'l', ı: 'i' };
/** Letters without accents, for names. @param {string} text */
const simple = text => text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/[ßæœøđðþłıÆŒØĐÐÞŁ]/g, char => { const small = LETTERS[char.toLowerCase()]; return char === char.toLowerCase() ? small : capital(small); });
/** The words of a line, also of names such as “myFileName”. @param {string} line */
const words = line => simple(line).replace(/['\u2019]/g, '').replace(/(\p{Ll}|\p{N})(\p{Lu})/gu, '$1 $2').replace(/(\p{Lu})(\p{Lu}\p{Ll})/gu, '$1 $2').match(/[\p{L}\p{N}]+/gu) || [];
/** @param {(words: string[]) => string} join @returns {(text: string) => string} */
const name = join => text => lines(text, all => all.map(line => join(words(line).map(word => word.toLowerCase()))));

/** Everything that one press does. @type {Record<string, (text: string) => string>} */
export const ACTIONS = {
  trim: text => lines(text, all => all.map(line => line.trim())).trim(),
  spaces: text => text.replace(/[ \t]{2,}|\t/g, ' '),
  empty: text => lines(text, all => all.filter(line => line.trim())),
  twice: text => lines(text, all => { const seen = new Set(); return all.filter(line => !line.trim() || (!seen.has(line) && !!seen.add(line))); }),
  tags: stripTags,
  curly, straight,
  'a-z': text => sorted(text, plain.compare),
  'z-a': text => sorted(text, (a, b) => plain.compare(b, a)),
  natural: text => sorted(text, natural.compare),
  length: text => sorted(text, (a, b) => [...a].length - [...b].length || plain.compare(a, b)),
  lower: text => text.toLocaleLowerCase(),
  upper: text => text.toLocaleUpperCase(),
  sentence,
  title: text => text.toLocaleLowerCase().replace(WORD, capital),
  camel: name(all => all.map((word, index) => (index ? capital(word) : word)).join('')),
  snake: name(all => all.join('_')),
  kebab: name(all => all.join('-')),
  slug: name(all => all.map(word => word.replace(/[^a-z0-9]/g, '')).filter(Boolean).join('-')),
};
