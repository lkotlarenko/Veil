/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Chance that nobody can guess. The browser gets it from the operating system.

const RANGE = 2 ** 32;
const pool = new Uint32Array(256);
let used = pool.length;

function next() {
  if (used >= pool.length) { crypto.getRandomValues(pool); used = 0; }
  const value = pool[used];
  pool[used] = 0; // Nothing of a password stays here.
  used += 1;
  return value;
}

/** A whole number from 0 up to but without ``limit``. Every one is equally likely. @param {number} limit at most 2³² */
export function below(limit) {
  const fair = RANGE - (RANGE % limit); // Without this, small numbers would come a little more often.
  let value = next();
  while (value >= fair) value = next();
  return value % limit;
}

/** @template T @param {ArrayLike<T>} list */
export const oneOf = list => list[below(list.length)];
