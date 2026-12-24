/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The navigation: at the side of large windows, at the bottom of small ones. At the bottom it shows as many tools as
// fit with whole names. "More" leads to all others.

import { openDialog } from '../kit/dialog.js';
import { fill, h, icon } from '../kit/dom.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { jobsButton } from './jobs.js';
import { notificationsButton } from './notifications.js';
import { signOf } from './sign.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ mode: 'fixed' | 'smart', order: string[], hidden: string[], pinned: string[] }} BarChoices */

export const ARRANGE = '#/settings/bar';
const AIR = 4; // Pixels that every tool gets in addition to its name.

/** The addons in the bar, in order. @param {AddonList} list */
export function inBar({ addons, bar }) {
  const rank = new Map(bar.order.map((id, at) => [id, at]));
  return addons.filter(addon => addon.has_page && !bar.hidden.includes(addon.id)).sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
}

/** @param {string} id @param {string} name @param {string} iconName @param {string} [extra] */
const link = (id, name, iconName, extra = '') => h('a', { class: `nav-item ${extra}`, href: `#/${id}`, data: { place: id } }, icon(iconName), h('span', {}, name));

/** @param {{ list: () => AddonList, current: () => string }} shell */
export function createBar({ list, current }) {
  const bottom = matchMedia('(max-width: 47.99rem)');
  const home = link('', 'Home', 'house');
  const tools = h('div', { class: 'rail-tools' });
  const jobs = jobsButton();
  const more = h('button', { type: 'button', class: 'nav-item phone', on: { click: () => openMore() } }, icon('ellipsis'), h('span', {}, 'More'));
  const settings = link('settings', 'Settings', 'settings', 'desktop');
  const small = (/** @type {string} */ label, /** @type {string} */ sign, /** @type {() => void} */ run) => h('button', { type: 'button', class: 'button quiet icon-only', 'aria-label': label, title: label, on: { click: run } }, icon(sign));
  const { demo } = list();
  const alerts = notificationsButton(!demo);
  const names = small('Show or hide names', 'panel-left', () => setPrefs({ wideRail: !prefs.wideRail }));
  const element = h('nav', { class: 'rail', 'aria-label': 'Main', data: { region: 'nav' } }, home, tools,
    h('div', { class: 'rail-end' }, demo && h('a', { class: 'nav-item desktop', href: demo.href }, icon('download'), h('span', {}, 'Download')), alerts, jobs, more, settings,
      h('div', { class: 'rail-row desktop' }, names, small('Arrange the bar', 'sliders-horizontal', () => { location.hash = ARRANGE; }))));

  const mark = () => {
    let found = false;
    for (const item of /** @type {NodeListOf<HTMLElement>} */ (element.querySelectorAll('[data-place]'))) {
      const here = item.dataset.place === current();
      if (here) { item.setAttribute('aria-current', 'page'); found ||= item.checkVisibility(); if (!bottom.matches) item.scrollIntoView({ block: 'nearest' }); } else item.removeAttribute('aria-current');
    }
    if (found) more.removeAttribute('aria-current'); else more.setAttribute('aria-current', 'true');
  };

  /** Hide what does not fit at the bottom of a small window. */
  const fit = () => {
    const links = /** @type {HTMLElement[]} */ ([...tools.children]);
    links.forEach(item => { item.hidden = false; });
    if (bottom.matches) {
      element.classList.add('measuring');
      const need = (/** @type {HTMLElement} */ item) => (item.hidden ? 0 : item.getBoundingClientRect().width + AIR);
      const { paddingLeft, paddingRight } = getComputedStyle(element);
      let left = element.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight) - need(home) - need(alerts) - need(jobs) - need(more);
      const widths = links.map(need);
      element.classList.remove('measuring');
      let full = false;
      links.forEach((item, at) => { left -= widths[at]; full ||= left < 0; item.hidden = full; });
    }
    // Without names next to the icons, the pointer shows them.
    const quiet = document.documentElement.dataset.rail === 'icons';
    for (const item of /** @type {NodeListOf<HTMLElement>} */ (element.querySelectorAll('.nav-item'))) item.title = quiet ? item.textContent || '' : '';
    mark();
  };
  let frame = 0;
  const later = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(fit); };
  const watcher = new ResizeObserver(later);
  watcher.observe(element);
  watcher.observe(alerts);
  watcher.observe(jobs);
  document.addEventListener('veil:prefs', () => { names.hidden = prefs.sidebar !== 'device'; later(); });
  names.hidden = prefs.sidebar !== 'device';

  const openMore = () => {
    const state = list();
    const shown = new Set([...tools.children].filter(item => !(/** @type {HTMLElement} */ (item).hidden)).map(item => /** @type {HTMLElement} */ (item).dataset.place));
    const usual = inBar(state);
    const all = [...usual.filter(addon => !shown.has(addon.id)), ...state.addons.filter(addon => addon.has_page && !usual.includes(addon)), ...usual.filter(addon => shown.has(addon.id))];
    const row = (/** @type {string} */ href, /** @type {string} */ sign, /** @type {string} */ name, /** @type {Element | null} */ mark = null) => h('a', { class: 'more-item', href, 'aria-current': href === `#/${current()}` ? 'page' : null, on: { click: () => dialog.close() } }, icon(sign), h('span', {}, name), mark);
    const dialog = openDialog({ title: 'All tools', content: [h('div', { class: 'stack fill more' },
      h('nav', { class: 'more-grid', 'aria-label': 'All tools' }, all.map(addon => row(`#/${addon.id}`, addon.icon, addon.name, signOf(addon)))),
      h('nav', { class: 'more-grid', 'aria-label': 'Veil' }, row('#/settings', 'settings', 'Settings'), row(ARRANGE, 'sliders-horizontal', 'Arrange the bar'), demo && row(demo.href, 'download', 'Download')))] });
    dialog.body.querySelector('a')?.focus();
  };

  const update = () => {
    const focused = tools.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset.place : undefined;
    fill(tools, inBar(list()).map(addon => { const item = link(addon.id, addon.name, addon.icon); item.append(signOf(addon)); return item; }));
    fit();
    if (focused) /** @type {HTMLElement} */ (tools.querySelector(`[data-place="${focused}"]`) || home).focus();
  };
  update();
  return { element, mark, update };
}
