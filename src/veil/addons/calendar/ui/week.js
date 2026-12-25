/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A week or a day along the hours. Where a week has no room for seven columns, its days stand below each other.

import { many, t } from '../../kit/i18n.js';
import { arrange, hoursOf } from './layout.js';
import { byDay, colourOf, eventRow, pathOf, timeOn, titleOf } from './parts.js';

const ROOM = 46; // Widths of a letter that seven columns need.
const WHOLE_DAY = 3; // Events for a whole day that a week shows for each day.

/** @typedef {import('./parts.js').Item} Item */

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Shared} shared @param {7 | 1} count @returns {import('./parts.js').Period} */
export function createHours(host, shared, count) {
  const { h, fill, button, days } = host;
  const element = h('div', { class: 'stack fill' });
  const single = count === 1;
  /** @type {import('./parts.js').Range | null} */
  let data = null;
  let columns = 0;
  /** How many columns of events fit into one day, or 0 for a list. */
  const room = () => {
    const letter = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const wide = element.clientWidth / letter;
    return single ? Math.max(1, Math.min(6, Math.floor((wide - 4) / 5))) : wide < ROOM ? 0 : Math.max(1, Math.min(4, Math.floor((wide - 4) / 7 / 3)));
  };
  /** @param {string} day */
  const all = day => { const first = single ? day : days.startOfWeek(day); return Array.from({ length: count }, (_, index) => days.addDays(first, index)); };

  /** Minutes since midnight of the part of an event that is on a day. @param {Item} item @param {string} day */
  const span = (item, day) => {
    const [before, after] = [item.start.slice(0, 10) < day, item.finish.slice(0, 10) > day];
    return { item, before, after, from: before ? 0 : days.minutesOf(item.start.slice(11)), to: after ? 1440 : days.minutesOf(item.finish.slice(11)) };
  };

  /** @param {import('./layout.js').Block<Item>} block @param {string} day @param {number} first */
  const blockOf = (block, day, first) => {
    const { items } = block;
    const [item] = items;
    const crowd = items.length > 1;
    const calendars = data?.calendars || [];
    const found = crowd ? h('button', { type: 'button', class: 'ca-block small', 'aria-label': t`${many(items.length, '{n} event', '{n} events')} at the same time`, on: { click: () => shared.choose(day, single ? 'agenda' : 'day') } }, h('strong', {}, String(items.length)))
      : h('a', { class: `ca-block small tag-${colourOf(item, calendars)}`, href: pathOf(item), 'aria-label': `${titleOf(item)}, ${timeOn(host, item, day)}` }, h('strong', { class: 'cut' }, titleOf(item)), h('span', { class: 'cut' }, timeOn(host, item, day)));
    for (const [name, value] of Object.entries({ from: block.from / 60 - first, long: (block.to - block.from) / 60, at: block.column / block.columns, share: 1 / block.columns })) found.style.setProperty(`--${name}`, String(value));
    return found;
  };

  const drawGrid = (/** @type {import('./parts.js').Range} */ range, /** @type {string[]} */ shown, /** @type {Map<string, Item[]>} */ found) => {
    const timed = new Map(shown.map(day => [day, (found.get(day) || []).filter(item => timeOn(host, item, day) !== t('All day')).map(item => span(item, day))]));
    const whole = new Map(shown.map(day => [day, (found.get(day) || []).filter(item => timeOn(host, item, day) === t('All day'))]));
    const [first, last] = hoursOf([...timed.values()].flat());
    const now = days.minutesOf(range.now.slice(11)) / 60;
    const wholeRow = [...whole.values()].some(items => items.length);
    const grid = h('div', { class: `ca-hours ${single ? 'single' : ''}` },
      !single && [h('span'), ...shown.map(day => h('button', { type: 'button', class: 'ca-head', 'aria-current': day === range.today ? 'date' : null, 'aria-label': days.dayText(day), on: { click: () => shared.choose(day, 'day') } }, h('span', { class: 'small' }, days.dayText(day, { weekday: 'short' })), h('strong', {}, String(Number(day.slice(8))))))],
      !single && wholeRow && [h('span', { class: 'small soft ca-side' }, t('All day')), ...shown.map(day => {
        const items = whole.get(day) || [];
        const few = items.slice(0, items.length > WHOLE_DAY ? WHOLE_DAY - 1 : WHOLE_DAY);
        return h('div', { class: 'ca-whole' }, few.map(item => h('a', { class: `ca-block small tag-${colourOf(item, range.calendars)}`, href: pathOf(item), 'aria-label': t`${titleOf(item)}, all day` }, h('strong', { class: 'cut' }, titleOf(item)))),
          items.length > few.length && h('button', { type: 'button', class: 'ca-block small', 'aria-label': t`${many(items.length - few.length, '{n} more event', '{n} more events')} on ${days.dayText(day)}`, on: { click: () => shared.choose(day, 'day') } }, t`${items.length - few.length} more`));
      })],
      h('div', { class: 'ca-times small soft', 'aria-hidden': 'true' }, Array.from({ length: last - first }, (_, index) => h('span', {}, days.timeText(days.timeOf((first + index) * 60))))),
      shown.map(day => {
        const column = h('div', { class: `ca-column ${day === range.today ? 'today' : ''}`, title: '', on: { click: (/** @type {MouseEvent} */ event) => {
          if (event.target !== column) return; // Empty places are a shortcut for the button.
          const hour = first + Math.floor(event.offsetY / (column.clientHeight / (last - first)));
          shared.add(day, days.timeOf(Math.min(23, Math.max(0, hour)) * 60));
        } } }, arrange((timed.get(day) || []).map(part => ({ ...part, from: Math.max(part.from, first * 60), to: Math.min(part.to, last * 60) })), columns).map(block => blockOf(block, day, first)));
        if (day === range.today && now >= first && now <= last) {
          const line = h('span', { class: 'ca-now', 'aria-hidden': 'true' });
          line.style.setProperty('--from', String(now - first));
          column.append(line);
        }
        return column;
      }));
    grid.style.setProperty('--count', String(last - first));
    const items = whole.get(shown[0]) || [];
    fill(element, single && items.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('All day')), h('ul', { class: 'list ca-list' }, items.map(item => eventRow(host, item, shown[0], range.calendars)))), grid);
  };
  const drawList = (/** @type {import('./parts.js').Range} */ range, /** @type {string[]} */ shown, /** @type {Map<string, Item[]>} */ found) => {
    fill(element, shown.map(day => {
      const items = found.get(day) || [];
      return h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', { class: day === range.today ? 'ca-today' : '' }, days.dayText(day, { weekday: 'long', day: 'numeric', month: 'long' })),
        button({ label: t('New'), icon: 'plus', iconOnly: true, kind: 'quiet', about: days.dayText(day), onClick: () => shared.add(day) })),
      items.length ? h('ul', { class: 'list ca-list' }, items.map(item => eventRow(host, item, day, range.calendars))) : h('p', { class: 'soft small' }, t('Nothing planned.')));
    }));
  };
  const draw = (/** @type {string} */ day) => {
    if (!data) return;
    columns = room();
    const shown = all(day);
    const found = byDay(host, data.events, shown);
    if (columns) drawGrid(data, shown, found); else drawList(data, shown, found);
  };
  new ResizeObserver(() => { if (element.isConnected && data && room() !== columns) draw(shared.day); }).observe(element);

  return {
    element,
    range: day => { const shown = all(day); return [shown[0], shown[shown.length - 1]]; },
    step: (day, way) => days.addDays(day, way * count),
    title: day => {
      if (single) return days.dayText(day);
      const shown = all(day);
      const [from, until] = [shown[0], shown[6]];
      const style = /** @type {Intl.DateTimeFormatOptions} */ ({ day: 'numeric', month: 'short', year: 'numeric' });
      return `${days.dayText(from, from.slice(0, 4) === until.slice(0, 4) ? { day: 'numeric', month: 'short' } : style)} – ${days.dayText(until, style)}`;
    },
    draw: (next, day) => { data = next; draw(day); },
  };
}
