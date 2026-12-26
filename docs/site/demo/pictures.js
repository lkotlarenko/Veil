/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Pictures that somebody puts into a note or a document of the demo. They stay in this browser.

import { VeilError } from '../kit/api.js';
import { t } from '../kit/i18n.js';

/** @typedef {import('../../../src/veil/addons/notes/ui/pictures.js').Picture} Picture */

const EDGE = 1280; // The browser gives a website little room, so the demo keeps smaller pictures.

/** Keep a smaller version of a picture. @param {File} file @param {string} name @returns {Promise<Picture>} */
export async function shrink(file, name) {
  const bitmap = await createImageBitmap(file).catch(() => { throw new VeilError(t('This picture could not be read. It may be damaged.'), ''); });
  const scale = Math.min(1, EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [Math.max(1, Math.round(bitmap.width * scale)), Math.max(1, Math.round(bitmap.height * scale))];
  /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d')).drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const full = canvas.toDataURL('image/webp', 0.8);
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(byte => byte.toString(16).padStart(2, '0')).join('');
  const title = name.replace(/\.\w{1,5}$/, '').replace(/[[\]()`!\\/]/g, ' ').trim().slice(0, 80) || 'Picture';
  return { id, name: title, file: `${title}.webp`, size: file.size, width: canvas.width, height: canvas.height, full, small: full, download: full };
}
