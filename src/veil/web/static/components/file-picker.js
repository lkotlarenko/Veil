/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Chooses files: from addons that offer some, such as the Gallery, or from this device.

import { api, upload } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { growingList } from '../kit/growing.js';
import { many, t } from '../kit/i18n.js';
import { accepted, fits } from '../kit/kinds.js';
import { searchField } from '../kit/long-list.js';
import { openFiles } from '../kit/open-files.js';
import { createOrder } from '../kit/order.js';
import { sizeText } from './job-card.js';

/** @typedef {import('./send-to.js').InputFile} InputFile */

/** As many files as a tool takes at once, see MAX_FILES in core/inputs.py. */
export const MAX_FILES = 100;
const PAGE = 60;
/** @type {Record<string, string>} */
export const KIND_ICONS = { image: 'image', video: 'film', audio: 'file-music', text: 'file-text', deck: 'layers', book: 'book-open', ebook: 'book-open-text', document: 'file-pen-line', table: 'table', backup: 'file-archive', extension: 'puzzle', subtitle: 'captions', addon: 'blocks', calendar: 'calendar-days', code: 'braces', export: 'file-archive' };

/** @param {InputFile} file */
export function thumbnail(file) {
  const area = h('span', { class: 'thumb' }, icon(KIND_ICONS[file.kind] || 'file'));
  if (file.thumb) {
    const picture = h('img', { class: 'private', src: file.thumb, alt: '', loading: 'lazy', on: { error: () => picture.remove() } });
    area.append(picture);
  }
  return area;
}

/**
 * A dialog with the files of one addon. Pressing a file selects it.
 * @param {{ source: { id: string, name: string }, kinds: string[], endings?: string[], room: number }} options
 * @returns {Promise<InputFile[]>}
 */
async function pickFiles({ source, kinds, endings = [], room }) {
  /** @type {Map<string, InputFile>} */
  const chosen = new Map();
  let accepted = false;
  const life = new AbortController();
  const tiles = h('div', { class: 'pick-grid' });
  const status = h('p', { class: 'soft small', role: 'status' });
  const use = button({ label: t('Choose files'), kind: 'primary', disabled: true, onClick: () => { accepted = true; dialog.close(); } });
  /** @param {InputFile} file */
  const tile = file => {
    const element = h('button', { type: 'button', class: 'pick', 'aria-pressed': chosen.has(file.ref), 'aria-label': file.name, title: file.name, data: { ref: file.ref }, on: { click: () => {
      if (chosen.has(file.ref)) chosen.delete(file.ref);
      else if (room === 1) { chosen.clear(); chosen.set(file.ref, file); for (const other of tiles.children) other.setAttribute('aria-pressed', 'false'); } else if (chosen.size >= room) { toast(t`You can use up to ${MAX_FILES} files per task.`); return; } else chosen.set(file.ref, file);
      element.setAttribute('aria-pressed', String(chosen.has(file.ref)));
      use.disabled = !chosen.size;
      use.textContent = chosen.size ? t`Use ${many(chosen.size, '{n} file', '{n} files')}` : t('Choose files');
    } } }, thumbnail(file), h('span', { class: 'cut small' }, file.name), icon('circle-check', 'tick'));
    return element;
  };
  const failed = (/** @type {unknown} */ error) => { rows.clear(); fill(status, explain(error)); };
  const search = searchField({ label: t('Search by name'), search: () => { void rows.start().catch(failed); }, down: () => /** @type {HTMLElement | null} */ (tiles.querySelector('button'))?.focus() });
  const rows = growingList({
    signal: life.signal, list: tiles, draw: tile, empty: () => h('div'),
    load: async from => {
      const reply = await api(`/api/files?${new URLSearchParams({ source: source.id, search: search.input.value, kinds: kinds.join(','), from: String(from), limit: String(PAGE) })}`);
      fill(status, reply.total ? many(reply.total, '{n} file', '{n} files') : search.input.value ? t('No matches.') : t`There are no fitting files in the ${source.name} yet.`);
      return reply;
    },
  });
  const dialog = openDialog({ title: t`Choose from the ${source.name}`, className: 'large', top: [search.element, status], content: [rows.element], foot: [use] });
  await rows.start().catch(failed);
  (/** @type {HTMLElement | null} */ (tiles.querySelector('button')) || search.input).focus();
  await dialog.closed;
  life.abort();
  return accepted ? [...chosen.values()] : [];
}

/** @param {string[]} kinds @returns {Promise<{ id: string, name: string }[]>} */
async function sourcesOf(kinds) {
  const reply = await api('/api/files');
  return reply.sources.filter((/** @type {{ kinds: string[] }} */ source) => source.kinds.some(kind => kinds.includes(kind)));
}

/**
 * Choose a single file, of this device or of an addon. One of this device is not sent anywhere.
 * @param {string[]} kinds
 * @param {string} [note] what happens to a file of this device
 * @returns {Promise<File | InputFile | null>}
 */
export async function pickOne(kinds, note = t('The file is only read here and is not sent to Veil.')) {
  const sources = await sourcesOf(kinds);
  /** @type {{ id: string, name: string } | null} */
  let from = null;
  /** @type {File | null} */
  let own = null;
  const input = h('input', { type: 'file', accept: accepted(kinds), hidden: true, 'aria-label': t('File'), on: { change: () => { own = input.files?.[0] || null; dialog.close(); } } });
  const row = (/** @type {string} */ name, /** @type {string} */ text, /** @type {string} */ sign, /** @type {() => void} */ choose, first = false) => h('button', { type: 'button', class: 'folder', data: first ? { first: '' } : {}, on: { click: choose } },
    icon(sign), h('span', { class: 'stack stack-none' }, h('strong', {}, name), h('span', { class: 'soft small' }, text)));
  const dialog = openDialog({ title: t('Open a file'), content: [h('div', { class: 'folder-list short' },
    row(t('From this device'), note, 'folder-open', () => { void openFiles(input); }, true),
    sources.map(source => row(t`From ${source.name}`, t('Choose one of the files there.'), 'inbox', () => { from = source; dialog.close(); }))), input] });
  await dialog.closed;
  if (from) return (await pickFiles({ source: from, kinds, room: 1 }))[0] || null;
  return own;
}

/** A list of files without an order. @template T @param {(file: T, index: number) => import('../kit/dom.js').Child[]} row */
export function plainList(row) {
  const element = h('ul', { class: 'list files' });
  return { element, set: (/** @type {T[]} */ files) => fill(element, files.map((file, index) => h('li', {}, row(file, index)))) };
}

/**
 * The part of a page in which files are chosen.
 * With ``most: 1``, a new file replaces the old one. ``endings`` limits a kind to files with these endings, such as ``.pdf``.
 * With ``sorted``, people can put the files in order. While ``busy()`` is true, more of them are on their way.
 * @param {{ kinds: string[], endings?: string[], sorted?: boolean, changed: (files: InputFile[]) => void, most?: number }} options
 */
export function fileField({ kinds, endings = [], sorted = false, changed, most = MAX_FILES }) {
  /** @type {InputFile[]} */
  let files = [];
  /** @param {InputFile} file @param {number} index */
  const row = (file, index) => [thumbnail(file), h('div', { class: 'grow' }, h('p', { class: 'cut' }, file.name), h('p', { class: 'soft small' }, sizeText(file.size))),
    button({ label: t`Remove ${file.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => {
      forget(file);
      set(files.filter(item => item !== file));
      const left = list.element.querySelectorAll('li');
      /** @type {HTMLElement | null} */ (left[Math.min(index, left.length - 1)]?.querySelector('button') || sources.querySelector('button'))?.focus();
    } })];
  /** How many files are still on their way. */
  let waiting = 0;
  const list = sorted ? createOrder({ label: t('Files'), name: file => file.name, row, changed: next => { files = next; changed(files); } }) : plainList(row);
  const sending = h('div', { class: 'stack fill' });
  const status = h('p', { class: 'soft', role: 'status' });
  const sources = h('div', { class: 'row' });
  const input = h('input', { type: 'file', multiple: most > 1, accept: accepted(kinds, endings), hidden: true, on: { change: () => { void send([...input.files || []]); input.value = ''; } } });
  const clear = button({ label: t('Remove all'), kind: 'quiet', onClick: () => { files.forEach(forget); set([]); sources.querySelector('button')?.focus(); } });

  /** An upload is only here for this. @param {InputFile} file */
  const forget = file => { if (file.thumb.startsWith('blob:')) URL.revokeObjectURL(file.thumb); if (file.ref.startsWith('upload:')) void api('/api/files/remove', { ref: file.ref }).catch(() => {}); };
  /** @param {InputFile[]} next */
  const set = next => {
    files = next;
    list.set(files);
    const size = files.reduce((sum, file) => sum + file.size, 0);
    fill(status, files.length ? `${many(files.length, '{n} file', '{n} files')}, ${sizeText(size)}` : t('No files chosen yet.'));
    clear.hidden = files.length < 2;
    changed(files);
  };
  /** @param {InputFile[]} added */
  const add = added => {
    if (most === 1 && added.some(file => fits(file, kinds, endings))) { files.filter(file => file.ref !== added[0].ref).forEach(forget); files = []; }
    const known = new Set(files.map(file => file.ref));
    const fitting = added.filter(file => fits(file, kinds, endings));
    const wrong = added.find(file => !fitting.includes(file));
    if (wrong) { toast(t`“${wrong.name}” cannot be used here.`, { problem: true }); added.filter(file => !fitting.includes(file)).forEach(forget); }
    const next = [...files, ...fitting.filter(file => !known.has(file.ref))];
    if (next.length > most) toast(t`You can use up to ${most} files per task. The rest was skipped.`);
    set(next.slice(0, most));
  };
  const room = () => (most === 1 ? 1 : most - files.length);
  /** Send files to Veil, one after another. @param {File[]} chosen */
  const send = async chosen => {
    const fitting = chosen.slice(0, room());
    waiting += fitting.length;
    for (const file of fitting) {
      const bar = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': t`Sending ${file.name}` });
      const abort = new AbortController();
      const row = h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('p', { class: 'grow cut' }, t`Sending ${file.name}`), button({ label: t('Stop'), icon: 'x', onClick: () => abort.abort() })), bar);
      sending.append(row);
      try {
        const { file: arrived } = await upload('/api/files/upload', file, part => { bar.value = part; }, abort.signal);
        waiting -= 1;
        if (most === 1 && arrived.kind === 'image') arrived.thumb = URL.createObjectURL(file); // Only for one: a page of large photos would need much memory.
        add([arrived]);
      } catch (error) {
        waiting -= 1;
        if (!abort.signal.aborted) toast(explain(error), { problem: true });
        changed(files);
      } finally { row.remove(); }
    }
  };
  /** @param {{ id: string, name: string }} source */
  const pick = async source => add(await pickFiles({ source, kinds, endings, room: room() }));
  const element = h('div', { class: 'stack fill drop', on: {
    dragover: (/** @type {DragEvent} */ event) => { if (event.dataTransfer?.types.includes('Files')) event.preventDefault(); },
    drop: (/** @type {DragEvent} */ event) => { if (event.dataTransfer?.files.length) { event.preventDefault(); void send([...event.dataTransfer.files]); } },
  } }, sources, input, h('div', { class: 'row row-apart' }, status, clear), sending, list.element);
  const load = async () => {
    const offered = await sourcesOf(kinds);
    fill(sources, offered.map((source, index) => button({ label: t`From ${source.name}`, icon: 'images', kind: index || most === 1 ? '' : 'primary', first: !index && most > 1, onClick: () => { void pick(source); } })),
      button({ label: t('From this device'), icon: 'upload', onClick: () => { void openFiles(input); } }));
  };
  /** Files that are pasted there are chosen, too. @param {HTMLElement} place */
  const pasteIn = place => place.addEventListener('paste', event => {
    const pasted = [...event.clipboardData?.files || []];
    // Programs for texts and tables put a picture of the text next to it. Then the text is meant.
    if (pasted.length && !event.clipboardData?.types.includes('text/plain')) { event.preventDefault(); void send(pasted); }
  });
  set([]);
  return { element, load, set, pasteIn, send, files: () => files, busy: () => waiting > 0 };
}
