/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A long list of which only the visible parts are loaded.

const PAGE = 100;
const MAX_PAGES = 30;

/**
 * @template T
 * @param {{ load: (from: number, limit: number) => Promise<(T | null)[]>, changed: (from: number, to: number) => void, failed: (error: unknown) => void }} options
 */
export function createWindow({ load, changed, failed }) {
  /** @type {Map<number, (T | null)[]>} */
  let pages = new Map();
  /** @type {Map<number, Promise<void>>} */
  let pending = new Map();
  let count = 0;
  let run = 0;

  /** @param {number} number */
  const fetchPage = number => {
    const waiting = pending.get(number);
    if (waiting) return waiting;
    const mine = run;
    const work = load(number * PAGE, PAGE).then(items => {
      if (mine !== run) return;
      pages.set(number, items);
      while (pages.size > MAX_PAGES) {
        const far = [...pages.keys()].reduce((a, b) => (Math.abs(b - number) > Math.abs(a - number) ? b : a));
        pages.delete(far);
      }
      changed(number * PAGE, Math.min(count, (number + 1) * PAGE));
    }).catch(error => { if (mine === run) failed(error); }).finally(() => { if (mine === run) pending.delete(number); });
    pending.set(number, work);
    return work;
  };

  return {
    count: () => count,
    /** Undefined means not loaded yet, null means that it no longer exists. @param {number} index */
    item: index => pages.get(Math.floor(index / PAGE))?.[index % PAGE],
    /** @param {number} first @param {number} last */
    need: (first, last) => {
      const end = Math.min(count - 1, last);
      for (let number = Math.floor(Math.max(0, first) / PAGE); number <= Math.floor(end / PAGE); number += 1) if (!pages.has(number)) void fetchPage(number);
    },
    /** Wait for one item. Returns nothing if it is there already. @param {number} index */
    ready: index => (pages.has(Math.floor(index / PAGE)) ? undefined : fetchPage(Math.floor(index / PAGE))),
    /** Start with a new list of this length. @param {number} next */
    reset: next => {
      run += 1;
      count = next;
      pages = new Map();
      pending = new Map();
    },
  };
}
/** @template T @typedef {ReturnType<typeof createWindow<T>>} Window */
