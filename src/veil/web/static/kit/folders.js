/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a folder of the computer where Veil runs, by clicking.

import { api } from './api.js';
import { openDialog, showLoading } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';

/** @typedef {{ id: string, name: string, missing?: boolean }} Folder */

/** @returns {Promise<Folder | null>} */
export async function pickFolder() {
  /** @type {Folder | null} */
  let chosen = null;
  /** @type {Folder | null} */
  let current = null;
  const place = h('p', { class: 'soft', role: 'status' });
  const list = h('div', { class: 'folder-list' });
  const accept = button({ label: 'Choose this folder', kind: 'primary', disabled: true, onClick: () => { chosen = current; dialog.close(); } });
  const dialog = openDialog({ title: 'Choose a folder', content: [place, list, h('div', { class: 'dialog-actions' }, accept)] });

  /** @param {string} id @param {string} [from] the folder to focus */
  const open = async (id, from) => {
    accept.disabled = true; // A quick click must not choose the folder before.
    showLoading(list);
    try {
      const reply = await api('/api/folders', { id });
      current = id ? { id: reply.id, name: reply.name } : null;
      accept.disabled = !current;
      place.textContent = current ? `Folders in “${reply.name}”` : 'Folders on the computer where Veil runs';
      /** @param {string} label @param {string} name @param {string} target @param {string} [back] */
      const entry = (label, name, target, back) => h('button', { type: 'button', class: 'folder', data: { folder: target }, on: { click: () => { void open(target, back); } } }, icon(name), h('span', { class: 'cut' }, label));
      fill(list, reply.parent !== null && entry('Back', 'arrow-up', reply.parent, id),
        reply.folders.map((/** @type {Folder} */ folder) => entry(folder.name, 'folder', folder.id)),
        !reply.folders.length && h('p', { class: 'soft' }, 'There are no more folders inside.'),
        reply.more && h('p', { class: 'soft' }, 'Only the first 500 folders are shown.'));
    } catch (error) {
      fill(list, h('p', { class: 'problem' }, explain(error)), id && button({ label: 'Start again', onClick: () => { void open(''); } }));
    }
    const entries = /** @type {HTMLElement[]} */ ([...list.querySelectorAll('button')]);
    (entries.find(item => from && item.dataset.folder === from) || entries[current && entries.length > 1 ? 1 : 0] || accept).focus();
  };
  void open('');
  await dialog.closed;
  return chosen;
}
