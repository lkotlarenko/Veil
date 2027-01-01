/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tools for pictures and videos, money, and dates.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { add, compare, divide, fraction, HUNDRED, isExact, isNegative, isWhole, isZero, MathProblem, multiply, round, subtract, toNumber, whole, ZERO } from './exact.js';
import { addDays, addMonths, between, interest, loan, readDay, readTime, writeDay, writeTime } from './figures.js';

/**
 * @typedef {import('./exact.js').Num} Num
 * @typedef {import('./forms.js').Mode} Mode
 */

/** @param {Num[]} values */
function above(...values) {
  if (values.some(value => isZero(value) || isNegative(value))) throw new MathProblem(t('Use numbers above 0.'));
}

const thin = (/** @type {number} */ value) => value.toLocaleString('en').replaceAll(',', '\u202f');
const daysText = (/** @type {number} */ count) => many(count, '{0} day', '{0} days', thin(count));
const weeksText = (/** @type {number} */ count) => many(count, '{0} week', '{0} weeks', thin(count));
const monthsText = (/** @type {number} */ count) => many(count, '{0} month', '{0} months', thin(count));
const yearsText = (/** @type {number} */ count) => many(count, '{0} year', '{0} years', thin(count));

const COMMON = [[1, 1], [5, 4], [4, 3], [3, 2], [16, 10], [16, 9], [21, 9], [9, 16], [3, 4], [2, 3], [4, 5]];

/** @type {Mode[]} */
const MEDIA = [
  { id: 'ratio', label: t('Aspect ratio'), fields: [{ name: 'w', label: t('Width'), start: '1920' }, { name: 'h', label: t('Height'), start: '1080' }], solve: ({ w, h }, { tell }) => {
    above(w, h);
    const ratio = divide(w, h);
    const near = COMMON.find(([a, b]) => Math.abs(toNumber(ratio) / (a / b) - 1) < 0.02);
    const exact = isExact(ratio) ? `${ratio.n}:${ratio.d}` : `${tell.n(ratio)}:1`;
    return { lines: [[t('Aspect ratio'), exact], [t('Width divided by height'), tell.n(ratio)], ...(near && `${near[0]}:${near[1]}` !== exact ? [/** @type {[string, string]} */ ([t('Close to'), `${near[0]}:${near[1]}`])] : []), [t('Megapixels'), tell.n(divide(multiply(w, h), whole(1_000_000)), 2)]] };
  } },
  { id: 'resize', label: t('New size'), fields: [{ name: 'w', label: t('Width now'), start: '1920' }, { name: 'h', label: t('Height now'), start: '1080' }, { name: 'side', label: t('Which side do you know?'), kind: 'choice', options: [['w', t('New width')], ['h', t('New height')]] }, { name: 'n', label: t('New length of this side'), start: '1280' }], solve: ({ w, h, side, n }, { tell }) => {
    above(w, h, n);
    const other = side === 'w' ? divide(multiply(n, h), w) : divide(multiply(n, w), h);
    const size = [n, round(other, 'near')];
    if (side === 'h') size.reverse();
    return { lines: [[t('New size'), `${tell.n(size[0])} × ${tell.n(size[1])}`], [t('Scale'), `${tell.n(multiply(divide(n, side === 'w' ? w : h), HUNDRED), 1)}%`]], steps: [`${side === 'w' ? t('Height') : t('Width')} = ${tell.n(n)} × ${tell.n(side === 'w' ? h : w)} / ${tell.n(side === 'w' ? w : h)} ${tell.is(other)}`], note: isWhole(other) ? undefined : t('Rounded to whole pixels.') };
  } },
  { id: 'size', label: t('File size'), fields: [{ name: 'v', label: t('Video in Mbit per second'), start: '8' }, { name: 'a', label: t('Sound in kbit per second'), start: '192', optional: true }, { name: 'time', label: t('Duration'), kind: 'text', start: '1:30:00', help: t('Hours, minutes and seconds, or only minutes.') }], solve: ({ v, a, time }, { tell, decimal }) => {
    const seconds = readTime(time, decimal());
    above(v, seconds);
    const rate = add(multiply(v, whole(1_000_000)), multiply(a ?? ZERO, whole(1000)));
    const bytes = divide(multiply(rate, seconds), whole(8));
    return { lines: [[t('File size'), t`${tell.n(divide(bytes, whole(1e9)), 2)} GB`], [t('In GiB'), tell.n(divide(bytes, whole(2 ** 30)), 2)], [t('In MB'), tell.n(divide(bytes, whole(1e6)), 1)]], steps: [t`Both together: ${tell.n(divide(rate, whole(1_000_000)))} Mbit per second`, t`Times ${tell.n(seconds)} seconds, divided by 8 because a byte has 8 bits`] };
  } },
  { id: 'rate', label: t('Bitrate for a size'), fields: [{ name: 'mb', label: t('Size of the file in MB'), start: '25' }, { name: 'time', label: t('Duration'), kind: 'text', start: '0:03:00', help: t('Hours, minutes and seconds, or only minutes.') }, { name: 'a', label: t('Sound in kbit per second'), start: '128', optional: true }], solve: ({ mb, time, a }, { tell, decimal }) => {
    const seconds = readTime(time, decimal());
    above(mb, seconds);
    const all = divide(multiply(mb, whole(8000)), seconds);
    const video = subtract(all, a ?? ZERO);
    if (isNegative(video) || isZero(video)) throw new MathProblem(t('The sound alone is larger than this file. Use a lower bitrate for it, or a larger file.'));
    return { lines: [[t('Video'), t`${tell.n(video, 0)} kbit/s`], [t('Video and sound'), t`${tell.n(all, 0)} kbit/s`]], steps: [t`${tell.n(mb)} MB are ${tell.n(multiply(mb, whole(8000)))} kbit.`, t`Divided by ${tell.n(seconds)} seconds ${tell.is(all)} kbit/s`] };
  } },
];

/** @type {import('./forms.js').Field} */
const EFFECTIVE = { name: 'way', label: t('How the interest is meant'), kind: 'choice', options: [['effective', t('Per year, in total')], ['nominal', t('A twelfth every month')]] };
/** @type {import('./forms.js').Field[]} */
const TERM = [{ name: 'time', label: t('For how long?'), start: '10' }, { name: 'unit', label: t('Counted in'), kind: 'choice', options: [['years', t('Years')], ['months', t('Months')]] }];
/** @param {Num} time @param {string} unit */
const inMonths = (time, unit) => (unit === 'years' ? multiply(time, whole(12)) : time);
const ROUGH = t('Worked out on this device, without fees and taxes. The offer of a bank can differ.');

/** @type {Mode[]} */
const INTEREST = [{ id: 'one', label: t('Compound interest'), fields: [{ name: 'start', label: t('Money at the start'), start: '1000' }, { name: 'deposit', label: t('Added every month'), start: '100', optional: true }, { name: 'yearly', label: t('Interest per year, in percent'), start: '5' }, ...TERM, EFFECTIVE], solve: ({ start, deposit, yearly, time, unit, way }, { tell }) => {
  const found = interest({ start, deposit: deposit ?? ZERO, yearly, months: inMonths(time, unit), effective: way === 'effective' });
  return { lines: [[t('At the end'), tell.n(found.value, 2)], [t('Paid in'), tell.n(found.paid, 2)], [t('Interest earned'), tell.n(found.earned, 2)]], note: ROUGH,
    steps: [t`Interest of one month: ${tell.n(found.rate * 100, 4)}%`, t('Every month, the interest is added to the money, and then the new deposit. The next month earns interest on all of it.')],
    table: { head: [t('After'), t('Money'), t('Paid in'), t('Interest')], rows: found.years.map(row => [row.month % 12 ? monthsText(row.month) : yearsText(row.month / 12), tell.n(row.value, 2), tell.n(row.paid, 2), tell.n(row.earned, 2)]) } };
} }];

/** @type {Mode[]} */
const LOAN = [{ id: 'one', label: t('Loan'), fields: [{ name: 'amount', label: t('Amount'), start: '10000' }, { name: 'yearly', label: t('Interest per year, in percent'), start: '6' }, { ...TERM[0], start: '4' }, TERM[1], { name: 'kind', label: t('Payments'), kind: 'choice', options: [['equal', t('Always the same')], ['falling', t('Getting smaller')]] }, EFFECTIVE], solve: ({ amount, yearly, time, unit, kind, way }, { tell }) => {
  const found = loan({ amount, yearly, months: inMonths(time, unit), equal: kind === 'equal', effective: way === 'effective' });
  return { lines: [...(kind === 'equal' ? [/** @type {[string, string]} */ ([t('Every month'), tell.n(found.first, 2)])] : /** @type {[string, string][]} */ ([[t('First payment'), tell.n(found.first, 2)], [t('Last payment'), tell.n(found.last, 2)]])), [t('Paid in total'), tell.n(found.total, 2)], [t('Interest in total'), tell.n(found.cost, 2)]], note: ROUGH,
    steps: [t`Interest of one month: ${tell.n(found.rate * 100, 4)}% of what is still owed`, kind === 'equal' ? t('The payment stays the same (Price system). At first it is mostly interest, later mostly repayment.') : t('The same part of the debt is paid back every month (constant amortization, SAC). The interest gets less, and so does the payment.')],
    table: { head: [t('Month'), t('Payment'), t('Interest'), t('Repayment'), t('Still owed')], rows: found.rows.map(row => [String(row.month), tell.n(row.payment, 2), tell.n(row.cost, 2), tell.n(row.back, 2), tell.n(row.left, 2)]) } };
} }];

/** @type {Mode[]} */
const BILL = [{ id: 'one', label: t('Bill'), fields: [{ name: 'amount', label: t('Bill'), start: '84.50' }, { name: 'tip', label: t('Tip in percent'), start: '10', optional: true }, { name: 'people', label: t('People'), start: '3' }], solve: ({ amount, tip, people }, { tell }) => {
  if (!isWhole(people) || people.n < 1n || people.n > 1000n) throw new MathProblem(t('“People” needs a whole number between 1 and 1000.'));
  if (isNegative(amount) || (tip && isNegative(tip))) throw new MathProblem(t('Use numbers from 0 on.'));
  const extra = divide(multiply(amount, tip ?? ZERO), HUNDRED);
  const total = add(amount, extra);
  const each = divide(total, people);
  // Nobody can pay a part of a cent, so it is rounded up and the bill is always covered.
  const fair = divide(round(multiply(each, HUNDRED), 'up'), HUNDRED);
  const over = subtract(multiply(fair, people), total);
  return { lines: [[t('Each person pays'), tell.n(fair, 2)], [t('Tip'), tell.n(extra, 2)], [t('Together'), tell.n(total, 2)]], note: compare(over, fraction(1n, 200n)) > 0 ? t`Rounded up. ${tell.n(over, 2)} are left over.` : undefined };
} }];

const DATE_HELP = t('Year, month and day, such as 2026-12-31.');
const today = () => { const now = new Date(); return writeDay(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())); };
/** @param {number} time */
const weekday = time => new Intl.DateTimeFormat(LOCALE, { weekday: 'long', timeZone: 'UTC' }).format(time);

/** @type {Mode[]} */
const DATES = [
  { id: 'between', label: t('Between two dates'), fields: [{ name: 'a', label: t('From'), kind: 'text', start: today(), help: DATE_HELP }, { name: 'b', label: t('To'), kind: 'text', start: writeDay(addMonths(readDay(today()), 1)), help: DATE_HELP }], solve: ({ a, b }) => {
    const found = between(readDay(a), readDay(b));
    const parts = [found.years && yearsText(found.years), found.months && monthsText(found.months), found.rest && daysText(found.rest)].filter(Boolean);
    return { lines: [[t('Difference'), daysText(found.days)], [t('That is'), parts.join(', ') || t('The same day')], [t('In weeks'), `${weeksText(Math.floor(found.days / 7))}${found.days % 7 ? `, ${daysText(found.days % 7)}` : ''}`], [t('Monday to Friday'), daysText(found.working)]], note: t('The first day counts and the last one does not. Public holidays are not known here.') };
  } },
  { id: 'add', label: t('Later or earlier'), fields: [{ name: 'a', label: t('Date'), kind: 'text', start: today(), help: DATE_HELP }, { name: 'way', label: t('Direction'), kind: 'choice', options: [['later', t('Later')], ['earlier', t('Earlier')]] }, { name: 'n', label: t('How many?'), start: '30' }, { name: 'unit', label: t('Counted in'), kind: 'choice', options: [['days', t('Days')], ['weeks', t('Weeks')], ['months', t('Months')], ['years', t('Years')]] }], solve: ({ a, way, n, unit }) => {
    if (!isWhole(n) || n.n < 0n || n.n > 4_000_000n) throw new MathProblem(t('“How many?” needs a whole number.'));
    const times = Number(n.n) * (way === 'later' ? 1 : -1);
    const start = readDay(a);
    const end = unit === 'days' ? addDays(start, times) : unit === 'weeks' ? addDays(start, times * 7) : addMonths(start, unit === 'months' ? times : times * 12);
    return { lines: [[t('Date'), writeDay(end)], [t('Day of the week'), weekday(end)]] };
  } },
  { id: 'time', label: t('Hours and minutes'), fields: [{ name: 'a', label: t('Time'), kind: 'text', start: '1:30', help: t('Such as 1:30 (hours and minutes), 1:30:15 or 90 (minutes).') }, { name: 'way', label: t('What to do'), kind: 'choice', options: [['more', t('Add')], ['less', t('Take away')], ['times', t('Multiply')]] }, { name: 'b', label: t('Second time, or how many times'), kind: 'text', start: '2:45' }], solve: ({ a, way, b }, { tell, decimal }) => {
    const first = readTime(a, decimal());
    /** @type {Num} */
    let value;
    if (way === 'times') {
      if (!/^\d{1,6}([.,]\d{1,4})?$/.test(b)) throw new MathProblem(t('To multiply, use a number such as 3.'));
      value = multiply(first, divide(readTime(b, decimal()), whole(60)));
    } else value = way === 'more' ? add(first, readTime(b, decimal())) : subtract(first, readTime(b, decimal()));
    const minus = isNegative(value);
    const size = minus ? subtract(ZERO, value) : value;
    return { lines: [[t('Hours, minutes, seconds'), `${minus ? '−' : ''}${writeTime(size)}`], [t('In hours'), tell.n(divide(value, whole(3600)))], [t('In minutes'), tell.n(divide(value, whole(60)))]] };
  } },
];

/** @type {{ id: string, name: string, icon: string, text: string, modes: Mode[] }[]} */
export const EVERYDAY = [
  { id: 'media', name: t('Pictures and videos'), icon: 'film', text: t('Aspect ratio, new sizes, file size and bitrate.'), modes: MEDIA },
  { id: 'interest', name: t('Compound interest'), icon: 'landmark', text: t('How money grows, with or without deposits.'), modes: INTEREST },
  { id: 'loan', name: t('Loan'), icon: 'file-text', text: t('Payments, interest and a table for every month.'), modes: LOAN },
  { id: 'bill', name: t('Tip and bill'), icon: 'sigma', text: t('Split a bill fairly, with a tip.'), modes: BILL },
  { id: 'dates', name: t('Dates and times'), icon: 'rotate-ccw-clock', text: t('Days between dates, and adding hours and minutes.'), modes: DATES },
];
