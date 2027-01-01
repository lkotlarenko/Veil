/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Counting days. A day is a text such as 2026-03-09, so no time zone and no summer time can change a result.

import { addDays, addMonths, daysBetween, weekday } from '../../kit/days.js';

/**
 * How long it is from one day to a later one, as people say it: whole years, then whole months, then the days that are left.
 * @param {string} from @param {string} to @returns {{ years: number, months: number, days: number }}
 */
export function calendarParts(from, to) {
  let months = (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12 + Number(to.slice(5, 7)) - Number(from.slice(5, 7));
  if (addMonths(from, months) > to) months -= 1;
  return { years: Math.floor(months / 12), months: months % 12, days: daysBetween(addMonths(from, months), to) };
}

/** Days from Monday to Friday after the first day, up to the last one. @param {string} from @param {string} to */
export function workingDays(from, to) {
  const all = daysBetween(from, to);
  let count = Math.floor(all / 7) * 5;
  for (let index = 1; index <= all % 7; index += 1) if (![0, 6].includes(weekday(addDays(from, index)))) count += 1;
  return count;
}

/** Minutes between two times on the clock of the wall. @param {string} from Such as 2026-03-09T12:00 @param {string} to */
export const minutesBetween = (from, to) => Math.round((Date.parse(`${to}Z`) - Date.parse(`${from}Z`)) / 60000);
