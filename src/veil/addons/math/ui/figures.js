/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Lists of numbers, number bases, money and dates.

import { LOCALE, t } from '../../kit/i18n.js';
import { add, compare, divide, fraction, isZero, MathProblem, multiply, ONE, power, read, root, subtract, toNumber, whole, ZERO } from './exact.js';

/** @typedef {import('./exact.js').Num} Num */

// --- Lists ---

export const MAX_VALUES = 10_000;

/** Read numbers that are parted by lines, spaces or semicolons. @param {string} text @param {'.' | ','} decimal */
export function readList(text, decimal) {
  // Where the point is the decimal sign, a comma parts numbers as well.
  const parts = text.split(decimal === '.' ? /[\s;,]+/ : /[\s;]+/).filter(Boolean);
  if (parts.length > MAX_VALUES) throw new MathProblem(t`These are too many numbers. Use up to ${MAX_VALUES.toLocaleString(LOCALE)}.`);
  return parts.map(part => {
    const plain = part.replace(/^[−–]/, '-').replace(decimal, '.');
    if (!/^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d{1,3})?$/i.test(plain) || plain.length > 50) throw new MathProblem(t`“${part.slice(0, 30)}” is not a number.`);
    const value = read(plain.replace(/^[+-]/, ''));
    return plain.startsWith('-') ? subtract(ZERO, value) : value;
  });
}

/** @param {Num[]} values */
export function statistics(values) {
  if (!values.length) throw new MathProblem(t('Type or paste at least one number.'));
  const sorted = [...values].sort(compare);
  const count = whole(values.length);
  const sum = values.reduce(add, ZERO);
  const mean = divide(sum, count);
  const squares = values.reduce((/** @type {Num} */ total, value) => { const gap = subtract(value, mean); return add(total, multiply(gap, gap)); }, ZERO);
  /** Between two numbers, go the part of the way that is left. @param {bigint} quarter */
  const quartile = quarter => {
    const position = BigInt(values.length - 1) * quarter;
    const low = sorted[Number(position / 4n)];
    const high = sorted[Math.min(values.length - 1, Number(position / 4n) + 1)];
    return add(low, multiply(subtract(high, low), fraction(position % 4n, 4n)));
  };
  /** @type {Map<string, { value: Num, times: number }>} */
  const seen = new Map();
  for (const value of sorted) {
    const key = typeof value === 'number' ? String(value) : `${value.n}/${value.d}`;
    const entry = seen.get(key);
    if (entry) entry.times += 1; else seen.set(key, { value, times: 1 });
  }
  const most = Math.max(...[...seen.values()].map(entry => entry.times));
  const variance = divide(squares, count);
  const sample = values.length > 1 ? divide(squares, whole(values.length - 1)) : null;
  return {
    count: values.length, sum, mean, median: quartile(2n), low: quartile(1n), high: quartile(3n), least: sorted[0], most: sorted[sorted.length - 1],
    modes: most > 1 ? [...seen.values()].filter(entry => entry.times === most).map(entry => entry.value) : [], times: most,
    variance, deviation: root(variance), sample, sampleDeviation: sample && root(sample),
  };
}

// --- Number bases ---

/** @type {[number, string, string][]} */
export const BASES = [[2, t('Binary'), '0b'], [8, t('Octal'), '0o'], [10, t('Decimal'), ''], [16, t('Hexadecimal'), '0x']];
const MAX_DIGITS = 256;

/** @param {string} text @param {number} base @returns {bigint} */
export function readBase(text, base) {
  const plain = text.replaceAll(/[\s_]/g, '').replace('−', '-').toLowerCase();
  const minus = plain.startsWith('-');
  const start = BASES.find(([own]) => own === base)?.[2] || '';
  const unsigned = plain.replace(/^[+-]/, '');
  const digits = start && unsigned.startsWith(start) ? unsigned.slice(start.length) : unsigned;
  if (!digits) throw new MathProblem(t('Type a number.'));
  if (digits.length > MAX_DIGITS) throw new MathProblem(t`This number is too long. Use up to ${MAX_DIGITS} digits.`);
  let value = 0n;
  for (const digit of digits) {
    const worth = '0123456789abcdef'.indexOf(digit);
    if (worth < 0 || worth >= base) throw new MathProblem(t`“${digit}” is no digit of a ${BASES.find(([own]) => own === base)?.[1].toLowerCase()} number.`);
    value = value * BigInt(base) + BigInt(worth);
  }
  return minus ? -value : value;
}

/** Write a number in groups that are easy to read. @param {bigint} value @param {number} base */
export function writeBase(value, base) {
  const digits = (value < 0n ? -value : value).toString(base).toUpperCase();
  const size = base === 10 || base === 8 ? 3 : 4;
  return (value < 0n ? '−' : '') + digits.replaceAll(new RegExp(`\\B(?=(\\w{${size}})+$)`, 'g'), ' ');
}

/** @type {Record<string, (a: bigint, b: bigint, bits: bigint) => bigint>} */
const BIT_WORK = { and: (a, b) => a & b, or: (a, b) => a | b, xor: (a, b) => a ^ b, not: a => ~a, left: (a, b) => a << b, right: (a, b) => a >> b };

/** @param {string} name @param {bigint} a @param {bigint} b @param {number} bits @returns {{ value: bigint, signed: bigint }} */
export function bitwise(name, a, b, bits) {
  for (const value of name === 'not' ? [a] : [a, b]) if (BigInt.asUintN(bits, value) !== value && BigInt.asIntN(bits, value) !== value) throw new MathProblem(t`This number does not fit into ${bits} bits.`);
  const [left, right] = [BigInt.asUintN(bits, a), BigInt.asUintN(bits, b)];
  if ((name === 'left' || name === 'right') && right > BigInt(bits)) throw new MathProblem(t`Shift by up to ${bits} places.`);
  const value = BigInt.asUintN(bits, BIT_WORK[name](left, right, BigInt(bits)));
  return { value, signed: BigInt.asIntN(bits, value) };
}

// --- Money ---

const MAX_MONTHS = 1200;

/** @param {Num} months */
function monthsOf(months) {
  const count = toNumber(months);
  if (!Number.isInteger(count) || count < 1 || count > MAX_MONTHS) throw new MathProblem(t('Use between 1 month and 100 years, in whole months.'));
  return count;
}

/** Interest of a month: a twelfth of the year, or what makes up the year when it is added each time. @param {Num} yearly in percent @param {boolean} effective */
function monthly(yearly, effective) {
  const rate = toNumber(yearly) / 100;
  if (rate <= -1 || rate > 100) throw new MathProblem(t('Use an interest between 0 and 10 000 percent.'));
  return effective ? (1 + rate) ** (1 / 12) - 1 : rate / 12;
}

/**
 * Money that grows. The deposits come at the end of each month.
 * @param {{ start: Num, deposit: Num, yearly: Num, months: Num, effective: boolean }} plan
 */
export function interest({ start, deposit, yearly, months, effective }) {
  const count = monthsOf(months);
  const rate = monthly(yearly, effective);
  let value = toNumber(start);
  let paid = value;
  const years = [];
  for (let month = 1; month <= count; month += 1) {
    value = value * (1 + rate) + toNumber(deposit);
    paid += toNumber(deposit);
    if (month % 12 === 0 || month === count) years.push({ month, value, paid, earned: value - paid });
  }
  if (!Number.isFinite(value)) throw new MathProblem(t('This number is too large.'));
  return { value, paid, earned: value - paid, years, rate };
}

/**
 * A loan that is paid back every month: with equal payments, or with equal parts of the debt, so that the payments get smaller.
 * @param {{ amount: Num, yearly: Num, months: Num, equal: boolean, effective: boolean }} plan
 */
export function loan({ amount, yearly, months, equal, effective }) {
  const count = monthsOf(months);
  const rate = monthly(yearly, effective);
  const debt = toNumber(amount);
  if (debt <= 0) throw new MathProblem(t('Use an amount above 0.'));
  const fixed = rate === 0 ? debt / count : debt * rate / (1 - (1 + rate) ** -count);
  let left = debt;
  let total = 0;
  const rows = [];
  for (let month = 1; month <= count; month += 1) {
    const cost = left * rate;
    const back = equal ? fixed - cost : debt / count;
    left = month === count ? 0 : left - back;
    total += cost + back;
    rows.push({ month, payment: cost + back, cost, back, left });
  }
  return { first: rows[0].payment, last: rows[rows.length - 1].payment, total, cost: total - debt, rows, rate };
}

// --- Dates ---

const DAY = 86_400_000;

/** A day as the number of milliseconds since 1970, without any time zone. @param {string} text such as 2026-12-31 */
export function readDay(text) {
  const parts = /^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$/.exec(text);
  const [year, month, day] = parts ? parts.slice(1).map(Number) : [0, 0, 0];
  const time = Date.UTC(year, month - 1, day);
  const found = new Date(time);
  if (!parts || year < 100 || found.getUTCMonth() !== month - 1 || found.getUTCDate() !== day) throw new MathProblem(t('Write the date like 2026-12-31: year, month, day.'));
  return time;
}

/** @param {number} time */
export const writeDay = time => new Date(time).toISOString().slice(0, 10);

/** Months later, on the same day. If the month is shorter, on its last day. @param {number} time @param {number} count */
export function addMonths(time, count) {
  const date = new Date(time);
  const target = date.getUTCFullYear() * 12 + date.getUTCMonth() + count;
  const [year, month] = [Math.floor(target / 12), ((target % 12) + 12) % 12];
  return inRange(Date.UTC(year, month, Math.min(date.getUTCDate(), new Date(Date.UTC(year, month + 1, 0)).getUTCDate())));
}

/** @param {number} time */
function inRange(time) {
  if (!(time >= Date.UTC(100, 0, 1) && time <= Date.UTC(9999, 11, 31))) throw new MathProblem(t('Use dates between the years 100 and 9999.'));
  return time;
}

/** @param {number} time @param {number} count */
export const addDays = (time, count) => inRange(time + count * DAY);

/** @param {number} from @param {number} to */
export function between(from, to) {
  const [start, end] = from <= to ? [from, to] : [to, from];
  const days = Math.round((end - start) / DAY);
  const [a, b] = [new Date(start), new Date(end)];
  let months = (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth();
  if (addMonths(start, months) > end) months -= 1;
  const rest = Math.round((end - addMonths(start, months)) / DAY);
  // Whole weeks have five working days, and the few days left are counted one by one.
  let working = Math.floor(days / 7) * 5;
  for (let day = days - (days % 7); day < days; day += 1) if (![0, 6].includes(new Date(start + day * DAY).getUTCDay())) working += 1;
  return { days, years: Math.floor(months / 12), months: months % 12, rest, working };
}

/** Seconds of a time such as 1:30:15, 1:30 or 45 (minutes). @param {string} text @param {'.' | ','} decimal */
export function readTime(text, decimal) {
  const parts = text.trim().replace(decimal, '.').split(':');
  if (parts.length > 3 || !parts.every(part => /^\d{1,9}(\.\d{1,6})?$/.test(part)) || parts.slice(0, -1).some(part => part.includes('.'))) throw new MathProblem(t('Write the time like 1:30:00 (hours, minutes, seconds), 1:30 (hours, minutes) or 90 (minutes).'));
  if (parts.slice(1).some(part => Number(part) >= 60)) throw new MathProblem(t('Minutes and seconds go up to 59.'));
  const values = parts.map(read);
  const worth = parts.length === 1 ? [60] : [3600, 60, 1];
  return values.reduce((/** @type {Num} */ sum, value, index) => add(sum, multiply(value, whole(worth[index]))), ZERO);
}

/** @param {Num} seconds */
export function writeTime(seconds) {
  const all = Math.round(toNumber(seconds));
  return `${Math.floor(all / 3600)}:${String(Math.floor(all / 60) % 60).padStart(2, '0')}:${String(all % 60).padStart(2, '0')}`;
}

/** How likely something is at least once. @param {Num} chance between 0 and 1 @param {Num} tries */
export function atLeastOnce(chance, tries) {
  const never = subtract(ONE, chance);
  return isZero(tries) ? ZERO : subtract(ONE, power(never, tries));
}
