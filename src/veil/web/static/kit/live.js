/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Something that is loaded again whenever it may have changed, and never shows an old answer after a newer one.

/** @template T @typedef {{ reload: () => Promise<void>, value: () => T | null, set: (next: T) => void }} Live */

const LONGEST_PRESS = 1000;

/** Wait until no button is held down. A button that is replaced between pressing and letting go would do nothing. */
async function calm() {
  if (!document.querySelector('button:active, a:active, summary:active, input:active')) return;
  await new Promise(done => {
    const stop = new AbortController();
    const end = () => { stop.abort(); clearTimeout(timer); setTimeout(done); }; // The click comes right after letting go.
    const timer = setTimeout(end, LONGEST_PRESS);
    for (const kind of ['pointerup', 'pointercancel', 'keyup']) addEventListener(kind, end, { capture: true, signal: stop.signal });
  });
}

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
      if (mine === run) await calm();
      if (mine === run) { value = next; draw(next); }
    } catch (error) { if (mine === run) failed(error); }
  };
  return { reload, value: () => value, /** Show an answer that came with a change. If something else can change the same thing meanwhile, use ``reload`` instead: the answer may be older than what is shown. */ set: next => { run += 1; value = next; draw(next); } };
}
