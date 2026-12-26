/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The older interface of Aidoku extensions, which lists for Rakuyomi still use. Extensions keep their values with the
// host here, and build them step by step. Everything that needs Veil goes through the functions of the newer
// interface, so an older extension can do nothing that a newer one cannot. The values follow the branch "legacy" of aidoku-rs.

import { readDate } from './dates.js';
import * as dom from './dom.js';
import { fileOf, functionsFor, keepPicture } from './functions.js';

/**
 * @typedef {import('./functions.js').Run} Run @typedef {import('./functions.js').Saved} Saved
 * @typedef {Record<string, Record<string, (...values: any[]) => any>>} Functions
 * @typedef {null | boolean | bigint | number | string | Moment | Nodes | any[] | Map<string, any>} Value whole numbers are bigint, others are number
 */

class Moment {
  /** @param {number} seconds */
  constructor(seconds) { this.seconds = seconds; }
}
class Nodes {
  /** @param {any[]} nodes */
  constructor(nodes) { this.nodes = nodes; }
}

const KINDS = { nothing: 0, whole: 1, number: 2, text: 3, bool: 4, list: 5, object: 6, date: 7, node: 8 };
const [MAX_ENTRIES, MAX_DEPTH, STANDARD_PERIOD] = [200_000, 100, 60];
const letters = new TextDecoder();

/** Whether a program uses this interface. @param {WebAssembly.Module} module */
export function isOlder(module) {
  const names = new Set(WebAssembly.Module.exports(module).map(({ name }) => name));
  return !names.has('start') && names.has('get_manga_list') && names.has('get_chapter_list') && names.has('get_page_list');
}

/** Read JSON, and keep whole numbers apart from others. @param {string} text @returns {Value} */
function fromJson(text) {
  let entries = 0;
  /** @param {any} value @param {number} depth @returns {Value} */
  const convert = (value, depth) => {
    entries += 1;
    if (entries > MAX_ENTRIES || depth > MAX_DEPTH) throw new Error('This is too much.');
    if (Array.isArray(value)) return value.map(item => convert(item, depth + 1));
    if (value && typeof value === 'object') return new Map(Object.entries(value).map(([key, item]) => [key, convert(item, depth + 1)]));
    return value;
  };
  const limits = [-(2n ** 63n), 2n ** 63n - 1n];
  return convert(JSON.parse(text, /** @type {any} */ ((/** @type {string} */ _key, /** @type {any} */ value, /** @type {{ source?: string } | undefined} */ context) => {
    if (typeof value !== 'number' || !/^-?\d{1,19}$/.test(context?.source ?? String(value))) return value;
    const whole = BigInt(context?.source ?? value);
    return whole < limits[0] || whole > limits[1] ? value : whole;
  })), 0);
}

/** The values of an extension. @param {import('./store.js').Store} store */
function valuesOf(store) {
  /** Lists and objects that are in more than one place. Like in Aidoku, a change is only made in one of them. @type {WeakSet<object>} */
  const shared = new WeakSet();
  /** @param {number} number @returns {Value | undefined} nothing if there is no such value */
  const read = number => {
    const thing = /** @type {any} */ (store.get(number));
    if (thing.data) return letters.decode(thing.data);
    if (thing.nodes) return new Nodes(thing.nodes);
    if (thing.node) return new Nodes([thing.node]);
    return thing.value;
  };
  /** Read a value that becomes a part of another one. @param {number} number */
  const part = number => { const value = read(number); if (value && typeof value === 'object') shared.add(value); return value; };
  /** @param {Value | undefined} value @returns {number} */
  const keep = value => {
    if (value === undefined) return -1;
    if (typeof value === 'string') return store.keepText(value);
    if (value instanceof Nodes) return store.keep(value.nodes.length === 1 ? { node: value.nodes[0] } : { nodes: value.nodes });
    if (value && typeof value === 'object') shared.add(value);
    return store.keep(/** @type {any} */ ({ value }));
  };
  /** Change a list or an object. @param {number} number @param {(value: any) => boolean} fits @param {(value: any) => void} work */
  const change = (number, fits, work) => {
    const thing = /** @type {any} */ (store.get(number));
    if (!fits(thing.value)) return;
    if (shared.has(thing.value)) thing.value = Array.isArray(thing.value) ? [...thing.value] : new Map(thing.value);
    if ((thing.value.length ?? thing.value.size) >= MAX_ENTRIES) throw new Error('This extension keeps too much.');
    work(thing.value);
  };
  return { read, part, keep, change };
}

const isList = (/** @type {any} */ value) => Array.isArray(value);
const isObject = (/** @type {any} */ value) => value instanceof Map;

/** @param {Value | undefined} value */
function kindOf(value) {
  switch (typeof value) {
    case 'bigint': return KINDS.whole;
    case 'number': return KINDS.number;
    case 'string': return KINDS.text;
    case 'boolean': return KINDS.bool;
    default: return isList(value) ? KINDS.list : isObject(value) ? KINDS.object : value instanceof Moment ? KINDS.date : value instanceof Nodes ? KINDS.node : KINDS.nothing;
  }
}

/** @param {Value | undefined} value @returns {bigint} */
function asWhole(value) {
  if (typeof value === 'bigint') return value;
  if (typeof value === 'boolean') return value ? 1n : 0n;
  if (typeof value === 'number') return Number.isFinite(value) ? BigInt.asIntN(64, BigInt(Math.trunc(value))) : 0n;
  return typeof value === 'string' && /^[+-]?\d{1,18}$/.test(value) ? BigInt(value) : 0n;
}

/** @param {Value | undefined} value @returns {number} */
function asNumber(value) {
  if (typeof value === 'bigint' || typeof value === 'number') return Number(value);
  return typeof value === 'string' && /^\s*[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?\s*$/i.test(value) ? Number(value) : -1;
}

/** What stays of an extension, as a value. @param {Saved | undefined} saved @returns {Value | undefined} */
const fromSaved = saved => (!saved ? undefined : saved[0] === 'int' ? BigInt(Math.trunc(saved[1])) : saved[0] === 'texts' ? [...saved[1]] : saved[1]);
/** @param {Value | undefined} value @returns {Saved | null} */
function toSaved(value) {
  switch (typeof value) {
    case 'boolean': return ['bool', value];
    case 'bigint': return ['int', Number(value)];
    case 'number': return ['float', value];
    case 'string': return ['text', value];
    default: return Array.isArray(value) && value.every(item => typeof item === 'string') ? ['texts', value] : null;
  }
}

/** All functions that an older extension can call. @param {Run} run @returns {Functions} */
export function olderFunctions(run) {
  const { store, saved } = run;
  const { read, part, keep, change } = valuesOf(store);
  const newer = /** @type {Functions} */ (functionsFor(run));
  /** An optional text. @param {number} at @param {number} size */
  const text = (at, size) => (size > 0 && at >= 0 ? store.text(at, size) || '' : '');
  /** How much of an answer was already read. @type {Map<number, number>} */
  const taken = new Map();
  /** Numbers below 0 all mean the same here. @param {(...values: any[]) => number} work @returns {(...values: any[]) => number} */
  const plain = work => (...values) => Math.max(-1, work(...values));
  /** @param {(value: any) => any} work @returns {(number: number) => number} */
  const about = work => number => { const value = read(number); return keep(value === undefined ? undefined : work(value)); };
  const phrase = (/** @type {any} */ value) => (value instanceof Nodes ? value.nodes.map((/** @type {any} */ node) => dom.textOf(node)).join(' ') : typeof value === 'string' ? value : undefined);
  const { html, net } = newer;

  return {
    env: { print: () => {}, abort: () => {} },
    std: {
      copy: about(value => value),
      destroy: number => { store.things.delete(number); taken.delete(number); },
      create_null: () => keep(null),
      create_int: value => keep(value),
      create_float: value => keep(value),
      create_string: (at, size) => keep(size ? store.text(at, size) ?? undefined : ''),
      create_bool: value => keep(value !== 0),
      create_array: () => store.keep(/** @type {any} */ ({ value: [] })),
      create_object: () => store.keep(/** @type {any} */ ({ value: new Map() })),
      create_date: seconds => keep(new Moment(seconds < 0 ? Date.now() / 1000 : seconds)),
      typeof: number => kindOf(read(number)),
      string_len: number => store.get(number).data?.length ?? -1,
      read_string: (number, at, size) => { const { data } = store.get(number); if (data && size >>> 0 <= data.length) store.write(at, data.subarray(0, size >>> 0)); },
      read_int: number => asWhole(read(number)),
      read_float: number => asNumber(read(number)),
      read_bool: number => { const value = read(number); return value === true || (typeof value === 'bigint' && value !== 0n) ? 1 : 0; },
      read_date: number => { const value = read(number); return value instanceof Moment ? value.seconds : 0; },
      read_date_string: (number, at, size, localeAt, localeSize, zoneAt, zoneSize) => {
        const value = read(number);
        return typeof value === 'string' ? readDate(value, text(at, size), text(localeAt, localeSize), text(zoneAt, zoneSize)) ?? -1 : -1;
      },
      object_len: number => { const value = read(number); return value instanceof Map ? value.size : 0; },
      object_get: (number, at, size) => { const value = read(number); return keep(value instanceof Map ? value.get(text(at, size)) : undefined); },
      object_set: (number, at, size, from) => { const value = part(from); if (value !== undefined) change(number, isObject, object => object.set(text(at, size), value)); },
      object_remove: (number, at, size) => change(number, isObject, object => object.delete(text(at, size))),
      object_keys: about(value => (value instanceof Map ? [...value.keys()] : undefined)),
      object_values: about(value => (value instanceof Map ? [...value.values()] : undefined)),
      array_len: number => { const value = read(number); return Array.isArray(value) ? value.length : 0; },
      array_get: (number, index) => { const value = read(number); return keep(Array.isArray(value) ? value[index] : undefined); },
      array_set: (number, index, from) => { const value = part(from); if (value !== undefined) change(number, isList, list => { if (index >= 0 && index < list.length) list[index] = value; }); },
      array_append: (number, from) => { const value = part(from); if (value !== undefined) change(number, isList, list => list.push(value)); },
      array_remove: (number, index) => change(number, isList, list => { if (index >= 0) list.splice(index, 1); }),
    },
    json: { parse: (at, size) => { const found = store.text(at, size); try { return found === null ? -1 : keep(fromJson(found)); } catch { return -1; } } },
    defaults: {
      get: (at, size) => keep(fromSaved(saved.get(text(at, size)))),
      set: (at, size, from) => {
        const [key, value] = [text(at, size), toSaved(read(from))];
        if (!key) return;
        if (value) saved.set(key, value); else saved.delete(key);
        run.changes[key] = value;
      },
    },
    net: {
      init: net.init, set_url: net.set_url, set_header: net.set_header, set_body: net.set_body, get_status_code: plain(net.get_status_code), get_header: plain(net.get_header), html: plain(net.html),
      send: number => { net.send(number); taken.delete(number); },
      close: number => { store.things.delete(number); taken.delete(number); },
      get_url: number => { const { request } = store.get(number); return request ? store.keepText(request.response?.url || request.url) : -1; },
      get_data_size: number => { const { request } = store.get(number); return request?.response ? request.response.data.length - (taken.get(number) || 0) : 0; },
      get_data: (number, at, size) => {
        const data = store.get(number).request?.response?.data;
        const from = taken.get(number) || 0;
        if (!data || size >>> 0 > data.length - from) return;
        store.write(at, data.subarray(from, from + (size >>> 0)));
        taken.set(number, from + (size >>> 0));
      },
      json: number => { const response = store.get(number).request?.response; try { return response ? keep(fromJson(letters.decode(response.data))) : -1; } catch { return -1; } },
      set_rate_limit: count => { run.limit = [count, run.limit?.[1] || STANDARD_PERIOD]; },
      set_rate_limit_period: seconds => { run.limit = [run.limit?.[0] || 0, seconds]; },
    },
    html: {
      ...Object.fromEntries(['attr', 'set_text', 'set_html', 'prepend', 'append', 'next', 'previous', 'base_uri', 'text', 'untrimmed_text', 'data', 'id', 'tag_name', 'class_name', 'has_class', 'has_attr', 'html', 'outer_html'].map(name => [name, plain(html[name])])),
      parse: plain(html.parse), parse_with_uri: plain(html.parse), parse_fragment: plain(html.parse_fragment), parse_fragment_with_uri: plain(html.parse_fragment),
      select: (number, at, size) => { const found = html.select(number, at, size); return found < 0 ? -1 : keep(read(found)); },
      body: about(value => { if (!(value instanceof Nodes)) return undefined; const [page] = value.nodes; const root = page?.childNodes?.find((/** @type {any} */ node) => node.tagName === 'html'); const body = root?.childNodes.find((/** @type {any} */ node) => node.tagName === 'body'); return body && new Nodes([body]); }),
      first: about(value => (value instanceof Nodes && value.nodes.length ? new Nodes(value.nodes.slice(0, 1)) : undefined)),
      last: about(value => (value instanceof Nodes && value.nodes.length ? new Nodes(value.nodes.slice(-1)) : undefined)),
      own_text: about(value => (value instanceof Nodes ? (value.nodes[0]?.childNodes ? dom.ownText(value.nodes[0]) : undefined) : typeof value === 'string' ? value : undefined)),
      array: about(value => (value instanceof Nodes ? value.nodes.map((/** @type {any} */ node) => new Nodes([node])) : undefined)),
      escape: about(value => { const found = phrase(value); return found === undefined ? undefined : dom.escape(found); }),
      unescape: about(value => { const found = phrase(value); return found === undefined ? undefined : dom.unescape(found); }),
    },
    aidoku: {
      create_manga: (id, idSize, cover, coverSize, title, titleSize, author, authorSize, artist, artistSize, words, wordsSize, url, urlSize, tags, tagSizes, tagCount, status, rating, viewer) => {
        const count = Math.min(Math.max(0, tagCount), 500);
        const found = Array.from({ length: tags > 0 && tagSizes > 0 ? count : 0 }, (_, index) => text(store.number(tags + index * 4), store.number(tagSizes + index * 4)));
        return keep(new Map(/** @type {[string, any][]} */ ([
          ['id', text(id, idSize)], ['cover_url', text(cover, coverSize)], ['title', text(title, titleSize)], ['author', text(author, authorSize)], ['artist', text(artist, artistSize)],
          ['description', text(words, wordsSize)], ['url', text(url, urlSize)], ['tags', found.filter(Boolean)], ['status', BigInt(status)], ['nsfw', BigInt(rating)], ['viewer', BigInt(viewer)],
        ])));
      },
      create_manga_result: (list, more) => { const manga = part(list); return keep(Array.isArray(manga) ? new Map(/** @type {[string, any][]} */ ([['manga', manga], ['has_next_page', more !== 0]])) : undefined); },
      create_chapter: (id, idSize, title, titleSize, volume, chapter, date, team, teamSize, url, urlSize, language, languageSize) => keep(new Map(/** @type {[string, any][]} */ ([
        ['id', text(id, idSize)], ['title', text(title, titleSize)], ['volumeNum', volume], ['chapterNum', chapter], ['dateUploaded', date], ['scanlator', text(team, teamSize)], ['url', text(url, urlSize)], ['lang', text(language, languageSize)],
      ]))),
      create_page: (index, url, urlSize, coded, codedSize, words, wordsSize) => keep(new Map(/** @type {[string, any][]} */ ([['index', BigInt(index)], ['imageUrl', text(url, urlSize)], ['base64', text(coded, codedSize)], ['text', text(words, wordsSize)]]))),
      create_deeplink: (work, chapter) => keep(new Map(/** @type {[string, any][]} */ ([['manga', read(work) ?? null], ['chapter', read(chapter) ?? null]]))),
    },
  };
}

// --- What Veil asks for, in the words of the older interface ---

/** The kinds of filters. */
const [CHECK, SELECT, SORT, TITLE, AUTHOR, GENRE, TEXT] = [3n, 4n, 5n, 7n, 8n, 9n, 2n];

/** @param {string} words @param {any[]} filters @returns {Map<string, any>[]} */
function filtersOf(words, filters) {
  /** @param {bigint} type @param {string} name @param {any} value @param {string} [id] */
  const filter = (type, name, value, id) => new Map(/** @type {[string, any][]} */ ([['type', type], ['name', name], ['value', value], ...(id ? [['id', id]] : [])]));
  const found = words ? [filter(TITLE, 'Title', words)] : [];
  for (const item of filters) {
    // Folio gave these names when it read the package. See packages.py.
    const [kind, name = ''] = /** @type {string} */ (item.id).split(/:(.*)/s);
    if (kind === 'author') found.push(filter(AUTHOR, 'Author', item.value));
    else if (kind === 'text') found.push(filter(TEXT, name, item.value));
    else if (kind === 'select') found.push(filter(SELECT, name, BigInt(Math.trunc(Number(item.value)) || 0)));
    else if (kind === 'sort') found.push(filter(SORT, name, new Map(/** @type {[string, any][]} */ ([['index', BigInt(item.index)], ['ascending', item.ascending]]))));
    else if (kind === 'check' && item.value) found.push(filter(CHECK, name, item.value > 0));
    else if (kind === 'genres') {
      for (const [values, wanted] of /** @type {[string[], boolean][]} */ ([[item.included, true], [item.excluded, false]]))
        for (const value of values) { const [genre, id] = value.split('\u001f'); found.push(filter(GENRE, genre, wanted, id)); }
    }
  }
  return found;
}

/** @param {any} value */
const some = value => (typeof value === 'string' && value ? value : null);
/** @param {any} value the first one is 0 */
const above = value => (typeof value === 'number' && value >= 0 ? value : null);

/** @param {any} found @param {string} [key] */
function workOf(found, key) {
  if (!(found instanceof Map)) throw new Error('This is no work.');
  const one = (/** @type {string} */ name) => (some(found.get(name)) ? [found.get(name)] : null);
  return {
    key: key || found.get('id') || '', title: found.get('title') || '', cover: some(found.get('cover_url')), artists: one('artist'), authors: one('author'), about: some(found.get('description')), url: some(found.get('url')),
    tags: found.get('tags')?.length ? found.get('tags') : null, status: Number(found.get('status') || 0), rating: Number(found.get('nsfw') || 0) + 1,
    // Here, right to left comes before left to right.
    viewer: [0, 2, 1, 3, 4][Number(found.get('viewer') || 0)] || 0, strategy: 0, next: null, chapters: /** @type {any[] | null} */ (null),
  };
}

/** @param {any} found */
const chapterOf = found => ({
  key: found.get('id') || '', title: some(found.get('title')), number: above(found.get('chapterNum')), volume: found.get('volumeNum') > 0 ? found.get('volumeNum') : null,
  published: found.get('dateUploaded') > 0 ? Math.trunc(found.get('dateUploaded')) : null, teams: some(found.get('scanlator')) ? [found.get('scanlator')] : null, url: some(found.get('url')),
  language: some(found.get('lang')), thumbnail: null, locked: false,
});

/** The names under which Veil knows what an extension can do. @type {[string, string][]} */
const NAMES = [['get_manga_list', 'get_search_manga_list'], ['get_manga_listing', 'get_manga_list'], ['modify_image_request', 'modify_image_request'], ['handle_url', 'handle_deep_link'], ['handle_notification', 'handle_notification']];

/**
 * @param {{ run: Run, exports: Record<string, any>, task: any, files: Uint8Array[], covers: (works: any[]) => any, refuse: (kind: string) => Error }} host
 */
export function olderTasks({ run: { store }, exports, task, files, covers, refuse }) {
  const { read, keep } = valuesOf(store);
  const can = (/** @type {string} */ name) => typeof exports[name] === 'function';
  /** @param {string} name @param {...any} values @returns {any} */
  const call = (name, ...values) => {
    if (!can(name)) throw refuse('unsupported');
    const number = exports[name](...values);
    const found = number >= 0 ? read(number) : undefined;
    if (found === undefined) throw refuse('other');
    return found;
  };
  /** @param {any} found */
  const listed = found => {
    const manga = found instanceof Map ? found.get('manga') : null;
    if (!Array.isArray(manga)) throw refuse('data');
    const entries = manga.filter(isObject).map(item => workOf(item));
    return { entries, more: found.get('has_next_page') === true, covers: covers(entries) };
  };
  /** @param {string} url */
  const requestFor = url => {
    if (!can('modify_image_request')) return { url, headers: {} };
    const request = { method: 'GET', url, headers: {}, body: null, timeout: 0, response: null };
    const number = store.keep({ request });
    try { exports.modify_image_request(number); } catch { return { url, headers: {} }; }
    store.things.delete(number);
    return { url: request.url || url, headers: request.headers };
  };
  /** @param {any} page */
  const pageOf = page => {
    if (some(page.get('imageUrl'))) return { ...requestFor(page.get('imageUrl')), context: null };
    if (!some(page.get('base64'))) return { text: page.get('text') || '' };
    try {
      const data = Uint8Array.from(atob(page.get('base64').replace(/^data:[^,]*,/, '').replace(/\s+/g, '')), letter => letter.charCodeAt(0));
      const { picture } = store.get(keepPicture(store, data));
      return picture ? { image: files.push(fileOf(picture, true)) - 1 } : { text: '' };
    } catch { return { text: '' }; }
  };
  /** @type {Record<string, () => any>} */
  const tasks = {
    look: () => ({ can: ['older', 'get_page_list', ...NAMES.filter(([name]) => can(name)).map(([, name]) => name)] }),
    search: () => listed(call('get_manga_list', keep(filtersOf(task.words || '', task.filters)), task.page)),
    // Without a list of its own, the first one is a search for nothing.
    list: () => (can('get_manga_listing') && task.listing.name ? listed(call('get_manga_listing', keep(new Map([['name', task.listing.name]])), task.page)) : listed(call('get_manga_list', keep([]), task.page))),
    update: () => {
      const { key } = task.work;
      const wanted = () => keep(new Map([['id', key]]));
      const work = task.details && can('get_manga_details') ? workOf(call('get_manga_details', wanted()), key) : { ...task.work };
      if (!work.title) work.title = task.work.title;
      if (task.chapters) { const found = call('get_chapter_list', wanted()); if (!Array.isArray(found)) throw refuse('data'); work.chapters = found.filter(isObject).map(chapterOf); }
      return { ...work, covers: covers([work]) };
    },
    pages: () => {
      const { key, number } = task.chapter;
      const found = call('get_page_list', keep(new Map(/** @type {[string, any][]} */ ([['id', key], ['mangaId', task.work.key], ...(number === null ? [] : [['chapterNum', number]])]))));
      if (!Array.isArray(found)) throw refuse('data');
      return found.filter(isObject).sort((a, b) => Number(a.get('index') - b.get('index'))).slice(0, task.most).map(pageOf);
    },
    requests: () => Object.fromEntries(task.urls.map((/** @type {string} */ url) => [url, requestFor(url)])),
    link: () => {
      const found = call('handle_url', store.keepText(task.url));
      if (!(found instanceof Map)) return null;
      return { work: found.get('manga')?.get('id') || null, chapter: found.get('chapter')?.get('id') || null, listing: null };
    },
    notify: () => { exports.handle_notification?.(store.keepText(task.name)); return {}; },
  };
  return { tasks, requestFor, start: () => { exports.initialize?.(); } };
}
