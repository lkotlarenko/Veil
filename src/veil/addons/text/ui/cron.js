/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Explains when a schedule for servers runs, such as “30 8 * * 1-5”.

import { LANGUAGE, t, together } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';

const DAYS = [t('Sunday'), t('Monday'), t('Tuesday'), t('Wednesday'), t('Thursday'), t('Friday'), t('Saturday')];
const MONTHS = [t('January'), t('February'), t('March'), t('April'), t('May'), t('June'), t('July'), t('August'), t('September'), t('October'), t('November'), t('December')];
/** @type {Record<string, string>} */
const SHORT = { '@hourly': '0 * * * *', '@daily': '0 0 * * *', '@midnight': '0 0 * * *', '@weekly': '0 0 * * 0', '@monthly': '0 0 1 * *', '@yearly': '0 0 1 1 *', '@annually': '0 0 1 1 *' };
const FIELDS = [
  { name: t('minute'), min: 0, max: 59, words: /** @type {string[]} */ ([]) },
  { name: t('hour'), min: 0, max: 23, words: [] },
  { name: t('day of the month'), min: 1, max: 31, words: [] },
  { name: t('month'), min: 1, max: 12, words: ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'] },
  { name: t('day of the week'), min: 0, max: 7, words: ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'] },
];
const YEARS = 30; // A 29 February on a certain day of the week can be 28 years away, or even 40.

/** @typedef {{ any: boolean, step: number, values: number[], parts: { from: number, to: number, step: number }[] }} Field */

/** @param {string} text @param {typeof FIELDS[number]} field @returns {Field} */
function readField(text, { name, min, max, words }) {
  const fail = (/** @type {string} */ why) => new TextProblem(t`The ${name} “${text.slice(0, 40)}” ${why}`);
  const number = (/** @type {string} */ part) => {
    const word = words.indexOf(part.toLowerCase());
    if (word >= 0) return word + min;
    if (!/^\d{1,2}$/.test(part)) throw fail(/[LW#?]/i.test(part) ? t('uses a sign that only a few programs know, so Veil cannot explain it.') : t('is not a number that Veil understands.'));
    const value = Number(part);
    if (value < min || value > max) throw fail(t`must be from ${min} to ${max}.`);
    return value;
  };
  /** @type {Set<number>} */
  const values = new Set();
  const parts = text.split(',').map(part => {
    const [range, every, more] = part.split('/');
    if (more !== undefined || every === '' || !range) throw fail(t('is not complete.'));
    if (every !== undefined && (!/^\d{1,2}$/.test(every) || Number(every) < 1)) throw fail(t('needs a number from 1 after the “/”.'));
    const step = every === undefined ? 1 : Number(every);
    let from = min;
    let to = name === t('day of the week') ? 6 : max;
    if (range !== '*') {
      const [start, end, rest] = range.split('-');
      if (rest !== undefined) throw fail(t('has a “-” too many.'));
      from = number(start);
      if (end !== undefined) to = number(end); else if (every === undefined) to = from;
      if (to < from) throw fail(t('begins after its end.'));
    }
    for (let value = from; value <= to; value += step) values.add(name === t('day of the week') ? value % 7 : value);
    return { from, to, step };
  });
  const any = parts.some(part => part.from <= min && part.to >= (name === t('day of the week') ? 6 : max) && part.step === 1);
  return { any, step: parts.length === 1 && text.startsWith('*/') ? parts[0].step : 0, values: [...values].sort((a, b) => a - b), parts };
}

/** @param {string} text */
export function readCron(text) {
  const line = text.trim().replace(/\s+/g, ' ');
  if (!line) throw new TextProblem(t('Write a schedule first, such as 30 8 * * 1-5.'));
  if (line === '@reboot') throw new TextProblem(t('This runs once whenever the computer starts.'));
  const all = (SHORT[line.toLowerCase()] || line).split(' ');
  if (all.length !== 5) throw new TextProblem(t`A schedule has five parts: minute, hour, day of the month, month, and day of the week. This has ${all.length}.`);
  const [minute, hour, day, month, week] = all.map((part, index) => readField(part, FIELDS[index]));
  return { minute, hour, day, month, week, stars: { day: all[2].startsWith('*'), week: all[4].startsWith('*') } };
}
/** @typedef {ReturnType<typeof readCron>} Cron */

/** @param {string[]} items */
const listed = items => together(items);
const two = (/** @type {number} */ value) => String(value).padStart(2, '0');
/** @param {number} day */
const nth = day => (LANGUAGE !== 'en' ? String(day) : `${day}${day % 10 === 1 && day !== 11 ? 'st' : day % 10 === 2 && day !== 12 ? 'nd' : day % 10 === 3 && day !== 13 ? 'rd' : 'th'}`);
/** @param {Field} field @param {(value: number) => string} say */
const spoken = (field, say) => listed(field.parts.flatMap(({ from, to, step }) => {
  if (step > 1) { const all = []; for (let value = from; value <= to; value += step) all.push(say(value)); return all.length > 6 ? [t`every ${nth(step)} from ${say(from)} to ${say(to)}`] : all; }
  return from === to ? [say(from)] : [t`${say(from)} to ${say(to)}`];
}));

/** @param {Cron} cron */
function time({ minute, hour }) {
  const single = minute.values.length * hour.values.length <= 6 && !minute.any && !hour.any;
  if (single) return t`At ${listed(hour.values.flatMap(h => minute.values.map(m => `${two(h)}:${two(m)}`)))}`;
  const minutes = minute.any ? t('Every minute') : minute.step ? 60 % minute.step ? t`Every ${minute.step} minutes, beginning again every hour` : t`Every ${minute.step} minutes` : minute.values.length === 1 && minute.values[0] === 0 ? '' : t`At minute ${spoken(minute, String)}`;
  if (hour.any) return minutes ? minute.any || minute.step ? minutes : t`${minutes} of every hour` : t('Every hour, on the hour');
  if (!minutes) return hour.step ? t`Every ${hour.step} hours, beginning at midnight` : t`On the hour at ${spoken(hour, h => `${two(h)}:00`)}`;
  if (hour.step) return minute.any || minute.step ? t`${minutes}, in the hours that come every ${hour.step} hours, beginning at midnight` : t`${minutes}, every ${hour.step} hours, beginning at midnight`;
  return t`${minutes}, in the hours ${spoken(hour, h => `${two(h)}:00`)}`;
}

/** One sentence about a schedule. @param {Cron} cron */
export function explainCron(cron) {
  const { day, month, week, stars } = cron;
  const days = day.any ? '' : t`on the ${spoken(day, nth)} of the month`;
  const weeks = week.any ? '' : t`on ${spoken(week, value => DAYS[value % 7])}`;
  // Programs run it if one of them fits, unless one of them begins with a star.
  const when = days && weeks ? (stars.day || stars.week ? t`${days}, but only ${weeks}` : t`${days}, and also ${weeks}`) : days || weeks || t('every day');
  const months = month.any ? '' : `, ${t`in ${spoken(month, value => MONTHS[value - 1])}`}`;
  return `${time(cron)}, ${when}${months}.`;
}

/** The next times on this device. @param {Cron} cron @param {number} count @param {Date} [now] */
export function nextTimes({ minute, hour, day, month, week, stars }, count, now = new Date()) {
  /** @type {Date[]} */
  const times = [];
  const last = now.getFullYear() + YEARS;
  for (let date = new Date(now.getFullYear(), now.getMonth(), now.getDate()); times.length < count && date.getFullYear() <= last; date = new Date(date.getFullYear(), date.getMonth(), date.getDate() + 1)) {
    if (!month.values.includes(date.getMonth() + 1)) { date = new Date(date.getFullYear(), date.getMonth() + 1, 0); continue; }
    const fits = [day.values.includes(date.getDate()), week.values.includes(date.getDay())];
    if (stars.day || stars.week ? !fits.every(Boolean) : !fits.some(Boolean)) continue;
    for (const h of hour.values) {
      for (const m of minute.values) {
        const at = new Date(date.getFullYear(), date.getMonth(), date.getDate(), h, m);
        // In the night in which the clocks go forward, some times do not exist.
        if (at > now && at.getHours() === h && times.length < count) times.push(at);
      }
      if (times.length >= count) break;
    }
  }
  return times;
}
