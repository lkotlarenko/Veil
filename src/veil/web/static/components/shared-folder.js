/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Asks into which folder new files go. Addons such as the Gallery share theirs.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { longList } from '../kit/long-list.js';
import { memory } from '../kit/memory.js';

/** @typedef {import('../kit/folders.js').Folder} Folder */

const LAST = 'veil.last-folder';

/** @returns {Promise<{ folders: Folder[], owners: { id: string, name: string }[] }>} */
export async function sharedFolders() { return api('/api/shared-folders'); }

/**
 * The default folder of this person, or else the one that was used last, or the only one. For one ``kind`` of files, such
 * as songs, it is the last one for them, or the one of an addon that is made for them.
 * @param {Folder[]} folders @param {string} [kind] @returns {Folder | null}
 */
export function usualFolder(folders, kind = '') {
  if (folders.length === 1) return folders[0];
  const main = folders.find(folder => folder.main);
  if (main && (!kind || !folders.some(folder => folder.made_for?.includes(kind)))) return main;
  const known = folders.filter(folder => folder.name === memory.getItem(kind ? `${LAST}.${kind}` : LAST));
  if (known.length === 1) return known[0];
  if (!kind) return null;
  const others = folders.filter(folder => !folder.made_for?.length);
  return folders.find(folder => folder.made_for?.includes(kind)) || usualFolder(others) || others[0] || null;
}

/** @param {Folder} folder @param {string} [kind] */
export function rememberFolder(folder, kind = '') { memory.setItem(kind ? `${LAST}.${kind}` : LAST, folder.name); }

/** Explain that there is no folder yet. @param {{ id: string, name: string }[]} owners */
function askForFolders(owners) {
  const owner = owners[0];
  if (owner) toast(t`Choose a folder in ${owner.name} first. Then you can save files there.`, { action: { label: t`Open ${owner.name}`, run: () => { location.hash = `#/${owner.id}`; } } });
  else toast(t('There is no folder to save files in.'), { problem: true });
}

/** @param {Folder[]} folders @param {string} inside the folder that Veil makes there @returns {Promise<Folder | null>} */
export async function askFolder(folders, inside) {
  /** @type {Folder | null} */
  let chosen = null;
  const rows = longList({ items: folders, text: folder => folder.name, row: (folder, index) => h('button', { type: 'button', class: 'folder', data: index ? {} : { first: '' }, on: { click: () => { chosen = folder; dialog.close(); } } }, icon('folder'), h('span', { class: 'any-name' }, folder.name)) });
  await rows.start();
  const note = h('p', { class: 'soft small' }, t`Veil makes a folder “${inside}” inside and never replaces your files.`);
  const dialog = openDialog({ title: t('Save to which folder?'), content: rows.search ? [rows.element] : [rows.element, note], ...(rows.search ? { top: [note, rows.search] } : {}) });
  await dialog.closed;
  rows.end();
  return chosen;
}

/**
 * Return the usual folder, or ask. ``several`` tells whether there is another choice.
 * @param {{ inside: string, choose?: boolean }} options
 * @returns {Promise<{ folder: Folder, several: boolean } | null>}
 */
export async function chooseSharedFolder({ inside, choose = false }) {
  const { folders, owners } = await sharedFolders();
  if (!folders.length) { askForFolders(owners); return null; }
  const several = folders.length > 1;
  const folder = (!choose || !several) && usualFolder(folders) || await askFolder(folders, inside);
  if (!folder) return null;
  rememberFolder(folder);
  return { folder, several };
}
