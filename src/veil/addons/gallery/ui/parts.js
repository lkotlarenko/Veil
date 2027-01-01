/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What all parts of the Gallery share.

import { many, t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/shell/host.js').Host} Host */
/** @typedef {import('../../../web/static/kit/events.js').Job} Job */
/** @typedef {{ id: number, name: string, place: string, kind: 'image' | 'video' | 'audio', size: number, modified: number, saved: boolean, stars: number, cover: boolean, web: boolean, change: boolean, motion: string | null, seconds: number | null, moving: string, folder: number, thumb: string, url: string, download_url: string }} GalleryItem */
/** ``motion`` of a file is its kind if it moves, '' if it does not, and null as long as nobody looked. */
/** @typedef {{ id: number, name: string, count: number, cover: string }} Album */
/** @typedef {{ id: number, name: string, inside: boolean, count?: number, covers?: string[] }} Folder ``inside`` tells whether there are folders in it. */
/** Where ``change`` is false, somebody may only look. The owner of Veil decides about that. */
/** @typedef {{ folders: { id: number, name: string, place: number, change: boolean, main?: boolean }[], albums: Album[], tags: { tag: string, count: number }[], films: boolean, links: boolean, deleted: number }} Library */

/** As many files as can be changed at once. */
export const MAX_CHANGED = 1000;
export const WEB = 0;
/** Two numbers that no folder has: above all chosen folders, and what is only a link. */
export const TOP = 0;
export const FROM_WEB = -1;
export const EMPTY = /** @type {Library} */ ({ folders: [], albums: [], tags: [], films: false, links: false, deleted: 0 });

/** @param {number} count */
export const filesText = count => many(count, '{n} file', '{n} files');

/** @param {number} count */
export const foldersText = count => many(count, '{n} folder', '{n} folders');

/** Wait until a job is done. @param {Host} host @param {Job} job @returns {Promise<Job>} */
export function finished(host, job) {
  return new Promise(resolve => {
    const stop = host.watchJob(job, now => {
      if (now.state === 'queued' || now.state === 'running') return;
      queueMicrotask(() => stop());
      resolve(now);
    });
  });
}

/** Choose an album, or make a new one. @param {Host} host @param {Library} library @returns {Promise<{ id: number, name: string } | null>} */
export async function chooseAlbum(host, library) {
  const chosen = library.albums.length ? await host.choose(t('Add to which album?'), [
    { value: 0, label: t('New album'), icon: 'plus' },
    ...library.albums.map(album => ({ value: album.id, label: album.name, note: filesText(album.count), icon: 'images' })),
  ]) : 0;
  if (chosen === undefined) return null;
  return library.albums.find(album => album.id === chosen) || newAlbum(host);
}

/** @param {Host} host @returns {Promise<{ id: number, name: string } | null>} */
export async function newAlbum(host) {
  /** @type {{ id: number, name: string } | null} */
  let made = null;
  await host.askText({ title: t('New album'), label: t('Name'), confirm: t('Create album'), maxLength: 80, help: t('An album collects files from all your folders. The files stay where they are.') }, async name => {
    made = { id: (await host.api('albums/new', { name })).id, name: name.trim() };
  });
  return made;
}

/** Versions before 0.12.0 kept saved files in the browser. Hand them over once. @param {Host} host */
export async function takeOldList(host) {
  const key = 'veil.saved.local.v1';
  /** @type {string[]} */
  let paths = [];
  try { paths = JSON.parse(host.memory.getItem(key) || '[]').map((/** @type {any} */ item) => item?.relative).filter(Boolean); } catch { return; }
  if (paths.length) await host.api('saved/import', { paths: paths.reverse().slice(0, 1000) });
  host.memory.removeItem(key);
}
