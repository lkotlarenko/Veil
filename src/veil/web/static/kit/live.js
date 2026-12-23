/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Something that is loaded again whenever it may have changed, and never shows an old answer after a newer one.

/** @template T @typedef {{ reload: () => Promise<void>, value: () => T | null, set: (next: T) => void }} Live */

/**
 * @template T
 * @param {{ load: () => Promise<T>, draw: (value: T) => void, failed: (error: unknown) => void }} options
 * @returns {Live<T>}
 */
export function createLive({ load, draw, failed }) {
  let run = 0;
  /** @type {T | null} */
  let value = null;
  const reload = async () => {
    run += 1;
    const mine = run;
    try {
      const next = await load();
      if (mine === run) { value = next; draw(next); }
    } catch (error) { if (mine === run) failed(error); }
  };
  return { reload, value: () => value, /** Show an answer that came with a change. */ set: next => { run += 1; value = next; draw(next); } };
}
