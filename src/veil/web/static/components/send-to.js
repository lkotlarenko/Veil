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

/** @param {AddonInfo[]} choices @param {InputFile[]} files @returns {Promise<AddonInfo | null>} */
export async function chooseReceiver(choices, files) {
  /** @type {AddonInfo | null} */
  let chosen = null;
  const dialog = openDialog({ title: files.length === 1 ? 'What would you like to do?' : `What would you like to do with ${files.length} files?`, content: [
    h('div', { class: 'folder-list short' }, choices.map((addon, index) => h('button', { type: 'button', class: 'folder', data: index ? {} : { first: '' }, on: { click: () => { chosen = addon; dialog.close(); } } },
      icon(addon.icon), h('span', { class: 'stack stack-none' }, h('strong', {}, addon.accepts?.action || addon.name), h('span', { class: 'soft small' }, addon.description))))),
  ] });
  await dialog.closed;
  return chosen;
}
