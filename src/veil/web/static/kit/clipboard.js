/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Copying a text, and saving it as a file of this device.

import { toast } from './dialog.js';
import { t } from './i18n.js';
import { kindOf } from './kinds.js';

/** @param {string} text @param {string} [message] @returns {Promise<boolean>} whether it was copied */
export async function copyText(text, message = t('Copied.')) {
  try { await navigator.clipboard.writeText(text); } catch {
    toast(t('This browser does not let Veil copy. Select the text to copy it.'), { problem: true });
    return false;
  }
  toast(message);
  return true;
}

/**
 * Copy a picture, so that it can be pasted anywhere. Browsers only take PNG, so it is drawn once more.
 * @param {string} url @param {string} [message] @returns {Promise<boolean>} whether it was copied
 */
export async function copyPicture(url, message = t('Copied.')) {
  const draw = async () => {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = new OffscreenCanvas(image.naturalWidth, image.naturalHeight);
    /** @type {OffscreenCanvasRenderingContext2D} */ (canvas.getContext('2d')).drawImage(image, 0, 0);
    return canvas.convertToBlob({ type: 'image/png' });
  };
  // Safari only allows this right after the press, so it gets the promise and not the picture.
  try { await navigator.clipboard.write([new ClipboardItem({ 'image/png': draw() })]); } catch {
    toast(t('This browser does not let Veil copy pictures. Download it instead.'), { problem: true });
    return false;
  }
  toast(message);
  return true;
}

/** The pictures that somebody pastes or drops. @param {DataTransfer | null} data @returns {File[]} */
export const picturesIn = data => [...(data?.files || [])].filter(file => file.type.startsWith('image/') || kindOf(file.name) === 'image');

/** @param {string} name @param {string | Blob} content */
export function saveFile(name, content) {
  const address = URL.createObjectURL(typeof content === 'string' ? new Blob([content], { type: 'text/plain' }) : content);
  const link = document.createElement('a');
  link.href = address;
  link.download = name.replace(/[\\/:*?"<>|\p{Cc}\p{Cf}]/gu, '_').slice(0, 150) || t('File');
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}
