/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Checksums of a text. The browser knows the SHA family. MD5 and CRC32 are only here because people still
// find them next to downloads: they show an accident, but no forgery.

/** @param {Uint8Array} bytes */
const hex = bytes => Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');

let table = /** @type {Uint32Array | null} */ (null);
/** @param {Uint8Array} bytes */
export function crc32(bytes) {
  table ??= Uint32Array.from({ length: 256 }, (_, value) => { for (let bit = 0; bit < 8; bit += 1) value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1; return value >>> 0; });
  let sum = 0xffffffff;
  for (const byte of bytes) sum = (sum >>> 8) ^ table[(sum ^ byte) & 255];
  return ((sum ^ 0xffffffff) >>> 0).toString(16).padStart(8, '0');
}

const TURNS = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
const SINES = Uint32Array.from({ length: 64 }, (_, index) => Math.floor(Math.abs(Math.sin(index + 1)) * 2 ** 32));

/** As RFC 1321 describes it. @param {Uint8Array} bytes */
export function md5(bytes) {
  const size = ((bytes.length + 8) >>> 6) + 1;
  const words = new Uint32Array(size * 16);
  for (let at = 0; at < bytes.length; at += 1) words[at >> 2] |= bytes[at] << ((at % 4) * 8);
  words[bytes.length >> 2] |= 0x80 << ((bytes.length % 4) * 8);
  words[size * 16 - 2] = bytes.length << 3;
  words[size * 16 - 1] = Math.floor(bytes.length / 2 ** 29);
  const sum = Uint32Array.of(0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476);
  for (let block = 0; block < words.length; block += 16) {
    let [a, b, c, d] = sum;
    for (let step = 0; step < 64; step += 1) {
      const round = step >> 4;
      const mixed = round === 0 ? (b & c) | (~b & d) : round === 1 ? (d & b) | (~d & c) : round === 2 ? b ^ c ^ d : c ^ (b | ~d);
      const from = round === 0 ? step : round === 1 ? (5 * step + 1) % 16 : round === 2 ? (3 * step + 5) % 16 : (7 * step) % 16;
      const all = (a + mixed + SINES[step] + words[block + from]) | 0;
      const turn = TURNS[round * 4 + (step % 4)];
      [a, d, c, b] = [d, c, b, (b + ((all << turn) | (all >>> (32 - turn)))) | 0];
    }
    sum[0] += a; sum[1] += b; sum[2] += c; sum[3] += d;
  }
  return hex(new Uint8Array(sum.buffer));
}

/** All checksums of a text, as it would be in a file. @param {string} text */
export async function checksums(text) {
  const bytes = new TextEncoder().encode(text);
  /** @type {[string, string][]} */
  const all = [];
  // Only pages with a secure connection have this. Veil's own pages always do.
  if (crypto.subtle) for (const name of ['SHA-256', 'SHA-512', 'SHA-1']) all.push([name, hex(new Uint8Array(await crypto.subtle.digest(name, bytes)))]);
  all.push(['MD5', md5(bytes)], ['CRC32', crc32(bytes)]);
  return { bytes: bytes.length, all };
}
