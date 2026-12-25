/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Writes a PDF with one picture on each page. The pictures go in as they are. Pages in black and white become much
// smaller and sharper, because they need only one bit for each pixel.

import { t } from '../../kit/i18n.js';

/** @typedef {{ width: number, height: number, bytes: Uint8Array<ArrayBuffer>, filter: 'DCTDecode' | 'FlateDecode', gray: boolean, bits: 1 | 8 }} Sheet */

const A4 = [595.28, 841.89];
const LETTER = [612, 792];

/** What a JPEG says about itself. @param {Uint8Array<ArrayBuffer>} bytes @returns {Sheet} */
export function jpegSheet(bytes) {
  let at = 2;
  while (at < bytes.length - 9) {
    if (bytes[at] !== 0xff) break;
    const kind = bytes[at + 1];
    if (kind === 0xff) { at += 1; continue; }
    if (kind >= 0xc0 && kind <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(kind)) {
      return { height: bytes[at + 5] * 256 + bytes[at + 6], width: bytes[at + 7] * 256 + bytes[at + 8], gray: bytes[at + 9] === 1, bits: 8, bytes, filter: 'DCTDecode' };
    }
    at += 2 + bytes[at + 2] * 256 + bytes[at + 3];
  }
  throw new Error(t('A page is damaged.'));
}

/** @param {import('./find.js').Pixels} page @returns {Promise<Sheet>} */
export async function blackSheet({ width, height, data }) {
  const line = Math.ceil(width / 8);
  const bits = new Uint8Array(line * height);
  for (let y = 0; y < height; y += 1) for (let x = 0; x < width; x += 1) if (data[(y * width + x) * 4 + 1] > 127) bits[y * line + (x >> 3)] |= 128 >> (x & 7);
  const packed = new Blob([bits]).stream().pipeThrough(new CompressionStream('deflate'));
  return { width, height, bytes: new Uint8Array(await new Response(packed).arrayBuffer()), filter: 'FlateDecode', gray: true, bits: 1 };
}

/** The size of the paper in points. @param {number} width @param {number} height @returns {number[]} */
export function paperSize(width, height) {
  const form = Math.max(width, height) / Math.min(width, height);
  const paper = [A4, LETTER].find(([short, long]) => Math.abs(long / short / form - 1) < 0.02);
  const [short, long] = paper || [A4[1] / form, A4[1]];
  return width > height ? [long, short] : [short, long];
}

/** @param {string} text as PDF wants it: UTF-16, in hexadecimal */
const written = text => `<FEFF${[...Array(text.length).keys()].map(at => text.charCodeAt(at).toString(16).padStart(4, '0')).join('').toUpperCase()}>`;

/** @param {string} title @param {Sheet[]} sheets @param {Awaited<ReturnType<typeof import('./text-layer.js').textLayer>>} [text] the invisible text of the same pages @returns {Blob} */
export function makePdf(title, sheets, text = null) {
  const after = 4 + sheets.length * 3; // The numbers of what follows the pages: their texts, and then the font.
  /** @type {BlobPart[]} */
  const parts = [];
  let length = 0;
  /** @type {number[]} */
  const places = [];
  const put = (/** @type {string | Uint8Array<ArrayBuffer>} */ part) => { const bytes = typeof part === 'string' ? new TextEncoder().encode(part) : part; parts.push(bytes); length += bytes.length; };
  const object = (/** @type {string} */ head, /** @type {Uint8Array<ArrayBuffer> | null} */ stream = null) => {
    places.push(length);
    put(`${places.length} 0 obj\n${head}\n`);
    if (stream) { put('stream\n'); put(stream); put('\nendstream\n'); }
    put('endobj\n');
  };
  put('%PDF-1.5\n%\u00e2\u00e3\n');
  object('<< /Type /Catalog /Pages 2 0 R >>');
  object(`<< /Type /Pages /Count ${sheets.length} /Kids [${sheets.map((_, at) => `${4 + at * 3} 0 R`).join(' ')}] >>`);
  object(`<< /Title ${written(title)} /Producer (Veil) >>`);
  sheets.forEach(({ width, height, bytes, filter, gray, bits }, at) => {
    const [wide, high] = paperSize(width, height).map(value => value.toFixed(2));
    const first = 4 + at * 3;
    const content = new TextEncoder().encode(`q ${wide} 0 0 ${high} 0 0 cm /Page Do Q`);
    object(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${wide} ${high}] /Resources << /XObject << /Page ${first + 2} 0 R >>${text?.pages[at] ? ` /Font << /F1 ${after + sheets.length} 0 R >>` : ''} >> /Contents ${text?.pages[at] ? `[${first + 1} 0 R ${after + at} 0 R]` : `${first + 1} 0 R`} >>`);
    object(`<< /Length ${content.length} >>`, content);
    object(`<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /${gray ? 'DeviceGray' : 'DeviceRGB'} /BitsPerComponent ${bits} /Filter /${filter} /Length ${bytes.length} >>`, bytes);
  });
  for (const part of text ? [...text.pages, ...text.font(after + sheets.length)] : []) object(part ? `${part.head}${part.bytes ? t` /Length ${part.bytes.length}` : ''} >>` : 'null', part?.bytes);
  const start = length;
  put(`xref\n0 ${places.length + 1}\n0000000000 65535 f \n${places.map(place => `${String(place).padStart(10, '0')} 00000 n \n`).join('')}`);
  put(`trailer\n<< /Size ${places.length + 1} /Root 1 0 R /Info 3 0 R >>\nstartxref\n${start}\n%%EOF\n`);
  return new Blob(parts, { type: 'application/pdf' });
}
