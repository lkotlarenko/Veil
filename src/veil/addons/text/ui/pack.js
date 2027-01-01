/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Puts a whole text into as few characters as possible, and brings back exactly the same text.
// First it makes the bytes smaller in several ways and takes the best one. Then it writes them with many
// different characters. The first character tells how it was done, so opening needs no questions.

import { t } from '../../kit/i18n.js';
import { MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';
import { DENSITIES, dense, undense } from './dense.js';
import { squeeze, unsqueeze } from './squeeze.js';

/** @typedef {import('./dense.js').Density} Density */
/** @typedef {{ characters: number, bytes: number }} Size */
/** @typedef {'own' | 'deflate' | 'plain'} Way */

/** The own way is the best one, but it takes its time. Longer texts use what every browser has built in. */
const MAX_OWN = 500_000;
const MAX_BYTES = MAX_TEXT * 3;
const MEMORY = 22;
/** @type {Way[]} */
const WAYS = ['own', 'deflate', 'plain'];
/** The first character of a result, for every way. @type {Record<Density, string[]>} */
const TAGS = { wide: ['\ua490', '\ua491', '\ua492'], safe: ['\ua494', '\ua495', '\ua496'], emoji: ['\u{1f4e6}', '\u{1f9f3}', '\u{1f381}'], letters: ['\u00a7', '\u00b6', '\u00bf'], ascii: ['~', '^', '='] };
/** What apps put between characters, such as new lines. */
const BETWEEN = /[\s\u200b-\u200d\u2060\ufe0e\ufe0f\ufeff]+/gu;

/** UTF-8, but half an emoji stays what it is. @param {string} text */
export function bytesOf(text) {
  const encoder = new TextEncoder();
  if (!/[\ud800-\udfff]/u.test(text)) return encoder.encode(text);
  /** @type {number[]} */
  const out = [];
  for (const sign of text) {
    const code = /** @type {number} */ (sign.codePointAt(0));
    if (code >= 0xd800 && code <= 0xdfff) out.push(0xed, 0x80 | ((code >> 6) & 63), 0x80 | (code & 63));
    else for (const byte of encoder.encode(sign)) out.push(byte);
  }
  return Uint8Array.from(out);
}

/** @param {Uint8Array} data */
export function textOf(data) {
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  /** @type {string[]} */
  const parts = [];
  let from = 0;
  for (let at = data.indexOf(0xed); at >= 0; at = data.indexOf(0xed, at + 1)) {
    if (data[at + 1] < 0xa0 || at + 2 >= data.length) continue;
    parts.push(decoder.decode(data.subarray(from, at)), String.fromCharCode(0xd000 | ((data[at + 1] & 63) << 6) | (data[at + 2] & 63)));
    from = at + 3;
  }
  return parts.join('') + decoder.decode(data.subarray(from));
}

/** Eight bits that change if the text changes. @param {Uint8Array} data */
function checkOf(data) {
  let check = 0x5a;
  for (const value of data) { check ^= value; for (let bit = 0; bit < 8; bit += 1) check = check & 128 ? ((check << 1) ^ 7) & 255 : check << 1; }
  return check;
}

/** @param {Uint8Array} data @param {GenericTransformStream} through */
async function streamed(data, through) {
  const reader = new Blob([/** @type {Uint8Array<ArrayBuffer>} */ (data)]).stream().pipeThrough(through).getReader();
  /** @type {Uint8Array<ArrayBuffer>[]} */
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MAX_BYTES) { await reader.cancel(); throw new TextProblem(TOO_LONG); }
    parts.push(value);
  }
  return new Uint8Array(await new Blob(parts).arrayBuffer());
}

/** With the check before it, and a one after it, so that zeros at the end are not lost. @param {Uint8Array} data @param {number} check */
const framed = (data, check) => { const all = new Uint8Array(data.length + 2); all[0] = check; all.set(data, 1); all[data.length + 1] = 128; return all; };
/** @param {Uint8Array} data */
const unframed = data => { let end = data.length - 1; while (end > 0 && !data[end]) end -= 1; return end > 0 && data[end] === 128 ? { data: data.subarray(1, end), check: data[0] } : null; };

/** @param {Uint8Array} packed @param {Way} way */
async function opened(packed, way) {
  if (way === 'own') return unsqueeze(packed, MEMORY, MAX_BYTES);
  const inside = unframed(packed);
  return inside && way === 'deflate' ? { ...inside, data: await streamed(inside.data, new DecompressionStream('deflate-raw')) } : inside;
}

/** @param {string} text @returns {Size} */
export const sizeOf = text => { let signs = 0; for (const _ of text) signs += 1; return { characters: signs, bytes: bytesOf(text).length }; };

/** @param {string} text @param {Density} density */
async function read(text, density) {
  const sign = String.fromCodePoint(text.codePointAt(0) || 0);
  const way = WAYS[TAGS[density].indexOf(sign)];
  const packed = way && undense(text.slice(sign.length), density);
  if (!packed) return null;
  try {
    const inside = await opened(packed, way);
    return inside && checkOf(inside.data) === inside.check ? { text: textOf(inside.data), density, way } : null;
  } catch (error) { if (error instanceof TextProblem) throw error; return null; }
}

/**
 * The text in every density, always opened again and compared before anybody gets it.
 * @param {string} text
 * @returns {Promise<{ before: Size, way: Way, results: Record<Density, Size & { text: string }> }>}
 */
export async function pack(text) {
  const data = bytesOf(text);
  const check = checkOf(data);
  /** @type {[Way, Uint8Array][]} */
  const tried = [['plain', framed(data, check)], ['deflate', framed(await streamed(data, new CompressionStream('deflate-raw')), check)]];
  if (data.length <= MAX_OWN) tried.push(['own', squeeze(data, MEMORY, check)]);
  const [way, best] = tried.reduce((a, b) => (b[1].length < a[1].length ? b : a));
  const inside = await opened(best, way);
  if (!inside || inside.check !== check || textOf(inside.data) !== text) throw new TextProblem(t('This text could not be compressed without a loss, so nothing was changed.'));
  const results = /** @type {Record<Density, Size & { text: string }>} */ ({});
  for (const density of DENSITIES) {
    const packed = dense(best, density);
    const back = undense(packed, density);
    if (!back || best.some((value, at) => value !== (back[at] || 0))) throw new TextProblem(t('This text could not be compressed without a loss, so nothing was changed.'));
    const whole = TAGS[density][WAYS.indexOf(way)] + packed;
    results[density] = { ...sizeOf(whole), text: whole };
  }
  return { before: sizeOf(text), way, results };
}

/** Whether this looks like a result of ``pack``, without opening it. @param {string} text */
export function packedAs(text) {
  const sign = String.fromCodePoint(text.trimStart().codePointAt(0) || 32);
  return DENSITIES.find(density => TAGS[density].includes(sign) && undense([...text.replace(BETWEEN, '').slice(sign.length, 4000)].slice(0, 1500).join(''), density)) || null;
}

/** @param {string} text */
export async function unpack(text) {
  const clean = text.replace(BETWEEN, '');
  const density = clean && DENSITIES.find(name => TAGS[name].some(tag => clean.startsWith(tag)));
  const found = density ? await read(clean, density) : null;
  if (!found) throw new TextProblem(density ? t('This is not a compressed text, or a part of it is missing or was changed.') : t('This is not a compressed text. Compressed texts begin with a special character, so copy all of it.'));
  return { ...found, before: sizeOf(text), after: sizeOf(found.text) };
}
