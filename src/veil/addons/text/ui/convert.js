/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Changes how text is written down: Base64, addresses, HTML and JSON.

import { t } from '../../kit/i18n.js';

/** As much text as the page works with, also as a result. */
export const MAX_TEXT = 2_000_000;
const DEEPEST = 200;
export const TOO_LONG = t('The result would be longer than the 2,000,000 characters that fit here.');

/** Something that the user can read. */
export class TextProblem extends Error {}

/** @param {string} text */
const toBase64 = text => {
  const bytes = new TextEncoder().encode(text);
  /** @type {string[]} */
  const parts = [];
  for (let from = 0; from < bytes.length; from += 0x6000) parts.push(btoa(String.fromCharCode(...bytes.subarray(from, from + 0x6000)))); // A multiple of 3.
  return parts.join('');
};
/** @param {string} text */
const fromBase64 = text => {
  const clean = text.replace(/\s+/g, '').replace(/-/g, '+').replace(/_/g, '/');
  try { return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(Uint8Array.from(atob(clean), char => char.charCodeAt(0))); } catch (error) {
    throw new TextProblem(error instanceof TypeError ? t('This Base64 holds a file or other data, not text.') : t('This is not complete Base64. Check that nothing is missing.'));
  }
};

/** @type {Record<string, string>} */
const ENTITIES = {
  amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0', shy: '\u00ad', ensp: '\u2002', emsp: '\u2003', thinsp: '\u2009', zwnj: '\u200c', zwj: '\u200d', lrm: '\u200e', rlm: '\u200f',
  ndash: '–', mdash: '—', hellip: '…', bull: '•', lsquo: '‘', rsquo: '’', sbquo: '‚', ldquo: '“', rdquo: '”', bdquo: '„', laquo: '«', raquo: '»', lsaquo: '‹', rsaquo: '›', prime: '′', Prime: '″',
  euro: '€', trade: '™', larr: '←', uarr: '↑', rarr: '→', darr: '↓', harr: '↔', minus: '−', infin: '∞', ne: '≠', le: '≤', ge: '≥', asymp: '≈', radic: '√', sum: '∑', check: '✓', hearts: '♥', dagger: '†', Dagger: '‡', permil: '‰',
  OElig: 'Œ', oelig: 'œ', Scaron: 'Š', scaron: 'š', Yuml: 'Ÿ', fnof: 'ƒ', circ: 'ˆ', tilde: '˜',
};
// The entities of Latin-1 are in the order of their codes.
('iexcl cent pound curren yen brvbar sect uml copy ordf - not - reg macr deg plusmn sup2 sup3 acute micro para middot cedil sup1 ordm - frac14 frac12 frac34 iquest '
  + 'Agrave Aacute Acirc Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde Ograve Oacute Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig '
  + 'agrave aacute acirc atilde auml aring aelig ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde ouml divide oslash ugrave uacute ucirc uuml yacute thorn yuml')
  .split(' ').forEach((name, index) => { if (name !== '-') ENTITIES[name] = String.fromCharCode(0xa1 + index); });

/** @param {string} text */
export const decodeEntities = text => text.replace(/&(?:#(\d{1,7})|#x([0-9a-f]{1,6})|([a-z][a-z0-9]{1,30}));/gi, (all, number, hex, name) => {
  if (name) return Object.hasOwn(ENTITIES, name) ? ENTITIES[name] : all;
  const code = number ? Number(number) : parseInt(hex, 16);
  return code > 0 && code <= 0x10ffff && !(code >= 0xd800 && code <= 0xdfff) ? String.fromCodePoint(code) : all;
});
/** @param {string} text */
const encodeEntities = text => text.replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[char] || '&#39;');

/** @param {string} text */
const fromAddress = text => { try { return decodeURIComponent(text.replace(/\+/g, ' ')); } catch { throw new TextProblem(t('This is not a complete encoded address. A “%” must be followed by two digits or letters from A to F.')); } };

const TOKEN = /[ \t\r\n]*(?:([{}[\],:])|("(?:[^"\\\0-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*")|(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)(?![\w.+-]))/y;

/**
 * Read JSON piece by piece. Numbers and texts are copied as they are: reading and writing them again
 * would change long numbers. Problems are explained with their line.
 * @param {string} text @param {string} indent for each level, or nothing for one line
 */
export function formatJson(text, indent) {
  /** @type {string[]} */
  const out = [];
  /** @type {string[]} */
  const open = [];
  /** What may come next. */
  let state = 'value';
  let at = 0;
  const end = text.trimEnd().length;
  /** @param {string} what */
  const fail = what => {
    const place = at + (/^\s*/.exec(text.slice(at, at + 10_000))?.[0].length || 0);
    const above = text.slice(0, place).split('\n');
    return new TextProblem(t`${what} Look at line ${above.length}, character ${[...above[above.length - 1]].length + 1}.`);
  };
  let size = 0;
  /** @param {string} part */
  const put = part => { size += part.length; if (size > MAX_TEXT) throw new TextProblem(TOO_LONG); out.push(part); };
  const newLine = () => { if (indent) put(`\n${indent.repeat(open.length)}`); };
  if (!end) throw new TextProblem(t('There is no JSON yet.'));
  while (at < end) {
    if (state === 'done') throw fail(t('There is something after the end.'));
    TOKEN.lastIndex = at;
    const found = TOKEN.exec(text);
    if (!found) throw fail(t('This is not valid JSON.'));
    const [, sign, string, other] = found;
    const inside = open.at(-1);
    const after = () => { state = open.length ? 'next' : 'done'; };
    if (sign === '{' || sign === '[') {
      if (state !== 'value' && state !== 'first') throw fail(t('A comma is missing.'));
      if (state === 'first') newLine();
      put(sign);
      if (open.length >= DEEPEST) throw fail(t('There are too many brackets inside each other.'));
      open.push(sign);
      state = sign === '{' ? 'firstKey' : 'first';
    } else if (sign === '}' || sign === ']') {
      if (inside !== (sign === '}' ? '{' : '[')) throw fail(t('A bracket does not fit.'));
      if (state !== 'next' && state !== 'first' && state !== 'firstKey') throw fail(t('Something is missing before this bracket.'));
      open.pop();
      if (state === 'next') newLine();
      put(sign);
      after();
    } else if (sign === ',') {
      if (state !== 'next') throw fail(t('There is a comma too many.'));
      put(',');
      newLine();
      state = inside === '{' ? 'key' : 'value';
    } else if (sign === ':') {
      if (state !== 'colon') throw fail(t('There is a colon too many.'));
      put(indent ? ': ' : ':');
      state = 'value';
    } else {
      if (state === 'firstKey' || state === 'key') {
        if (!string) throw fail(t('A name in quotes is missing.'));
        if (state === 'firstKey') newLine();
        put(string);
        state = 'colon';
      } else if (state === 'value' || state === 'first') {
        if (state === 'first') newLine();
        put(string || other);
        after();
      } else throw fail(state === 'colon' ? t('A colon is missing.') : t('A comma is missing.'));
    }
    at = TOKEN.lastIndex;
  }
  if (state !== 'done') { at = end; throw fail(t('The end is missing.')); }
  return out.join('');
}

/** @type {Record<string, (text: string) => string>} */
export const CONVERSIONS = {
  'base64': toBase64, 'from-base64': fromBase64,
  'address': text => encodeURIComponent(text.replace(/[\ud800-\udfff]/gu, '\ufffd')), 'from-address': fromAddress,
  'html': encodeEntities, 'from-html': decodeEntities,
  'json': text => formatJson(text, '  '), 'json-short': text => formatJson(text, ''),
};
