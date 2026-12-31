/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which of the shown pictures move, and how long videos are. Veil looks at a file when it is first seen, after the page is there.

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

const WAIT = 150;
/** As many files as one request can ask for. */
const AT_ONCE = 50;
/** Small files move as they are. For larger ones, Veil makes a small preview. */
const SMALL = 1_000_000;

/**
 * @param {import('./parts.js').Host} host
 * @param {{ item: (index: number) => GalleryItem | null | undefined, changed: (index: number) => void }} options
 */
export function createMotion(host, { item, changed }) {
  /** @type {Set<number>} */
  const wanted = new Set();
  let timer = 0;
  let busy = false;

  const ask = async () => {
    timer = 0;
    if (busy) return;
    busy = true;
    try {
      while (wanted.size) {
        const places = [...wanted].slice(0, AT_ONCE);
        for (const index of places) wanted.delete(index);
        const items = places.flatMap(index => { const found = item(index); return found && (found.motion === null || found.seconds === null) ? [found] : []; });
        if (!items.length) continue;
        /** @type {{ motion: Record<string, string | null>, seconds: Record<string, number | null> }} */
        const { motion, seconds } = await host.api('motion', { ids: items.map(({ id }) => id) });
        for (const one of items) {
          one.motion = motion[one.id] || '';
          one.seconds = seconds[one.id] ?? (one.id in seconds ? null : 0);
          if (one.motion) one.moving = `/api/addons/${host.addon.id}/moving/${one.id}?v=${one.modified}`;
        }
        for (const index of places) {
          const found = item(index);
          if (found?.motion || found?.seconds) changed(index);
          if (found?.seconds === null) wanted.add(index); // Veil had no time for this one yet.
        }
      }
    } catch { wanted.clear(); /* Only the signs are missing. */ } finally { busy = false; }
  };

  return {
    /** Find out about a file that is shown now. @param {number} index */
    need: index => {
      const found = item(index);
      if (!found || (found.motion !== null && found.seconds !== null)) return;
      wanted.add(index);
      timer ||= window.setTimeout(() => { void ask(); }, WAIT);
    },
    /** Where the picture for the grid is that moves. @param {GalleryItem} file */
    source: file => (!file.motion ? '' : file.size < SMALL ? file.url : file.moving),
  };
}
