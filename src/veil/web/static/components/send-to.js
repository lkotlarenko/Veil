/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Offers to open files in another addon. Which ones can is written in their description.

import { openDialog } from '../kit/dialog.js';
import { h, icon } from '../kit/dom.js';
import { fits } from '../kit/kinds.js';

/**
 * ``ref`` stands for a file without telling where it is.
 * @typedef {{ ref: string, name: string, kind: string, size: number, thumb: string }} InputFile
 * @typedef {import('../shell/host.js').AddonInfo} AddonInfo
 */

/** The addons that take all of these files. @param {AddonInfo[]} addons @param {{ kind: string, name?: string }[]} files @param {string} [except] */
export function receivers(addons, files, except = '') {
  return addons.filter(({ id, accepts }) => id !== except && accepts && files.length && files.every(file => fits(file, accepts.kinds, accepts.endings)));
}

/**
 * Something else that can be done with the files. It comes before the other addons.
 * @typedef {{ icon: string, action: string, description: string, run: () => void }} Extra
 */

/** @param {AddonInfo[]} choices @param {InputFile[]} files @param {Extra[]} [extras] @param {string} [note] what to know before @returns {Promise<AddonInfo | null>} */
export async function chooseReceiver(choices, files, extras = [], note = '') {
  /** @type {AddonInfo | null} */
  let chosen = null;
  /** @type {Extra | null} */
  let extra = null;
  const rows = [
    ...extras.map(item => ({ icon: item.icon, action: item.action, description: item.description, choose: () => { extra = item; } })),
    ...choices.map(addon => ({ icon: addon.icon, action: addon.accepts?.action || addon.name, description: addon.description, choose: () => { chosen = addon; } })),
  ];
  const dialog = openDialog({ title: files.length === 1 ? 'What would you like to do?' : `What would you like to do with ${files.length} files?`, content: [
    note && h('p', { class: 'soft' }, note),
    h('div', { class: 'folder-list short' }, rows.map((row, index) => h('button', { type: 'button', class: 'folder', data: index ? {} : { first: '' }, on: { click: () => { row.choose(); dialog.close(); } } },
      icon(row.icon), h('span', { class: 'stack stack-none' }, h('strong', {}, row.action), h('span', { class: 'soft small' }, row.description))))),
  ] });
  await dialog.closed;
  /** @type {Extra | null} */ (extra)?.run();
  return chosen;
}
