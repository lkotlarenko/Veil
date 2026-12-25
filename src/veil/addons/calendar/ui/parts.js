/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Calendar writes days, times, repeats and reminders. Several of its pages use this.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, source: number, kind: 'local' | 'ics' | 'dav', name: string, colour: string, shown: boolean, remind: boolean, writable: boolean, count?: number }} Calendar
 * @typedef {{ id: number, moment: string, calendar: number, title: string, place: string, all_day: boolean, start: string, finish: string, repeats: boolean,
 *   colour?: string, from?: string, icon?: string, href?: string, done?: boolean }} Item
 * @typedef {{ freq: 'daily' | 'weekly' | 'monthly' | 'yearly', interval: number, count: number, until: string, days: [number, number][], month_days: number[], months: number[], positions: number[], week_start: number }} Rule
 * @typedef {Item & { note: string, reminders: number[], rule: Rule | null, zone: string, single: boolean }} Detail
 * @typedef {{ events: Item[], more: boolean, failed: string[], today: string, now: string, calendars: Calendar[] }} Range
 * @typedef {{ element: HTMLElement, range: (day: string) => [string, string], step: (day: string, count: number) => string, title: (day: string) => string, draw: (data: Range, day: string) => void }} Period
 * @typedef {{ day: string, choose: (day: string, view?: string) => void, add: (day: string, time?: string) => void }} Shared
 */

/** @param {number} count @param {string} one @param {string} [many] */
export const some = (count, one, many = `${one}s`) => `${count.toLocaleString(LOCALE)} ${count === 1 ? one : many}`;

/** The last day on which something is seen. What ends at midnight does not reach into the next day. @param {Host} host @param {Item} item */
export function lastDay(host, item) {
  const day = item.finish.slice(0, 10);
  return !item.all_day && item.finish.slice(11) === '00:00' && day > item.start.slice(0, 10) ? host.days.addDays(day, -1) : day;
}

/** Everything of each day: first what takes the whole day, then by time. @param {Host} host @param {Item[]} items @param {string[]} days @returns {Map<string, Item[]>} */
export function byDay(host, items, days) {
  /** @type {Map<string, Item[]>} */
  const found = new Map(days.map(day => [day, []]));
  for (const item of items) {
    const last = lastDay(host, item);
    let day = item.start.slice(0, 10) < days[0] ? days[0] : item.start.slice(0, 10);
    for (; day <= last && found.has(day); day = host.days.addDays(day, 1)) found.get(day)?.push(item);
  }
  /** @param {Item} item @param {string} day */
  const order = (item, day) => (item.all_day || item.start.slice(0, 10) < day ? '' : item.start.slice(11));
  for (const [day, list] of found) list.sort((one, other) => order(one, day).localeCompare(order(other, day)) || one.title.localeCompare(other.title));
  return found;
}

/** When something is on one day, such as "9:00 – 10:00". @param {Host} host @param {Item} item @param {string} day */
export function timeOn(host, item, day) {
  const { timeText } = host.days;
  if (item.all_day) return t('All day');
  const [from, start] = [item.start.slice(0, 10), item.start.slice(11)];
  const [until, finish] = [lastDay(host, item), item.finish.slice(11)];
  if (from < day) return until > day ? t('All day') : t`Until ${timeText(finish)}`;
  if (until > day) return t`From ${timeText(start)}`;
  return item.finish === item.start ? timeText(start) : `${timeText(start)} – ${timeText(finish)}`;
}

/** The page of an event, or the place in another tool. @param {Item} item */
export const pathOf = item => (item.href ? `#/${item.href}` : `#/calendar/event/${item.id}${item.moment ? `/${item.moment}` : ''}`);

/** @param {Item} item */
export const titleOf = item => item.title || t('Untitled');

/** @param {Item} item @param {Calendar[]} calendars */
export const colourOf = (item, calendars) => item.colour || calendars.find(calendar => calendar.id === item.calendar)?.colour || 'gray';

/** A line in a list that opens the event. @param {Host} host @param {Item} item @param {string} day @param {Calendar[]} calendars */
export function eventRow(host, item, day, calendars) {
  const { h, icon } = host;
  const where = item.from || (calendars.length > 1 ? calendars.find(calendar => calendar.id === item.calendar)?.name : '');
  return h('li', {}, h('a', { class: `ca-link tag-${colourOf(item, calendars)}`, href: pathOf(item) }, h('span', { class: 'ca-bar', 'aria-hidden': 'true' }),
    h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, titleOf(item)), h('span', { class: 'soft small' }, timeOn(host, item, day)),
      (item.place || where) && h('span', { class: 'soft small any-name' }, [item.place, where].filter(Boolean).join(' · '))),
    item.done ? icon('circle-check') : item.icon ? icon(item.icon) : item.repeats && icon('repeat')));
}

/** The days of the week from Monday on. @param {Host} host @param {'short' | 'long'} style */
export const weekdays = (host, style) => Array.from({ length: 7 }, (_, index) => host.days.dayText(host.days.addDays('2024-01-01', index), { weekday: style }));

/** From 1 for Monday to 7. @param {Host} host @param {string} day */
export const weekdayOf = (host, day) => host.days.weekday(day) || 7;

/** The words for the first, second or last Monday. @type {Record<number, (day: string) => string>} */
const PLACES = {
  1: day => t`first ${day}`, 2: day => t`second ${day}`, 3: day => t`third ${day}`, 4: day => t`fourth ${day}`, 5: day => t`fifth ${day}`,
  [-1]: day => t`last ${day}`, [-2]: day => t`second-last ${day}`, [-3]: day => t`third-last ${day}`, [-4]: day => t`fourth-last ${day}`, [-5]: day => t`fifth-last ${day}`,
};
/** How often something happens. @type {Record<string, (count: number) => string>} */
const EVERY = {
  daily: (/** @type {number} */ count) => many(count, 'Every day', 'Every {n} days'), weekly: (/** @type {number} */ count) => many(count, 'Every week', 'Every {n} weeks'),
  monthly: (/** @type {number} */ count) => many(count, 'Every month', 'Every {n} months'), yearly: (/** @type {number} */ count) => many(count, 'Every year', 'Every {n} years'),
};

/** Such as "second Monday". @param {Host} host @param {[number, number]} pair */
export const placeText = (host, [place, day]) => (PLACES[place] || ((/** @type {string} */ name) => `${place}. ${name}`))(weekdays(host, 'long')[day - 1]);

/** Whether the form can show a rule. Other programs know more kinds of them. @param {Rule} rule @param {string} start */
export function isPlain(rule, start) {
  if (rule.positions.length) return false;
  const [month, day] = [Number(start.slice(5, 7)), Number(start.slice(8, 10))];
  const same = rule.month_days.length <= 1 && rule.month_days.every(item => item === day);
  if (rule.freq === 'yearly') return !rule.days.length && same && rule.months.length <= 1 && rule.months.every(item => item === month);
  if (rule.months.length) return false;
  if (rule.freq === 'weekly') return !rule.month_days.length && rule.days.every(([place]) => !place);
  if (rule.freq === 'daily') return !rule.month_days.length && !rule.days.length;
  return rule.days.length ? rule.days.length === 1 && !!rule.days[0][0] && !rule.month_days.length : same || (rule.month_days.length === 1 && rule.month_days[0] === -1);
}

/** Such as "Every 2 weeks on Monday and Thursday, until June 1, 2026". @param {Host} host @param {Rule} rule @param {string} start */
export function describeRule(host, rule, start) {
  const day = start.slice(0, 10);
  const every = EVERY[rule.freq](rule.interval);
  const names = weekdays(host, 'long');
  /** @param {string[]} list */
  const joined = list => (list.length > 1 ? t`${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : list[0]);
  let on = '';
  if (!isPlain(rule, day)) on = t(', on days that another program chose');
  else if (rule.freq === 'weekly') on = t` on ${joined((rule.days.length ? rule.days.map(([, item]) => item) : [weekdayOf(host, day)]).map(item => names[item - 1]))}`;
  else if (rule.freq === 'monthly') on = rule.days.length ? t` on the ${placeText(host, rule.days[0])}` : rule.month_days[0] === -1 ? t(' on the last day') : t` on day ${Number(day.slice(8))}`;
  else if (rule.freq === 'yearly') on = t` on ${host.days.dayText(day, { month: 'long', day: 'numeric' })}`;
  const end = rule.count ? `, ${many(rule.count, '{n} time', '{n} times')}` : rule.until ? t`, until ${host.days.dayText(rule.until, { day: 'numeric', month: 'long', year: 'numeric' })}` : '';
  return `${every}${on}${end}`;
}

/** What can be chosen for a reminder, in minutes before the beginning. */
export const TIMED = [0, 5, 10, 15, 30, 60, 120, 1440, 2880, 10080];
export const WHOLE = [-540, 900, 360, 2340, 9540];

/** @param {Host} host @param {number} minutes @param {boolean} all_day */
export function describeReminder(host, minutes, all_day) {
  if (all_day) {
    const days = Math.max(0, Math.ceil(minutes / 1440));
    const at = host.days.timeText(host.days.timeOf(days * 1440 - minutes));
    return days === 0 ? t`On the day at ${at}` : days === 1 ? t`The day before at ${at}` : days === 7 ? t`A week before at ${at}` : many(days, '{n} day before at {0}', '{n} days before at {0}', at);
  }
  if (minutes <= 0) return minutes ? many(-minutes, '{n} minute after it begins', '{n} minutes after it begins') : t('When it begins');
  if (minutes % 10080 === 0) return many(minutes / 10080, '{n} week before', '{n} weeks before');
  if (minutes % 1440 === 0) return many(minutes / 1440, '{n} day before', '{n} days before');
  return minutes % 60 === 0 ? many(minutes / 60, '{n} hour before', '{n} hours before') : many(minutes, '{n} minute before', '{n} minutes before');
}

/** The whole time of an event in words. @param {Host} host @param {Item} item */
export function whenText(host, item) {
  const { dayText, timeText } = host.days;
  const [from, until] = [item.start.slice(0, 10), item.finish.slice(0, 10)];
  if (item.all_day) return from === until ? t`${dayText(from)}, all day` : `${dayText(from)} – ${dayText(until)}`;
  const start = `${dayText(from)}, ${timeText(item.start.slice(11))}`;
  if (item.start === item.finish) return start;
  return `${start} – ${from === until ? '' : `${dayText(until)}, `}${timeText(item.finish.slice(11))}`;
}
