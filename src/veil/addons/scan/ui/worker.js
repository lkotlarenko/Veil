/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The heavy work, away from the page, so that the page stays quick.

import { findPaper } from './find.js';
import { makePage } from './flatten.js';

/** @typedef {import('./find.js').Pixels} Pixels */

/** @type {Pixels | null} */
let photo = null;

const TASKS = {
  /** @param {Pixels} next */
  open: next => { photo = next; },
  find: () => photo && findPaper(photo),
  /** @param {import('./flatten.js').Recipe} recipe @param {number} edge */
  make: (recipe, edge) => photo && makePage(photo, recipe, edge),
};
/** @typedef {typeof TASKS} Tasks */

self.addEventListener('message', ({ data: { id, task, args } }) => {
  try {
    const result = /** @type {any} */ (TASKS)[task](...args);
    /** @type {any} */ (self).postMessage({ id, result }, result?.data ? [result.data.buffer] : []);
  } catch (error) { postMessage({ id, problem: String(error) }); }
});
