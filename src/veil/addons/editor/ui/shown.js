/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A canvas that always shows the newest preview, and remembers the last ones.

const SLOW = 250;

/**
 * ``painted`` is called after each new picture, ``slow`` when one takes a while, ``failed`` when there is none. ``path`` is what draws them.
 * @typedef {{ file: string, recipe: import('./edits.js').Recipe, edge: number, format: string, first?: number }} Question
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ canvas: HTMLCanvasElement, most: number, path?: string, painted: () => void, slow?: () => void, failed?: (error: unknown) => void }} options
 */
export function createShown(host, { canvas, most, path = 'preview', painted, slow = () => {}, failed = () => {} }) {
  /** @type {Map<string, ImageBitmap>} */
  const kept = new Map();
  let drawn = '';
  let wanted = '';
  let asking = false;

  /** @param {string} key @param {ImageBitmap} bitmap */
  const paint = (key, bitmap) => {
    drawn = key;
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
    canvas.hidden = false;
    painted();
  };

  const load = async () => {
    asking = true;
    while (wanted && wanted !== drawn) {
      const key = wanted;
      const timer = setTimeout(slow, SLOW);
      try {
        const bitmap = await host.picture(path, JSON.parse(key));
        kept.set(key, bitmap);
        for (const [old, item] of kept) { if (kept.size <= most) break; item.close(); kept.delete(old); }
        // A picture on the way is better than none, unless it belongs to another file.
        if (wanted && (key === wanted || JSON.parse(key).file === JSON.parse(wanted).file)) paint(key, bitmap);
      } catch (error) {
        if (key !== wanted) continue;
        canvas.hidden = true;
        drawn = '';
        failed(error);
        break;
      } finally { clearTimeout(timer); }
    }
    asking = false;
  };

  return {
    /** @param {Question} question */
    ask: question => {
      wanted = JSON.stringify(question);
      if (wanted === drawn) return;
      const ready = kept.get(wanted);
      if (ready) paint(wanted, ready);
      else if (!asking) void load();
    },
    /** Show nothing until something is asked for again. */
    clear: () => { wanted = ''; drawn = ''; canvas.hidden = true; },
  };
}
