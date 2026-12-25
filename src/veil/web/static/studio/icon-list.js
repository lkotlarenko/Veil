/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All icons of Veil, to look at, to search and to choose from.

import { h, icon } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { ICONS } from '../kit/icons.js';

/** @param {{ chosen?: string, pick: (name: string) => void }} options */
export function iconList({ chosen, pick }) {
  const tiles = Object.keys(ICONS).map(name => h('button', { type: 'button', class: 'studio-icon', 'aria-pressed': chosen === undefined ? null : String(name === chosen), on: { click: () => {
    if (chosen !== undefined) for (const tile of tiles) tile.setAttribute('aria-pressed', String(tile.dataset.name === name));
    pick(name);
  } }, data: { name } }, icon(name, 'icon-large'), h('span', { class: 'small any-name' }, name)));
  const none = h('p', { class: 'soft', hidden: true, role: 'status' }, t('No icon has this name.'));
  const search = textField({ label: t('Search for an icon'), type: 'search', maxLength: 40, on: { input: () => {
    const words = search.input.value.toLowerCase().split(/[\s-]+/).filter(Boolean);
    for (const tile of tiles) tile.hidden = !words.every(word => tile.dataset.name?.includes(word));
    none.hidden = tiles.some(tile => !tile.hidden);
  } } });
  return h('div', { class: 'stack fill' }, search.element, h('div', { class: 'studio-icons' }, tiles), none);
}
