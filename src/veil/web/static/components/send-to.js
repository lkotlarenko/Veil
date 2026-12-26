/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Offers to open files in another addon. Which ones can is written in their description.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { explain, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { fits } from '../kit/kinds.js';
import { chooseSharedFolder } from './shared-folder.js';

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

/**
 * An addon that takes new files, and which kinds. Without ``kinds``, it takes all of them.
 * @typedef {{ id: string, name: string, kinds?: string[] }} Keeper
 */

/** The addons that keep a copy of all these files. @param {{ kind: string }[]} files @param {string} [except] @returns {Promise<Keeper[]>} */
export async function keepersFor(files, except = '') {
  /** @type {{ keepers: Keeper[] }} */
  const { keepers } = await api('/api/files');
  return keepers.filter(({ id, kinds }) => id !== except && files.every(({ kind }) => !kinds || kinds.includes(kind)));
}

const SMALL = 100_000_000; // The same as MAX_AT_ONCE in core/shared.py.
const FEW = 50;

/**
 * Places where small files can be kept: a folder of the Gallery, and addons such as Drop.
 * @param {InputFile[]} files @param {{ self: string, inside: string }} options ``inside`` is the folder that Veil makes in the chosen one
 * @returns {Promise<Extra[]>}
 */
export async function placesFor(files, { self, inside }) {
  if (files.length > FEW || files.reduce((sum, file) => sum + file.size, 0) > SMALL) return [];
  const keepers = await keepersFor(files, self).catch(() => []);
  /** @param {() => Promise<void>} work */
  const calm = work => () => { void work().catch(error => toast(explain(error), { problem: true })); };
  /** @type {Extra[]} */
  const places = keepers.map(({ id, name }) => ({ icon: 'inbox', action: t`Save in ${name}`, description: t('It stays there until you delete it.'), run: calm(async () => {
    for (const { ref } of files) await api('/api/files/keep', { ref, keeper: id });
    toast(files.length === 1 ? t`Saved in ${name}.` : t`${files.length} files saved in ${name}.`);
  }) }));
  if (files.every(({ kind }) => ['image', 'video', 'audio'].includes(kind))) {
    places.unshift({ icon: 'folder-down', action: t('Save to a folder'), description: t('Keep it in one of the folders of your Gallery.'), run: calm(async () => {
      const place = await chooseSharedFolder({ inside });
      if (!place) return;
      const { names, folder } = await api('/api/files/save', { refs: files.map(({ ref }) => ref), folder: place.folder.id });
      toast(names.length === 1 ? t`Saved as “${names[0]}” in “${folder}”.` : t`${names.length} files saved in “${folder}”.`);
    }) });
  }
  return places;
}

/**
 * Give one file to somebody who uses this Veil. A copy goes into an addon that lends files, and the dialog there asks who may see it.
 * @param {{ kind: string, size?: number }} file @param {{ addons: AddonInfo[], household: boolean, ref: () => Promise<string> | string }} options ``ref`` is only asked if somebody wants this
 * @returns {Extra[]}
 */
export function peopleFor({ kind, size = 0 }, { addons, household, ref }) {
  const lender = household && kind && size <= SMALL ? addons.find(({ lends }) => lends) : null;
  return !lender ? [] : [{ icon: 'share-2', action: t('Give to somebody here'), description: t`A copy goes into ${lender.name}, and you choose who sees it.`, run: () => {
    void (async () => {
      const from = await ref();
      const { item, name } = await api('/api/files/lend', { ref: from, keeper: lender.id });
      const { shareDialog } = await import('../shell/shares.js');
      await shareDialog({ addon: lender.id, kind: lender.lends || '', item, title: name });
    })().catch(error => toast(explain(error), { problem: true }));
  } }];
}

/** What an addon would do with these files. @param {AddonInfo} addon @param {{ kind: string }[]} files */
export const actionFor = ({ accepts, name }, files) => (files.every(({ kind }) => kind === files[0].kind) && accepts?.actions?.[files[0].kind]) || accepts?.action || name;

/** @param {AddonInfo[]} choices @param {InputFile[]} files @param {Extra[]} [extras] @param {string} [note] what to know before @returns {Promise<AddonInfo | null>} */
export async function chooseReceiver(choices, files, extras = [], note = '') {
  /** @type {AddonInfo | null} */
  let chosen = null;
  /** @type {Extra | null} */
  let extra = null;
  const rows = [
    ...extras.map(item => ({ icon: item.icon, action: item.action, description: item.description, choose: () => { extra = item; } })),
    ...choices.map(addon => ({ icon: addon.icon, action: actionFor(addon, files), description: addon.description, choose: () => { chosen = addon; } })),
  ];
  const dialog = openDialog({ title: files.length === 1 ? t('What would you like to do?') : t`What would you like to do with ${files.length} files?`, content: [
    note && h('p', { class: 'soft' }, note),
    h('div', { class: 'folder-list short' }, rows.map((row, index) => h('button', { type: 'button', class: 'folder', data: index ? {} : { first: '' }, on: { click: () => { row.choose(); dialog.close(); } } },
      icon(row.icon), h('span', { class: 'stack stack-none' }, h('strong', {}, row.action), h('span', { class: 'soft small' }, row.description))))),
  ] });
  await dialog.closed;
  /** @type {Extra | null} */ (extra)?.run();
  return chosen;
}
