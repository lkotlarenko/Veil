/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The part of a page that asks where results go: into a shared folder or to this device.

import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { askFolder, rememberFolder, sharedFolders, usualFolder } from './shared-folder.js';

/** @typedef {import('../kit/folders.js').Folder} Folder */

/** @param {{ inside: string, download?: boolean }} options ``inside`` is the folder that Veil makes in the chosen one */
export function folderField({ inside, download = true }) {
  /** @type {Folder[]} */
  let folders = [];
  /** @type {Folder | null} */
  let folder = null;
  let owner = { id: '', name: t('Gallery') };
  let kind = '';
  /** Whether songs, for example, have a folder of their own. Otherwise all files have the same one. */
  const made = () => (folders.some(item => item.made_for?.includes(kind)) ? kind : '');
  const area = h('div', { class: 'stack fill' });
  const draw = () => {
    const change = button({ label: folder ? t('Change') : t('Choose folder'), icon: 'folder', onClick: async () => {
      const next = await askFolder(folders, inside);
      if (next) { folder = next; rememberFolder(next, made()); }
      draw();
      /** @type {HTMLElement | null} */ (area.querySelector('button'))?.focus();
    } });
    fill(area,
      h('p', { class: 'row' }, icon(folder ? 'folder' : 'download'), folder ? h('span', {}, h('strong', {}, `${folder.name} / ${inside}`)) : download ? t('As a download for this device') : t('No folder chosen yet')),
      h('p', { class: 'soft small' }, folder ? t`${folder.shown_in ? t`The results appear in ${folder.shown_in.name} right away.` : t('The results go there right away.')} Veil never replaces a file.` : folders.length ? t('You can also save into one of your folders.') : t`Choose a folder in ${owner.name} to save results there.`),
      h('div', { class: 'row' }, folders.length ? change : owner.id && button({ label: t`Open ${owner.name}`, icon: 'images', onClick: () => { location.hash = `#/${owner.id}`; } }),
        folder && download && button({ label: t('Download instead'), kind: 'quiet', onClick: () => { folder = null; draw(); /** @type {HTMLElement | null} */ (area.querySelector('button'))?.focus(); } })));
  };
  const load = async () => {
    const reply = await sharedFolders();
    const first = !folders.length;
    folders = reply.folders;
    owner = reply.owners[0] || owner;
    folder = folders.find(item => item.id === folder?.id) || (first ? usualFolder(folders, made()) || folders[0] || null : null);
    draw();
  };
  /** Suggest the usual folder for one kind of files, such as songs. @param {string} next */
  const prefer = next => {
    if (kind === next) return;
    kind = next;
    if (folder) folder = usualFolder(folders, kind) || folder; // Without a folder, somebody wants a download.
    draw();
  };
  return { element: area, load, prefer, value: () => folder, /** The addon in which the results can be seen, if there is one. */ owner: () => folder?.shown_in || null };
}
