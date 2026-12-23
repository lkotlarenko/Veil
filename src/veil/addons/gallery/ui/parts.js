/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What all parts of the Gallery share.

/** @typedef {import('../../../web/static/shell/host.js').Host} Host */
/** @typedef {import('../../../web/static/kit/events.js').Job} Job */
/** @typedef {{ id: number, name: string, place: string, kind: 'image' | 'video' | 'audio', size: number, modified: number, saved: boolean, stars: number, web: boolean, thumb: string, url: string, download_url: string }} GalleryItem */
/** @typedef {{ id: number, name: string, count: number, cover: string }} Album */
/** @typedef {{ folders: { id: number, name: string }[], albums: Album[], tags: { tag: string, count: number }[], films: boolean, links: boolean, deleted: number }} Library */

/** As many files as can be changed at once. */
export const MAX_CHANGED = 1000;
export const WEB = 0;
export const EMPTY = /** @type {Library} */ ({ folders: [], albums: [], tags: [], films: false, links: false, deleted: 0 });

/** @param {number} count */
export const filesText = count => `${count.toLocaleString()} ${count === 1 ? 'file' : 'files'}`;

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

/**
 * Choose one of the own folders, and a folder in it. Both can be used with a gamepad.
 * @param {Host} host @param {Library} library
 */
export function placeFields(host, library) {
  let folder = String(library.folders[0]?.id ?? '');
  const inside = host.textField({ label: 'Folder inside', help: 'Leave this empty to use the folder itself. Veil makes a new one if there is none with this name.', maxLength: 80, autocapitalize: 'sentences' });
  const { h } = host;
  return {
    element: h('div', { class: 'stack fill' },
      library.folders.length > 1 ? host.choiceField({ label: 'Folder', options: library.folders.map(({ id, name }) => /** @type {[string, string]} */ ([String(id), name])), value: folder, onChange: next => { folder = next; } })
        : h('p', {}, 'Folder: ', h('strong', {}, library.folders[0]?.name || '')),
      inside.element),
    read: () => ({ folder: Number(folder), inside: inside.input.value }),
  };
}

/** Choose an album, or make a new one. @param {Host} host @param {Library} library @returns {Promise<{ id: number, name: string } | null>} */
export async function chooseAlbum(host, library) {
  const chosen = library.albums.length ? await host.choose('Add to which album?', [
    { value: 0, label: 'New album', icon: 'plus' },
    ...library.albums.map(album => ({ value: album.id, label: album.name, note: filesText(album.count), icon: 'images' })),
  ]) : 0;
  if (chosen === undefined) return null;
  return library.albums.find(album => album.id === chosen) || newAlbum(host);
}

/** @param {Host} host @returns {Promise<{ id: number, name: string } | null>} */
export async function newAlbum(host) {
  /** @type {{ id: number, name: string } | null} */
  let made = null;
  await host.askText({ title: 'New album', label: 'Name', confirm: 'Make album', maxLength: 80, help: 'An album collects files from all your folders. The files stay where they are.' }, async name => {
    made = { id: (await host.api('albums/new', { name })).id, name: name.trim() };
  });
  return made;
}
