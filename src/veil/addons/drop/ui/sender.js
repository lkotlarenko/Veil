/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Sends files one after another in small parts. A lost connection only costs the current part.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ file: File, id: string, sent: number, done: number, speed: number, state: 'waiting' | 'sending' | 'lost' | 'failed', problem: string, abort: AbortController }} Sending
 */

const PART = 8000000; // As much as Veil takes at once, see PART in store.py.
const TRIES = 8; // In a row, without any progress in between.
const LONGEST_PAUSE = 15000;
const SPEED_EVERY = 500;
// The connection was lost, a part was damaged, or Veil has more or less of the file than we thought.
const TRY_AGAIN = ['offline', 'damaged', 'offset', 'gone'];

/** @param {ArrayBuffer} data */
async function checksum(data) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
  return Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
}

/** Wait, but not longer than until the network is back. @param {number} time @param {AbortSignal} signal @returns {Promise<void>} */
function pause(time, signal) {
  return new Promise(resolve => {
    const done = () => {
      clearTimeout(timer);
      removeEventListener('online', done);
      signal.removeEventListener('abort', done);
      resolve();
    };
    const timer = setTimeout(done, time);
    addEventListener('online', done);
    signal.addEventListener('abort', done);
  });
}

/** Keep the screen of a phone on. Otherwise it stops sending. @returns {Promise<() => void>} */
async function keepAwake() {
  try {
    const lock = await navigator.wakeLock.request('screen');
    return () => { void lock.release(); };
  } catch { return () => {}; } // Not every browser can do that.
}

/**
 * ``changed`` is called whenever the list or one of its files changes.
 * @param {Host} host
 * @param {string} base what the addresses of this Drop begin with
 * @param {(entry?: Sending) => void} changed
 */
export function createSender(host, base, changed) {
  /** @type {Sending[]} */
  const entries = [];
  let working = false;

  /** @param {Sending} entry */
  const send = async entry => {
    const { file, abort: { signal } } = entry;
    let tries = 0;
    let measured = performance.now();
    let before = entry.sent;
    /** @param {number} done */
    const moved = done => {
      entry.done = done;
      const now = performance.now();
      if (now - measured < SPEED_EVERY) return;
      const speed = Math.max(0, done - before) * 1000 / (now - measured);
      entry.speed = entry.speed ? entry.speed * 0.7 + speed * 0.3 : speed;
      measured = now;
      before = done;
      changed(entry);
    };
    for (;;) {
      try {
        if (!entry.id) {
          const started = await host.api(`${base}start`, { name: file.name, size: file.size });
          Object.assign(entry, { id: started.id, sent: 0, done: 0 });
        } else entry.sent = (await host.api(`${base}sent/${entry.id}`)).sent;
        while (entry.sent < file.size) {
          signal.throwIfAborted();
          const part = file.slice(entry.sent, entry.sent + PART);
          /** @type {ArrayBuffer} */
          let data;
          try { data = await part.arrayBuffer(); } catch { throw new Error(t('This file can no longer be read. Choose it again.')); }
          const start = entry.sent;
          const query = { from: String(start), sum: await checksum(data) };
          entry.sent = (await host.upload(`${base}part/${entry.id}`, query, new Blob([data]), done => moved(start + done * part.size), signal)).sent;
          if (entry.state === 'lost') entry.state = 'sending';
          tries = 0;
          moved(entry.sent);
          changed(entry);
        }
        signal.throwIfAborted();
        await host.api(`${base}finish`, { id: entry.id });
        return;
      } catch (error) {
        signal.throwIfAborted();
        const code = /** @type {{ code?: string }} */ (error).code || '';
        if (!TRY_AGAIN.includes(code) || tries >= TRIES) throw error;
        if (code === 'gone') entry.id = ''; // Veil was started again, or waited too long. Begin again.
        entry.state = 'lost';
        entry.speed = 0;
        changed(entry);
        await pause(Math.min(LONGEST_PAUSE, 1000 * 2 ** tries), signal);
        signal.throwIfAborted();
        tries += 1;
      }
    }
  };

  /** Let Veil delete what has arrived. It would also notice the silence. @param {Sending} entry */
  const forget = entry => { if (entry.id) void host.api(`${base}cancel`, { id: entry.id }).catch(() => {}); };

  /** @param {Sending} entry */
  const drop = entry => { const index = entries.indexOf(entry); if (index >= 0) entries.splice(index, 1); };

  const work = async () => {
    if (working) return;
    working = true;
    const sleep = await keepAwake();
    for (let entry; (entry = entries.find(item => item.state === 'waiting'));) {
      entry.state = 'sending';
      changed(entry);
      try {
        await send(entry);
        // Stopped while Veil was completing it.
        if (entry.abort.signal.aborted) { void host.api(`${base}remove`, { ids: [entry.id] }).catch(() => {}); continue; }
        drop(entry);
        changed();
      } catch (error) {
        if (entry.abort.signal.aborted) { forget(entry); continue; }
        entry.state = 'failed';
        entry.problem = host.explain(error);
        changed(entry);
      }
    }
    sleep();
    working = false;
  };

  return {
    entries: () => entries,
    active: () => entries.some(entry => entry.state !== 'failed'),
    /** @param {File[]} files */
    add: files => {
      for (const file of files) entries.push({ file, id: '', sent: 0, done: 0, speed: 0, state: 'waiting', problem: '', abort: new AbortController() });
      changed();
      void work();
    },
    /** @param {Sending} entry */
    again: entry => { entry.state = 'waiting'; changed(entry); void work(); },
    /** @param {Sending[]} stopped */
    stop: stopped => {
      for (const entry of stopped) {
        drop(entry);
        entry.abort.abort();
        forget(entry);
      }
      changed();
    },
  };
}

