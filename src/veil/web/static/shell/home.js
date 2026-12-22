/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage. Every card comes from the list of addons.

import { button, h, icon } from '../kit/dom.js';
import { offerCertificateGuide, openConnect } from './connect.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

const GROUPS = { browse: 'Browse', media: 'Media tools' };
/** Fewer cards than this are easier to read without headings. */
const GROUP_FROM = 7;

/** @param {AddonInfo} addon */
function card(addon) {
  return h('a', { class: 'addon-card', href: `#/${addon.id}` },
    h('span', { class: 'mark' }, icon(addon.icon)),
    h('span', {}, h('span', { class: 'name' }, addon.name), h('span', { class: 'soft' }, addon.description)));
}

/**
 * @param {AddonInfo[]} addons
 * @param {import('./connect.js').Network} network
 * @param {() => void} refresh
 */
export function homePage(addons, network, refresh) {
  const grouped = addons.length >= GROUP_FROM;
  const groups = grouped
    ? Object.entries(GROUPS).map(([key, name]) => ({ name, items: addons.filter(addon => addon.group === key) })).filter(group => group.items.length)
    : [{ name: '', items: addons }];
  const open = () => { void openConnect(refresh); };
  const connect = button({ label: 'Connect a phone', icon: 'smartphone', onClick: open });
  connect.className = 'pill';
  const page = h('div', { class: 'home' },
    h('header', { class: 'home-head' }, h('h1', { tabIndex: -1 }, 'What would you like to do?'),
      h('div', { class: 'status' },
        h('button', { type: 'button', class: `pill ${network.enabled ? 'on' : ''}`, on: { click: open } }, icon(network.enabled ? 'wifi' : 'monitor'), network.enabled ? 'Open to your Wi-Fi' : 'Only on this computer'),
        connect)),
    offerCertificateGuide(),
    groups.map(group => h('section', { class: 'group', 'aria-label': group.name || 'Addons' }, group.name && h('h2', {}, group.name),
      h('div', { class: 'cards' }, group.items.map(card)))));
  /** @type {HTMLElement | null} */ (page.querySelector('.addon-card'))?.setAttribute('data-first', '');
  return page;
}
