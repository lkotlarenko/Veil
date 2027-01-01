/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A list that people put in order: with buttons, which work with everything, or by dragging with a mouse.

import { button, fill, h } from './dom.js';
import { t } from './i18n.js';

/** Take something out of a list and put it in somewhere else. @template T @param {T[]} list @param {number} from @param {number} to @returns {T[]} */
export function moveItem(list, from, to) {
  const next = [...list];
  next.splice(Math.max(0, Math.min(to, next.length - 1)), 0, ...next.splice(from, 1));
  return next;
}

/**
 * Let a mouse drag the children of an element. Each of them has ``data-index`` and is ``draggable``.
 * @param {HTMLElement} area @param {(from: number, to: number) => void} moved
 */
export function dragToMove(area, moved) {
  let from = -1;
  /** @type {HTMLElement | null} */
  let over = null;
  const item = (/** @type {Event} */ event) => /** @type {HTMLElement | null} */ (event.target instanceof Element ? event.target.closest('[data-index]') : null);
  const mark = (/** @type {HTMLElement | null} */ next) => { if (next === over) return; over?.classList.remove('drop-here'); over = next; over?.classList.add('drop-here'); };
  area.addEventListener('dragstart', event => {
    from = Number(item(event)?.dataset.index ?? -1);
    if (from < 0) return;
    event.dataTransfer?.setData('application/x-veil-order', String(from));
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
  });
  area.addEventListener('dragover', event => {
    if (from < 0) return; // Files from outside belong to somebody else.
    event.preventDefault();
    event.stopPropagation();
    mark(item(event));
  });
  area.addEventListener('drop', event => {
    const to = Number(item(event)?.dataset.index ?? -1);
    if (from < 0) return;
    event.preventDefault();
    event.stopPropagation();
    if (to >= 0 && to !== from) moved(from, to);
  });
  area.addEventListener('dragend', () => { from = -1; mark(null); });
}

/**
 * ``row`` draws what an item shows, ``name`` is for screen readers. ``changed`` gets the new order.
 * @template T
 * @param {{ label: string, name: (item: T) => string, row: (item: T, index: number) => import('./dom.js').Child[], changed: (items: T[]) => void, fixed?: boolean }} options ``fixed`` lists cannot be changed
 */
export function createOrder({ label, name, row, changed, fixed = false }) {
  /** @type {T[]} */
  let items = [];
  const status = h('p', { class: 'hidden-label', role: 'status' });
  const list = h('ol', { class: 'list order', 'aria-label': label });
  /** @param {number} from @param {number} to @param {string} [way] which button has the focus afterwards */
  const move = (from, to, way = '') => {
    const moved = items[from];
    items = moveItem(items, from, to);
    draw();
    fill(status, t`${name(moved)}: place ${to + 1} of ${items.length}.`);
    const buttons = /** @type {NodeListOf<HTMLButtonElement>} */ (list.children[to]?.querySelectorAll('[data-way]'));
    if (way) ([...buttons].find(item => item.dataset.way === way && !item.disabled) || [...buttons].find(item => !item.disabled))?.focus();
    changed(items);
  };
  const draw = () => {
    fill(list, items.map((item, index) => {
      const step = (/** @type {'up' | 'down'} */ way, /** @type {string} */ label, /** @type {number} */ to) => {
        const made = button({ label, about: name(item), icon: `chevron-${way}`, iconOnly: true, kind: 'quiet', disabled: to < 0 || to >= items.length, onClick: () => move(index, to, way) });
        made.dataset.way = way;
        return made;
      };
      return h('li', { data: { index }, draggable: !fixed && items.length > 1 }, row(item, index), !fixed && items.length > 1 && h('div', { class: 'row order-buttons' }, step('up', t('Up'), index - 1), step('down', t('Down'), index + 1)));
    }));
  };
  dragToMove(list, (from, to) => move(from, to));
  return {
    element: h('div', { class: 'stack fill' }, list, status), list,
    /** @param {T[]} next */
    set: next => { items = [...next]; draw(); },
    items: () => items,
  };
}
