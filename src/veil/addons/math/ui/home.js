/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The first page with all tools, and the page where somebody hides, pins and moves them.

import { t } from '../../kit/i18n.js';
import { usualDecimal } from './parts.js';
import { TOOLS } from './tools.js';

/** @typedef {import('./parts.js').Desk} Desk */

/** Tools in the order that somebody chose. New ones come at their usual place at the end. @param {Desk} desk */
export function ordered(desk) {
  const { order, pinned, hidden } = desk.state.prefs;
  const place = new Map(order.map((id, index) => [id, index]));
  const all = TOOLS.map((tool, index) => ({ tool, place: place.get(tool.id) ?? order.length + index })).sort((a, b) => a.place - b.place).map(({ tool }) => tool);
  return { all, pinned: all.filter(tool => pinned.includes(tool.id) && !hidden.includes(tool.id)), others: all.filter(tool => !pinned.includes(tool.id) && !hidden.includes(tool.id)), hidden };
}

/** @param {Desk} desk @returns {import('./parts.js').Tool} */
export function createHome(desk) {
  const { h, icon, fill, button } = desk.host;
  const element = h('div', { class: 'stack fill' });
  /** @param {import('./tools.js').ToolInfo[]} tools */
  const cards = tools => h('ul', { class: 'mt-tools' }, tools.map(tool => h('li', {}, h('a', { class: 'preset', href: `#/${desk.host.addon.id}/${tool.id}` }, icon(tool.icon), h('span', { class: 'grow stack stack-none' }, h('strong', {}, tool.name), h('span', { class: 'soft small' }, tool.text))))));
  const draw = () => {
    const { pinned, others, hidden } = ordered(desk);
    fill(element,
      pinned.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Pinned')), cards(pinned)),
      others.length > 0 && h('section', { class: 'stack fill' }, pinned.length > 0 && h('h2', {}, t('More tools')), cards(others)),
      !pinned.length && !others.length && h('p', { class: 'soft' }, t('All tools are hidden. Show them again with “Customize tools”.')),
      h('div', { class: 'row' }, button({ label: t('Customize tools'), icon: 'sliders-horizontal', onClick: () => desk.host.go('customize') }), hidden.length > 0 && h('span', { class: 'soft small' }, t`${hidden.length} hidden`)));
  };
  draw();
  return { element, changed: draw };
}

/** @param {Desk} desk @returns {import('./parts.js').Tool} */
export function createCustomize(desk) {
  const { host } = desk;
  const { h, icon, fill, button } = host;
  const list = h('ol', { class: 'mt-order' });
  /** Change something, draw it, and keep the focus on the same button. @param {Partial<import('./parts.js').Prefs>} prefs @param {string} focus */
  const change = async (prefs, focus) => {
    const saving = host.attempt(() => desk.prefer(prefs));
    draw(focus);
    if (!await saving) { await host.attempt(() => desk.reload()); draw(focus); }
  };
  /** @param {string[]} ids @param {string} id */
  const toggled = (ids, id) => (ids.includes(id) ? ids.filter(item => item !== id) : [...ids, id]);
  const draw = (focus = '') => {
    const { prefs } = desk.state;
    const { all } = ordered(desk);
    /** @param {number} index @param {number} step */
    const move = (index, step) => {
      const ids = all.map(tool => tool.id);
      const [id] = ids.splice(index, 1);
      ids.splice(index + step, 0, id);
      const edge = index + step === 0 || index + step === ids.length;
      void change({ order: ids }, `${id}-${(step < 0) === !edge ? 'up' : 'down'}`);
    };
    fill(list, all.map((tool, index) => {
      const pinned = prefs.pinned.includes(tool.id);
      const hidden = prefs.hidden.includes(tool.id);
      /** @param {string} name @param {Parameters<typeof button>[0]} options */
      const key = (name, options) => { const made = button({ iconOnly: true, kind: 'quiet', ...options }); made.dataset.key = `${tool.id}-${name}`; return made; };
      return h('li', { class: hidden ? 'off' : '' }, icon(tool.icon), h('span', { class: 'grow' }, tool.name, hidden && h('span', { class: 'soft small' }, ' (hidden)')),
        h('span', { class: 'row mt-buttons' },
          key('up', { label: t`Move ${tool.name} up`, icon: 'chevron-up', disabled: index === 0, onClick: () => { move(index, -1); } }),
          key('down', { label: t`Move ${tool.name} down`, icon: 'chevron-down', disabled: index === all.length - 1, onClick: () => { move(index, 1); } }),
          key('pin', { label: t`Pin ${tool.name}`, icon: 'pin', pressed: pinned, disabled: hidden, onClick: () => { void change({ pinned: toggled(prefs.pinned, tool.id) }, `${tool.id}-pin`); } }),
          key('show', { label: t`Show ${tool.name}`, icon: hidden ? 'eye-off' : 'eye', pressed: !hidden, onClick: () => { void change({ hidden: toggled(prefs.hidden, tool.id) }, `${tool.id}-show`); } })));
    }));
    if (focus) { const next = /** @type {HTMLButtonElement | null} */ (list.querySelector(`[data-key="${focus}"]`)); next?.focus(); }
  };
  const decimal = host.choiceField({ label: t('Decimal sign'), options: [['auto', t`Like this browser (1${usualDecimal()}5)`], ['.', t('Point (1.5)')], [',', t('Comma (1,5)')]], value: desk.state.prefs.decimal, onChange: next => { void host.attempt(() => desk.prefer({ decimal: next })); } });
  const reset = button({ label: t('Show everything as at first'), icon: 'rotate-ccw', onClick: () => { void change({ order: [], pinned: [], hidden: [] }, ''); } });
  draw();
  return { element: h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('Pinned tools come first. Hidden tools stay here, so you can show them again. This applies to all your devices.')), list, h('div', { class: 'row' }, reset), decimal,
    h('p', { class: 'soft small' }, t('Between the values of a function, always write “;”, such as max(1; 2).'))), changed: () => { draw(list.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset.key : ''); } };
}
