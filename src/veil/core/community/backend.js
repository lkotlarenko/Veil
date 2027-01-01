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
const PIECE = 4 * 1024 ** 2;
/** Cut data into pieces that can travel. At least one, even if it is empty. @param {string | Uint8Array | ArrayBuffer} data */
function* piecesOf(data) {
  const bytes = bytesOf(data);
  for (let at = 0; at === 0 || at < bytes.length; at += PIECE) yield toText(bytes.subarray(at, at + PIECE));
}

/** @param {string} service @param {Record<string, unknown>} [given] */
function question(service, given = {}) {
  const { head } = ask({ ask: service, given });
  if (typeof head.problem === 'string') throw new Error(head.problem);
  return head.answer ?? null;
}

/** Bytes travel as text on their way to the database. @param {unknown} value */
const intoSql = value => (value instanceof Uint8Array || value instanceof ArrayBuffer ? { $bytes: toText(new Uint8Array(value)) } : value);
/** @param {Record<string, any>} row @returns {Record<string, any>} */
const fromSql = row => Object.fromEntries(Object.entries(row).map(([name, value]) => [name, value && typeof value === 'object' ? toBytes(value.$bytes) : value]));
/** @param {[string, unknown[]?][]} statements */
const batch = async statements => question('db.run', { statements: statements.map(([sql, values = []]) => [sql, values.map(intoSql)]) })
  .map((/** @type {any} */ found) => ({ rows: found.rows.map(fromSql), changes: found.changes, lastId: found.last_id }));

const veil = Object.freeze({
  /** The version of the SDK. It grows with what Veil offers. The same as ``SDK`` in core/manifest.py. */
  sdk: '3.0',
  /** Whether this Veil offers something, such as ``store.all``. @param {string} name */
  has: name => Boolean(String(name).split('.').reduce((/** @type {any} */ at, key) => (at && Object.hasOwn(at, key) ? at[key] : null), veil)),
  /** The language of the person who asks, such as ``es``. */
  language: task.language,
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
  /** Its own SQLite database. The files in ``migrations`` of the description make the tables. */
  db: Object.freeze({
    /** All rows. @param {string} sql @param {unknown[]} [values] for the question marks in ``sql`` @returns {Promise<Record<string, any>[]>} */
    all: async (sql, values) => (await batch([[sql, values]]))[0].rows,
    /** The first row, or null. @param {string} sql @param {unknown[]} [values] @returns {Promise<Record<string, any> | null>} */
    get: async (sql, values) => (await batch([[sql, values]]))[0].rows[0] ?? null,
    /** Change something. @param {string} sql @param {unknown[]} [values] @returns {Promise<{ changes: number, lastId: number }>} */
    run: async (sql, values) => { const [{ changes, lastId }] = await batch([[sql, values]]); return { changes, lastId }; },
    /** Several statements, completely or not at all. */
    batch,
  }),
  /** Files that the addon keeps. */
  library: Object.freeze({
    /** @param {{ search?: string, kinds?: string[], start?: number, limit?: number }} [options] */
    list: async options => question('library.list', { ...options }),
    /** @param {string} id */
    about: async id => question('library.about', { id }),
    /** @param {string} id @param {number} [start] @param {number} [length] */
    read: async (id, start, length) => { const { body, ...about } = question('library.read', { id, start, length }); return { ...about, bytes: toBytes(body) }; },
    /** @param {string} name @param {string | Uint8Array | ArrayBuffer} data */
    add: async (name, data) => { const file = await veil.library.create(name); await file.write(data); return file.finish(); },
    /** Begin a large file that is written in pieces. @param {string} name */
    create: async name => {
      const { id } = question('library.create', { name });
      return { write: async (/** @type {string | Uint8Array | ArrayBuffer} */ data) => { for (const body of piecesOf(data)) question('library.write', { id, body }); }, finish: async () => question('library.finish', { id }) };
    },
    /** Keep a copy of a file that the user handed over. @param {string} ref @param {string} [name] */
    keep: async (ref, name) => question('library.keep', { ref, name }),
    /** Only in tasks: load a file from the internet straight to the disk. @param {string} url @param {string} name */
    fetch: async (url, name) => question('library.fetch', { url, name }),
    /** @param {string} id @param {string} name */
    rename: async (id, name) => question('library.rename', { id, name }),
    /** @param {string} id */
    remove: async id => { question('library.remove', { id }); },
  }),
  /** One folder at a service that the owner chose in the settings of the addon. */
  service: Object.freeze({
    /** Whether a service was chosen, and its name. */
    about: async () => question('service.about'),
    list: async () => question('service.list'),
    /** @param {string} name @param {number} [start] @param {number} [length] */
    read: async (name, start, length) => { const { body, ...about } = question('service.read', { name, start, length }); return { ...about, bytes: toBytes(body) }; },
    /** Send a file of the library, or one that the user handed over. @param {{ id: string } | { ref: string }} file @param {string} name */
    send: async (file, name) => question('service.send', { ...file, name }),
    /** Only in tasks: bring a file into the library. @param {string} name @param {string} [as] another name for it */
    bring: async (name, as) => question('service.bring', { name, as }),
    /** @param {string} name */
    remove: async name => { question('service.remove', { name }); },
  }),
  ffmpeg: Object.freeze({
    /** What is in a video, a sound or a picture. @param {{ id: string } | { ref: string }} file */
    about: async file => question('ffmpeg.about', { ...file }),
    /** Only in tasks: make a file from others. @param {{ inputs: ({ id?: string, ref?: string, start?: number, length?: number })[], options: string[], name: string, library?: boolean }} work */
    run: async work => question('ffmpeg.run', { ...work }),
    /** Only in tasks: the encoders of graphics cards that work on this computer, such as ``h264_nvenc``. */
    hardware: async () => question('ffmpeg.hardware'),
  }),
  /** Language models that the person chose for the addon on its page. */
  models: Object.freeze({
    chosen: async () => question('models.chosen'),
    /** Only in tasks. @param {{ model: string, turns: Record<string, unknown>[], temperature?: number, longest?: number, seed?: number, think?: boolean }} wish */
    ask: async wish => question('models.ask', { ...wish }),
  }),
  /** Folders that the person chose in the settings, to look and read only. */
  folders: Object.freeze({
    /** @param {string} [folder] */
    list: async folder => question('folders.list', { folder }),
    /** @param {string} file @param {number} [start] @param {number} [length] */
    read: async (file, start, length) => { const { body, ...about } = question('folders.read', { file, start, length }); return { ...about, bytes: toBytes(body) }; },
    /** Copy a file into the library. @param {string} file @param {string} [name] */
    keep: async (file, name) => question('folders.keep', { file, name }),
  }),
  /** What Veil knows about a picture or a video. @param {{ id: string } | { ref: string } | { file: string }} file */
  captionsOf: async file => question('captions.of', { ...file }),
  calendar: Object.freeze({
    sources: async () => question('calendar.sources'),
    /** @param {string} source @param {string} feed @param {string} [first] @param {string} [last] */
    read: async (source, feed, first, last) => question('calendar.read', { source, feed, first, last }),
  }),
  statistics: Object.freeze({
    sources: async () => question('statistics.sources'),
    /** @param {string} source @param {string} measure @param {string} [first] @param {string} [last] */
    read: async (source, measure, first, last) => question('statistics.read', { source, measure, first, last }),
  }),
  speech: Object.freeze({
    options: async () => question('speech.options'),
    /** Only in tasks: write down what is said. @param {{ id: string } | { ref: string } | { file: string }} file @param {{ model: string, language?: string }} how */
    write: async (file, { model, language }) => question('speech.write', { ...file, model, language }),
  }),
  texts: Object.freeze({
    languages: async () => question('texts.languages'),
    /** Only in tasks: read the text in a picture. @param {{ id: string } | { ref: string } | { file: string }} file @param {string[]} languages */
    read: async (file, languages) => question('texts.read', { ...file, languages }),
  }),
  /** Run the function ``wake`` of ``tasks`` once at this moment, 15 minutes from now at the earliest. Nothing takes it back. @param {Date | number | null} at */
  wakeAt: async at => { question('wake', { at: at instanceof Date ? at.getTime() / 1000 : at }); },
  /** A short sign next to the name of the addon, such as a number. An empty one removes it. @param {string | number} text */
  badge: async text => { question('badge', { text: String(text ?? '') }); },
  /** What a widget of the homepage shows from now on. @param {string} name @param {{ value: string, text?: string, path?: string, part?: number } | null} state */
  widget: async (name, state) => { question('widget', { name, state }); },
  /** Say something outside of the page. @param {Record<string, unknown>} note topic, title, text, private, path and key @returns {Promise<boolean>} */
  notify: async note => question('notify', { ...note }),
  /** Say something later. @param {Record<string, any>} note as above, with a key and ``at``: a date, or seconds since 1970 */
  remind: async note => { question('remind', { ...note, at: note.at instanceof Date ? note.at.getTime() / 1000 : note.at }); },
  reminders: Object.freeze({
    list: async () => question('reminders.list'),
    /** @param {string} key */
    cancel: async key => { question('reminders.cancel', { key }); },
  }),
  dates: Object.freeze({
    /** Replace everything of one of the ``dates`` in the description. @param {string} feed @param {Record<string, unknown>[]} items */
    set: async (feed, items) => { question('dates.set', { feed, items }); },
  }),
  search: Object.freeze({
    /** Replace everything that the search over all of Veil finds. @param {Record<string, unknown>[]} items */
    set: async items => { question('search.set', { items }); },
  }),
  measures: Object.freeze({
    /** @param {string} measure @param {Record<string, number | null>} days */
    set: async (measure, days) => { question('measures.set', { measure, days }); },
    /** @param {string} measure @param {number} [amount] @param {string} [day] */
    add: async (measure, amount = 1, day) => { question('measures.add', { measure, amount, day }); },
  }),
  /** What people show each other. Who gets something is only decided on the page, by the person. */
  sharing: Object.freeze({
    /** @param {Record<string, unknown>} item */
    put: async item => question('sharing.put', { ...item }),
    list: async () => question('sharing.list'),
    received: async () => question('sharing.received'),
    /** @param {string} id @param {{ received?: boolean }} [options] */
    remove: async (id, { received = false } = {}) => { question('sharing.remove', { id, received }); },
  }),
  /** Ask Veil not to put the addon to rest for some seconds, up to an hour. @param {number} seconds */
  stayAwake: async seconds => { question('stay_awake', { seconds }); },
  /** Let every open page of the addon hear ``host.onChange``, with a short message if there is one. @param {unknown} [data] */
  tellPages: async data => { question('pages.tell', { data: data ?? null }); },
  /** Only in tasks: stop early if the disk has no room for so many bytes. @param {number} bytes */
  needSpace: async bytes => { question('space', { bytes }); },
  /** Only in tasks: say how far it is. @param {{ done?: number, total?: number, part?: number, text?: string }} state */
  progress: async state => { question('progress', { ...state }); },
  /** Only in tasks: write to the file that the user gets in the end. @param {string} name @param {string | Uint8Array} data */
  write: async (name, data) => {
    for (const body of piecesOf(data)) question('result.write', { name, body });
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
