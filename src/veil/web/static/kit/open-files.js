/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Opens the window of the system for choosing files.

/** @typedef {(options: object) => Promise<{ getFile: () => Promise<File> }[]>} ShowPicker */

/** What a field accepts, in the words of the newer window. @param {string} accept @returns {object[]} */
function typesOf(accept) {
  const parts = accept.split(',').map(part => part.trim()).filter(Boolean);
  if (!parts.length) return [];
  const endings = parts.filter(part => part.startsWith('.'));
  const kinds = parts.filter(part => part.includes('/'));
  return [{ accept: { ...Object.fromEntries(kinds.map(kind => [kind, []])), ...(endings.length && { 'application/octet-stream': endings }) } }];
}

/**
 * Let somebody choose files for a field. Where the browser can do that, the window begins in the folder for downloads, and
 * the next time where they chose something before. Otherwise the browser decides.
 * @param {HTMLInputElement} input of the type ``file``. It hears of ``change`` as usual.
 */
export async function openFiles(input) {
  const show = /** @type {{ showOpenFilePicker?: ShowPicker }} */ (/** @type {unknown} */ (window)).showOpenFilePicker;
  // The window of a phone offers its pictures and its camera, which this one does not.
  if (!show || input.hasAttribute('capture') || !matchMedia('(any-pointer: fine)').matches) { input.click(); return; }
  /** @type {{ getFile: () => Promise<File> }[]} */
  let chosen;
  try {
    chosen = await show.call(window, { id: 'veil', startIn: 'downloads', multiple: input.multiple, types: typesOf(input.accept) });
  } catch (error) {
    if (!(error instanceof DOMException && error.name === 'AbortError')) input.click(); // The browser does not allow it here.
    return;
  }
  const files = new DataTransfer();
  for (const one of chosen) files.items.add(await one.getFile());
  input.files = files.files;
  input.dispatchEvent(new Event('change', { bubbles: true }));
}
