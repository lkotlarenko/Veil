/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// On which days something repeats, like addons/calendar/rules.py. tests/test_ui_site.py compares both.

import { addDays, addMonths, daysBetween, weekday } from '../kit/days.js';

/** @typedef {{ freq: string, interval: number, count: number, until: string, days: [number, number][], month_days: number[], months: number[], positions: number[], week_start: number }} Rule */

const LAST_YEAR = 2200;
const MAX_EMPTY = 500;

/** From 1 for Monday to 7. @param {string} day */
const isoDay = day => weekday(day) || 7;
/** @param {number} value @param {number} by */
const mod = (value, by) => ((value % by) + by) % by;
const two = (/** @type {number} */ value) => String(value).padStart(2, '0');

/** What a page sends, with everything that it left out. @param {any} given @returns {Rule | null} */
export const wholeRule = given => (given ? { freq: given.freq, interval: given.interval || 1, count: given.count || 0, until: given.until || '',
  days: [...given.days || []].sort((a, b) => a[0] - b[0] || a[1] - b[1]), month_days: given.month_days || [], months: given.months || [], positions: given.positions || [], week_start: given.week_start || 1 } : null);

/** The days of a list that a place such as "the second" or "the last" means. @param {string[]} every @param {number} place */
const placed = (every, place) => (!place ? every : Math.abs(place) <= every.length ? [/** @type {string} */ (every.at(place > 0 ? place - 1 : place))] : []);

/** @param {string} first @param {string} last @param {[number, number][]} days */
const weekdaysIn = (first, last, days) => days.flatMap(([place, day]) => {
  const every = [];
  for (let at = addDays(first, mod(day - isoDay(first), 7)); at <= last; at = addDays(at, 7)) every.push(at);
  return placed(every, place);
});

/** @param {string} month such as 2026-03 @param {Rule} rule @param {number} usual @returns {string[]} */
function inMonth(month, rule, usual) {
  const last = Number(addDays(addMonths(`${month}-01`, 1), -1).slice(8));
  const whole = (/** @type {number} */ day) => `${month}-${two(day)}`;
  /** @type {string[] | null} */
  let found = rule.month_days.length ? rule.month_days.map(day => (day > 0 ? day : last + 1 + day)).filter(day => day >= 1 && day <= last).map(whole) : null;
  if (rule.days.length) { const fits = weekdaysIn(whole(1), whole(last), rule.days); found = found ? found.filter(day => fits.includes(day)) : fits; }
  return found || (usual <= last ? [whole(usual)] : []);
}

/** The days of the period with this number, or nothing beyond the last year. @param {Rule} rule @param {string} start @param {number} index @returns {string[] | null} */
function period(rule, start, index) {
  const step = index * rule.interval;
  /** @type {string[]} */
  let found;
  if (rule.freq === 'daily') {
    const day = addDays(start, step);
    const last = Number(addDays(addMonths(`${day.slice(0, 8)}01`, 1), -1).slice(8));
    const number = Number(day.slice(8));
    found = (!rule.months.length || rule.months.includes(Number(day.slice(5, 7)))) && (!rule.month_days.length || rule.month_days.some(item => item === number || item === number - last - 1))
      && (!rule.days.length || rule.days.some(([, item]) => item === isoDay(day))) ? [day] : [];
  } else if (rule.freq === 'weekly') {
    const first = addDays(start, step * 7 - mod(isoDay(start) - rule.week_start, 7));
    const days = rule.days.length ? rule.days.map(([, day]) => day) : [isoDay(start)];
    found = Array.from({ length: 7 }, (_, offset) => addDays(first, offset)).filter(day => days.includes(isoDay(day)) && (!rule.months.length || rule.months.includes(Number(day.slice(5, 7)))));
  } else {
    const usual = Number(start.slice(8));
    const month = Number(start.slice(0, 4)) * 12 + Number(start.slice(5, 7)) - 1 + (rule.freq === 'monthly' ? step : 0);
    const year = Math.floor(month / 12) + (rule.freq === 'yearly' ? step : 0);
    if (year > LAST_YEAR) return null;
    if (rule.freq === 'monthly') found = !rule.months.length || rule.months.includes(month % 12 + 1) ? inMonth(`${year}-${two(month % 12 + 1)}`, rule, usual) : [];
    else if (rule.days.length && !rule.months.length && !rule.month_days.length) found = weekdaysIn(`${year}-01-01`, `${year}-12-31`, rule.days);
    else found = (rule.months.length ? rule.months : rule.month_days.length ? Array.from({ length: 12 }, (_, item) => item + 1) : [Number(start.slice(5, 7))]).flatMap(item => inMonth(`${year}-${two(item)}`, rule, usual));
  }
  const listed = [...new Set(found)].sort();
  if (!rule.positions.length) return listed;
  const places = rule.positions.map(place => (place > 0 ? place - 1 : listed.length + place));
  return listed.filter((_, at) => places.includes(at));
}

/** Every day between two days, both included. The start always belongs to it. @param {Rule} rule @param {string} start @param {string} first @param {string} last @returns {Generator<string>} */
export function* repeats(rule, start, first, last) {
  if (rule.until && rule.until < last) last = rule.until;
  if (first <= start && start <= last) yield start;
  if (first > last) return;
  const short = (rule.freq === 'daily' ? 1 : rule.freq === 'weekly' ? 7 : 0) * rule.interval;
  const from = first > start ? first : start;
  const months = (Number(from.slice(0, 4)) - Number(start.slice(0, 4))) * 12 + Number(from.slice(5, 7)) - Number(start.slice(5, 7));
  const far = { daily: daysBetween(start, from), weekly: Math.floor(daysBetween(start, from) / 7), monthly: months, yearly: Number(from.slice(0, 4)) - Number(start.slice(0, 4)) }[rule.freq] || 0;
  let index = Math.max(0, Math.floor(far / rule.interval) - 1);
  let empty = 0;
  while (empty < MAX_EMPTY && !(short && addDays(start, Math.max(0, index - 1) * short) > last)) {
    const days = period(rule, start, index);
    if (!days) return;
    index += 1;
    empty = days.length || short ? 0 : empty + 1;
    for (const day of days) {
      if (day > last) return;
      if (day > start && day >= first) yield day;
    }
  }
}

/** Give a rule with a number of repeats its last day. @template {Rule | null} T @param {T} rule @param {string} start @returns {T} */
export function withEnd(rule, start) {
  if (!rule?.count) return rule;
  let last = start;
  let number = 0;
  for (const day of repeats({ ...rule, until: '' }, start, start, `${LAST_YEAR}-12-31`)) { last = day; number += 1; if (number >= rule.count) break; }
  return { ...rule, until: last };
}
