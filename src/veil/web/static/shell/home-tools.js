/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of all tools, to put them in order. The homepage and its settings use it.

import { button, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { createOrder } from '../kit/order.js';
import { createChanger, inOrder } from './home-choices.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('./home-choices.js').Shell} Shell */

/** The list in which people put their tools in order and pin some of them. @param {Shell} shell */
export function arrangeTools(shell) {
  const { list } = shell;
  const change = createChanger(shell, () => draw());
  /** @param {AddonInfo} addon */
  const row = addon => {
    const { pinned } = list().home;
    const on = pinned.includes(addon.id);
    const pin = button({ label: on ? t('Do not pin') : t('Pin'), about: addon.name, icon: 'pin', iconOnly: true, kind: 'quiet', pressed: on, onClick: () => { void change({ pinned: on ? pinned.filter(id => id !== addon.id) : [...pinned, addon.id] }); } });
    pin.dataset.pin = addon.id;
    return [icon(addon.icon), h('span', { class: 'grow' }, addon.name), pin];
  };
  /** @type {ReturnType<typeof createOrder<AddonInfo>>} */
  const order = createOrder({ label: t('Tools on the homepage'), name: addon => addon.name, row, changed: addons => {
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
