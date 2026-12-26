/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Runs one question to one Aidoku extension, and then ends. Deno starts it without any permission: it cannot
// read or write files, connect, start programs or see variables. What an extension wants from the internet, and
// everything it wants to keep, goes through the questions in channel.js, which Veil checks.

import { receive, send } from '../../../core/sandbox/channel.js';
import { fileOf, functionsFor, keepPicture } from './functions.js';
import { isOlder, olderFunctions, olderTasks } from './older.js';
import { decode, list, maybe, table, text, whole } from './postcard.js';
import * as shapes from './shapes.js';
import { Store } from './store.js';

/** @typedef {import('./functions.js').Run} Run @typedef {(...values: number[]) => number} Entry */

/** The numbers with which an extension says what went wrong. @type {Record<number, string>} */
const TROUBLE = { [-2]: 'unsupported', [-3]: 'network', [-4]: 'page', [-5]: 'script', [-6]: 'drawing', [-7]: 'text', [-8]: 'data', [-9]: 'data' };
const MAX_REQUESTS = 5000;

/** Something that an extension says went wrong. */
class Trouble extends Error {
  /** @param {string} kind @param {string} [message] */
  constructor(kind, message = '') { super(message); this.kind = kind; }
}

const { head: task, parts } = receive();
const store = new Store();
/** @type {Uint8Array[]} */
const partial = [];
/** @type {Run} */
const run = { store, saved: new Map(Object.entries(task.saved || {})), changes: {}, limit: null, partial: data => { if (partial.length < 1000) partial.push(data); } };
/** @type {Record<string, any>} */
let exports = {};
/** What only extensions of the older interface need. @type {ReturnType<typeof olderTasks> | null} */
let older = null;

/** @param {string} name @returns {boolean} */
const can = name => typeof exports[name] === 'function';

/** Call the extension and read what it returns. @template T @param {string} name @param {number[]} values @param {(data: Uint8Array) => T} read @returns {T} */
function call(name, values, read) {
  if (!can(name)) throw new Trouble('unsupported');
  const at = /** @type {Entry} */ (exports[name])(...values);
  if (at < 0) throw new Trouble(TROUBLE[at] || 'other');
  const size = store.number(at);
  if (size === -1) {
    const message = store.text(at + 12, store.number(at + 8) - 12) || '';
    exports.free_result?.(at);
    throw new Trouble('message', message.slice(0, 500));
  }
  const data = store.item(at);
  exports.free_result?.(at);
  return read(data);
}
/** @template T @param {import('./postcard.js').Shape<T>} shape @returns {(data: Uint8Array) => T} */
const as = shape => data => decode(shape, data);
/** @param {import('./postcard.js').Shape<any>} shape @param {any} value */
const give = (shape, value) => store.keepValue(shape, value);

// --- Pictures ---

/** How to ask for a picture. @param {string} url @param {Record<string, string> | null} [context] */
function requestFor(url, context = null) {
  if (older) return older.requestFor(url);
  if (!can('get_image_request')) return { url, headers: {} };
  try {
    const number = call('get_image_request', [give(text, url), context ? give(table, context) : -1], as(whole));
    const { request } = store.get(number);
    store.things.delete(number);
    return request?.url ? { url: request.url, headers: request.headers } : { url, headers: {} };
  } catch { return { url, headers: {} }; }
}

/** The covers of works, each with its request. @param {any[]} works */
function covers(works) {
  if (!can(older ? 'modify_image_request' : 'get_image_request')) return {};
  const urls = [...new Set(works.map(work => work.cover).filter(url => /^https?:/i.test(url || '')))].slice(0, MAX_REQUESTS);
  return Object.fromEntries(urls.map(url => [url, requestFor(url)]));
}

/** Let the extension change a picture, such as one whose parts were mixed up. @param {string} name @param {number[]} more */
function processed(name, more) {
  const picture = keepPicture(store, parts[1]);
  if (!picture) throw new Trouble('drawing');
  const { code, headers, request } = task.response;
  const answer = give(shapes.imageAnswer, { code, headers, request, image: picture });
  const found = store.get(call(name, [answer, ...more], as(whole))).picture;
  if (!found) throw new Trouble('drawing');
  return fileOf(found, true);
}

// --- What Veil can ask for ---

/** @param {any} found */
const listed = found => ({ ...found, covers: covers(found.entries) });
/** @param {any} value @returns {any[]} all works of a start page */
const worksOf = value => value.components.flatMap((/** @type {any} */ { value: { entries = [], links = [] } }) => [
  ...entries.map((/** @type {any} */ entry) => entry.manga || entry), ...links.map((/** @type {any} */ link) => link.value?.manga).filter(Boolean),
]);

/** @type {Record<string, () => any>} */
const TASKS = {
  look: () => ({ can: Object.keys(exports).filter(can) }),
  search: () => listed(call('get_search_manga_list', [store.keepText(task.words || ''), task.page, give(list(shapes.filterValue), task.filters)], as(shapes.mangaPage))),
  list: () => listed(call('get_manga_list', [give(shapes.listing, task.listing), task.page], as(shapes.mangaPage))),
  home: () => {
    let found = call('get_home', [], as(shapes.home));
    if (!found.components.length) {
      // Some sources only send the parts one by one.
      for (const data of partial) {
        const part = decode(shapes.homePart, data);
        if (part.type === 'layout') found = part.home;
        else { const at = found.components.findIndex((/** @type {any} */ { title, value }) => title === part.component.title && value.type === part.component.value.type); if (at < 0) found.components.push(part.component); else found.components[at] = part.component; }
      }
    }
    return { ...found, covers: covers(worksOf(found)) };
  },
  listings: () => call('get_listings', [], as(list(shapes.listing))),
  filters: () => call('get_filters', [], as(list(shapes.filter))),
  settings: () => call('get_settings', [], shapes.readSettings),
  update: () => {
    let found;
    try { found = call('get_manga_update', [give(shapes.manga, task.work), task.details ? 1 : 0, task.chapters ? 1 : 0], as(shapes.manga)); } catch (error) {
      if (!partial.length) throw error;
      found = decode(shapes.manga, /** @type {Uint8Array} */ (partial.at(-1)));
    }
    return { ...found, covers: covers([found]) };
  },
  pages: () => {
    const found = call('get_page_list', [give(shapes.manga, task.work), give(shapes.chapter, task.chapter)], as(list(shapes.page)));
    return found.slice(0, task.most).map(({ content }) => {
      switch (content.type) {
        case 'url': return { ...requestFor(content.url, content.context), context: content.context };
        case 'image': { const { picture } = store.get(content.image); store.things.delete(content.image); return picture ? { image: files.push(fileOf(picture, true)) - 1 } : { text: '' }; }
        case 'zip': return { zip: content.url, path: content.path };
        default: return { text: content.text };
      }
    });
  },
  page: () => { files.push(processed('process_page_image', [task.context ? give(table, task.context) : -1])); return {}; },
  cover: () => { files.push(processed('process_cover_image', [])); return {}; },
  requests: () => Object.fromEntries(task.urls.map((/** @type {string} */ url) => [url, requestFor(url)])),
  link: () => call('handle_deep_link', [give(text, task.url)], as(maybe(linked))),
  notify: () => { /** @type {Entry} */ (exports.handle_notification)?.(give(text, task.name)); return {}; },
  login: () => ({ good: call('handle_basic_login', [give(text, task.key), give(text, task.user), give(text, task.password)], data => data[0] === 1) }),
  // Extensions can change how they name works and chapters.
  migrate: () => task.keys.map((/** @type {[string, string | null]} */ [work, chapter]) => { try { return call('handle_key_migration', [chapter === null ? 0 : 1, give(text, work), chapter === null ? -1 : give(text, chapter)], as(text)); } catch { return null; } }),
};
const linked = { read: (/** @type {any} */ from) => ({ work: maybe(text).read(from), chapter: maybe(text).read(from), listing: maybe(shapes.listing).read(from) }), write: () => {} };

/** @type {Uint8Array[]} */
const files = [];
/** @type {any} */
let result = null;
/** @type {{ kind: string, message: string } | null} */
let trouble = null;
try {
  const module = new WebAssembly.Module(parts[0]);
  const isOld = isOlder(module);
  const functions = isOld ? olderFunctions(run) : functionsFor(run);
  if (WebAssembly.Module.imports(module).some(({ module: group, name, kind }) => kind !== 'function' || !functions[group]?.[name])) throw new Trouble('version');
  ({ exports } = new WebAssembly.Instance(module, /** @type {any} */ (functions)));
  store.memory = exports.memory;
  if (isOld) older = olderTasks({ run, exports, task, files, covers, refuse: kind => new Trouble(kind) });
  if (!can(isOld ? 'get_manga_list' : 'start') || !can('get_page_list') || !(store.memory instanceof WebAssembly.Memory)) throw new Trouble('version');
  if (older) older.start(); else exports.start();
  const work = (older ? older.tasks : TASKS)[task.do];
  if (!work) throw new Trouble('unsupported');
  result = work();
} catch (error) {
  trouble = error instanceof Trouble ? { kind: error.kind, message: error.message } : { kind: 'crash', message: '' };
}
send({ done: true, result, trouble, changes: run.changes, limit: run.limit }, trouble ? [] : files);
