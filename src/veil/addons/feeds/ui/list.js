/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of articles: what somebody chose, newest first, with a search.

import { t } from '../../kit/i18n.js';
import { ago, signOf } from './parts.js';

/** @typedef {import('./parts.js').Item} Item @typedef {import('./parts.js').Choice} Choice */

const PAUSE = 250;
const TOGETHER = 500; // Milliseconds until the articles that somebody scrolled past are marked together.

/**
 * @param {import('./parts.js').Host} host
 * @param {{ empty: (words: string) => HTMLElement, changed: (feed: number, unread: number) => void }} options ``changed`` hears how many unread articles a feed has more or less
 */
export function createList(host, { empty, changed }) {
  const { h, icon } = host;
  /** @type {Choice} */
  let choice = { kind: 'unread', id: 0 };
  let words = '';
  let since = 0;
  let until = 0;
  let current = 0;
  /** @type {number | undefined} */
  let timer;
  /** @type {Set<number>} */
  const passed = new Set();

  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search articles'), 'aria-label': t('Search articles'), autocomplete: 'off', data: { search: '' }, on: { input: () => {
    clearTimeout(timer);
    timer = setTimeout(() => { words = field.value.trim(); void host.attempt(begin); }, PAUSE);
  } } });
  const list = h('ul', { class: 'fd-articles', 'aria-label': t('Articles') });

  /** @param {Item} item */
  const draw = item => h('li', { class: 'fd-item', data: { item: String(item.id) } }, h('a', { class: 'fd-row', href: `#/${host.addon.id}/article/${item.id}`, data: { ref: String(item.id) }, 'aria-current': item.id === current ? 'true' : undefined },
    h('span', { class: 'fd-words' },
      h('span', { class: 'fd-from' }, signOf(host, { id: item.feed, icon: item.icon }), h('span', { class: 'cut' }, item.source), h('span', { class: 'fd-time' }, ago(item.published))),
      h('strong', { class: 'fd-title' }, h('span', { class: 'fd-dot', 'aria-hidden': 'true' }), h('span', { class: 'hidden-label fd-state' }, item.read ? '' : `${t('Unread')}: `), item.title),
      item.excerpt && h('span', { class: 'fd-excerpt' }, item.excerpt),
      h('span', { class: 'fd-marks' }, h('span', { class: 'fd-star', hidden: !item.starred }, icon('star'), h('span', { class: 'hidden-label' }, t('With a star'))), item.sound && h('span', {}, icon('headphones'), t('Sound')), item.film && h('span', {}, icon('film'), t('Film')))),
    item.picture >= 0 && host.addon.values.pictures && h('img', { class: 'fd-thumb', src: host.url(`picture/${item.id}`, { at: String(item.picture) }), alt: '', loading: 'lazy', decoding: 'async', on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } })));
  /** @param {number} id */
  const rowOf = id => /** @type {HTMLElement | null} */ (list.querySelector(`[data-item="${id}"]`));
  const articles = host.growingList({
    list, empty: () => empty(words), draw: (/** @type {Item} */ item) => { const row = draw(item); row.classList.toggle('fd-read', item.read); return row; },
    load: async from => {
      const query = new URLSearchParams({ only: ['unread', 'starred'].includes(choice.kind) ? choice.kind : '', from: String(from), words, ...(choice.kind === 'feed' ? { feed: String(choice.id) } : choice.kind === 'folder' ? { folder: String(choice.id) } : {}), ...(from ? { since: String(since), until: String(until) } : {}) });
      const found = await host.api(`list?${query}`);
      if (!from) { since = found.now; until = found.until; }
      return found;
    },
  });
  const begin = async () => { passed.clear(); await articles.start(); };
  const find = (/** @type {number} */ id) => articles.items().find(item => item.id === id);

  /** Show at once that articles are read or not. @param {Item[]} items @param {boolean} read */
  const show = (items, read) => {
    for (const item of items) {
      if (item.read === read) continue;
      item.read = read;
      changed(item.feed, read ? -1 : 1);
      const row = rowOf(item.id);
      row?.classList.toggle('fd-read', read);
      const state = row?.querySelector('.fd-state');
      if (state) state.textContent = read ? '' : `${t('Unread')}: `;
    }
  };
  /** @param {number[]} ids @param {boolean} read */
  const mark = async (ids, read) => {
    const items = ids.flatMap(id => find(id) || []);
    show(items, read);
    if (!await host.attempt(() => host.api('mark', { ids, read }))) show(items, !read);
  };

  // Articles that left the top of the list are read, if somebody wants that.
  let asked = false;
  /** @type {number | undefined} */
  let together;
  const look = () => {
    asked = false;
    if (!host.addon.values.scroll_reads || !list.checkVisibility()) return;
    const top = Math.max(0, /** @type {HTMLElement} */ (element).getBoundingClientRect().top);
    for (const item of articles.items()) {
      const row = rowOf(item.id);
      if (!row || row.getBoundingClientRect().bottom > top + 1) break;
      if (!item.read) passed.add(item.id);
    }
    if (!passed.size) return;
    clearTimeout(together);
    together = setTimeout(() => { const ids = [...passed].slice(0, 500); passed.clear(); void mark(ids, true); }, TOGETHER);
  };
  document.addEventListener('scroll', event => {
    if (asked || !(event.target === document || (event.target instanceof Element && event.target.contains(list)))) return;
    asked = true;
    requestAnimationFrame(look);
  }, { capture: true, passive: true, signal: host.signal });

  const element = h('div', { class: 'stack fill' }, h('div', { class: 'search' }, icon('search'), field), articles.element);
  return {
    element, mark, begin, find, field,
    until: () => until,
    /** @param {Choice} next */
    open: async next => {
      if (next.kind !== choice.kind || next.id !== choice.id) { articles.clear(); field.value = ''; words = ''; clearTimeout(timer); host.showLoading(list); list.hidden = false; }
      choice = next;
      await begin();
    },
    /** @param {number} id @param {boolean} on */
    star: (id, on) => { const item = find(id); if (item) item.starred = on; const star = /** @type {HTMLElement | null | undefined} */ (rowOf(id)?.querySelector('.fd-star')); if (star) star.hidden = !on; },
    /** @param {number} id */
    select: id => {
      current = id;
      list.querySelector('[aria-current]')?.removeAttribute('aria-current');
      const link = rowOf(id)?.querySelector('a');
      link?.setAttribute('aria-current', 'true');
      if (link?.checkVisibility()) link.scrollIntoView({ block: 'nearest' });
    },
    /** The article before or after another one. @param {number} id @param {1 | -1} way */
    beside: async (id, way) => {
      const at = articles.items().findIndex(item => item.id === id);
      if (at < 0) return way > 0 ? articles.items()[0] : undefined;
      if (at + way >= articles.items().length) await articles.more();
      return articles.items()[at + way];
    },
    /** @param {number} id */
    focus: id => { const link = rowOf(id)?.querySelector('a'); if (link) host.focusElement(link); },
  };
}
