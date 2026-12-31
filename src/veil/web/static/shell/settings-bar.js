/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Arranging the navigation bar. It is the same on every device.

import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { createOrder } from '../kit/order.js';
import { inBar } from './bar.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/**
 * @param {() => AddonList} list
 * @param {(list: AddonList) => void} use
 */
export function barSection(list, use) {
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => attempt(async () => {
    waiting += 1;
    let bar;
    try { ({ bar } = await api(`/api/navigation${path}`, data)); } finally { waiting -= 1; }
    // Somebody who presses quickly is ahead of the first answers.
    if (!waiting) { use({ ...list(), bar }); draw(); }
  });
  let waiting = 0;
  const place = h('div', { class: 'stack fill' });

  /** The switch of one addon. @param {AddonInfo} addon */
  const shown = addon => {
    const { bar } = list();
    const field = switchField({ label: addon.name, checked: !bar.hidden.includes(addon.id), onChange: on => { void change('', { hidden: on ? list().bar.hidden.filter(id => id !== addon.id) : [...list().bar.hidden, addon.id] }); } });
    field.input.setAttribute('aria-label', t`Show ${addon.name} in the bar`);
    return [icon(addon.icon), h('div', { class: 'grow' }, field.element)];
  };
  /** @param {AddonInfo} addon */
  const pin = addon => {
    const { pinned } = list().bar;
    const on = pinned.includes(addon.id);
    return button({ label: on ? t('Unpin from the front') : t('Pin to the front'), about: addon.name, icon: 'pin', iconOnly: true, pressed: on, onClick: () => { void change('', { pinned: on ? pinned.filter(id => id !== addon.id) : [...pinned, addon.id] }); } });
  };
  /** Every addon that could be in the bar, in its order. */
  const all = () => { const state = list(); return inBar({ ...state, bar: { ...state.bar, hidden: [] } }); };
  /** The new order, in which addons without a page or that are off keep their place. @param {AddonInfo[]} addons */
  const reorder = addons => {
    const next = addons.map(addon => addon.id);
    const moved = new Set(next);
    void change('', { order: list().bar.order.map(id => (moved.has(id) ? next.shift() : id)) });
  };
  /** @type {ReturnType<typeof createOrder<AddonInfo>>} */
  const order = createOrder({ label: t('Tools in the bar'), name: addon => addon.name, row: shown, changed: reorder });

  let mode = '';
  const draw = () => {
    if (waiting) return;
    const { bar } = list();
    const active = place.contains(document.activeElement) ? document.activeElement : null;
    const name = active?.getAttribute('aria-label')?.replace(t('Unpin from the front'), t('Pin to the front'));
    if (mode !== bar.mode || bar.mode === 'smart') {
      mode = bar.mode;
      fill(place,
        choiceField({ label: t('Order'), options: [['fixed', t('Custom order')], ['name', t('A to Z')], ['smart', t('Most used first')]], value: bar.mode, onChange: next => { void change('', { mode: next }); } }),
        h('p', { class: 'soft small' }, bar.mode === 'fixed' ? t('Move the tools with the arrows, or drag them with a mouse.')
          : bar.mode === 'name' ? t('Tools are sorted by name. Pinned tools always stay in front.')
          : t('Veil counts on this computer how often you open a tool. Older use counts less and less. The order changes when you go to the homepage. Tools with a pin always stay in front.')),
        bar.mode === 'fixed' ? order.element : h('ul', { class: 'list order' }, all().map(addon => h('li', {}, shown(addon), pin(addon)))),
        bar.mode === 'smart' && h('div', {}, button({ label: t('Reset usage order'), icon: 'rotate-ccw', onClick: async () => {
          if (!await ask({ title: t('Reset the usage order?'), text: t('Veil starts counting again from zero. Pinned tools stay pinned.'), confirm: t('Reset') })) return;
          await change('/forget', {});
          toast(t('Usage order reset.'));
        } })));
    }
    if (bar.mode === 'fixed') order.set(all());
    if (!active || active.isConnected) return;
    const same = [...place.querySelectorAll('[aria-label]')].find(item => item.getAttribute('aria-label')?.replace(t('Unpin from the front'), t('Pin to the front')) === name);
    /** @type {HTMLElement | null} */ (name && same || place.querySelector('.choice [aria-pressed="true"]'))?.focus({ preventScroll: true });
  };
  draw();
  const element = section(t('Navigation bar'), 'panel-left', h('p', { class: 'soft' }, t('Choose which tools appear in the bar. The others stay on the homepage. Applies to all your devices.')), place);
  element.id = 'bar';
  return { element, draw };
}
