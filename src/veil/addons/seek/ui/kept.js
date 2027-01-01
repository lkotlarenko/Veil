/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What somebody kept: searches, results in collections, and what was searched for.

import { many, t } from '../../kit/i18n.js';
import { kindName, pathOf } from './parts.js';

/** @param {import('./parts.js').Host} host @param {{ state: () => import('./parts.js').State | null, changed: () => void }} options */
export function createKept(host, { state, changed }) {
  const { h, fill, icon, button } = host;
  let name = '';
  const collection = h('ul', { class: 'list' });
  const items = host.growingList({
    list: collection, empty: () => h('p', { class: 'soft' }, t('Nothing is kept here.')),
    load: from => host.api(`pins?${new URLSearchParams({ collection: name, from: String(from) })}`),
    draw: (/** @type {{ id: number, url: string, title: string, text: string, site: string, preview: boolean }} */ one) => h('li', {},
      one.preview && h('img', { class: 'seek-thumb', src: host.url(`picture/pin.${one.id}`), alt: '', loading: 'lazy', decoding: 'async', on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } }),
      h('div', { class: 'grow' }, h('a', { class: 'seek-link', href: one.url, target: '_blank', rel: 'noopener noreferrer' }, h('span', { class: 'seek-site' }, h('span', { class: 'cut' }, one.site)), h('span', { class: 'seek-title' }, one.title))),
      button({ label: t('Save or send'), about: one.title, icon: 'share-2', iconOnly: true, kind: 'quiet', onClick: () => { void host.sendTo([{ id: `text:pin.${one.id}`, name: `${one.title}.md`, kind: 'text', size: 0, thumb: '' }], [], { save: true }); } }),
      button({ label: t('Remove'), about: one.title, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void host.attempt(async () => { await host.api('pin/remove', { id: one.id }); changed(); await items.start(); }); } })),
  });
  const element = h('div', { class: 'stack fill' });

  const draw = () => {
    const now = state();
    if (!now) return;
    const { saved, collections, history } = now;
    const nothing = !saved.length && !collections.length && !history.length;
    fill(element, nothing && host.emptyState({ icon: 'bookmark', title: t('Nothing kept yet'), text: t('Choose the bookmark next to a result, or save a search that you need often.') }),
      saved.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Saved searches')), h('ul', { class: 'list' }, saved.map(one => h('li', {}, icon('search'), h('div', { class: 'grow any-name' }, h('a', { class: 'seek-link', href: `#/${host.addon.id}/${pathOf(one)}` }, h('span', { class: 'seek-title' }, one.name), h('span', { class: 'seek-site' }, h('span', { class: 'cut' }, [one.name === one.words ? '' : one.words, kindName(one.kind)].filter(Boolean).join(' · '))))),
        button({ label: t('Delete'), about: one.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void host.attempt(async () => { await host.api('saved/remove', { id: one.id }); changed(); }); } }))))),
      collections.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Collections')), h('nav', { class: 'chips', 'aria-label': t('Collections') }, collections.map(one => h('a', { class: 'pill', href: `#/${host.addon.id}/kept/${encodeURIComponent(one.name)}`, 'aria-current': one.name === name ? 'page' : undefined }, icon('bookmark'), h('span', { class: 'any-name' }, one.name), h('span', { class: 'soft small' }, String(one.count))))), name && items.element),
      history.length > 0 && h('section', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('What you searched for')), button({ label: t('Clear the history'), icon: 'trash', onClick: () => { void clear(); } })), h('ul', { class: 'list' }, history.map(one => h('li', {}, icon('history'), h('a', { class: 'grow any-name seek-link', href: `#/${host.addon.id}/${pathOf({ words: one.words, kind: one.kind, since: '', lens: 0 })}` }, one.words), h('span', { class: 'soft small' }, kindName(one.kind)),
        button({ label: t('Delete'), about: one.words, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void host.attempt(async () => { await host.api('history/forget', { id: one.id }); changed(); }); } }))))));
  };
  const clear = async () => {
    const { history } = state() || { history: [] };
    if (!await host.ask({ title: t('Clear the history?'), text: many(history.length, 'Veil forgets one search.', 'Veil forgets all searches.'), confirm: t('Clear the history') })) return;
    await host.attempt(async () => { await host.api('history/forget', {}); changed(); });
  };
  return { element, draw, open: async (/** @type {string} */ chosen) => { name = chosen; draw(); if (name) await items.start(); } };
}
