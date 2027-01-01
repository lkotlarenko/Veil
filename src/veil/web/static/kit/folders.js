/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a folder of the computer where Veil runs, by clicking.

import { api } from './api.js';
import { openDialog } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';
import { growingList } from './growing.js';
import { t } from './i18n.js';
import { MANY, searchField } from './long-list.js';

/** @typedef {{ id: string, name: string, missing?: boolean, shown_in?: { id: string, name: string } | null, made_for?: string[], main?: boolean }} Folder */ // ``shown_in`` is the addon in which new files can be seen.

/** Ask for an address, until there is a folder. @returns {Promise<string>} its id, or nothing */
async function askAddress() {
  let id = '';
  const field = h('input', { class: 'input', maxLength: 4000, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', enterKeyHint: 'go', data: { first: '' } });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title: t('Type or paste an address'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    if (!field.value.trim()) return;
    try { ({ id } = await api('/api/folders', { address: field.value })); dialog.close(); } catch (error) { fill(problem, explain(error)); field.focus(); }
  } } }, h('label', { class: 'field' }, h('span', { class: 'label' }, t('Address of a folder')), field, h('span', { class: 'soft small' }, t('For example copied from your file manager. It has to be on the computer where Veil runs.'))), problem,
  h('div', { class: 'dialog-actions' }, button({ label: t('Open this folder'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return id;
}

/** @returns {Promise<Folder | null>} */
export async function pickFolder() {
  /** @type {Folder | null} */
  let chosen = null;
  /** @type {Folder | null} */
  let current = null;
  /** The open folder, and the one around it, which is null at the top. */
  let here = '';
  /** @type {string | null} */
  let around = null;
  /** The folder that somebody comes back from. */
  let near = '';
  const life = new AbortController();
  const place = h('p', { class: 'soft any-name', role: 'status' });
  const list = h('div', { class: 'folder-list short' });
  const problem = h('div', { class: 'stack fill' });
  const accept = button({ label: t('Choose this folder'), kind: 'primary', disabled: true, onClick: () => { chosen = current; dialog.close(); } });
  const back = button({ label: t('Back'), icon: 'arrow-up', onClick: () => { void open(around || '', here); } });
  const typed = button({ label: t('Type an address'), icon: 'pencil', kind: 'quiet', onClick: () => { void type(); } });
  const search = searchField({ label: t('Search in this folder'), search: () => { near = ''; void rows.start().catch(failed); }, down: () => rowsOf()[0]?.focus() });
  const rowsOf = () => /** @type {HTMLElement[]} */ ([...list.querySelectorAll('button')]);
  /** @param {unknown} error */
  const failed = error => { rows.clear(); fill(problem, h('p', { class: 'problem', role: 'alert' }, explain(error)), here && h('div', {}, button({ label: t('Start again'), onClick: () => { void open(''); } }))); };
  /** @param {any} reply */
  const show = reply => {
    here = reply.id || '';
    around = reply.parent;
    current = here ? { id: here, name: reply.name } : null;
    accept.disabled = !current;
    back.hidden = around === null;
    place.textContent = current ? t`Folders in “${reply.name}”` : t('Folders on the computer where Veil runs');
    search.element.hidden = !here || (!search.input.value && reply.total <= MANY);
  };
  const rows = growingList({
    signal: life.signal, list,
    load: async from => {
      const reply = await api('/api/folders', { id: here, search: search.input.value.trim(), from, near });
      if (!from) show(reply);
      return { items: /** @type {Folder[]} */ (reply.folders), total: reply.total };
    },
    draw: folder => h('button', { type: 'button', class: 'folder', data: { folder: folder.id }, on: { click: () => { void open(folder.id); } } }, icon('folder'), h('span', { class: 'any-name' }, folder.name)),
    empty: () => h('p', { class: 'soft', role: 'status' }, search.input.value ? t('No matches.') : t('There are no more folders inside.')),
  });
  const dialog = openDialog({ title: t('Choose a folder'), top: [h('div', { class: 'row row-apart' }, h('div', { class: 'grow' }, place), back), search.element], content: [problem, rows.element], foot: [typed, accept] });
  dialog.body.classList.add('fill');

  /** @param {string} id @param {string} [from] the folder to focus */
  const open = async (id, from = '') => {
    accept.disabled = true; // A quick click must not choose the folder before.
    fill(problem);
    here = id;
    near = from;
    search.input.value = '';
    dialog.body.scrollTop = 0;
    try { await rows.start(); } catch (error) { failed(error); }
    const entries = rowsOf();
    (entries.find(item => from && item.dataset.folder === from) || entries[0] || (current ? accept : dialog.element.querySelector('button')))?.focus();
  };
  const type = async () => {
    const id = await askAddress();
    if (!id) return;
    await open(id);
    accept.focus();
  };
  void open('');
  await dialog.closed;
  life.abort();
  return chosen;
}
