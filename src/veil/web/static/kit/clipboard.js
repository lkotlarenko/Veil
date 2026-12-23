/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Copying a text, and saving it as a file of this device.

import { toast } from './dialog.js';

/** @param {string} text @param {string} [message] @returns {Promise<boolean>} whether it was copied */
export async function copyText(text, message = 'Copied.') {
  try { await navigator.clipboard.writeText(text); } catch {
    toast('This browser does not let Veil copy. Select the text to copy it.', { problem: true });
    return false;
  }
  toast(message);
  return true;
}

/** @param {string} name @param {string | Blob} content */
export function saveFile(name, content) {
  const address = URL.createObjectURL(typeof content === 'string' ? new Blob([content], { type: 'text/plain' }) : content);
  const link = document.createElement('a');
  link.href = address;
  link.download = name.replace(/[\\/:*?"<>|\p{Cc}\p{Cf}]/gu, '_').slice(0, 150) || 'File';
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}
