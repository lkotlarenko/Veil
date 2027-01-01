/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The short moving previews of videos: where they are, and making those on the screen before somebody points at them.

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

const REST = 500; // Milliseconds without scrolling.

/** @param {import('./parts.js').Host} host @param {GalleryItem} item */
const has = ({ addon }, item) => !!addon.values.overviews && item.kind === 'video' && !item.web && !!item.thumb;

/** The address of a preview. It changes with the file and with the sound. @param {import('./parts.js').Host} host @param {GalleryItem} item */
export const filmOf = (host, item) => (has(host, item) ? host.url(`overview/${item.id}`, { v: `${item.modified}${host.addon.values.overview_sound ? 's' : ''}` }) : undefined);

/**
 * @param {import('./parts.js').Host} host
 * @param {{ visible: () => GalleryItem[], free: () => boolean }} options ``free`` is false while something covers the files
 */
export function createFilms(host, { visible, free }) {
  /** What was asked for already. @type {Set<string>} */
  const asked = new Set();
  let timer = 0;
  let working = false;
  /** One after the other, from the top. Whatever has left the screen is not made. */
  const work = async () => {
    if (working) return;
    working = true;
    try {
      while (!host.signal.aborted && host.root.isConnected && !document.hidden && free()) {
        const next = visible().find(item => has(host, item) && !asked.has(filmOf(host, item) || ''));
        if (!next) return;
        asked.add(filmOf(host, next) || '');
        if ((await host.api('overviews/make', { id: next.id })).later) { asked.delete(filmOf(host, next) || ''); return; }
      }
    } catch { /* Pointing at a video still makes its preview. */ } finally { working = false; }
  };
  return {
    /** Other files may be on the screen now. */
    look: () => {
      if (!host.addon.values.overviews || document.documentElement.dataset.motion === 'less') return;
      clearTimeout(timer);
      timer = window.setTimeout(() => { void work(); }, REST);
    },
  };
}
