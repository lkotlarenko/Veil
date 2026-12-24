/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the page of an addon by other people gets. It runs in a frame without any access to Veil. Everything
// that leaves the frame goes through ``ask`` to the page around it, and from there to checks on the server.
// docs/ADDON_SDK.md describes all of it.

import { hostKit } from '../components/host-kit.js';
import { definePrompts } from '../input/prompts.js';
import { toast } from '../kit/dialog.js';
import { explain } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { createLive } from '../kit/live.js';
import { chosenFiles } from './files.js';
import { taskPage } from './task-page.js';

/**
 * @typedef {{ id: string, name: string, description: string, icon: string, version: string, author: string,
 *   values: Record<string, any> }} GuestInfo
 * @typedef {{ ref: string, name: string, kind: string, size: number }} GivenFile
 * @typedef {(name: string, given?: Record<string, unknown>) => Promise<any>} Ask
 * @typedef {ReturnType<typeof createGuestHost>} GuestHost
 * @typedef {{ show: (path: string) => void | Promise<unknown>, receive?: (files: GivenFile[]) => void }} GuestPage
 */

// A browser never lets a page in a locked frame copy a picture, so nothing here promises it.
const { copyPicture: _unavailable, ...kit } = hostKit;

/** @param {string} text */
export const toBytes = text => Uint8Array.from(atob(text), letter => letter.charCodeAt(0));
/** @param {Uint8Array} data */
export function toText(data) {
  let text = '';
  for (let at = 0; at < data.length; at += 32768) text += String.fromCharCode(...data.subarray(at, at + 32768));
  return btoa(text);
}

/** @param {GuestInfo} addon @param {HTMLElement} root where the page draws itself @param {Ask} ask */
export function createGuestHost(addon, root, ask) {
  let prompts = 0;
  /** @param {string} name @param {Record<string, unknown>} [given] */
  const service = async (name, given = {}) => (await ask('service', { service: name, given })).answer;
  const host = {
    ...kit,
    addon, root,
    /** The version of the SDK. It grows with what Veil offers. The same as ``SDK`` in core/manifest.py. */
    sdk: '1.2',
    /** Whether this Veil offers something, such as ``shareFile`` or ``store.all``. @param {string} name @returns {boolean} */
    has: name => Boolean(String(name).split('.').reduce((/** @type {any} */ at, key) => (at && Object.hasOwn(at, key) ? at[key] : null), host)),

    // --- The program of the addon ---
    /** Call a function of ``routes`` in the backend. @param {string} name @param {unknown} [data] @returns {Promise<any>} */
    run: async (name, data = null) => (await ask('run', { name, data })).result,
    /** Start a function of ``tasks`` in the backend, for work that takes longer. @param {string} name @param {{ data?: unknown, files?: GivenFile[], title?: string }} [options] @returns {Promise<import('../kit/events.js').Job>} */
    startTask: async (name, { data = null, files = [], title = '' } = {}) => {
      const { job } = await ask('task', { name, data, files: files.map(file => file.ref), title });
      noteJob(job);
      return job;
    },
    /** @param {import('../kit/events.js').Job} job @param {(job: import('../kit/events.js').Job) => void} changed */
    watchJob: (job, changed) => { const stop = onNews(`job:${job.id}`, changed); queueMicrotask(() => changed(jobs.get(job.id) || job)); return stop; },
    /** The newest own task that is not finished. */
    runningJob: () => [...jobs.values()].find(job => !isFinished(job)),
    /** Let the user download the file that a task made. @param {{ id: string }} job */
    downloadJob: job => ask('jobs.download', { id: job.id }),
    /** Let the user put the file that a task made into another addon, such as the Gallery. @param {{ id: string }} job @returns {Promise<boolean>} whether that was done */
    keepJob: job => ask('jobs.keep', { id: job.id }),
    /** Learn that the backend called ``veil.tellPages()``, perhaps because of another device. @param {() => void} handler */
    onChange: handler => { onNews('changed', handler); },

    // --- Services. The manifest must ask for them. ---
    store: {
      /** @param {string} key @returns {Promise<any>} */
      get: key => service('store.get', { key }),
      /** @param {string} key @param {unknown} value @returns {Promise<void>} */
      set: (key, value) => service('store.set', { key, value }),
      /** @param {string} key @returns {Promise<void>} */
      delete: key => service('store.delete', { key }),
      /** @param {string} [start] @returns {Promise<string[]>} */
      keys: start => service('store.keys', { start }),
      /** Many values at once, by their names. @param {string} [start] @returns {Promise<Record<string, any>>} */
      all: start => service('store.all', { start }),
    },
    cards: {
      /** The addons that keep cards. @returns {Promise<{ id: string, name: string }[]>} */
      keepers: () => service('cards.keepers'),
      /** @param {string} keeper @param {string} deck @param {{ key: string, front: string, back: string, tags?: string[] }[]} cards @returns {Promise<{ added: number, changed: number, same: number, own: number }>} */
      keep: (keeper, deck, cards) => service('cards.keep', { keeper, deck, cards }),
    },
    /** Ask a server on the internet. Veil does it, so the server learns nothing about the browser. @param {string} url @param {{ method?: string, headers?: Record<string, string>, body?: string | Uint8Array }} [options] */
    fetch: async (url, { method, headers, body } = {}) => {
      const data = body === undefined ? undefined : toText(typeof body === 'string' ? new TextEncoder().encode(body) : body);
      const { body: found, ...about } = await service('fetch', { url: String(url), method, headers, body: data });
      const bytes = toBytes(found);
      const text = () => new TextDecoder().decode(bytes);
      return { .../** @type {{ status: number, url: string, headers: Record<string, string> }} */ (about), ok: about.status >= 200 && about.status < 300, bytes, text, json: () => JSON.parse(text()) };
    },
    /** Read a part of a file that the user handed over, up to 8 MB. @param {GivenFile} file @param {number} [start] @param {number} [length] @returns {Promise<Uint8Array>} */
    readFile: async (file, start = 0, length) => toBytes((await service('files.read', { ref: file.ref, start, length })).body),
    /** Let the user hand files to the addon, in a dialog of Veil. @param {{ kinds: string[], endings?: string[], most?: number }} options @returns {Promise<GivenFile[]>} empty if the user changed their mind */
    chooseFiles: ({ kinds, endings = [], most = 1 }) => ask('files.choose', { kinds, endings, most }),
    /** The part of a page in which files are chosen. @param {{ kinds: string[], endings?: string[], sorted?: boolean, changed: (files: GivenFile[]) => void, most?: number }} options */
    fileField: options => chosenFiles(host.chooseFiles, options),

    // --- What the browser only lets Veil do ---
    /** Copy a text. This only works while the user presses something. @param {string} text @param {string} [message] @returns {Promise<boolean>} whether it was copied */
    copyText: async (text, message = 'Copied.') => {
      try { await ask('text.copy', { text }); } catch (error) { toast(explain(error), { problem: true }); return false; }
      toast(message);
      return true;
    },
    /** Save a file on this device, after the user agreed. @param {string} name @param {string | Blob} content @returns {Promise<boolean>} whether it was saved */
    saveFile: (name, content) => ask('file.save', { name, content }),
    /**
     * Let the user save a file that this page made, put it into another addon, or open it there.
     * @param {{ name: string, kind: string, content: string | Blob }} file @returns {Promise<boolean>} whether something was done with it
     */
    shareFile: ({ name, kind, content }) => ask('file.share', { name, kind, content }),
    /**
     * Load something now and whenever the backend calls ``veil.tellPages()``.
     * @template T @param {() => Promise<T>} load @param {(value: T) => void} draw
     */
    live: (load, draw) => {
      const live = createLive({ load, draw, failed: error => toast(explain(error), { problem: true }) });
      onNews('changed', () => { void live.reload(); });
      return live;
    },

    // --- The place in Veil ---
    /** Change the part of the address behind the addon. Then Veil calls ``show``. @param {string} path */
    go: path => { void ask('go', { path }); },
    /** Open a website in a new tab, after the user agreed. @param {string} url */
    openLink: url => ask('link', { url }),
    /** Open the settings of the addon. @returns {Promise<boolean>} whether something was saved */
    openSettings: async () => { const { saved, values } = await ask('settings.open'); addon.values = values; return saved; },
    /** Change settings without a dialog. @param {Record<string, unknown>} values */
    saveSettings: async values => { addon.values = (await ask('settings.save', { values })).values; },
    /** Say what the buttons of a gamepad do while the focus is inside an element. @param {HTMLElement} element @param {[string[], string][]} set */
    showPrompts: (element, set) => { const id = `addon-${prompts += 1}`; definePrompts(id, set); element.dataset.prompts = id; },
    /** The address of a file next to the page, for pictures and sounds. @param {string} name */
    file: name => new URL(`../../addon/${name}`, import.meta.url).href,
    /** A whole form for an addon that makes a file from others. @param {import('./task-page.js').TaskPage} options */
    taskPage: options => taskPage(/** @type {any} */ (host), options),
  };
  // Links in texts lead to websites. The frame itself cannot open them.
  root.addEventListener('click', event => {
    const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
    if (!(link instanceof HTMLAnchorElement) || !['http:', 'https:'].includes(link.protocol) || link.target !== '_blank') return;
    event.preventDefault();
    host.openLink(link.href).catch(error => toast(explain(error), { problem: true }));
  });
  return host;
}
