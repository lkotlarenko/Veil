/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Offers to open files in another addon. Which ones can is written in their description.

import { openDialog } from '../kit/dialog.js';
import { h, icon } from '../kit/dom.js';

/**
 * ``ref`` stands for a file without telling where it is.
 * @typedef {{ ref: string, name: string, kind: string, size: number, thumb: string }} InputFile
 * @typedef {import('../shell/host.js').AddonInfo} AddonInfo
 */

/** @param {AddonInfo[]} addons @param {string[]} kinds @param {string} [except] */
export function receivers(addons, kinds, except = '') {
  return addons.filter(({ id, accepts }) => id !== except && accepts && kinds.length && kinds.every(kind => accepts.kinds.includes(kind)));
}

/**
 * Something else that can be done with the files. It comes before the other addons.
 * @typedef {{ icon: string, action: string, description: string, run: () => void }} Extra
 */

/** @param {AddonInfo[]} choices @param {InputFile[]} files @param {Extra[]} [extras] @returns {Promise<AddonInfo | null>} */
export async function chooseReceiver(choices, files, extras = []) {
  /** @type {AddonInfo | null} */
  let chosen = null;
  /** @type {Extra | null} */
  let extra = null;
  const rows = [
    ...extras.map(item => ({ icon: item.icon, action: item.action, description: item.description, choose: () => { extra = item; } })),
    ...choices.map(addon => ({ icon: addon.icon, action: addon.accepts?.action || addon.name, description: addon.description, choose: () => { chosen = addon; } })),
  ];
  const dialog = openDialog({ title: files.length === 1 ? 'What would you like to do?' : `What would you like to do with ${files.length} files?`, content: [
    h('div', { class: 'folder-list short' }, rows.map((row, index) => h('button', { type: 'button', class: 'folder', data: index ? {} : { first: '' }, on: { click: () => { row.choose(); dialog.close(); } } },
      icon(row.icon), h('span', { class: 'stack stack-none' }, h('strong', {}, row.action), h('span', { class: 'soft small' }, row.description))))),
  ] });
  await dialog.closed;
  /** @type {Extra | null} */ (extra)?.run();
  return chosen;
}
