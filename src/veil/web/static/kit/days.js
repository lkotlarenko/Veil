/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Days and times of the clock on the wall. They are texts such as 2026-03-09 and 08:30, and no time zone can move them.

import { LOCALE } from './i18n.js';

const DAY = 86400000;
const TIME = /^([01]?\d|2[0-3])[:.]?([0-5]\d)$/;

/** @param {string} day */
const read = day => Date.parse(`${day}T00:00:00Z`);
/** @param {number} time */
const write = time => new Date(time).toISOString().slice(0, 10);

/** Whether a text is a day that exists. @param {string} day */
export const isDay = day => /^\d{4}-\d\d-\d\d$/.test(day) && !Number.isNaN(read(day)) && write(read(day)) === day;

/** @param {string} day @param {number} count */
export const addDays = (day, count) => write(read(day) + count * DAY);

/** How many days lie between two days. @param {string} from @param {string} to */
export const daysBetween = (from, to) => Math.round((read(to) - read(from)) / DAY);

/** The same day in another month, or its last day. @param {string} day @param {number} count */
export function addMonths(day, count) {
  const date = new Date(read(day));
  const wanted = date.getUTCDate();
  date.setUTCDate(1);
  date.setUTCMonth(date.getUTCMonth() + count);
  const last = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate();
  date.setUTCDate(Math.min(wanted, last));
  return write(date.getTime());
}

/** From 0 for Sunday to 6. @param {string} day */
export const weekday = day => new Date(read(day)).getUTCDay();

/** Where a week begins for the person at this device, from 0 for Sunday to 6. */
function weekStart() {
  try {
    const chosen = /-fw-(mon|sun)/.exec(LOCALE)?.[1];
    if (chosen) return chosen === 'sun' ? 0 : 1;
    const locale = /** @type {any} */ (new Intl.Locale(LOCALE));
    return ((locale.getWeekInfo?.() || locale.weekInfo)?.firstDay ?? 1) % 7;
  } catch { return 1; }
}

/** The first day of the week in which a day lies. @param {string} day @param {number} [start] */
export const startOfWeek = (day, start = weekStart()) => addDays(day, -((weekday(day) - start + 7) % 7));

/** All days that a page for a month shows, in whole weeks. @param {string} day @param {number} [start] @returns {string[]} */
export function monthDays(day, start = weekStart()) {
  const first = `${day.slice(0, 8)}01`;
  const from = startOfWeek(first, start);
  const last = addDays(addMonths(first, 1), -1);
  const count = daysBetween(from, addDays(startOfWeek(last, start), 7));
  return Array.from({ length: count }, (_, index) => addDays(from, index));
}

/** What a person reads instead of 2026-03-09. @param {string} day @param {Intl.DateTimeFormatOptions} [style] */
export const dayText = (day, style = { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) => new Date(read(day)).toLocaleDateString(LOCALE, { ...style, timeZone: 'UTC' });

/** What a person reads instead of 08:30, such as 8:30 AM. @param {string} time */
export const timeText = time => new Date(`2000-01-01T${time}:00Z`).toLocaleTimeString(LOCALE, { hour: 'numeric', minute: '2-digit', timeZone: 'UTC' });

/** Read what somebody typed, such as 8:30, 0830 or 8. Returns an empty text if it is no time. @param {string} text */
export function readTime(text) {
  const half = /^(.*?)\s*([ap])\.?m?\.?$/i.exec(text.trim());
  const plain = (half ? half[1] : text).trim();
  const match = TIME.exec(/^\d{1,2}$/.test(plain) ? `${plain}:00` : plain);
  if (!match) return '';
  let hour = Number(match[1]);
  if (half) { if (hour < 1 || hour > 12) return ''; hour = hour % 12 + (half[2].toLowerCase() === 'p' ? 12 : 0); }
  return `${String(hour).padStart(2, '0')}:${match[2]}`;
}

/** Minutes since midnight. @param {string} time */
export const minutesOf = time => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));

/** @param {number} minutes */
export const timeOf = minutes => `${String(Math.floor(minutes / 60) % 24).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;

/** The next time that a day comes round, today included. Somebody born on February 29 celebrates on the 28th in other years. @param {string} day @param {string} today */
export function nextYearly(day, today) {
  if (day >= today) return day;
  const years = Number(today.slice(0, 4)) - Number(day.slice(0, 4));
  const now = addMonths(day, years * 12);
  return now >= today ? now : addMonths(day, (years + 1) * 12);
}
