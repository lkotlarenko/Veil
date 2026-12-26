/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a folder of the computer where Veil runs, by clicking.

import { api } from './api.js';
import { openDialog, showLoading } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';
import { t } from './i18n.js';

/** @typedef {{ id: string, name: string, missing?: boolean, shown_in?: { id: string, name: string } | null, made_for?: string[] }} Folder */ // ``shown_in`` is the addon in which new files can be seen.

/** @returns {Promise<Folder | null>} */
export async function pickFolder() {
  /** @type {Folder | null} */
  let chosen = null;
  /** @type {Folder | null} */
  let current = null;
  const place = h('p', { class: 'soft', role: 'status' });
  const list = h('div', { class: 'folder-list' });
  const field = h('input', { class: 'input', maxLength: 4000, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', enterKeyHint: 'go' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const typed = h('details', {}, h('summary', {}, t('Type or paste an address')), h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => {
    event.preventDefault();
    if (field.value.trim()) void open('', '', field.value);
  } } }, h('label', { class: 'field' }, h('span', { class: 'label' }, t('Address of a folder')), field, h('span', { class: 'soft small' }, t('For example copied from your file manager. It has to be on the computer where Veil runs.'))), problem, h('div', {}, button({ label: t('Open this folder'), type: 'submit' }))));
  const accept = button({ label: t('Choose this folder'), kind: 'primary', disabled: true, onClick: () => { chosen = current; dialog.close(); } });
  const dialog = openDialog({ title: t('Choose a folder'), content: [place, list, typed, h('div', { class: 'dialog-actions' }, accept)] });

  /** @param {string} id @param {string} [from] the folder to focus @param {string} [address] typed by the owner */
  const open = async (id, from, address = '') => {
    fill(problem);
    accept.disabled = true; // A quick click must not choose the folder before.
    if (!address) showLoading(list);
    try {
      const reply = await api('/api/folders', address ? { address } : { id });
      current = id || address ? { id: reply.id, name: reply.name } : null;
      accept.disabled = !current;
      place.textContent = current ? t`Folders in “${reply.name}”` : t('Folders on the computer where Veil runs');
      /** @param {string} label @param {string} name @param {string} target @param {string} [back] */
      const entry = (label, name, target, back) => h('button', { type: 'button', class: 'folder', data: { folder: target }, on: { click: () => { void open(target, back); } } }, icon(name), h('span', { class: 'cut' }, label));
      fill(list, reply.parent !== null && entry(t('Back'), 'arrow-up', reply.parent, id),
        reply.folders.map((/** @type {Folder} */ folder) => entry(folder.name, 'folder', folder.id)),
        !reply.folders.length && h('p', { class: 'soft' }, t('There are no more folders inside.')),
        reply.more && h('p', { class: 'soft' }, t('Only the first 500 folders are shown.')));
    } catch (error) {
      if (address) { fill(problem, explain(error)); accept.disabled = !current; field.focus(); return; }
      fill(list, h('p', { class: 'problem' }, explain(error)), id && button({ label: t('Start again'), onClick: () => { void open(''); } }));
    }
    const entries = /** @type {HTMLElement[]} */ ([...list.querySelectorAll('button')]);
    (entries.find(item => from && item.dataset.folder === from) || (address ? accept : entries[current && entries.length > 1 ? 1 : 0]) || accept).focus();
  };
  void open('');
  await dialog.closed;
  return chosen;
}
