/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage. Every card comes from the list of addons.

import { emptyState } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { offerCertificateGuide, openConnect } from './connect.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/** @param {Pick<AddonInfo, 'id' | 'name' | 'icon' | 'description'> & { frame?: AddonInfo['frame'] }} addon @param {string} [elsewhere] where it is, if it cannot be used here */
function card(addon, elsewhere) {
  return h('a', { class: `addon-card ${elsewhere ? 'away' : ''}`, href: elsewhere || `#/${addon.id}` },
    h('span', { class: 'mark' }, icon(addon.icon)),
    h('span', {}, h('span', { class: 'name' }, addon.name), h('span', { class: 'soft' }, addon.description), addon.frame && h('span', { class: 'soft small by' }, `By ${addon.frame.author}`),
      elsewhere && h('span', { class: 'by' }, h('span', { class: 'badge' }, icon('monitor'), 'Desktop app'))));
}

/** @template {{ category: string }} T @param {Record<string, string>} categories their names, in order @param {T[]} addons @param {(addon: T) => Element} draw */
function groupsOf(categories, addons, draw) {
  const filled = Object.entries(categories).map(([key, name]) => ({ name, items: addons.filter(addon => addon.category === key) })).filter(group => group.items.length);
  // Headings only help if there is more than one.
  const groups = filled.length > 1 ? filled : [{ name: '', items: addons }];
  return groups.filter(group => group.items.length).map(group => h('section', { class: 'group', 'aria-label': group.name || 'Addons' }, group.name && h('h2', {}, group.name),
    h('div', { class: 'cards' }, group.items.map(draw))));
}

/** The homepage of the demo on the website. @param {import('./settings-addons.js').AddonList} list */
export function demoHome({ all, demo }) {
  const href = demo?.href || '';
  const page = h('div', { class: 'home' },
    h('header', { class: 'home-head' }, h('h1', { tabIndex: -1 }, 'What would you like to do?')),
    h('section', { class: 'card demo-note', 'aria-label': 'About this demo' }, h('div', { class: 'stack stack-tight' }, h('h2', {}, 'This is Veil in your browser'),
      h('p', { class: 'soft' }, 'These are the real tools. What you do here stays in this browser. Tools for your own files need the free desktop app.')),
    h('a', { class: 'button primary', href }, icon('download'), 'Get Veil')),
    groupsOf({ here: 'Try them now', there: 'In the desktop app' }, all.map(addon => ({ ...addon, category: addon.enabled ? 'here' : 'there' })), addon => card(addon, addon.enabled ? '' : href)));
  /** @type {HTMLElement | null} */ (page.querySelector('.addon-card'))?.setAttribute('data-first', '');
  return page;
}

/**
 * @param {AddonInfo[]} addons
 * @param {Record<string, string>} categories their names, in order
 * @param {import('./connect.js').Network} network
 * @param {() => void} refresh
 */
export function homePage(addons, categories, network, refresh) {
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
    groupsOf(categories, addons, addon => card(addon)));
  /** @type {HTMLElement | null} */ (page.querySelector('.addon-card'))?.setAttribute('data-first', '');
  return page;
}
