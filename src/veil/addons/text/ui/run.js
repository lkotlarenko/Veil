/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Asks a worker. A task that takes too long is stopped together with its worker. This is what makes
// patterns safe: some need years for a short text, and nothing else could interrupt them.

import { t, workerAddress } from '../../kit/i18n.js';

/** @typedef {import('./worker.js').Tasks} Tasks */

const REST_AFTER = 30_000;

/** The task was stopped because its result is not needed any more. */
export class Stopped extends Error {}

/** @param {number} patience in milliseconds @param {string} reason what the user reads if it was not enough */
export function createRunner(patience, reason) {
  /** @type {Worker | null} */
  let worker = null;
  let last = 0;
  let resting = 0;
  /** @type {Map<number, { done: (result: any) => void, fail: (problem: Error) => void }>} */
  const waiting = new Map();

  /** What was asked before the worker had its words. @type {{ id: number, task: string, args: any[] }[]} */
  const early = [];
  let ready = false;

  const stop = (problem = /** @type {Error} */ (new Stopped())) => {
    clearTimeout(resting);
    worker?.terminate();
    worker = null;
    const tasks = [...waiting.values()];
    waiting.clear();
    for (const { fail } of tasks) fail(problem);
  };
  const start = () => {
    const fresh = new Worker(workerAddress('./worker.js', import.meta.url, 'text'), { type: 'module' });
    fresh.addEventListener('message', ({ data }) => {
      if (data === 'ready') { ready = true; early.splice(0).forEach(message => fresh.postMessage(message)); return; }
      const task = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.problem) task?.fail(new Error(data.problem)); else task?.done(data.result);
    });
    fresh.addEventListener('error', () => { if (worker === fresh) stop(new Error(t('This did not work. Please load the page again.'))); });
    worker = fresh;
    ready = false;
    early.length = 0;
  };
  return {
    /**
     * @template {keyof Tasks} T
     * @param {T} task @param {Parameters<Tasks[T]>} args @returns {Promise<Awaited<ReturnType<Tasks[T]>>>}
     */
    run: (task, ...args) => new Promise((resolve, reject) => {
      const id = last += 1;
      clearTimeout(resting);
      const timer = setTimeout(() => stop(new Error(reason)), patience);
      // An idle worker needs memory, so it goes after a while.
      const over = () => { clearTimeout(timer); clearTimeout(resting); if (!waiting.size && worker) resting = window.setTimeout(() => stop(), REST_AFTER); };
      waiting.set(id, { done: result => { over(); resolve(result); }, fail: problem => { over(); reject(problem); } });
      if (!worker) start();
      if (ready) worker?.postMessage({ id, task, args }); else early.push({ id, task, args });
    }),
    stop: () => stop(),
    busy: () => waiting.size > 0,
  };
}
