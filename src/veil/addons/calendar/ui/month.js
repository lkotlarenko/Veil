/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A month at a glance. One day is always chosen, and what is on that day stands next to the month or below it.

import { many, t } from '../../kit/i18n.js';
import { byDay, colourOf, eventRow, titleOf } from './parts.js';

const NAMES = 3; // Events with a name in one day.
const DOTS = 4;

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Shared} shared @returns {import('./parts.js').Period} */
export function createMonth(host, shared) {
  const { h, fill, button, days } = host;
  const head = h('div', { class: 'ca-names small soft', 'aria-hidden': 'true' });
  const grid = h('div', { class: 'ca-month', role: 'group', 'aria-label': t('Days') });
  const list = h('section', { class: 'card stack fill ca-chosen', 'aria-live': 'polite' });
  const element = h('div', { class: 'ca-room' }, h('div', { class: 'ca-split' }, h('div', { class: 'ca-sheet' }, head, grid), list));
  /** @type {import('./parts.js').Range | null} */
  let data = null;
  /** @type {Map<string, import('./parts.js').Item[]>} */
  let found = new Map();

  /** @param {string} day */
  const cell = day => {
    const items = found.get(day) || [];
    const calendars = data?.calendars || [];
    return h('button', {
      type: 'button', class: `ca-day ${day.slice(0, 7) === shared.day.slice(0, 7) ? '' : 'other'}`, data: { day }, tabIndex: day === shared.day ? 0 : -1, 'aria-pressed': day === shared.day,
      'aria-current': day === data?.today ? 'date' : null, 'aria-label': `${days.dayText(day)}, ${items.length ? many(items.length, '{n} event', '{n} events') : t('nothing planned')}`, on: { click: () => take(day), dblclick: () => shared.choose(day, 'day') },
    }, h('span', { class: 'ca-number' }, String(Number(day.slice(8)))),
    h('span', { class: 'ca-chips' }, items.slice(0, items.length > NAMES ? NAMES - 1 : NAMES).map(item => h('span', { class: `ca-chip small tag-${colourOf(item, calendars)}` }, h('span', { class: 'dot' }), h('span', { class: 'cut' }, `${item.all_day || item.start.slice(0, 10) < day ? '' : `${days.timeText(item.start.slice(11))} `}${titleOf(item)}`))),
      items.length > NAMES && h('span', { class: 'small soft' }, t`${items.length - NAMES + 1} more`)),
    h('span', { class: 'ca-dots' }, items.slice(0, DOTS).map(item => h('span', { class: `dot tag-${colourOf(item, calendars)}` }))));
  };
  const drawList = () => {
    const items = found.get(shared.day) || [];
    fill(list, h('div', { class: 'row row-apart' }, h('h2', {}, days.dayText(shared.day, { weekday: 'long', day: 'numeric', month: 'long' })), button({ label: t('New'), icon: 'plus', about: days.dayText(shared.day), onClick: () => shared.add(shared.day) })),
      items.length ? h('ul', { class: 'list ca-list' }, items.map(item => eventRow(host, item, shared.day, data?.calendars || []))) : h('p', { class: 'soft' }, t('Nothing planned.')));
  };
  /** @param {string} day */
  const place = day => /** @type {HTMLElement | null} */ (grid.querySelector(`[data-day="${day}"]`));
  /** Choose a day. Another month is loaded first. @param {string} day */
  const take = day => {
    const same = day.slice(0, 7) === shared.day.slice(0, 7);
    if (!same) { shared.choose(day); return; }
    for (const item of grid.children) if (item instanceof HTMLElement) { item.setAttribute('aria-pressed', String(item.dataset.day === day)); item.tabIndex = item.dataset.day === day ? 0 : -1; }
    shared.day = day;
    drawList();
  };
  host.onAction(grid, ({ action }) => {
    const step = { left: -1, right: 1, up: -7, down: 7 }[/** @type {string} */ (action)];
    const from = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.day : undefined;
    if (!step || !from) return false;
    const next = place(days.addDays(from, step));
    if (!next) return false; // Around the days are the buttons for other months.
    for (const item of grid.children) if (item instanceof HTMLElement) item.tabIndex = item === next ? 0 : -1;
    host.focusElement(next);
    return true;
  });

  return {
    element,
    range: day => { const all = days.monthDays(day); return [all[0], all[all.length - 1]]; },
    step: (day, count) => days.addMonths(day, count),
    title: day => days.dayText(day, { month: 'long', year: 'numeric' }),
    draw: (next, day) => {
      data = next;
      const all = days.monthDays(day);
      const focused = document.activeElement instanceof HTMLElement && grid.contains(document.activeElement);
      found = byDay(host, next.events, all);
      fill(head, all.slice(0, 7).map(item => h('span', {}, days.dayText(item, { weekday: 'short' }))));
      fill(grid, all.map(cell));
      drawList();
      if (focused) host.focusElement(/** @type {HTMLElement} */ (place(day)));
    },
  };
}
