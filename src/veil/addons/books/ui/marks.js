/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The marked passages of all books.

import { many, t } from '../../kit/i18n.js';
import { editMark } from './parts.js';

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createMarks(host) {
  const { h, fill, icon, button } = host;
  /** @type {import('./parts.js').Keeper[]} */
  let keepers = [];
  let pause = 0;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Words, notes or books'), 'aria-label': t('Search your marked passages'), autocomplete: 'off', maxLength: 200, data: { search: '' }, on: { input: () => { clearTimeout(pause); pause = window.setTimeout(() => { void host.attempt(() => list.start()); }, 250); } } });
  const facts = h('p', { class: 'soft small', role: 'status' });
  const list = host.growingList({
    list: h('ul', { class: 'bk-passages', 'aria-label': t('Marked passages') }), empty: () => (field.value ? host.emptyState({ icon: 'search', title: t('Nothing found'), text: t('Try another word.') }) : host.emptyState({ icon: 'highlighter', title: t('Nothing marked yet'), text: t('Select some words while you read. They appear here with your notes.') })),
    load: async from => {
      const found = await host.api(`marks?${new URLSearchParams({ search: field.value, from: String(from) })}`);
      keepers = found.keepers;
      if (!from) fill(facts, found.total ? many(found.total, '{n} marked passage', '{n} marked passages') : '');
      return { items: found.marks, total: found.total };
    },
    draw: (/** @type {import('./parts.js').Mark} */ mark) => h('li', { class: 'card stack stack-tight', data: { item: `mark/${mark.id}` } }, h('blockquote', { class: 'bk-quote', data: { colour: mark.colour } }, mark.quote), mark.note && h('p', { class: 'bk-review' }, mark.note), h('p', { class: 'soft small' }, [mark.title, mark.author].filter(Boolean).join(' · ')),
      h('div', { class: 'row' }, button({ label: t('Open in the book'), about: mark.title, icon: 'book-open-text', onClick: () => host.go(`read/${mark.book}/mark/${mark.id}`) }), button({ label: t('Change'), about: mark.quote.slice(0, 60), icon: 'pencil', onClick: async () => { if (await editMark(host, mark, { keepers }) !== undefined) await host.attempt(() => list.start()); } }))),
  });
  return {
    element: h('div', { class: 'stack fill bk-page' }, h('div', { class: 'addon-tools' }, h('label', { class: 'search' }, icon('search'), field)), facts, list.element),
    load: async rest => { const wanted = rest.join('/'); if (wanted) field.value = wanted; await list.start(); }, changed: () => { void host.attempt(() => list.start()); },
  };
}
