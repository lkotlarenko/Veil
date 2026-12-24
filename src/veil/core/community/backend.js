/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Runs one function of the program of an addon, and then ends. Deno starts it without any permission. What the
// program wants goes as a question to Veil, which checks it. docs/ADDON_SDK.md describes everything in ``veil``.

import { ask, receive, send } from '../sandbox/channel.js';

const { head: task, parts } = receive();

/** @param {Uint8Array} data */
function toText(data) {
  let text = '';
  for (let at = 0; at < data.length; at += 32768) text += String.fromCharCode(...data.subarray(at, at + 32768));
  return btoa(text);
}
/** @param {string} text */
const toBytes = text => Uint8Array.from(atob(text), letter => letter.charCodeAt(0));
/** @param {string | Uint8Array | ArrayBuffer} value */
const bytesOf = value => (typeof value === 'string' ? new TextEncoder().encode(value) : new Uint8Array(value));

/** @param {string} service @param {Record<string, unknown>} [given] */
function question(service, given = {}) {
  const { head } = ask({ ask: service, given });
  if (typeof head.problem === 'string') throw new Error(head.problem);
  return head.answer ?? null;
}

const veil = Object.freeze({
  /** The version of the SDK. It grows with what Veil offers. The same as ``SDK`` in core/manifest.py. */
  sdk: '1.2',
  /** Whether this Veil offers something, such as ``store.all``. @param {string} name */
  has: name => Boolean(String(name).split('.').reduce((/** @type {any} */ at, key) => (at && Object.hasOwn(at, key) ? at[key] : null), veil)),
  /** The values of the settings, also of secret ones. */
  settings: Object.freeze(task.settings),
  /** The files that the user handed over: ref, name, kind and size. */
  files: Object.freeze({
    list: () => task.files,
    /** @param {string} ref @param {number} [start] @param {number} [length] */
    read: async (ref, start, length) => { const { body, ...about } = question('files.read', { ref, start, length }); return { ...about, bytes: toBytes(body) }; },
  }),
  store: Object.freeze({
    /** @param {string} key */
    get: async key => question('store.get', { key }),
    /** @param {string} key @param {unknown} value */
    set: async (key, value) => { question('store.set', { key, value }); },
    /** @param {string} key */
    delete: async key => { question('store.delete', { key }); },
    /** @param {string} [start] */
    keys: async start => question('store.keys', { start }),
    /** @param {string} [start] */
    all: async start => question('store.all', { start }),
  }),
  cards: Object.freeze({
    keepers: async () => question('cards.keepers'),
    /** @param {string} keeper @param {string} deck @param {Record<string, unknown>[]} cards */
    keep: async (keeper, deck, cards) => question('cards.keep', { keeper, deck, cards }),
  }),
  /** @param {string} url @param {{ method?: string, headers?: Record<string, string>, body?: string | Uint8Array }} [options] */
  fetch: async (url, { method, headers, body } = {}) => {
    const { body: found, ...about } = question('fetch', { url, method, headers, body: body ? toText(bytesOf(body)) : undefined });
    const bytes = toBytes(found);
    return { ...about, ok: about.status >= 200 && about.status < 300, bytes, text: () => new TextDecoder().decode(bytes), json: () => JSON.parse(new TextDecoder().decode(bytes)) };
  },
  /** Let every open page of the addon hear ``host.onChange``. */
  tellPages: async () => { question('pages.tell'); },
  /** Only in tasks: say how far it is. @param {{ done?: number, total?: number, part?: number, text?: string }} state */
  progress: async state => { question('progress', { ...state }); },
  /** Only in tasks: write to the file that the user gets in the end. @param {string} name @param {string | Uint8Array} data */
  write: async (name, data) => {
    const bytes = bytesOf(data);
    for (let at = 0; at === 0 || at < bytes.length; at += 4 * 1024 ** 2) question('result.write', { name, body: toText(bytes.subarray(at, at + 4 * 1024 ** 2)) });
  },
});

// The usual output is the way to Veil. Notes for authors must not get in between.
console.log = console.info = console.debug = console.error;

/** @type {unknown} */
let result = null;
/** @type {string | null} */
let trouble = null;
try {
  const address = URL.createObjectURL(new Blob([parts[0]], { type: 'text/javascript' }));
  const { default: program } = await import(address);
  const group = program?.[task.group];
  if (!group || !Object.hasOwn(group, task.name) || typeof group[task.name] !== 'function') throw new Error('This function does not exist.');
  result = await group[task.name](task.data, veil);
  JSON.stringify(result);
} catch (error) {
  result = null;
  trouble = error instanceof Error ? error.message : String(error);
}
send({ done: true, result: result ?? null, trouble });
