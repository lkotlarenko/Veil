/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything that is coming up, as a list from the chosen day on.

import { t } from '../../kit/i18n.js';
import { byDay, eventRow } from './parts.js';

const PART = 31; // Days.
const MOST = 12; // Parts.

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Shared} shared @param {() => void} reload @returns {import('./parts.js').Period} */
export function createAgenda(host, shared, reload) {
  const { h, fill, button, days } = host;
  let parts = 1;
  let start = '';
  const list = h('div', { class: 'stack fill' });
  const later = button({ label: t('Show later days'), icon: 'chevron-down', onClick: () => { parts += 1; reload(); } });
  const element = h('div', { class: 'stack fill' }, list, h('div', {}, later));
  /** @param {string} day @returns {[string, string]} */
  const range = day => {
    if (day !== start) { start = day; parts = 1; }
    return [day, days.addDays(day, PART * parts - 1)];
  };
  return {
    element, range,
    step: (day, count) => days.addDays(day, count * PART),
    title: day => t`From ${days.dayText(day, { day: 'numeric', month: 'long', year: 'numeric' })}`,
    draw: (data, day) => {
      const [first, last] = range(day);
      const all = Array.from({ length: days.daysBetween(first, last) + 1 }, (_, index) => days.addDays(first, index));
      const found = byDay(host, data.events, all);
      // What takes many days is only said once.
      const seen = new Set();
      const groups = all.flatMap(item => {
        const items = (found.get(item) || []).filter(event => { const key = `${event.id}/${event.moment}/${event.href || ''}/${event.start}/${event.title}`; const known = seen.has(key); seen.add(key); return !known; });
        return items.length ? [{ day: item, items }] : [];
      });
      later.hidden = parts >= MOST;
      if (!groups.length) {
        fill(list, host.emptyState({ icon: 'calendar-days', title: t('Nothing planned'), text: t`Until ${days.dayText(last)}, there is nothing in your calendars.`, action: { label: t('New event'), icon: 'plus', run: () => shared.add(day) } }));
        return;
      }
      fill(list, groups.map(({ day: item, items }) => h('section', { class: 'card stack stack-tight fill' }, h('h2', { class: item === data.today ? 'ca-today' : '' }, item === data.today ? t`Today, ${days.dayText(item, { day: 'numeric', month: 'long' })}` : days.dayText(item)),
        h('ul', { class: 'list ca-list' }, items.map(event => h('li', {}, [...eventRow(host, event, item, data.calendars).childNodes], event.all_day && event.finish > item && h('span', { class: 'soft small' }, t`Until ${days.dayText(event.finish, { day: 'numeric', month: 'short' })}`)))))));
    },
  };
}
