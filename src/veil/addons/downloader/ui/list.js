/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choose some videos of a playlist or a channel.

import { many, number, t } from '../../kit/i18n.js';

/** @typedef {{ number: number, url: string, title: string, duration: number, by: string }} Item */

const FILTER_FROM = 8; // A shorter list needs no filter.

/** @param {number} seconds */
export function length(seconds) {
  const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  return parts.slice(parts[0] ? 0 : 1).map((part, index) => (index ? String(part).padStart(2, '0') : String(part))).join(':');
}

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ items: Item[], more: boolean, changed: (count: number) => void }} options ``more`` says that the list goes on
 */
export function createList(host, { items, more, changed }) {
  const { h, fill, button, icon, switchField } = host;
  let filter = '';
  const status = h('p', { role: 'status' });
  const list = h('ul', { class: 'list dl-list' });
  const none = h('p', { class: 'soft' });
  const rows = items.map(item => {
    const box = /** @type {HTMLInputElement} */ (h('input', { type: 'checkbox', checked: true, 'aria-label': item.title, on: { change: () => { count(); } } }));
    const note = [item.duration ? length(item.duration) : '', item.by].filter(Boolean).join(' · ');
    return { item, box, element: h('li', {}, h('label', { class: 'row grow dl-choice' }, box, h('span', { class: 'soft dl-number' }, String(item.number)), h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, item.title), note && h('span', { class: 'soft small any-name' }, note)))) };
  });
  const shown = () => rows.filter(({ item }) => !filter || `${item.title} ${item.by}`.toLowerCase().includes(filter));
  const chosen = () => rows.filter(({ box }) => box.checked);
  const count = () => {
    const some = chosen().length;
    fill(status, many(rows.length, '{0} of {n} video chosen', '{0} of {n} videos chosen', number(some)));
    numbered.element.hidden = some < 2;
    changed(some);
  };
  const draw = () => { const now = shown(); fill(list, now.map(row => row.element)); fill(none, now.length ? '' : t('No video fits this filter.')); none.hidden = now.length > 0; };
  /** @param {boolean} on */
  const mark = on => { for (const { box } of shown()) box.checked = on; count(); };
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Filter by name'), 'aria-label': t('Filter by name'), autocomplete: 'off', on: { input: () => { filter = field.value.trim().toLowerCase(); draw(); } } });
  const numbered = switchField({ label: t('Number the files'), help: t('For example “01 First part”, so that they stay in their order.'), checked: false });
  const element = h('div', { class: 'stack fill' }, status,
    more && h('p', { class: 'row small' }, icon('info'), h('span', { class: 'grow' }, t`This list is longer. Veil shows the first ${number(items.length)} videos.`)),
    rows.length >= FILTER_FROM && h('div', { class: 'search fill' }, icon('search'), field),
    h('div', { class: 'row' }, button({ label: t('Choose all'), onClick: () => { mark(true); } }), button({ label: t('Choose none'), onClick: () => { mark(false); } })),
    list, none, numbered.element);
  draw();
  count();
  return { element, value: () => ({ items: chosen().map(({ item }) => ({ number: item.number, url: item.url, title: item.title })), numbered: numbered.input.checked }) };
}
