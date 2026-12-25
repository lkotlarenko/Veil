/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Turns text files into text and back, and remembers earlier versions.

import { LOCALE, t } from '../../kit/i18n.js';
import { MAX_TEXT } from './convert.js';

export const MAX_FILE = 8_000_000;
export const TOO_MUCH = t`Text can have up to ${MAX_TEXT.toLocaleString(LOCALE)} characters here.`;

/**
 * Read the bytes of a file. Marks at its beginning stay, because the page shows what is hidden.
 * @param {ArrayBuffer} bytes
 */
export function decode(bytes) {
  if (bytes.byteLength > MAX_FILE) throw new Error(t`This file is too large. ${TOO_MUCH}`);
  const [first, second] = new Uint8Array(bytes);
  const wide = first === 0xff && second === 0xfe ? 'utf-16le' : first === 0xfe && second === 0xff ? 'utf-16be' : '';
  let text;
  if (wide) text = new TextDecoder(wide).decode(bytes);
  else {
    try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch { text = new TextDecoder('windows-1252').decode(bytes); }
    if (text.slice(0, 10_000).includes('\0')) throw new Error(t('This does not look like a text file.'));
  }
  if (text.length > MAX_TEXT) throw new Error(t`This file is too large. ${TOO_MUCH}`);
  return { text: text.replace(/\r\n?/g, '\n'), windows: text.includes('\r\n') };
}

/** @typedef {{ text: string, from: number, to: number }} Version the marked part belongs to it */

const MAX_VERSIONS = 100;
const MAX_KEPT = 20_000_000; // Characters of all versions together.

/** @param {Version} first */
export function createVersions(first) {
  let list = [first];
  let at = 0;
  return {
    now: () => list[at],
    /** @param {Version} version */
    add: version => {
      list = [...list.slice(0, at + 1), version].slice(-MAX_VERSIONS);
      let size = list.reduce((sum, item) => sum + item.text.length, 0);
      while (list.length > 2 && size > MAX_KEPT) size -= /** @type {Version} */ (list.shift()).text.length;
      at = list.length - 1;
    },
    /** @param {1 | -1} way @returns {Version | null} */
    go: way => { if (!list[at + way]) return null; at += way; return list[at]; },
    can: (/** @type {1 | -1} */ way) => !!list[at + way],
  };
}
