/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The notes of the demo, like addons/notes/store.py and clips.py. They stay in this browser.

import { VeilError } from '../kit/api.js';
import { isDay } from '../kit/days.js';
import { t } from '../kit/i18n.js';
import { plainText } from '../kit/markdown.js';
import { keep } from './store.js';

/** @typedef {import('../../../src/veil/addons/notes/ui/note.js').Note} Note */
/** @typedef {import('../../../src/veil/addons/notes/ui/clips.js').Clip} Clip */
/** @typedef {import('../../../src/veil/addons/notes/ui/pictures.js').Picture} Picture */

const PAGE = 60;
const MAX_NOTES = 200; // The browser gives a website little room.
const MAX_CLIPS = 100;
const MAX_PICTURES = 12;
const EDGE = 1280; // The browser gives a website little room, so the demo keeps smaller pictures.
/** @type {Record<string, number>} */
const TIMES = { '1 hour': 3600, '24 hours': 86400 };
const WELCOME = t(`**Notes** keeps texts and lists. Try it: tick something off, or press **Edit**.

- [x] Look at the demo
- [ ] Install Veil
- [ ] Share a text from the computer and copy it on the phone

> In the desktop app, every device at home sees the same notes.

\`\`\`
Code has a button for copying.
\`\`\``);

const now = () => Date.now() / 1000;
const kept = keep('notes', () => ({
  last: 1, keep: 'Until I delete them', clips: /** @type {Clip[]} */ ([]), pictures: /** @type {Picture[]} */ ([]),
  notes: /** @type {Note[]} */ ([{ id: 1, title: t('Welcome'), body: WELCOME, folder: '', tags: [t('demo')], pinned: true, created: now(), changed: now(), version: 1 }]),
}));

/** @param {string} text */
const searchable = text => text.normalize('NFKC').toLowerCase();
/** @param {string[]} names */
const count = names => [...new Set(names)].sort((a, b) => a.localeCompare(b)).map(name => ({ name, count: names.filter(item => item === name).length }));

/** @type {Record<string, (state: ReturnType<typeof kept.read>, query: URLSearchParams, data: any) => any>} */
const ACTIONS = {
  list: ({ notes }, query) => {
    const [search, folder, tag, start] = ['search', 'folder', 'tag', 'start'].map(name => query.get(name) || '');
    const found = notes.filter(note => (!folder || note.folder === folder) && (!tag || note.tags.includes(tag))
      && searchable(search).split(/\s+/).every(word => searchable([note.title, note.body, note.folder, ...note.tags].join('\n')).includes(word)))
      .sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.changed - a.changed);
    return { total: found.length, folders: count(notes.map(note => note.folder).filter(Boolean)), tags: count(notes.flatMap(note => note.tags)),
      notes: found.slice(Number(start), Number(start) + PAGE).map(({ body, ...note }) => ({ ...note, size: body.length, excerpt: plainText(body.slice(0, 800)).replace(/\s+/g, ' ').trim().slice(0, 200) })) };
  },
  note: (state, query) => opened(state, one(state.notes, Number(query.get('id')))),
  save: (state, _, { id, version, ...data }) => {
    const old = id ? one(state.notes, id) : { id: 0, title: '', body: '', folder: '', tags: [], pinned: false, created: now(), changed: now(), version: 0 };
    if (id && old.version !== version) throw new VeilError(t('This note was changed on another device.'), 'changed');
    if (!id && state.notes.length >= MAX_NOTES) throw new VeilError(t`The demo holds up to ${MAX_NOTES} notes.`, '');
    const note = { ...old, ...data, id: id || (state.last += 1), version: old.version + 1, changed: 'body' in data || 'title' in data ? now() : old.changed };
    note.title = note.title.replace(/\s+/g, ' ').trim();
    state.notes = [note, ...state.notes.filter(item => item.id !== note.id)];
    return opened(state, note);
  },
  remove: (state, _, { ids }) => { state.notes = state.notes.filter(note => !ids.includes(note.id)); return {}; },
  clips: state => shared(state),
  share: (state, _, { text }) => {
    const old = state.clips.find(clip => !clip.image && clip.text === text);
    const clip = { id: old?.id || (state.last += 1), text, image: null, pinned: old?.pinned || false, created: now(), expires: expiry(state) };
    state.clips = [clip, ...state.clips.filter(item => item !== old)].slice(0, MAX_CLIPS);
    return shared(state);
  },
  pin: (state, _, { id, pinned }) => { state.clips = state.clips.map(clip => (clip.id === id ? { ...clip, pinned, expires: pinned ? null : expiry(state) } : clip)); return shared(state); },
  unshare: (state, _, { id, all }) => { state.clips = state.clips.filter(clip => (all ? clip.pinned : clip.id !== id)); return shared(state); },
};

/** @param {ReturnType<typeof kept.read>} state @param {Note} note */
const opened = (state, note) => ({ note: { ...note, pictures: state.pictures.filter(({ id }) => note.body.includes(`(image:${id})`)) } });

/** Keep a smaller version of a picture. @param {File} file @param {string} name @returns {Promise<Picture>} */
async function shrink(file, name) {
  const bitmap = await createImageBitmap(file).catch(() => { throw new VeilError(t('This picture could not be read. It may be damaged.'), ''); });
  const scale = Math.min(1, EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [Math.max(1, Math.round(bitmap.width * scale)), Math.max(1, Math.round(bitmap.height * scale))];
  /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d')).drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const full = canvas.toDataURL('image/webp', 0.8);
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(byte => byte.toString(16).padStart(2, '0')).join('');
  const title = name.replace(/\.\w{1,5}$/, '').replace(/[[\]()`!\\/]/g, ' ').trim().slice(0, 80) || 'Picture';
  return { id, name: title, file: `${title}.webp`, size: file.size, width: canvas.width, height: canvas.height, full, small: full, download: full };
}

/** @param {URLSearchParams} query @param {File} file */
async function take(query, file) {
  const picture = await shrink(file, query.get('name') || '');
  const state = kept.read();
  // Pictures that nothing shows any more make room.
  state.pictures = state.pictures.filter(({ id }) => state.clips.some(clip => clip.image?.id === id) || state.notes.some(note => note.body.includes(id)));
  if (state.pictures.length >= MAX_PICTURES) throw new VeilError(t`The demo holds up to ${MAX_PICTURES} pictures.`, '');
  state.pictures.push(picture);
  if (query.get('share')) state.clips = [{ id: state.last += 1, text: '', image: picture, pinned: false, created: now(), expires: expiry(state) }, ...state.clips].slice(0, MAX_CLIPS);
  kept.write(state);
  return { picture };
}

/** @param {Note[]} notes @param {number} id */
function one(notes, id) {
  const note = notes.find(item => item.id === id);
  if (!note) throw new VeilError(t('This note no longer exists.'), 'gone');
  return note;
}

/** @param {{ keep: string }} state */
const expiry = state => (TIMES[state.keep] ? now() + TIMES[state.keep] : null);

/** @param {ReturnType<typeof kept.read>} state */
function shared(state) {
  state.clips = state.clips.filter(clip => !clip.expires || clip.expires > now());
  return { keep: state.keep, clips: [...state.clips].sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.created - a.created) };
}

/** Another time to keep shared texts. The settings of the demo call it. @param {string} value */
export function keepNotes(value) {
  const state = kept.read();
  state.keep = value;
  state.clips = state.clips.map(clip => (clip.pinned ? clip : { ...clip, expires: expiry(state) }));
  kept.write(state);
}

/** @type {import('./api.js').Tool} */
export function notes(path, query, data) {
  if (path === 'picture' && data) return take(query, /** @type {File} */ (data.file));
  const action = ACTIONS[path];
  if (!action || ['save', 'remove', 'share', 'pin', 'unshare'].includes(path) !== !!data) return undefined;
  const state = kept.read();
  state.pictures ??= []; // An older demo had none.
  const answer = action(state, query, data);
  kept.write(state);
  return answer;
}

const DAY = /(?<![\w./-])@?(\d{4}-\d\d-\d\d)(?:(?: |, |T)([01]?\d|2[0-3]):([0-5]\d))?(?![\w/-])/g;
/** The days in notes, which Calendar shows, like addons/notes/dates.py. @param {string} feed @param {string} first @param {string} last */
export function notesDates(feed, first, last) {
  return kept.read().notes.flatMap(note => [note.title, ...note.body.split('\n')].flatMap((text, at) => {
    const task = at ? /^[ \t]*[-*+][ \t]+\[([ xX])\][ \t]/.exec(text) : null;
    if (!!task !== (feed === 'tasks')) return [];
    const rest = plainText(task ? text.slice(task[0].length) : text).replace(DAY, '').replace(/\(\s*\)|\s+(?=[,.;:!?)])|[\s,;:–-]+$|^[\s,;:–-]+/g, '').trim();
    const title = note.title || 'Note';
    return [...text.matchAll(DAY)].filter(([, day]) => isDay(day) && day >= first && day <= last).map(([, day, hour, minute]) => ({ title: rest || title, day, time: hour ? `${hour.padStart(2, '0')}:${minute}` : '', until: '',
      text: rest && rest !== title ? title : '', path: `note/${note.id}`, icon: task ? 'list-checks' : 'notebook-pen', done: !!task && task[1] !== ' ' }));
  }));
}
