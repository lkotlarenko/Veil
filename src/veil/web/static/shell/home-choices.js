/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people choose about the homepage. It is the same on every device. The settings and the homepage itself use this.

import { api } from '../kit/api.js';
import { button, h, icon } from '../kit/dom.js';
import { createOrder } from '../kit/order.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { attempt } from './settings-parts.js';

/**
 * @typedef {import('./settings-addons.js').AddonList} AddonList
 * @typedef {import('./host.js').AddonInfo} AddonInfo
 * @typedef {'grid' | 'compact' | 'list' | 'minimal'} Layout
 * @typedef {{ layout: Layout, greeting: 'question' | 'time' | 'own' | 'none', title: string, subtitle: string, grouped: boolean, order: string[], pinned: string[], start: string, widgets: string[],
 *   density: 'theme' | 'cozy' | 'balanced' | 'compact', corners: 'theme' | 'sharp' | 'rounded' | 'pill', pattern: 'none' | 'tint' | 'dots' | 'lines' | 'squares', sidebar: 'device' | 'names' | 'wide' | 'icons' | 'auto' }} HomeChoices
 * @typedef {{ list: () => AddonList, use: (list: AddonList) => void }} Shell
 */

/** @type {[Layout, string][]} */
export const LAYOUTS = [['grid', 'Cards'], ['compact', 'Small cards'], ['list', 'List'], ['minimal', 'Only icons']];

/** Shape and navigation hold for every page, also before anybody logs in. @param {HomeChoices} home */
export function useShape({ density, corners, sidebar }) {
  if (prefs.shape?.density === density && prefs.shape.corners === corners && prefs.sidebar === sidebar) return;
  setPrefs({ shape: { density, corners }, sidebar });
}

/** @param {Shell} shell @param {() => void} drawn called when everything is saved */
export function createChanger({ list, use }, drawn) {
  let waiting = 0;
  /** @param {Partial<HomeChoices>} data @param {string} [path] */
  return (data, path = '') => attempt(async () => {
    waiting += 1;
    let home;
    try { ({ home } = await api(`/api/home${path}`, data)); } finally { waiting -= 1; }
    // Somebody who presses quickly is ahead of the first answers.
    if (!waiting) { use({ ...list(), home }); drawn(); }
  });
}

/** The addons with a page, in the order of the homepage. @param {AddonList} list */
export function inOrder({ addons, home }) {
  const rank = new Map(home.order.map((id, at) => [id, at]));
  return addons.filter(addon => addon.has_page).sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
}

/** The list in which people put their tools in order and pin some of them. @param {Shell} shell */
export function arrangeTools(shell) {
  const { list } = shell;
  const change = createChanger(shell, () => draw());
  /** @param {AddonInfo} addon */
  const row = addon => {
    const { pinned } = list().home;
    const on = pinned.includes(addon.id);
    const pin = button({ label: on ? 'Do not pin' : 'Pin', about: addon.name, icon: 'pin', iconOnly: true, kind: 'quiet', pressed: on, onClick: () => { void change({ pinned: on ? pinned.filter(id => id !== addon.id) : [...pinned, addon.id] }); } });
    pin.dataset.pin = addon.id;
    return [icon(addon.icon), h('span', { class: 'grow' }, addon.name), pin];
  };
  /** @type {ReturnType<typeof createOrder<AddonInfo>>} */
  const order = createOrder({ label: 'Tools on the homepage', name: addon => addon.name, row, changed: addons => {
    // Addons without a page or that are off keep their place.
    const next = addons.map(addon => addon.id);
    const moved = new Set(next);
    void change({ order: list().home.order.map(id => (moved.has(id) ? /** @type {string} */ (next.shift()) : id)) });
  } });
  const draw = () => {
    const active = document.activeElement instanceof HTMLElement && order.element.contains(document.activeElement) ? document.activeElement : null;
    const pin = active?.dataset.pin;
    const place = active && !pin ? active.getAttribute('aria-label') : '';
    order.set(inOrder(list()));
    const same = pin ? order.element.querySelector(`[data-pin="${pin}"]`) : place && [...order.element.querySelectorAll('button')].find(item => item.getAttribute('aria-label') === place);
    if (same instanceof HTMLElement) same.focus({ preventScroll: true });
  };
  draw();
  return { element: order.element, draw };
}
