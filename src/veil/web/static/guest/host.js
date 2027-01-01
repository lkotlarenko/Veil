/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the page of an addon by other people gets. It runs in a frame without any access to Veil. Everything
// that leaves the frame goes through ``ask`` to the page around it, and from there to checks on the server.
// docs/ADDON_SDK.md describes all of it.

import { hostKit } from '../components/host-kit.js';
import { onAction } from '../input/actions.js';
import { definePrompts } from '../input/prompts.js';
import { toast } from '../kit/dialog.js';
import { dayText, timeText } from '../kit/days.js';
import { explain, loadStyle } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { VeilError } from '../kit/api.js';
import { LANGUAGE, many, number, t } from '../kit/i18n.js';
import { createLive } from '../kit/live.js';
import { canSpeak } from '../kit/speak.js';
import { chosenFiles } from './files.js';
import { taskPage } from './task-page.js';

/**
 * @typedef {{ id: string, name: string, description: string, icon: string, version: string, author: string,
 *   values: Record<string, any>, pad_actions: { name: string, label: string, button: string }[], listens?: boolean }} GuestInfo
 * @typedef {{ id: string, name: string, kind: string, size: number, created: number }} OwnFile a file of its library
 * @typedef {{ rows: Record<string, any>[], changes: number, lastId: number }} SqlAnswer
 * @typedef {{ ref: string, name: string, kind: string, size: number }} GivenFile
 * @typedef {(name: string, given?: Record<string, unknown>) => Promise<any>} Ask
 * @typedef {{ topic: string, title: string, text?: string, private?: string, path?: string, key?: string }} NoteText ``private`` replaces the text where others can see it
 * @typedef {{ title: string, day: string, time?: string, until?: string, text?: string, path?: string, icon?: string, done?: boolean }} DateItem
 * @typedef {{ id: string, name: string, where: 'here' | 'home' | 'cloud', sees: boolean }} ChosenModel how far the words travel, and whether it can look at pictures
 * @typedef {{ role: 'system' | 'person' | 'model', text: string, pictures?: ({ id: string } | { ref: string } | { file: string })[] }} ModelTurn
 * @typedef {{ file: string, name: string, kind: string, size: number, changed: number }} FolderFile
 * @typedef {ReturnType<typeof createGuestHost>} GuestHost
 * @typedef {{ show: (path: string) => void | Promise<unknown>, receive?: (files: GivenFile[]) => void, receiveLink?: (url: string) => void }} GuestPage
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

/** Bytes travel as text on their way to the database. @param {unknown} value */
const intoSql = value => (value instanceof Uint8Array ? { $bytes: toText(value) } : value);
/** @param {Record<string, any>} row @returns {Record<string, any>} */
const fromSql = row => Object.fromEntries(Object.entries(row).map(([name, value]) => [name, value && typeof value === 'object' ? toBytes(value.$bytes) : value]));
/** @param {Date | number} at */
const secondsOf = at => (at instanceof Date ? at.getTime() / 1000 : at);
/** The action that a button usually causes. Whoever moved it to another button finds it there. @type {Record<string, string>} */
const PAD_ACTIONS = { west: 'extra', north: 'search', l2: 'zoomOut', r2: 'zoomIn' };

/** @param {GuestInfo} addon @param {HTMLElement} root where the page draws itself @param {Ask} ask */
export function createGuestHost(addon, root, ask) {
  let prompts = 0;
  /** @param {string} name @param {Record<string, unknown>} [given] */
  const service = async (name, given = {}) => (await ask('service', { service: name, given })).answer;
  /** @type {Record<string, () => void>} */
  const buttons = {};
  /** Several statements, completely or not at all. @param {[string, unknown[]?][]} statements @returns {Promise<SqlAnswer[]>} */
  const batch = async statements => (await service('db.run', { statements: statements.map(([sql, values = []]) => [sql, values.map(intoSql)]) }))
    .map((/** @type {any} */ found) => ({ rows: found.rows.map(fromSql), changes: found.changes, lastId: found.last_id }));
  /** Wait for the answer of work that Veil itself does. @param {import('../kit/events.js').Job} job @param {AbortSignal} [signal] @returns {Promise<any>} */
  const finished = (job, signal) => new Promise((resolve, reject) => {
    noteJob(job);
    const stop = () => { void ask('jobs.stop', { id: job.id }).catch(() => {}); };
    const look = () => {
      const now = jobs.get(job.id) || job;
      if (!isFinished(now)) return;
      quiet();
      signal?.removeEventListener('abort', stop);
      if (now.state === 'succeeded') resolve(now.result.answer); else reject(new VeilError(now.error || t('This was stopped.'), now.state));
    };
    const quiet = onNews(`job:${job.id}`, look);
    signal?.addEventListener('abort', stop, { once: true });
    if (signal?.aborted) stop();
    look();
  });
  const host = {
    ...kit,
    addon, root,
    /** The version of the SDK. It grows with what Veil offers. The same as ``SDK`` in core/manifest.py. */
    sdk: '3.2',
    /** The language of Veil for this person, such as ``es``, and texts in it. The words lie in ``locales/es.json`` of the addon. */
    language: LANGUAGE, t, many, number,
    /** Whether this Veil offers something, such as ``shareFile`` or ``store.all``. @param {string} name @returns {boolean} */
    has: name => Boolean(String(name).split('.').reduce((/** @type {any} */ at, key) => (at && Object.hasOwn(at, key) ? at[key] : null), host)),

    // --- The program of the addon ---
    /** Call a function of ``routes`` in the backend. @param {string} name @param {unknown} [data] @returns {Promise<any>} */
    run: async (name, data = null) => (await ask('run', { name, data })).result,
    /** Start a function of ``tasks`` in the backend, for work that takes longer. @param {string} name @param {{ data?: unknown, files?: GivenFile[], title?: string, seconds?: number }} [options] ``seconds`` is how long it may take, usually an hour @returns {Promise<import('../kit/events.js').Job>} */
    startTask: async (name, { data = null, files = [], title = '', seconds } = {}) => {
      const { job } = await ask('task', { name, data, files: files.map(file => file.ref), title, seconds });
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
    /** Learn that the backend called ``veil.tellPages()``, perhaps because of another device. @param {(data?: any) => void} handler gets the message, if there is one */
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
    /** Its own SQLite database. The files in ``migrations`` of the description make the tables. */
    db: {
      /** All rows. @param {string} sql @param {unknown[]} [values] for the question marks in ``sql`` @returns {Promise<Record<string, any>[]>} */
      all: async (sql, values) => (await batch([[sql, values]]))[0].rows,
      /** The first row, or null. @param {string} sql @param {unknown[]} [values] @returns {Promise<Record<string, any> | null>} */
      get: async (sql, values) => (await batch([[sql, values]]))[0].rows[0] ?? null,
      /** Change something. @param {string} sql @param {unknown[]} [values] @returns {Promise<{ changes: number, lastId: number }>} */
      run: async (sql, values) => { const [{ changes, lastId }] = await batch([[sql, values]]); return { changes, lastId }; },
      batch,
    },
    /** Files that the addon keeps. */
    library: {
      /** @param {{ search?: string, kinds?: string[], start?: number, limit?: number }} [options] @returns {Promise<{ files: OwnFile[], total: number, size: number }>} */
      list: options => service('library.list', { ...options }),
      /** @param {string} id @returns {Promise<OwnFile>} */
      about: id => service('library.about', { id }),
      /** Read a part, up to 8 MB. @param {string} id @param {number} [start] @param {number} [length] @returns {Promise<Uint8Array>} */
      read: async (id, start = 0, length) => toBytes((await service('library.read', { id, start, length })).body),
      /** Put a file in. It goes straight to the disk of the computer with Veil. @param {string} name @param {string | Blob | Uint8Array<ArrayBuffer>} data @returns {Promise<OwnFile>} */
      add: (name, data) => ask('library.add', { name, content: data instanceof Blob ? data : new Blob([data]) }),
      /** The whole file, up to 500 MB, for pictures, sounds and videos: ``URL.createObjectURL(await host.library.open(id))``. @param {string} id @returns {Promise<Blob>} */
      open: id => ask('library.open', { id }),
      /** Let the user download a file. @param {string} id @returns {Promise<boolean>} whether they agreed */
      save: id => ask('library.save', { id }),
      /** Keep a copy of a file that the user handed over. Large ones need a task. @param {GivenFile} file @param {string} [name] @returns {Promise<OwnFile>} */
      keep: (file, name) => service('library.keep', { ref: file.ref, name }),
      /** Let the person open files in another addon. Needs ``offer_files``. @param {string | string[]} ids @returns {Promise<boolean>} whether they did */
      send: ids => ask('library.send', { ids }),
      /** @param {string} id @param {string} name @returns {Promise<OwnFile>} */
      rename: (id, name) => service('library.rename', { id, name }),
      /** @param {string} id @returns {Promise<void>} */
      remove: id => service('library.remove', { id }),
    },
    /** One folder at a service that the owner chose in the settings of the addon. Sending and bringing large files is for tasks. */
    service: {
      /** Whether a service was chosen, and its name. @returns {Promise<{ ready: boolean, name: string }>} */
      about: () => service('service.about'),
      /** @returns {Promise<{ name: string, size: number, changed: number }[]>} */
      list: () => service('service.list'),
      /** @param {string} name @param {number} [start] @param {number} [length] @returns {Promise<Uint8Array>} */
      read: async (name, start, length) => toBytes((await service('service.read', { name, start, length })).body),
      /** @param {string} name @returns {Promise<void>} */
      remove: name => service('service.remove', { name }),
    },
    /** Language models. An addon only reaches those that the person chose for it, in a dialog that says where the words go. */
    models: {
      /** Let the person choose one. Nothing if they changed their mind. @returns {Promise<ChosenModel | null>} */
      choose: () => ask('models.choose'),
      /** Those that were chosen and are still there. @returns {Promise<ChosenModel[]>} */
      chosen: () => service('models.chosen'),
      /** Do not use one any more. @param {string} id @returns {Promise<void>} */
      forget: async id => { await ask('models.forget', { id }); },
      /**
       * Ask one. ``onText`` gets the whole answer so far, again and again. ``signal`` stops it.
       * @param {{ model: string, turns: ModelTurn[], temperature?: number, longest?: number, seed?: number, think?: boolean, onText?: (text: string) => void, signal?: AbortSignal }} wish
       * @returns {Promise<{ text: string, end: string, read: number, written: number }>} ``end`` is done, too_long or stopped
       */
      ask: async ({ onText, signal, ...wish }) => {
        const stream = onText ? crypto.getRandomValues(new Uint32Array(3)).join('-') : undefined;
        let so = '';
        const quiet = stream ? onNews(`model:${stream}`, ({ at, text }) => { if (at === so.length) { so += text; onText?.(so); } }) : () => {};
        try {
          const answer = await finished((await ask('models.ask', { ...wish, stream })).job, signal);
          if (answer?.text !== so) onText?.(answer.text); // The last words come with the end.
          return answer;
        } finally { quiet(); }
      },
    },
    /** What the other addons of Veil can do. The person allows each use, and sees exactly what it is. */
    tools: {
      /** In the words of the Model Context Protocol, so that a model understands them. @returns {Promise<{ name: string, title: string, description: string, inputSchema: Record<string, any>, source: string }[]>} */
      list: () => service('tools.list'),
      /** Nothing if the person did not allow it. @param {string} name @param {Record<string, unknown>} [given] @returns {Promise<{ text: string, title: string } | null>} */
      use: async (name, given = {}) => { const { job } = await ask('tools.use', { name, given }); return job && finished(job); },
    },
    /** The folders that the person chose in a setting of the kind ``folders``, to look and read only. */
    folders: {
      /** What is in a folder, or the chosen folders themselves. @param {string} [folder] the id of one @returns {Promise<{ folders: { id: string, name: string }[], files: FolderFile[], more: boolean }>} */
      list: folder => service('folders.list', { folder }),
      /** Read a part, up to 8 MB. @param {string} file @param {number} [start] @param {number} [length] @returns {Promise<Uint8Array>} */
      read: async (file, start = 0, length) => toBytes((await service('folders.read', { file, start, length })).body),
      /** Copy a file into the library. Large ones need a task. @param {string} file @param {string} [name] @returns {Promise<OwnFile>} */
      keep: (file, name) => service('folders.keep', { file, name }),
    },
    /** Descriptions and subtitles that Veil knows for a picture or a video. @param {{ id: string } | { ref: string } | { file: string }} file @returns {Promise<{ descriptions: { style: string, language: string, text: string }[], subtitles: Record<string, any>[] }>} */
    captionsOf: file => service('captions.of', { ...file }),
    /** The dates that other parts of Veil show in a calendar. */
    calendar: {
      /** @returns {Promise<{ source: string, feed: string, name: string, icon: string, label: string, help: string }[]>} */
      sources: () => service('calendar.sources'),
      /** Days look like ``2027-01-31``. Without them, it is the next month. @param {string} source @param {string} feed @param {string} [first] @param {string} [last] @returns {Promise<{ items: Record<string, any>[], more: boolean, failed: boolean }>} */
      read: (source, feed, first, last) => service('calendar.read', { source, feed, first, last }),
    },
    /** The numbers of each day that other parts of Veil show to everybody. */
    statistics: {
      /** @returns {Promise<{ source: string, measure: string, name: string, icon: string, label: string, unit: string }[]>} */
      sources: () => service('statistics.sources'),
      /** @param {string} source @param {string} measure @param {string} [first] @param {string} [last] @returns {Promise<Record<string, number> | null>} */
      read: (source, measure, first, last) => service('statistics.read', { source, measure, first, last }),
    },
    /** Whether somebody can speak into a field here. Then ``searchField`` and the keyboard on the screen have a microphone by themselves. */
    canListen: () => canSpeak(),
    /** Let somebody speak instead of typing. Veil listens in a window of its own, and the page only gets the words. @returns {Promise<string>} empty if they changed their mind */
    listen: () => ask('speech.listen'),
    /** Writing down what is said. The work itself is for a task: ``veil.speech.write``. */
    speech: {
      /** The models and languages that are there. Without any model, call ``setUp``. @returns {Promise<{ models: { id: string, name: string, help: string }[], languages: { id: string, name: string, usual: boolean }[] }>} */
      options: () => service('speech.options'),
      /** Let the person set it up. @returns {Promise<boolean>} whether it is ready */
      setUp: () => ask('helper.setup', { name: 'speech' }),
    },
    /** Reading the text in pictures. The work itself is for a task: ``veil.texts.read``. */
    texts: {
      /** @returns {Promise<{ id: string, name: string }[]>} */
      languages: () => service('texts.languages'),
      /** @returns {Promise<boolean>} whether it is ready */
      setUp: () => ask('helper.setup', { name: 'texts' }),
    },
    /** Show pictures and videos of its library or of a chosen folder full screen, of any size. @param {({ id: string, name: string, kind: string } | { file: string, name: string, kind: string })[]} files @param {number} [start] @returns {Promise<number>} which was the last one */
    view: (files, start = 0) => ask('view', { files: files.map(file => ('file' in file ? { file: file.file, name: file.name, kind: file.kind } : { id: file.id, name: file.name, kind: file.kind })), start }),
    /** Let the person open an address in another addon, such as one that loads files. @param {string} url @returns {Promise<boolean>} whether they did */
    sendLink: url => ask('link.send', { url }),
    /** A short sign next to the name of the addon, such as a number. An empty one removes it. @param {string | number} text @returns {Promise<void>} */
    badge: text => service('badge', { text: String(text ?? '') }),
    /** What a widget of the homepage shows from now on. @param {string} name @param {{ value: string, text?: string, path?: string, part?: number } | null} state @returns {Promise<void>} */
    widget: (name, state) => service('widget', { name, state }),
    // --- Elsewhere in Veil. The addon writes it down once, and Veil shows it without starting the addon. ---
    /** Say something outside of the page. A note with the same key replaces the old one. @param {NoteText} note @returns {Promise<boolean>} whether the person wants to hear it */
    notify: note => service('notify', { ...note }),
    /** Say something later, also if the addon rests by then. @param {NoteText & { key: string, at: Date | number }} note ``at`` is a date, or seconds since 1970 @returns {Promise<void>} */
    remind: note => service('remind', { ...note, at: secondsOf(note.at) }),
    reminders: {
      /** What is still to come. @returns {Promise<(NoteText & { key: string, at: number })[]>} */
      list: () => service('reminders.list'),
      /** @param {string} key @returns {Promise<void>} */
      cancel: key => service('reminders.cancel', { key }),
    },
    /** What calendars show of the addon. */
    dates: {
      /** Replace everything of one of the ``dates`` in the description. @param {string} feed @param {DateItem[]} items @returns {Promise<void>} */
      set: (feed, items) => service('dates.set', { feed, items }),
    },
    /** What the search over all of Veil finds. */
    search: {
      /** Replace everything. ``words`` are looked at, but not shown. @param {{ title: string, path: string, text?: string, words?: string, icon?: string }[]} items @returns {Promise<void>} */
      set: items => service('search.set', { items }),
    },
    /** The numbers of ``measures`` in the description, for the statistics. */
    measures: {
      /** The values of some days, such as ``{ '2026-03-09': 4 }``. ``null`` takes one away. @param {string} measure @param {Record<string, number | null>} days @returns {Promise<void>} */
      set: (measure, days) => service('measures.set', { measure, days }),
      /** Add to a day, usually today. @param {string} measure @param {number} [amount] @param {string} [day] @returns {Promise<void>} */
      add: (measure, amount = 1, day) => service('measures.add', { measure, amount, day }),
    },
    /** What people show each other. Only the person decides who gets something, in a dialog of Veil. */
    sharing: {
      /** Prepare something, or change it. Whoever may copy it gets ``data``. @param {{ id: string, title: string, detail?: string, text?: string, facts?: [string, string][], pairs?: [string, string][], data?: unknown }} item @returns {Promise<{ id: string, title: string }>} */
      put: item => service('sharing.put', { ...item }),
      /** @returns {Promise<{ id: string, title: string, created: number }[]>} */
      list: () => service('sharing.list'),
      /** Let the user choose who may see something that was prepared. @param {string} id @returns {Promise<void>} */
      choose: id => ask('sharing.choose', { id }),
      /** Copies that others gave to this person. Look closely at ``data`` before using it. @returns {Promise<{ id: string, title: string, created: number, data: any }[]>} */
      received: () => service('sharing.received'),
      /** @param {string} id @param {{ received?: boolean }} [options] @returns {Promise<void>} */
      remove: (id, { received = false } = {}) => service('sharing.remove', { id, received }),
    },
    /** Ask Veil not to put the addon to rest for some seconds, up to an hour. Zero ends it. @param {number} seconds @returns {Promise<void>} */
    stayAwake: seconds => service('stay_awake', { seconds }),
    /** Do something when somebody presses the button of ``gamepad_actions`` in the description. @param {string} name @param {() => void} run */
    onGamepad: (name, run) => { buttons[name] = run; },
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
    copyText: async (text, message = t('Copied.')) => {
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
    /** Charts with a table of the same numbers. They are only loaded when a page shows some. */
    charts: async () => {
      const [{ barList, columnChart, lineChart }] = await Promise.all([import('../kit/chart.js'), loadStyle(new URL('../kit/chart.css', import.meta.url).href)]);
      return { barList, columnChart, lineChart };
    },
    /** What people read instead of 2026-03-09 and 08:30. */
    dayText, timeText,
    /** A whole form for an addon that makes a file from others. @param {import('./task-page.js').TaskPage} options */
    taskPage: options => taskPage(/** @type {any} */ (host), options),
  };
  // Wherever the focus is, unless a part of the page needs the button for itself.
  onAction(root, ({ action, repeated }) => {
    const wanted = addon.pad_actions.find(item => PAD_ACTIONS[item.button] === action);
    if (!wanted || !buttons[wanted.name]) return false;
    if (!repeated) buttons[wanted.name]();
    return true;
  });
  if (addon.pad_actions.length) host.showPrompts(root, [[['south'], t('Select')], ...addon.pad_actions.map(({ button, label }) => /** @type {[string[], string]} */ ([[button], label])), [['east'], t('Back')]]);
  // Links in texts lead to websites. The frame itself cannot open them.
  root.addEventListener('click', event => {
    const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
    if (!(link instanceof HTMLAnchorElement) || !['http:', 'https:'].includes(link.protocol) || link.target !== '_blank') return;
    event.preventDefault();
    host.openLink(link.href).catch(error => toast(explain(error), { problem: true }));
  });
  return host;
}
