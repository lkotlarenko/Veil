/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The invisible text of a PDF, so that people can search, mark and copy the words in its pictures.
//
// Every sign that occurs gets a number. The file never contains the text itself in a readable form, only these numbers
// and a table that says which sign each one means. So no text can become a command, and every script works. The font has
// one sign, a line without any thickness, because nobody ever sees it. Some programs skip signs that have no size.

import { t } from '../../kit/i18n.js';

/**
 * A line as the server gives it: [start, direction, [x1, y1, x2, y2], [[left, top, right, bottom, confidence, text], …]]
 * @typedef {[number, 0 | 1 | 2, number[], [number, number, number, number, number, string][]]} Line
 * @typedef {{ width: number, height: number, lines: Line[] }} Words
 * @typedef {{ head: string, bytes: Uint8Array<ArrayBuffer> | null }} Part ``head`` is an open dictionary
 */

const WIDE = 500; // The width of every sign in thousandths of its size. Each word is then stretched to its place.
const LETTERS = 65_000; // Numbers that a font can have.

const encode = (/** @type {string} */ text) => new TextEncoder().encode(text);
const hex = (/** @type {number} */ value) => value.toString(16).padStart(4, '0').toUpperCase();
const number = (/** @type {number} */ value) => (Number.isFinite(value) ? value : 0).toFixed(3);
/** Scripts that have no spaces between words. @param {string} sign */
const dense = sign => /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uff9f\u{20000}-\u{3ffff}]/u.test(sign);

/** A TrueType font whose second sign is a diagonal line without thickness. @returns {Uint8Array<ArrayBuffer>} */
function thinFont() {
  const words = (/** @type {number[]} */ ...values) => values.flatMap(value => [(value >> 8) & 255, value & 255]);
  const long = (/** @type {number} */ value) => words(value >>> 16, value & 0xffff);
  /** @type {[string, number[]][]} */
  const tables = [
    ['glyf', [...words(1, 0, 0xff38, WIDE, 800, 1, 0), 1, 1, ...words(0, WIDE, 0xff38, 1000)]],
    ['head', [...long(0x10000), ...long(0x10000), ...long(0), ...long(0x5f0f3cf5), ...words(0, 1000), ...Array(16).fill(0), ...words(0, 0xff38, WIDE, 800, 0, 8, 2, 0, 0)]],
    ['hhea', [...long(0x10000), ...words(800, 0xff38, 0, WIDE, 0, 0, WIDE, 1, 0, 0, 0, 0, 0, 0, 0, 1)]],
    ['hmtx', words(WIDE, 0, 0)],
    ['loca', words(0, 0, 12)],
    ['maxp', [...long(0x10000), ...words(2, 2, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0)]],
  ];
  const padded = (/** @type {number[]} */ data) => [...data, ...Array((4 - (data.length % 4)) % 4).fill(0)];
  const sum = (/** @type {number[]} */ data) => { let total = 0; const all = padded(data); for (let at = 0; at < all.length; at += 4) total = (total + ((all[at] << 24) | (all[at + 1] << 16) | (all[at + 2] << 8) | all[at + 3])) >>> 0; return total; };
  const head = [...long(0x10000), ...words(tables.length, 64, 2, 32)];
  /** @type {number[]} */
  const body = [];
  const start = head.length + tables.length * 16;
  for (const [name, data] of tables) {
    head.push(...encode(name), ...long(sum(data)), ...long(start + body.length), ...long(data.length));
    body.push(...padded(data));
  }
  const font = [...head, ...body];
  const place = start + tables.slice(0, 1).reduce((length, [, data]) => length + padded(data).length, 0) + 8;
  font.splice(place, 4, ...long((0xb1b0afba - sum(font)) >>> 0));
  return new Uint8Array(font);
}

/** Make a stream smaller, if this browser can. @param {string} head @param {Uint8Array<ArrayBuffer>} bytes @returns {Promise<Part>} */
async function packed(head, bytes) {
  if (!('CompressionStream' in window)) return { head, bytes };
  const small = new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
  return { head: `${head} /Filter /FlateDecode`, bytes: small };
}

/**
 * Write the words of one page at their places.
 * @param {Words} words @param {number[]} paper its size in points @param {(sign: string) => string} code
 */
function pageText({ width, height, lines }, [wide, high], code) {
  const [across, down] = [wide / width, high / height];
  const content = ['BT', '3 Tr'];
  let size = 0;
  for (const [, direction, base, words] of lines) {
    const [x1, y1, x2, y2] = [base[0] * across, high - base[1] * down, base[2] * across, high - base[3] * down];
    // Paper that lies a little askew has lines that do so, too. A steep one is a mistake of a very short line.
    const slope = x2 > x1 && Math.abs(y2 - y1) < (x2 - x1) / 3 ? (y2 - y1) / (x2 - x1) : 0;
    const angle = Math.atan(slope);
    const upright = direction === 2;
    const tall = Math.max(1, ...words.map(([left, top, right, bottom]) => (upright ? (right - left) * across : (bottom - top) * down)));
    if (tall.toFixed(3) !== size.toFixed(3)) { size = tall; content.push(`/F1 ${number(size)} Tf`); }
    words.forEach(([left, top, right, bottom, , text], at) => {
      const next = words[at + 1];
      const signs = [...text];
      const together = !!next && dense(signs.at(-1) || '') && dense([...next[5]][0] || '');
      let length = upright ? (bottom - top) * down : (right - left) * across;
      // Without spaces, a word reaches up to the next one. Otherwise a program could see a space there.
      if (together) { const until = upright ? (next[1] - top) * down : direction === 1 ? (right - next[2]) * across : (next[0] - left) * across; if (until > 0) length = until; }
      const [cos, sin] = [Math.cos(angle), Math.sin(angle)];
      const start = direction === 1 ? right : left;
      const place = upright ? [0, -1, 1, 0, left * across + tall * 0.2, high - top * down]
        : direction === 1 ? [-cos, -sin, -sin, cos, start * across, y1 + (start * across - x1) * slope]
          : [cos, sin, -sin, cos, start * across, y1 + (start * across - x1) * slope];
      const stretch = Math.max(0.1, (length / cos / (signs.length * size * WIDE / 1000)) * 100);
      content.push(t`${place.map(number).join(' ')} Tm ${number(stretch)} Tz <${signs.map(code).join('')}${next && !together ? code(' ') : ''}> Tj`);
    });
  }
  return `${[...content, 'ET'].join('\n')}\n`;
}

/**
 * The invisible text of some pages. Pages without words stay without it.
 * @param {{ paper: number[], words: Words | null }[]} pages
 * @returns {Promise<{ pages: (Part | null)[], font: (first: number) => Part[] } | null>} ``font`` gets the number of its first object
 */
export async function textLayer(pages) {
  if (!pages.some(({ words }) => words?.lines.length)) return null;
  /** @type {Map<string, number>} */
  const known = new Map();
  const code = (/** @type {string} */ sign) => {
    const clean = /[\p{Cc}\p{Cs}]/u.test(sign) ? '\ufffd' : sign;
    let found = known.get(clean);
    if (!found) { if (known.size >= LETTERS) return hex(1); found = known.size + 1; known.set(clean, found); }
    return hex(found);
  };
  const texts = [];
  for (const { paper, words } of pages) texts.push(words?.lines.length ? await packed('<<', encode(pageText(words, paper, code))) : null);
  const signs = [...known];
  const groups = Array.from({ length: Math.ceil(signs.length / 100) }, (_, at) => signs.slice(at * 100, at * 100 + 100));
  const table = `/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n${groups.map(group => t`${group.length} beginbfchar\n${group.map(([sign, value]) => `<${hex(value)}> <${Array.from({ length: sign.length }, (_, at) => hex(sign.charCodeAt(at))).join('')}>`).join('\n')}\nendbfchar\n`).join('')}endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n`;
  const glyphs = new Uint8Array((signs.length + 1) * 2).map((_, at) => at % 2); // Every number shows the same sign.
  const font = thinFont();
  const streams = [await packed('<<', encode(table)), await packed('<<', glyphs), await packed(`<< /Length1 ${font.length}`, font)];
  return { pages: texts, font: first => [
    { head: `<< /Type /Font /Subtype /Type0 /BaseFont /VeilText /Encoding /Identity-H /DescendantFonts [${first + 1} 0 R] /ToUnicode ${first + 3} 0 R`, bytes: null },
    { head: `<< /Type /Font /Subtype /CIDFontType2 /BaseFont /VeilText /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW ${WIDE} /FontDescriptor ${first + 2} 0 R /CIDToGIDMap ${first + 4} 0 R`, bytes: null },
    { head: `<< /Type /FontDescriptor /FontName /VeilText /Flags 4 /FontBBox [0 -200 ${WIDE} 800] /ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 800 /StemV 80 /FontFile2 ${first + 5} 0 R`, bytes: null },
    ...streams,
  ] };
}
