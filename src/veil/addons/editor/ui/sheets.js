/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Frames of moving pictures, some at a time below each other in one picture. The newest are kept.

/**
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {{ bitmap: ImageBitmap, top: number, width: number, height: number }} Cell
 */

/** So many frames are in one answer, see EDGES in motion_desk.py. */
const TOGETHER = 16;

/**
 * ``count`` tells how many frames a file has.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ edge: number, most: number, count: (ref: string) => number }} options
 */
export function createSheets(host, { edge, most, count }) {
  /** @type {Map<string, Promise<ImageBitmap>>} */
  const kept = new Map();
  /** @param {string} ref @param {number} number @param {Partial<Recipe>} recipe */
  const sheet = (ref, number, recipe) => {
    const first = number * TOGETHER;
    const question = { file: ref, first, count: Math.min(TOGETHER, count(ref) - first), edge, recipe };
    const key = JSON.stringify(question);
    const known = kept.get(key) || host.picture('motion/show', question);
    kept.delete(key);
    kept.set(key, known); // The one used last is the last to go.
    known.catch(() => { if (kept.get(key) === known) kept.delete(key); });
    for (const [old, picture] of kept) {
      if (kept.size <= most) break;
      kept.delete(old);
      picture.then(bitmap => bitmap.close(), () => {});
    }
    return known;
  };
  return {
    /** @param {string} ref @param {number} frame @param {Partial<Recipe>} [recipe] @returns {Promise<Cell>} */
    get: async (ref, frame, recipe = {}) => {
      const number = Math.floor(frame / TOGETHER);
      const bitmap = await sheet(ref, number, recipe);
      const height = bitmap.height / Math.min(TOGETHER, count(ref) - number * TOGETHER);
      return { bitmap, top: (frame % TOGETHER) * height, width: bitmap.width, height };
    },
    clear: () => { for (const picture of kept.values()) picture.then(bitmap => bitmap.close(), () => {}); kept.clear(); },
  };
}
/** @param {HTMLCanvasElement} canvas @param {Cell} cell */
export function paint(canvas, { bitmap, top, width, height }) {
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  const pen = canvas.getContext('2d');
  pen?.clearRect(0, 0, width, height);
  pen?.drawImage(bitmap, 0, top, width, height, 0, 0, width, height);
}
