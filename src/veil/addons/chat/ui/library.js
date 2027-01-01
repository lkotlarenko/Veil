/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The library of instructions: those of Veil, sorted by what they are for, and those that somebody wrote.

import { t } from '../../kit/i18n.js';
import { shelves } from './presets.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Overview} Overview */
/** @typedef {{ id: number, name: string, text: string, shelf: string }} Entry ``id`` is 0 for those of Veil. */

const ALL = 'all', OWN = 'own';
const plain = (/** @type {string} */ text) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

/**
 * Ask for a name and a text, and keep them. @param {Host} host @param {() => Promise<unknown>} refresh
 * @param {{ id?: number, name: string, text: string }} start @returns {Promise<boolean>} whether they were kept
 */
export async function writeInstructions(host, refresh, start) {
  const { h, button, fill } = host;
  let kept = false;
  const name = host.textField({ label: t('Name'), value: start.name, maxLength: 60 });
  const text = host.textField({ label: t('Instructions'), value: start.text, multiline: true, rows: 8, maxLength: 50000, spellcheck: true, autocapitalize: 'sentences' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = async () => {
    if (!name.input.value.trim()) { fill(problem, t('Give it a name.')); name.input.focus(); return; }
    if (!text.input.value.trim()) { fill(problem, t('Write some instructions first.')); text.input.focus(); return; }
    try { await host.api('prompt', { ...(start.id ? { id: start.id } : {}), name: name.input.value, text: text.input.value }); kept = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
  };
  const dialog = host.openDialog({ title: start.id ? t('Change your instructions') : t('Your own instructions'), content: [
    h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save(); } } }, name.element, text.element, problem,
      h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', type: 'submit' })))] });
  dialog.body.classList.add('fill');
  name.input.focus();
  await dialog.closed;
  if (kept) await refresh();
  return kept;
}

/**
 * Show the library. @param {Host} host
 * @param {{ about: () => Overview, refresh: () => Promise<unknown>, current: string }} place
 * @returns {Promise<{ name: string, text: string } | undefined>} the chosen instructions, empty for none, or nothing if somebody changed their mind
 */
export async function openLibrary(host, { about, refresh, current }) {
  const { h, button, fill, icon } = host;
  const built = shelves();
  /** @type {{ name: string, text: string } | undefined} */
  let chosen;
  let shelf = ALL;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search the instructions'), 'aria-label': t('Search the instructions'), autocomplete: 'off', data: { first: '' }, on: { input: () => draw() } });
  const tabs = h('div', { class: 'chips', role: 'group', 'aria-label': t('Kind') });
  const list = h('div', { class: 'stack fill' });
  const count = h('p', { class: 'hidden-label', role: 'status' });

  /** @returns {Entry[]} */
  const entries = () => [...about().prompts.map(one => ({ ...one, shelf: OWN })), ...built.flatMap(({ id, presets }) => presets.map(one => ({ id: 0, ...one, shelf: id })))];
  const names = () => [{ id: OWN, name: t('Yours'), icon: 'user' }, ...built];
  /** @param {{ name: string, text: string }} entry */
  const use = ({ name, text }) => { chosen = { name, text }; dialog.close(); };

  /** @param {Entry} entry */
  const row = entry => h('li', { class: 'chat-instruction', data: { current: String(entry.text === current) } },
    h('div', { class: 'stack stack-tight grow' }, h('h4', {}, entry.name, entry.text === current && h('b', { class: 'badge' }, t('In use'))), h('p', { class: 'soft small' }, entry.text)),
    h('div', { class: 'row' },
      button({ label: t('Use'), about: entry.name, icon: 'check', onClick: () => use(entry) }),
      button({ label: t('Duplicate and customise'), about: entry.name, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: async () => {
        if (await writeInstructions(host, refresh, { name: t`${entry.name} (mine)`.slice(0, 60), text: entry.text })) { shelf = OWN; field.value = ''; draw(); host.toast(t('Saved. You find it under “Yours”.')); }
      } }),
      entry.id > 0 && button({ label: t('Change'), about: entry.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: async () => { if (await writeInstructions(host, refresh, entry)) draw(); } }),
      entry.id > 0 && button({ label: t('Delete'), about: entry.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
        if (!await host.ask({ title: t`Delete “${entry.name}”?`, text: t('Chats that use these instructions keep them.'), confirm: t('Delete') })) return;
        if (await host.attempt(async () => { await host.api('prompt', { id: entry.id, remove: true }); await refresh(); })) { draw(); field.focus(); }
      } })));

  const draw = () => {
    const words = plain(field.value).split(/\s+/).filter(Boolean);
    const all = entries().filter(one => (shelf === ALL || one.shelf === shelf) && words.every(word => plain(`${one.name} ${one.text}`).includes(word)));
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.shelf : undefined;
    fill(tabs, [{ id: ALL, name: t('All'), icon: 'list' }, ...names()].map(one => h('button', { type: 'button', class: `chip ${shelf === one.id ? 'chosen' : ''}`, 'aria-pressed': String(shelf === one.id), data: { shelf: one.id }, on: { click: () => { shelf = one.id; draw(); } } }, one.name)));
    if (focused) /** @type {HTMLElement | null} */ (tabs.querySelector(`[data-shelf="${focused}"]`))?.focus();
    fill(count, t`${all.length} found`);
    fill(list, all.length ? names().filter(({ id }) => all.some(one => one.shelf === id)).map(one => h('section', { class: 'stack fill' }, h('h3', { class: 'row' }, icon(one.icon), one.name), h('ul', { class: 'chat-library' }, all.filter(entry => entry.shelf === one.id).map(row))))
      : h('p', { class: 'soft' }, shelf === OWN && !words.length ? t('Nothing of your own yet. Duplicate one of the others, or write your own.') : t('No matches.')));
  };

  const dialog = host.openDialog({ title: t('Library of instructions'), className: 'large', top: [h('div', { class: 'search' }, icon('search'), field)], content: [h('p', { class: 'soft' }, t('They tell the model how to answer, for this chat only. You can change every text after you have chosen it.')), tabs, count, list],
    foot: [button({ label: t('Write my own'), icon: 'plus', onClick: async () => { if (await writeInstructions(host, refresh, { name: '', text: '' })) { shelf = OWN; field.value = ''; draw(); } } }), !!current && button({ label: t('No instructions'), icon: 'x', onClick: () => use({ name: '', text: '' }) })] });
  dialog.body.classList.add('fill');
  draw();
  await dialog.closed;
  return chosen;
}
