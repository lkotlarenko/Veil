/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where songs from a web page go in a library: in which folder, and into which playlist. See core/sounds.py.

import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { memory } from '../kit/memory.js';
import { askText, choose } from '../kit/choose.js';

/** @typedef {{ id: string, name: string, folders: { id: string, name: string }[], playlists: { id: number, name: string }[] }} Library */

/** The folder is remembered for the next time, the playlist is not. @param {Library} library */
export function soundPlaceField({ id, name, folders, playlists }) {
  const key = `veil.sound-place.${id}`;
  let folder = folders.find(one => one.id === memory.getItem(key)) || folders[0];
  let playlist = 0;
  let fresh = '';
  const element = h('div', { class: 'stack fill' });
  /** @param {string} sign @param {string} label @param {string} value @param {(() => Promise<void>) | null} change */
  const line = (sign, label, value, change) => h('div', { class: 'row' }, icon(sign), h('span', { class: 'grow' }, h('span', { class: 'soft small' }, label), h('br'), h('strong', { class: 'any-name' }, value)),
    change && button({ label: t('Change'), about: label, onClick: async () => { await change(); draw(); /** @type {HTMLElement | null} */ (element.querySelector(`[aria-label*="${CSS.escape(label)}"]`))?.focus(); } }));
  const draw = () => fill(element,
    line('folder', t`Folder in ${name}`, folder?.name || '', folders.length > 1 ? async () => {
      const next = await choose(t`Folder in ${name}`, folders.map(one => ({ value: one.id, label: one.name, icon: 'folder' })), folder.id);
      if (next === undefined) return;
      folder = /** @type {typeof folder} */ (folders.find(one => one.id === next));
      memory.setItem(key, folder.id);
    } : null),
    line('list-music', t('Playlist'), fresh || playlists.find(one => one.id === playlist)?.name || t('None'), async () => {
      const next = await choose(t('Playlist'), [{ value: 0, label: t('None') }, { value: -1, label: t('New playlist…'), icon: 'plus' }, ...playlists.map(one => ({ value: one.id, label: one.name, icon: 'list-music' }))], playlist);
      if (next === undefined) return;
      if (next >= 0) { [playlist, fresh] = [next, '']; return; }
      await askText({ title: t('New playlist'), label: t('Name'), value: fresh, confirm: t('Choose'), maxLength: 120 }, async value => { [playlist, fresh] = [0, value.trim()]; });
    }));
  draw();
  return { element, /** What the server needs. */ value: () => ({ folder: folder?.id || '', playlist, new_playlist: fresh }) };
}
