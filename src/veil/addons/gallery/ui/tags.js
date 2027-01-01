/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tags: of one file, beside its picture or in a small dialog, and of many files at once.

import { many, t } from '../../kit/i18n.js';
import { filesText } from './parts.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */
/** @typedef {{ add?: string[], remove?: string[] }} Change */

const SHOWN = 30;

/**
 * A field for the tags of one file. Everything is saved at once.
 * @param {import('./parts.js').Host} host @param {GalleryItem} item
 * @param {{ mark: (items: GalleryItem[], change: Change) => Promise<unknown>, library: () => import('./parts.js').Library, suggestions?: boolean }} options
 */
export function tagField(host, item, { mark, library, suggestions = false }) {
  const { h, button, fill } = host;
  /** @type {string[]} */
  let tags = [];
  /** @type {string[]} */
  let made = [];
  const note = h('p', { class: 'soft small', hidden: true });
  const known = h('div', { class: 'chips' });
  const used = h('div', { class: 'field wide', hidden: true }, h('span', { class: 'label' }, t('Tags that you use')), known);
  const field = host.tagInput({ label: t('Add a tag'), placeholder: t('Add a tag'), spaces: true, onChange: next => {
    const before = tags;
    const add = next.filter(tag => !before.includes(tag));
    const remove = before.filter(tag => !next.includes(tag));
    tags = next;
    say();
    void host.attempt(() => mark([item], { add, remove })).then(good => { if (!good) { tags = before; field.set(before, true); say(); } });
  } });
  field.input.maxLength = 500;
  const say = () => {
    const left = made.filter(tag => tags.includes(tag));
    note.hidden = !left.length;
    fill(note, t`From Veil: ${left.join(', ')}. What you remove does not come back.`);
    const more = suggestions ? library().tags.map(({ tag }) => tag).filter(tag => !tags.includes(tag)).slice(0, SHOWN) : [];
    used.hidden = !more.length;
    fill(known, more.map(tag => h('button', { type: 'button', class: 'chip', on: { click: () => { field.set([...tags, tag]); field.input.focus(); } } }, tag)));
  };
  /** @param {{ tags: string[], made: string[] }} about */
  const show = about => { ({ tags, made } = about); field.set(tags, true); say(); };
  const load = async () => show(await host.api(`about/${item.id}`));
  const find = button({ label: t('Let Veil find tags'), icon: 'sparkles', onClick: async () => {
    find.disabled = true;
    fill(find, host.icon('loader-circle', 'spinner'), t('Veil looks at the picture …'));
    await host.attempt(async () => { if (await (await host.captions()).tags({ id: item.id })) await load(); });
    find.disabled = false;
    fill(find, host.icon('sparkles'), t('Let Veil find tags'));
  } });
  const element = h('div', { class: 'stack stack-tight fill' },
    h('form', { class: 'gallery-tag-form', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); field.take(); } } }, field.element, button({ label: t('Add'), type: 'submit' })),
    note, used, !item.web && ['image', 'video'].includes(item.kind) && h('div', {}, find));
  return { element, show, load, input: field.input };
}

/** Change the tags of one file quickly, above its picture. @param {import('./parts.js').Host} host @param {GalleryItem} item @param {Parameters<typeof tagField>[2]} options */
export async function editTags(host, item, options) {
  const field = tagField(host, item, { ...options, suggestions: true });
  if (!await host.attempt(field.load)) return;
  const dialog = host.openDialog({ title: t('Tags'), content: [host.h('p', { class: 'soft any-name' }, item.name), field.element], foot: [host.button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() })] });
  dialog.body.classList.add('fill');
  field.input.focus();
  await dialog.closed;
}

/**
 * Add and remove tags of many files. Nothing is saved before “Done”.
 * @param {import('./parts.js').Host} host @param {GalleryItem[]} items @param {Parameters<typeof tagField>[2]} options @returns {Promise<boolean>} whether something was changed
 */
export async function manageTags(host, items, { mark, library }) {
  const { h, button, fill } = host;
  /** @type {{ tag: string, count: number }[]} */
  let there = [];
  if (!await host.attempt(async () => { there = (await host.api('tags/of', { ids: items.map(({ id }) => id) })).tags; })) return false;
  /** What shall happen with a tag: nothing, if it is not in here. @type {Map<string, boolean>} */
  const wanted = new Map();
  let changed = false;
  const list = h('ul', { class: 'list gallery-tags' });
  const known = h('div', { class: 'chips' });
  const used = h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Tags that you use')), known);
  const problem = h('p', { class: 'problem', role: 'alert' });
  const field = host.tagInput({ label: t('Tags'), placeholder: t('Type a tag'), spaces: true, onChange: tags => { take(tags); } });
  field.input.maxLength = 500;
  /** What was typed moves into the list. @param {string[]} tags */
  const take = tags => { if (!tags.length) return; for (const tag of tags) wanted.set(tag, true); field.set([], true); draw(); };
  /** @param {string} tag @param {boolean} on */
  const choose = (tag, on) => { if (wanted.get(tag) === on) wanted.delete(tag); else wanted.set(tag, on); draw(); };
  const draw = () => {
    const active = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.do : undefined;
    const rows = [...[...wanted.keys()].filter(tag => !there.some(one => one.tag === tag)).map(tag => ({ tag, count: 0 })), ...there];
    fill(list, rows.map(({ tag, count }) => {
      const now = wanted.get(tag);
      const text = now === true ? t('All of them get it') : now === false ? t('It is removed') : count === items.length ? t('All have it') : t`${count} of ${items.length} have it`;
      const add = button({ label: t('Add to all'), about: tag, icon: 'plus', iconOnly: true, pressed: now === true, disabled: count === items.length, onClick: () => choose(tag, true) });
      const remove = button({ label: t('Remove from all'), about: tag, icon: 'x', iconOnly: true, pressed: now === false, disabled: !count && now !== true, onClick: () => (count ? choose(tag, false) : choose(tag, true)) });
      add.dataset.do = `add ${tag}`;
      remove.dataset.do = `remove ${tag}`;
      return h('li', {}, h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, tag), h('span', { class: 'soft small' }, text)), add, remove);
    }), !rows.length && h('li', { class: 'soft' }, t('These files have no tags yet.')));
    const more = library().tags.map(({ tag }) => tag).filter(tag => !rows.some(row => row.tag === tag)).slice(0, SHOWN);
    used.hidden = !more.length;
    fill(known, more.map(tag => h('button', { type: 'button', class: 'chip', on: { click: () => { choose(tag, true); field.input.focus(); } } }, tag)));
    if (active) ([.../** @type {NodeListOf<HTMLElement>} */ (list.querySelectorAll('[data-do]'))].find(one => one.dataset.do === active) || field.input).focus();
  };
  const save = async () => {
    field.take();
    const add = [...wanted].filter(([, on]) => on).map(([tag]) => tag), remove = [...wanted].filter(([, on]) => !on).map(([tag]) => tag);
    if (!add.length && !remove.length) { dialog.close(); return; }
    try { await mark(items, { add, remove }); changed = true; dialog.close(); host.toast(many(add.length + remove.length, '{n} tag changed.', '{n} tags changed.')); } catch (error) { fill(problem, host.explain(error)); }
  };
  const dialog = host.openDialog({ title: t`Tags for ${filesText(items.length)}`, content: [
    h('form', { class: 'gallery-tag-form', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); field.take(); } } }, field.element, button({ label: t('Add'), type: 'submit' })),
    list, used, h('p', { class: 'soft small' }, t('Put a comma between two tags. Tags are kept in Veil. Your files do not change.')), problem],
  foot: [button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Done'), kind: 'primary', onClick: () => { void save(); } })] });
  dialog.body.classList.add('fill');
  draw();
  field.input.focus();
  await dialog.closed;
  return changed;
}
