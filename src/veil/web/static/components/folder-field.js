/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The part of a page that asks where results go: into a shared folder or to this device.

import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { memory } from '../kit/memory.js';
import { askFolder, rememberFolder, sharedFolders, usualFolder } from './shared-folder.js';

/** @typedef {import('../kit/folders.js').Folder} Folder */

const WAY = 'veil.save-way';
const PACK = 'veil.save-pack';
/** @type {[string, string][]} */
const WAYS = [['download', t('Download now')], ['folder', t('Save to folder')], ['both', t('Both')]];
/** @type {[string, string][]} */
const PACKS = [['zip', t('One ZIP file')], ['each', t('Separately')]];

/**
 * ``inside`` is the folder that Veil makes in the chosen one. With ``both``, results can also be saved and downloaded at once.
 * Then ``question`` returns what the server needs, see ``wanted_download`` in core/media/work.py.
 * @param {{ inside: string, download?: boolean, both?: boolean }} options
 */
export function folderField({ inside, download = true, both = false }) {
  /** @type {Folder[]} */
  let folders = [];
  /** @type {Folder | null} */
  let folder = null;
  let owner = { id: '', name: t('Gallery') };
  let kind = '';
  let way = memory.getItem(WAY) || '';
  let pack = memory.getItem(PACK) === 'each' ? 'each' : 'zip';
  let several = false;
  const saves = () => !both || way !== 'download';
  /** Whether songs, for example, have a folder of their own. Otherwise all files have the same one. */
  const made = () => (folders.some(item => item.made_for?.includes(kind)) ? kind : '');
  const area = h('div', { class: 'stack fill' });
  /** @param {string} label @param {[string, string][]} options @param {string} value @param {(key: string) => void} choose */
  const group = (label, options, value, choose) => h('div', { class: 'choice', role: 'group', 'aria-label': label }, options.map(([key, text]) => h('button', { type: 'button', 'aria-pressed': key === value, data: { key }, on: { click: () => {
    choose(key);
    draw();
    /** @type {HTMLElement | null} */ (area.querySelector(`[data-key="${key}"]`))?.focus();
  } } }, text)));
  const drawBoth = () => {
    const now = folder ? way || 'folder' : 'download';
    const loads = now !== 'folder';
    const change = button({ label: folder ? t('Change') : t('Choose folder'), icon: 'folder', about: folder?.name, onClick: async () => {
      const next = await askFolder(folders, inside);
      if (next) { folder = next; rememberFolder(next, made()); if (way === 'download') { way = 'folder'; memory.setItem(WAY, way); } }
      draw();
      /** @type {HTMLElement | null} */ (area.querySelector('[data-change]'))?.focus();
    } });
    change.dataset.change = '';
    fill(area,
      folder && group(t('Save results to'), WAYS, now, key => { way = key; memory.setItem(WAY, key); }),
      folder && now !== 'download' && h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'row' }, icon('folder'), h('strong', { class: 'any-name' }, `${folder.name} / ${inside}`), change),
        h('p', { class: 'soft small' }, t`${folder.shown_in ? t`The results appear in ${folder.shown_in.name} right away.` : t('The results go there right away.')} Veil never replaces a file.`)),
      loads && h('p', { class: 'row' }, icon('download'), t('The download starts as soon as the results are ready.')),
      loads && several && group(t('Several files'), PACKS, pack, key => { pack = key; memory.setItem(PACK, key); }),
      loads && several && pack === 'each' && h('p', { class: 'soft small' }, t('Your browser may ask whether Veil may download several files.')),
      !folder && h('p', { class: 'soft small' }, folders.length ? t('You can also save into one of your folders.') : t`Choose a folder in ${owner.name} to save results there.`),
      !folder && h('div', { class: 'row' }, folders.length ? change : owner.id && button({ label: t`Open ${owner.name}`, icon: 'images', onClick: () => { location.hash = `#/${owner.id}`; } })));
  };
  const draw = () => {
    if (both) { drawBoth(); return; }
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
  /** Where files go that are never downloaded with the others. */
  const value = () => (saves() ? folder : null);
  return {
    element: area, load, prefer, value,
    /** Say how many files there will be. @param {number} count */
    expect: count => { if (several === count > 1) return; several = count > 1; draw(); },
    question: () => ({ folder: value()?.id || '', download: value() && way !== 'both' ? '' : several ? pack : 'zip' }),
    /** The addon in which the results can be seen, if there is one. */
    owner: () => value()?.shown_in || null,
  };
}
