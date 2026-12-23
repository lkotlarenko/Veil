/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage. Every card comes from the list of addons.

import { emptyState } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { offerCertificateGuide, openConnect } from './connect.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/** @param {AddonInfo} addon */
function card(addon) {
  return h('a', { class: 'addon-card', href: `#/${addon.id}` },
    h('span', { class: 'mark' }, icon(addon.icon)),
    h('span', {}, h('span', { class: 'name' }, addon.name), h('span', { class: 'soft' }, addon.description), addon.frame && h('span', { class: 'soft small by' }, `By ${addon.frame.author}`)));
}

/**
 * @param {AddonInfo[]} addons
 * @param {Record<string, string>} categories their names, in order
 * @param {import('./connect.js').Network} network
 * @param {() => void} refresh
 */
export function homePage(addons, categories, network, refresh) {
  const filled = Object.entries(categories).map(([key, name]) => ({ name, items: addons.filter(addon => addon.category === key) })).filter(group => group.items.length);
  // Headings only help if there is more than one.
  const groups = filled.length > 1 ? filled : [{ name: '', items: addons }];
  const open = () => { void openConnect(refresh); };
  const connect = button({ label: 'Connect a phone', icon: 'smartphone', onClick: open });
  connect.className = 'pill';
  const page = h('div', { class: 'home' },
    h('header', { class: 'home-head' }, h('h1', { tabIndex: -1 }, 'What would you like to do?'),
      h('div', { class: 'status' },
        h('button', { type: 'button', class: `pill ${network.enabled ? 'on' : ''}`, on: { click: open } }, icon(network.enabled ? 'wifi' : 'monitor'), network.enabled ? 'Open to your Wi-Fi' : 'Only on this computer'),
        connect, h('a', { class: 'pill', href: '#/settings/addons' }, icon('blocks'), 'Manage addons'))),
    offerCertificateGuide(),
    !addons.length && emptyState({ icon: 'blocks', title: 'All addons are switched off', text: 'Choose in the settings what you would like to use.', action: { label: 'Choose addons', run: () => { location.hash = '#/settings/addons'; } } }),
    groups.filter(group => group.items.length).map(group => h('section', { class: 'group', 'aria-label': group.name || 'Addons' }, group.name && h('h2', {}, group.name),
      h('div', { class: 'cards' }, group.items.map(card)))));
  /** @type {HTMLElement | null} */ (page.querySelector('.addon-card'))?.setAttribute('data-first', '');
  return page;
}
