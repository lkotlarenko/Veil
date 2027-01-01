/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Other ways to write a text down, and ciphers from old times. None of them keeps a secret: see cipher.js for that.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';

/** @typedef {Uint8Array<ArrayBuffer>} Bytes */

/** Base58 needs much longer for every further sign, because it is one large number. */
const MAX_BASE58 = 20_000;

/** @param {string} text @returns {Bytes} */
export const bytesOf = text => new TextEncoder().encode(text);
/** @param {Uint8Array} bytes */
export const textOf = bytes => {
  try { return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch { throw new TextProblem(t('What comes out is a file or other data, not text. The key may be wrong, too.')); }
};
/** @param {Uint8Array} bytes */
export function toBase(bytes) {
  let out = '';
  for (let from = 0; from < bytes.length; from += 0x6000) out += btoa(String.fromCharCode(...bytes.subarray(from, from + 0x6000))); // A multiple of 3.
  return out;
}
/** Base64, also as it is in web addresses. @param {string} text @returns {Bytes} */
export const fromBase = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), char => char.charCodeAt(0));

/** @param {string} text @param {RegExp} wrong @param {string} name */
const clean = (text, wrong, name) => {
  const found = text.replace(/\s+/g, '');
  const bad = wrong.exec(found);
  if (bad) throw new TextProblem(t`“${String.fromCodePoint(bad[0].codePointAt(0) || 0)}” does not belong in ${name}.`);
  return found;
};
/** @param {string} name */
const incomplete = name => new TextProblem(t`This is not complete ${name}. Check that nothing is missing.`);

// --- Base32 and Base58 ---

const LETTERS32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
/** @param {string} text */
function toBase32(text) {
  let [out, held, bits] = ['', 0, 0];
  for (const byte of bytesOf(text)) {
    held = (held << 8) | byte;
    bits += 8;
    while (bits >= 5) { bits -= 5; out += LETTERS32[(held >>> bits) & 31]; }
    held &= (1 << bits) - 1;
  }
  if (bits) out += LETTERS32[(held << (5 - bits)) & 31];
  return out.padEnd(Math.ceil(out.length / 8) * 8, '=');
}
/** @param {string} text */
function fromBase32(text) {
  const letters = clean(text.toUpperCase().replace(/[\s-]+/g, '').replace(/=+$/, ''), /[^A-Z2-7]/u, 'Base32');
  if ([1, 3, 6].includes(letters.length % 8)) throw incomplete('Base32');
  const out = new Uint8Array(Math.floor(letters.length * 5 / 8));
  let [held, bits, at] = [0, 0, 0];
  for (const letter of letters) {
    held = (held << 5) | LETTERS32.indexOf(letter);
    bits += 5;
    if (bits >= 8) { bits -= 8; out[at] = held >>> bits; at += 1; held &= (1 << bits) - 1; }
  }
  return textOf(out);
}

const LETTERS58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
/** Write a large number, given by its digits, with other digits. @param {Iterable<number>} digits @param {number} from @param {number} to the smallest first */
function rebase(digits, from, to) {
  /** @type {number[]} */
  const out = [];
  for (const digit of digits) {
    let carry = digit;
    for (let at = 0; at < out.length; at += 1) { carry += out[at] * from; out[at] = carry % to; carry = Math.floor(carry / to); }
    while (carry) { out.push(carry % to); carry = Math.floor(carry / to); }
  }
  return out;
}
const short = (/** @type {number} */ size) => { if (size > MAX_BASE58) throw new TextProblem(t`Base58 is for short texts, up to ${MAX_BASE58} characters.`); };
/** @param {string} text */
function toBase58(text) {
  const bytes = bytesOf(text);
  short(bytes.length);
  const zeros = bytes.findIndex(byte => byte !== 0);
  return '1'.repeat(zeros < 0 ? bytes.length : zeros) + rebase(bytes, 256, 58).reverse().map(digit => LETTERS58[digit]).join('');
}
/** @param {string} text */
function fromBase58(text) {
  const letters = clean(text, /[^1-9A-HJ-NP-Za-km-z]/u, 'Base58');
  short(letters.length);
  const zeros = /^1*/.exec(letters)?.[0].length || 0;
  return textOf(Uint8Array.from([...new Array(zeros).fill(0), ...rebase(Array.from(letters, letter => LETTERS58.indexOf(letter)), 58, 256).reverse()]));
}

// --- Hex and binary ---

/** @param {Uint8Array} bytes @param {number} base @param {number} size @param {string} between */
const digits = (bytes, base, size, between) => Array.from(bytes, byte => byte.toString(base).padStart(size, '0')).join(between);
/** @param {string} text @returns {Bytes} */
export function readHex(text) {
  const found = clean(text.replace(/0x|\\x|[:,]/gi, ' '), /[^0-9a-f]/iu, 'Hex');
  if (found.length % 2) throw incomplete('Hex');
  return Uint8Array.from({ length: found.length / 2 }, (_, at) => parseInt(found.slice(at * 2, at * 2 + 2), 16));
}
/** @param {string} text */
function fromBinary(text) {
  const found = clean(text, /[^01]/u, t('binary numbers'));
  if (found.length % 8) throw new TextProblem(t('Binary numbers of a text come in groups of eight. Something is missing.'));
  return textOf(Uint8Array.from({ length: found.length / 8 }, (_, at) => parseInt(found.slice(at * 8, at * 8 + 8), 2)));
}

// --- Morse ---

const MORSE = new Map(('A.- B-... C-.-. D-.. E. F..-. G--. H.... I.. J.--- K-.- L.-.. M-- N-. O--- P.--. Q--.- R.-. S... T- U..- V...- W.-- X-..- Y-.-- Z--.. '
  + '0----- 1.---- 2..--- 3...-- 4....- 5..... 6-.... 7--... 8---.. 9----. ,--..-- ?..--.. \'.----. !-.-.-- /-..-. (-.--. )-.--.- &.-... :---... ;-.-.-. =-...- +.-.-. _..--.- ".-..-. $...-..- @.--.-. '
  + 'Ä.-.- Ö---. Ü..-- É..-.. Ñ--.-- À.--.- Ç-.-.. ß...--..').split(' ').map(entry => [entry[0], entry.slice(1)]));
MORSE.set('.', '.-.-.-').set('-', '-....-');
const HEARD = new Map([...MORSE].map(([letter, code]) => [code, letter]));
/** The letter without its accent, if Morse has none of its own. @param {string} letter */
const tapped = letter => MORSE.get(letter) || MORSE.get(letter.normalize('NFD')[0]);
/** @param {string} text */
const toMorse = text => text.split('\n').map(line => line.trim().split(/\s+/).map(word => Array.from(word.normalize('NFC'), letter => {
  const code = tapped(letter) || tapped(letter.toUpperCase());
  if (!code) throw new TextProblem(t`Morse code has no “${letter}”.`);
  return code;
}).join(' ')).join(' / ')).join('\n');
/** @param {string} text */
const fromMorse = text => text.replace(/[·•∙]/g, '.').replace(/[−–—_]/g, '-').split('\n').map(line => line.trim().split(/\s*[/|]\s*|\s{3,}/).map(word => word.split(/\s+/).filter(Boolean).map(code => {
  const letter = HEARD.get(code);
  if (!letter) throw new TextProblem(t`“${code.slice(0, 20)}” is no Morse code. Put a space between the letters, and a / between the words.`);
  return letter;
}).join('')).join(' ')).join('\n');

// --- Old ciphers ---

/** Change every letter from A to Z, and leave the rest. @param {string} text @param {(place: number) => number} change */
const letters = (text, change) => text.replace(/[a-z]/gi, letter => {
  const start = letter <= 'Z' ? 65 : 97;
  return String.fromCharCode(start + (((change(letter.charCodeAt(0) - start) % 26) + 26) % 26));
});
/** @param {string} text @param {{ key: string, way: string }} options */
function vigenere(text, { key, way }) {
  const steps = Array.from(key.normalize('NFD').toUpperCase().replace(/[^A-Z]/g, ''), letter => letter.charCodeAt(0) - 65);
  if (!steps.length) throw new TextProblem(t('Enter a word with letters from A to Z as the key.'));
  let at = 0;
  return letters(text, place => { const step = steps[at % steps.length]; at += 1; return way === 'back' ? place - step : place + step; });
}
/** @param {string} text @param {{ key: string, way: string }} options */
function xor(text, { key, way }) {
  const mask = bytesOf(key);
  if (!mask.length) throw new TextProblem(t('Enter a key.'));
  const bytes = way === 'back' ? readHex(text) : bytesOf(text);
  const mixed = bytes.map((byte, at) => byte ^ mask[at % mask.length]);
  return way === 'back' ? textOf(mixed) : digits(mixed, 16, 2, '');
}

/** @type {Record<string, (text: string, options?: any) => string>} */
export const CODES = {
  'base32': toBase32, 'from-base32': fromBase32, 'base58': toBase58, 'from-base58': fromBase58,
  'hex': text => digits(bytesOf(text), 16, 2, ' '), 'from-hex': text => textOf(readHex(text)),
  'binary': text => digits(bytesOf(text), 2, 8, ' '), 'from-binary': fromBinary,
  'morse': toMorse, 'from-morse': fromMorse,
  'rot13': text => letters(text, place => place + 13), 'atbash': text => letters(text, place => 25 - place),
  'caesar': (text, { shift, way }) => letters(text, place => (way === 'back' ? place - shift : place + shift)),
  vigenere, xor,
};
