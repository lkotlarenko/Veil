/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The navigation: at the side of large windows, at the bottom of small ones. Every name has one line, so that all icons
// stand in one row. At the bottom, all places have the same width. "More" leads to the tools that do not fit.

import { openDialog } from '../kit/dialog.js';
import { fill, h, icon } from '../kit/dom.js';
import { LOCALE, t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { jobsButton } from './jobs.js';
import { notificationsButton } from './notifications.js';
import { settingsSign, signOf } from './sign.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ mode: 'fixed' | 'smart' | 'name', order: string[], hidden: string[], pinned: string[] }} BarChoices */

export const ARRANGE = '#/settings/bar';
const PLACE = 3.5; // How wide a place at the bottom is at least, measured in letters. A longer name gets more, or its tool waits in "More".
const TIGHT = 3; // While something is going on, the places move together, so that no tool has to leave.
const LEAST = 3;

const alphabet = new Intl.Collator(LOCALE, { sensitivity: 'base', numeric: true });

/** The addons in the bar, in order. By name, pins still come first. @param {AddonList} list */
export function inBar({ addons, bar }) {
  const rank = new Map(bar.order.map((id, at) => [id, at]));
  const there = addons.filter(addon => addon.has_page && !bar.hidden.includes(addon.id));
  if (bar.mode !== 'name') return there.sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
  const pin = (/** @type {{ id: string }} */ { id }) => { const at = bar.pinned.indexOf(id); return at < 0 ? bar.pinned.length : at; };
  return there.sort((a, b) => pin(a) - pin(b) || alphabet.compare(a.short_name, b.short_name));
}

/** @param {string} id @param {string} name @param {string} iconName @param {{ extra?: string, short?: string }} [more] */
const link = (id, name, iconName, { extra = '', short = name } = {}) => h('a', { class: `nav-item ${extra}`, href: `#/${id}`, 'aria-label': short === name ? null : name, data: { place: id, name } }, icon(iconName), h('span', { class: 'cut' }, short));

/** @param {{ list: () => AddonList, current: () => string }} shell */
export function createBar({ list, current }) {
  const { dataset } = document.documentElement;
  const atBottom = () => dataset.bar === 'bottom';
  const home = link('', t('Home'), 'house');
  const tools = h('div', { class: 'rail-tools' });
  const jobs = jobsButton();
  const more = h('button', { type: 'button', class: 'nav-item phone', on: { click: () => openMore() } }, icon('ellipsis'), h('span', { class: 'cut' }, t('More')));
  const settings = link('settings', t('Settings'), 'settings', { extra: 'desktop' });
  settings.append(signOf(settingsSign(list())));
  const small = (/** @type {string} */ label, /** @type {string} */ sign, /** @type {() => void} */ run) => h('button', { type: 'button', class: 'button quiet icon-only', 'aria-label': label, title: label, on: { click: run } }, icon(sign));
  const { demo } = list();
  const alerts = notificationsButton(!demo);
  const names = small(t('Show or hide names'), 'panel-left', () => setPrefs({ wideRail: !prefs.wideRail }));
  const element = h('nav', { class: 'rail', 'aria-label': t('Main'), data: { region: 'nav' } }, home, tools,
    h('div', { class: 'rail-end' }, demo && h('a', { class: 'nav-item desktop', href: demo.href }, icon('download'), h('span', { class: 'cut' }, t('Download'))), alerts, jobs, more, settings,
      h('div', { class: 'rail-row desktop' }, names, small(t('Arrange the bar'), 'sliders-horizontal', () => { location.hash = ARRANGE; }))));

  const mark = () => {
    let found = false;
    for (const item of /** @type {NodeListOf<HTMLElement>} */ (element.querySelectorAll('[data-place]'))) {
      const here = item.dataset.place === current();
      if (here) { item.setAttribute('aria-current', 'page'); found ||= item.checkVisibility(); if (!atBottom()) item.scrollIntoView({ block: 'nearest' }); } else item.removeAttribute('aria-current');
    }
    if (found) more.removeAttribute('aria-current'); else more.setAttribute('aria-current', 'true');
  };

  /** Hide what does not fit at the bottom of a small window. */
  const fit = () => {
    const links = /** @type {HTMLElement[]} */ ([...tools.children]);
    links.forEach(item => { item.hidden = false; });
    if (atBottom() && element.isConnected) {
      const { paddingLeft, paddingRight } = getComputedStyle(element);
      const room = element.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight);
      const letter = parseFloat(getComputedStyle(document.documentElement).fontSize);
      const always = [home, alerts, jobs, more].filter(item => !item.hidden);
      // All of them are visible now, so a name has the width that it needs, whether it is cut or not.
      const needs = [...always, ...links].map(item => dataset.barNames === 'off' ? 0 : /** @type {HTMLElement} */ (item.querySelector('span')).scrollWidth + letter / 4);
      /** How many tools fit if so many places are taken. */
      const fitting = (/** @type {number} */ taken, /** @type {number} */ least) => {
        let places = Math.max(LEAST, Math.min(taken + links.length, Math.floor(room / (least * letter))));
        while (places > Math.max(LEAST, taken) && Math.max(...needs.slice(0, always.length + places - taken)) > room / places) places -= 1;
        return places - taken;
      };
      const now = fitting(always.length, alerts.hidden && jobs.hidden ? PLACE : TIGHT);
      // The tasks appear and go again. Their place is counted before, so that no tool has to leave for them.
      const count = jobs.hidden ? Math.min(now, Math.max(LEAST - always.length, fitting(always.length + 1, TIGHT))) : now;
      links.forEach((item, at) => { item.hidden = at >= count; });
    }
    // The pointer shows names that are not there, or not whole.
    const quiet = atBottom() ? dataset.barNames === 'off' : dataset.rail === 'icons';
    for (const item of /** @type {NodeListOf<HTMLElement>} */ (element.querySelectorAll('.nav-item'))) {
      const label = item.querySelector('span');
      const whole = item.dataset.name || label?.textContent || '';
      item.title = quiet || label?.textContent !== whole || label.scrollWidth > label.clientWidth ? whole : '';
    }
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
    const dialog = openDialog({ title: t('All tools'), content: [h('div', { class: 'stack fill more' },
      h('nav', { class: 'more-grid', 'aria-label': t('All tools') }, all.map(addon => row(`#/${addon.id}`, addon.icon, addon.name, signOf(addon)))),
      h('nav', { class: 'more-grid', 'aria-label': 'Veil' }, row('#/settings', 'settings', t('Settings'), signOf(settingsSign(state))), row(ARRANGE, 'sliders-horizontal', t('Arrange the bar')), demo && row(demo.href, 'download', t('Download'))))] });
    dialog.body.querySelector('a')?.focus();
  };

  const update = () => {
    const focused = tools.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset.place : undefined;
    fill(tools, inBar(list()).map(addon => { const item = link(addon.id, addon.name, addon.icon, { short: addon.short_name }); item.append(signOf(addon)); return item; }));
    fit();
    if (focused) /** @type {HTMLElement} */ (tools.querySelector(`[data-place="${focused}"]`) || home).focus();
  };
  update();
  return { element, mark, update };
}
