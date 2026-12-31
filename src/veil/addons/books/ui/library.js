/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All books, by author, series, shelf and folder. Several books can be chosen at once.

import { many, t } from '../../kit/i18n.js';
import { STATUSES, bookCount, bookRow, bookTile, coverOf, putOnShelf, stackOf } from './parts.js';

/** @typedef {import('./parts.js').Host} Host @typedef {import('./parts.js').Book} Book @typedef {import('./parts.js').View} View */

/** @type {[string, string, string][]} */
const KINDS = [['library', t('Books'), 'book-open-text'], ['authors', t('Authors'), 'user'], ['series', t('Series'), 'layers'], ['shelves', t('Shelves'), 'library'], ['places', t('Folders'), 'folder']];
/** @type {[string, string][]} */
const SORTS = [['title', t('Title')], ['author', t('Author')], ['newest', t('Recently added')], ['opened', t('Recently read')], ['year', t('Newest year')], ['rating', t('Best rated')]];
const KEY = 'veil.books.library';

/**
 * Books as covers or as a list. In the mode for choosing, a press marks a book.
 * @param {Host} host @param {{ query: (from: number) => Record<string, string>, empty: () => HTMLElement, found?: (reply: any) => void, extra?: (books: number[]) => HTMLElement[] }} options
 */
function bookList(host, { query, empty, found, extra }) {
  const { h, fill, button, icon } = host;
  let covers = true;
  let choosing = false;
  /** @type {Set<number>} */
  const chosen = new Set();
  try { covers = host.memory.getItem(KEY) !== 'list'; } catch { /* Start with covers. */ }

  /** @param {Book} book */
  const pick = book => {
    const box = h('button', { type: 'button', class: 'bk-tile bk-pick', 'aria-pressed': String(chosen.has(book.id)), on: { click: () => { if (chosen.has(book.id)) chosen.delete(book.id); else chosen.add(book.id); box.setAttribute('aria-pressed', String(chosen.has(book.id))); showBar(); } } }, coverOf(host, book), h('span', { class: 'bk-check' }, icon('check')), h('span', { class: 'bk-tile-text' }, h('span', { class: 'bk-tile-title' }, book.title), book.author && h('span', { class: 'soft small bk-tile-author' }, book.author)));
    return box;
  };
  const make = () => host.growingList({
    list: covers || choosing ? h('div', { class: 'bk-tiles' }) : h('ul', { class: 'bk-list', 'aria-label': t('Books') }), empty,
    load: async from => { const reply = await host.api(`books?${new URLSearchParams({ ...query(from), from: String(from) })}`); if (!from) found?.(reply); return { items: reply.books, total: reply.total }; },
    draw: (/** @type {Book} */ book) => (choosing ? pick(book) : covers ? bookTile(host, book) : bookRow(host, book)),
  });
  let list = make();
  const place = h('div', { class: 'stack fill' }, list.element);
  const bar = h('div', { class: 'card row bk-chosen', hidden: true });
  const again = async () => { list = make(); fill(place, list.element); await list.start(); };
  const showBar = () => {
    bar.hidden = !choosing;
    const ids = [...chosen];
    const none = !ids.length;
    fill(bar, h('p', { class: 'grow', role: 'status' }, many(ids.length, '{n} book chosen', '{n} books chosen')), button({ label: t('Add to shelf'), icon: 'library', disabled: none, onClick: async () => { await putOnShelf(host, ids); await stop(); } }),
      button({ label: t('Status'), icon: 'bookmark', disabled: none, onClick: async () => {
        const status = await host.choose(t('Reading status'), [...STATUSES.map(([value, label, sign]) => ({ value, label, icon: sign })), { value: '', label: t('No status'), icon: 'x' }]);
        if (status === undefined) return;
        await host.attempt(async () => { for (const id of ids) await host.api('book/judge', { id, status }); });
        await stop();
      } }), ...(extra?.(ids) || []).map(one => { /** @type {HTMLButtonElement} */ (one).disabled = none; one.addEventListener('click', () => { void stop(); }); return one; }), button({ label: t('Done'), icon: 'check', kind: 'primary', onClick: () => { void stop(); } }));
  };
  const stop = async () => { choosing = false; chosen.clear(); showBar(); chooseButton.setAttribute('aria-pressed', 'false'); await host.attempt(again); chooseButton.focus(); };
  const lookButton = button({ label: covers ? t('Show as a list') : t('Show covers'), icon: covers ? 'list' : 'layout-grid', iconOnly: true, onClick: () => {
    covers = !covers;
    try { host.memory.setItem(KEY, covers ? 'covers' : 'list'); } catch { /* A private window may refuse. */ }
    const label = covers ? t('Show as a list') : t('Show covers');
    lookButton.title = label; lookButton.setAttribute('aria-label', label);
    fill(lookButton, icon(covers ? 'list' : 'layout-grid'));
    void host.attempt(again);
  } });
  const chooseButton = button({ label: t('Choose several books'), icon: 'list-checks', iconOnly: true, pressed: false, onClick: () => { if (choosing) { void stop(); return; } choosing = true; chooseButton.setAttribute('aria-pressed', 'true'); showBar(); void host.attempt(again); } });
  return { element: h('div', { class: 'stack fill' }, bar, place), tools: [lookButton, chooseButton], start: () => list.start(), clear: () => { list.clear(); } };
}

/** @param {Host} host @returns {View} */
export function createLibrary(host) {
  const { h, fill, button, icon } = host;
  let kind = 'library';
  let of = '';
  let status = '';
  let sort = 'title';
  let shown = '';
  let pause = 0;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Title, author or series'), 'aria-label': t('Search your books'), autocomplete: 'off', data: { search: '' }, on: { input: () => { clearTimeout(pause); pause = window.setTimeout(() => { void host.attempt(begin); }, 250); } } });
  const kinds = h('div', { class: 'choice', role: 'group', 'aria-label': t('What to show') }, KINDS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const sortButton = button({ label: t('Sort'), icon: 'arrow-up-down', onClick: async () => {
    const chosen = await host.choose(t('Sort by'), SORTS.map(([value, label]) => ({ value, label })), sort);
    if (chosen === undefined) return;
    sort = chosen;
    await host.attempt(begin);
    sortButton.focus();
  } });
  const filterButton = button({ label: t('Status'), icon: 'bookmark', onClick: async () => {
    const chosen = await host.choose(t('Reading status'), [{ value: '', label: t('All books'), icon: 'library' }, ...STATUSES.map(([value, label, sign]) => ({ value, label, icon: sign })), { value: 'none', label: t('No status'), icon: 'circle' }], status);
    if (chosen === undefined) return;
    status = chosen;
    await host.attempt(begin);
    filterButton.focus();
  } });
  const facts = h('p', { class: 'soft small', role: 'status' });
  const way = h('div', { class: 'row' });
  const place = h('div', { class: 'stack fill' });
  const nothing = () => (field.value || status ? host.emptyState({ icon: 'search', title: t('Nothing found'), text: t('Try another word or status.') }) : host.emptyState({ icon: 'book-open-text', title: t('No books here') }));
  const inside = () => kind === 'places' || (of && ['authors', 'series'].includes(kind));
  const books = bookList(host, {
    query: () => ({ view: kind === 'places' ? 'place' : of ? (kind === 'authors' ? 'author' : 'series') : status ? 'status' : 'all', of: of || status, search: field.value, sort: kind === 'places' ? 'title' : of ? (kind === 'series' ? 'series' : 'year') : sort }),
    empty: nothing, found: reply => fill(facts, reply.total ? bookCount(reply.total) : ''),
  });
  const groups = host.growingList({
    list: h('div', { class: 'bk-tiles' }), empty: () => (field.value ? nothing() : host.emptyState({ icon: 'user', title: t('Nothing to show'), text: kind === 'series' ? t('None of your books says that it belongs to a series. You can write it down on the page of a book.') : t('None of your books says who wrote it.') })),
    load: async from => { const found = await host.api(`${kind}?${new URLSearchParams({ search: field.value, from: String(from) })}`); if (!from) fill(facts, kind === 'authors' ? many(found.total, '{n} author', '{n} authors') : t`${found.total} series`); return found; },
    draw: (/** @type {{ name: string, books: number, done: number, author: string, covers: { id: number, version: number }[] }} */ one) => h('button', { type: 'button', class: 'bk-tile', on: { click: () => host.go(`${kind}/${encodeURIComponent(one.name)}`) } }, stackOf(host, one.covers, kind === 'authors' ? 'user' : 'layers'), h('span', { class: 'bk-tile-text' }, h('span', { class: 'bk-tile-title' }, one.name), h('span', { class: 'soft small' }, [kind === 'series' && one.author, one.done ? t`${one.done} of ${one.books} read` : bookCount(one.books)].filter(Boolean).join(' · ')))),
  });
  const newShelf = button({ label: t('New shelf'), icon: 'plus', onClick: async () => { await host.askText({ title: t('New shelf'), label: t('Name'), confirm: t('Save'), maxLength: 120 }, async name => { host.go(`shelf/${(await host.api('shelf/save', { name })).id}`); }); } });
  const tools = h('div', { class: 'addon-tools' }, h('label', { class: 'search' }, icon('search'), field), filterButton, sortButton, newShelf, books.tools);

  const begin = async () => {
    const mine = `${kind}/${of}`;
    if (mine !== shown) { books.clear(); groups.clear(); fill(facts); fill(place); }
    shown = mine;
    [...kinds.children].forEach((item, index) => item.setAttribute('aria-pressed', String(KINDS[index][0] === kind)));
    const all = kind === 'library';
    const list = all || (inside() && (kind !== 'places' || of !== ''));
    filterButton.hidden = sortButton.hidden = !all;
    for (const tool of books.tools) tool.hidden = !list;
    newShelf.hidden = kind !== 'shelves';
    fill(filterButton, icon('bookmark'), STATUSES.find(([name]) => name === status)?.[1] || (status ? t('No status') : t('Status')));
    /** @type {HTMLElement} */ (field.parentElement).hidden = kind === 'shelves' || (kind === 'places' && !of);
    if (kind === 'shelves') {
      const { shelves } = await host.api('shelves');
      fill(way); fill(facts);
      fill(place, shelves.length ? h('div', { class: 'bk-tiles' }, shelves.map((/** @type {{ id: number, name: string, books: number, covers: { id: number, version: number }[] }} */ shelf) => h('button', { type: 'button', class: 'bk-tile', on: { click: () => host.go(`shelf/${shelf.id}`) } }, stackOf(host, shelf.covers, 'library'), h('span', { class: 'bk-tile-text' }, h('span', { class: 'bk-tile-title' }, shelf.name), h('span', { class: 'soft small' }, bookCount(shelf.books))))))
        : host.emptyState({ icon: 'library', title: t('No shelves yet'), text: t('Shelves are your own collections, such as “Holidays” or “Lent to me”. A book can stand on several.') }));
      return;
    }
    if (kind === 'places') {
      const { items, name } = await host.api(`places?${new URLSearchParams({ inside: of })}`);
      const up = of.includes('/') ? of.slice(0, of.lastIndexOf('/')) : '';
      fill(way, of && button({ label: t('One folder up'), icon: 'arrow-up', kind: 'quiet', onClick: () => host.go(up ? `places/${encodeURIComponent(up)}` : 'places') }), name && h('h2', {}, name));
      const folders = h('div', { class: 'folder-list short' }, items.map((/** @type {{ id: string, name: string, books: number }} */ one) => h('button', { type: 'button', class: 'folder', on: { click: () => host.go(`places/${encodeURIComponent(one.id)}`) } }, icon('folder'), h('span', { class: 'grow any-name' }, one.name), h('span', { class: 'soft small' }, bookCount(one.books)))));
      fill(place, items.length > 0 && folders, of && books.element, !of && !items.length && nothing());
      if (!of) { fill(facts); return; }
      await books.start();
      return;
    }
    fill(way, of && button({ label: kind === 'authors' ? t('All authors') : t('All series'), icon: 'arrow-left', kind: 'quiet', onClick: () => host.go(kind) }), of && h('h2', {}, of));
    if (all || of) { fill(place, books.element); await books.start(); } else { fill(place, groups.element); await groups.start(); }
  };
  return {
    element: h('div', { class: 'stack fill bk-page' }, kinds, tools, way, facts, place), changed: () => { void host.attempt(begin); },
    load: async ([first = 'library', ...rest]) => {
      const next = KINDS.some(([name]) => name === first) ? first : 'library';
      const inner = next === 'library' ? '' : rest.join('/');
      if (next !== kind || inner !== of) field.value = '';
      kind = next;
      of = inner;
      if (next === 'library' && STATUSES.some(([name]) => name === rest[0])) status = rest[0];
      await begin();
    },
  };
}

/** One shelf. @param {Host} host @returns {View} */
export function createShelf(host) {
  const { h, fill, button } = host;
  let id = 0;
  let name = '';
  const head = h('div', { class: 'row' });
  const facts = h('p', { class: 'soft small', role: 'status' });
  const books = bookList(host, {
    query: () => ({ view: 'shelf', of: String(id), sort: 'own' }),
    empty: () => host.emptyState({ icon: 'library', title: t('Nothing on this shelf yet'), text: t('Open a book and choose “Put on a shelf”, or choose several in the library.'), action: { label: t('Go to the library'), icon: 'book-open-text', run: () => host.go('library') } }),
    found: reply => { name = reply.name; fill(facts, reply.total ? bookCount(reply.total) : ''); draw(); },
    extra: ids => [button({ label: t('Remove from shelf'), icon: 'minus', onClick: () => { void host.attempt(() => host.api('shelf/take', { id, books: ids })); } })],
  });
  const draw = () => fill(head, h('h2', { class: 'grow' }, name), button({ label: t('Rename'), icon: 'pencil', iconOnly: true, onClick: () => { void host.askText({ title: t('Rename the shelf'), label: t('Name'), value: name, confirm: t('Save'), maxLength: 120 }, async text => { await host.api('shelf/save', { id, name: text }); }); } }),
    host.canShare && button({ label: t('Share with others here'), icon: 'users-round', iconOnly: true, onClick: () => { void host.share('shelf', id, name); } }),
    button({ label: t('Delete the shelf'), icon: 'trash', iconOnly: true, onClick: async () => { if (await host.ask({ title: t`Delete the shelf “${name}”?`, text: t('Its books stay in your library.'), confirm: t('Delete') }) && await host.attempt(() => host.api('shelf/delete', { id }))) host.go('shelves'); } }), books.tools);
  const begin = async () => { await books.start(); };
  return { element: h('div', { class: 'stack fill bk-page' }, head, facts, books.element), changed: () => { void host.attempt(begin); }, load: async ([first = '']) => { const next = Number(first) || 0; if (next !== id) { books.clear(); fill(head); fill(facts); } id = next; await begin(); } };
}
