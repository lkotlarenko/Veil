/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The patterns that somebody keeps, with names and tags. Veil has them, so they are there on every device.

import { many, t } from '../../kit/i18n.js';

/** @typedef {{ id: number, name: string, pattern: string, instead: string, exact: boolean, dot: boolean, tags: string[] }} Kept */

const SHOWN = 100;

/** @param {string} text */
const tagsOf = text => [...new Set(text.split(',').map(tag => tag.trim().replace(/^#/, '').slice(0, 30)).filter(Boolean))].slice(0, 10);

/** Ask for a name and tags, and keep the pattern. @param {import('./desk.js').Host} host @param {Omit<Kept, 'id' | 'name' | 'tags'> & Partial<Kept>} kept @returns {Promise<boolean>} */
export async function keepPattern(host, kept) {
  const { h, button, fill } = host;
  let done = false;
  const name = host.textField({ label: t('Name'), value: kept.name || '', maxLength: 60, autocapitalize: 'sentences', first: true });
  const tags = host.textField({ label: t('Tags'), help: t('With commas between them. They help you to find it again.'), value: (kept.tags || []).join(', '), maxLength: 330 });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = host.openDialog({ title: kept.id ? t('Change the pattern') : t('Save this pattern'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    if (!name.input.value.trim()) { fill(problem, t('Give the pattern a name.')); name.input.focus(); return; }
    try { await host.api('pattern', { ...kept, name: name.input.value.trim(), tags: tagsOf(tags.input.value) }); done = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
  } } }, name.element, tags.element, h('pre', { class: 'tx-seen' }, kept.pattern), problem, h('div', { class: 'dialog-actions' }, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return done;
}

/** Show all kept patterns, and return the one that somebody wants to use. @param {import('./desk.js').Host} host @returns {Promise<Kept | null>} */
export async function choosePattern(host) {
  const { h, button, fill } = host;
  /** @type {Kept[]} */
  let all = [];
  /** @type {Kept | null} */
  let chosen = null;
  let tag = '';
  const load = async () => { all = (await host.api('patterns')).patterns; };
  await load();
  const search = host.textField({ label: t('Find a pattern'), type: 'search', maxLength: 60, first: true, on: { input: () => draw() } });
  const tags = h('div', { class: 'chips', role: 'group', 'aria-label': t('Tags') });
  const list = h('ul', { class: 'tx-tools' });
  const draw = () => {
    const names = [...new Set(all.flatMap(item => item.tags))].sort((a, b) => a.localeCompare(b)).slice(0, 40);
    if (!names.includes(tag)) tag = '';
    tags.hidden = !names.length;
    fill(tags, names.map(name => h('button', { type: 'button', class: `chip ${name === tag ? 'chosen' : ''}`, 'aria-pressed': String(name === tag), on: { click: () => { tag = name === tag ? '' : name; draw(); host.focusElement(/** @type {HTMLElement} */ ([...tags.children].find(item => item.textContent === name) || search.input)); } } }, name)));
    const words = search.input.value.toLowerCase().split(/\s+/).filter(Boolean);
    const found = all.filter(item => (!tag || item.tags.includes(tag)) && words.every(word => `${item.name} ${item.pattern} ${item.tags.join(' ')}`.toLowerCase().includes(word)));
    fill(list, found.slice(0, SHOWN).map(item => h('li', {}, h('button', { type: 'button', class: 'folder grow', on: { click: () => { chosen = item; dialog.close(); } } }, h('span', { class: 'grow stack stack-none' }, h('strong', {}, item.name), h('code', { class: 'small tx-hit' }, item.pattern.length > 120 ? `${item.pattern.slice(0, 120)}\u2026` : item.pattern), item.tags.length > 0 && h('span', { class: 'soft small' }, item.tags.join(', ')))),
      button({ label: t('Change'), about: item.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: async () => { if (await keepPattern(host, item)) { await host.attempt(load); draw(); } } }),
      button({ label: t('Delete'), about: item.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => { if (await host.ask({ title: t`Delete “${item.name}”?`, text: t('Your texts stay as they are.'), confirm: t('Delete') }) && await host.attempt(async () => { await host.api('pattern-delete', { id: item.id }); await load(); })) { draw(); host.focusElement(search.input); } } }))),
      !found.length && h('li', { class: 'soft' }, all.length ? t('Not found.') : t('You have not saved a pattern yet.')), found.length > SHOWN && h('li', { class: 'soft small' }, many(found.length - SHOWN, '{n} more. Type a word to find it.', '{n} more. Type a word to find them.')));
  };
  const dialog = host.openDialog({ title: t('My patterns'), content: [search.element, tags, list] });
  dialog.body.classList.add('fill');
  draw();
  await dialog.closed;
  return chosen;
}
