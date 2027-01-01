/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All tools of Math, in their usual order. Those that need more than fields and a result have a file of their own.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { commonOf, euclid, primesOf, repeating, solveEquation, solveSystem } from './algebra.js';
import { createCalculator } from './calculator.js';
import { EVERYDAY } from './everyday.js';
import { add, choices, compare, divide, factorial, HUNDRED, isExact, isNegative, isWhole, isZero, MathProblem, multiply, negate, ONE, subtract, whole } from './exact.js';
import { atLeastOnce, BASES, bitwise, readBase, readList, statistics, writeBase } from './figures.js';
import { formTool } from './forms.js';
import { createCompound, createThree } from './proportions.js';
import { createUnits } from './converter.js';

/**
 * @typedef {import('./parts.js').Desk} Desk
 * @typedef {import('./exact.js').Num} Num
 * @typedef {{ id: string, name: string, icon: string, text: string, start: (desk: Desk) => import('./parts.js').Tool, beside?: string }} ToolInfo ``beside`` is a page of Calendar that goes further
 */

/** @param {Num} value @param {string} name @param {number} [most] */
function count(value, name, most = 1_000_000) {
  if (!isWhole(value) || value.n < 0n || value.n > BigInt(most)) throw new MathProblem(t`“${name}” needs a whole number between 0 and ${most.toLocaleString(LOCALE)}.`);
  return value.n;
}

const NOT_ZERO = t('This does not work with 0. Use another number.');

/** @type {import('./forms.js').Mode[]} */
const PERCENT = [
  { id: 'of', label: t('Part of a number'), fields: [{ name: 'p', label: t('Percent'), start: '15' }, { name: 'n', label: t('Of this number'), start: '200' }], solve: ({ p, n }, { tell }) => {
    const value = divide(multiply(p, n), HUNDRED);
    return { lines: [[t`${tell.n(p)}% of ${tell.n(n)}`, tell.n(value)]], steps: [t`One percent of ${tell.n(n)} is ${tell.n(n)} / 100 ${tell.is(divide(n, HUNDRED))}`, t`${tell.n(p)} percent: ${tell.n(divide(n, HUNDRED))} × ${tell.n(p)} ${tell.is(value)}`] };
  } },
  { id: 'share', label: t('How many percent'), fields: [{ name: 'part', label: t('This number'), start: '30' }, { name: 'n', label: t('Of this number'), start: '120' }], solve: ({ part, n }, { tell }) => {
    if (isZero(n)) throw new MathProblem(NOT_ZERO);
    const value = multiply(divide(part, n), HUNDRED);
    return { lines: [[t`${tell.n(part)} of ${tell.n(n)}`, `${tell.n(value)}%`]], steps: [t`Divide the part by the whole: ${tell.n(part)} / ${tell.n(n)} ${tell.is(divide(part, n))}`, t`Multiply by 100: ${tell.n(value)}%`] };
  } },
  { id: 'change', label: t('More or less'), fields: [{ name: 'a', label: t('Before'), start: '80' }, { name: 'b', label: t('After'), start: '100' }], solve: ({ a, b }, { tell }) => {
    if (isZero(a)) throw new MathProblem(NOT_ZERO);
    const gap = subtract(b, a);
    const value = multiply(divide(gap, isNegative(a) ? negate(a) : a), HUNDRED);
    const size = isNegative(value) ? negate(value) : value;
    return { lines: [[t('Change'), isZero(value) ? t('No change') : isNegative(value) ? t`${tell.n(size)}% less` : t`${tell.n(size)}% more`], [t('Difference'), tell.n(gap)]], steps: [t`The difference is ${tell.n(b)} − ${tell.n(a)} ${tell.is(gap)}`, t`Divide it by the number before: ${tell.n(gap)} / ${tell.n(a)} ${tell.is(divide(gap, a))}`, t('Multiply by 100 to get percent.')] };
  } },
  { id: 'add', label: t('Add or take off'), fields: [{ name: 'n', label: t('Price or number'), start: '50' }, { name: 'way', label: t('What happens?'), kind: 'choice', options: [['less', t('Discount')], ['more', t('Increase')]] }, { name: 'p', label: t('Percent'), start: '20' }], solve: ({ n, way, p }, { tell }) => {
    const part = divide(multiply(n, p), HUNDRED);
    const value = way === 'less' ? subtract(n, part) : add(n, part);
    return { lines: [[way === 'less' ? t('After the discount') : t('After the increase'), tell.n(value)], [way === 'less' ? t('You save') : t('Added'), tell.n(part)]], steps: [t`${tell.n(p)}% of ${tell.n(n)} ${tell.is(part)}`, `${tell.n(n)} ${way === 'less' ? '−' : '+'} ${tell.n(part)} ${tell.is(value)}`] };
  } },
  { id: 'back', label: t('Number before'), text: t('You know the number after a discount or an increase, and want the one before.'), fields: [{ name: 'n', label: t('Number after the change'), start: '40' }, { name: 'way', label: t('What happened?'), kind: 'choice', options: [['less', t('Discount')], ['more', t('Increase')]] }, { name: 'p', label: t('Percent'), start: '20' }], solve: ({ n, way, p }, { tell }) => {
    const left = way === 'less' ? subtract(HUNDRED, p) : add(HUNDRED, p);
    if (isZero(left)) throw new MathProblem(t('After a discount of 100% nothing is left, so the number before cannot be found.'));
    const value = divide(multiply(n, HUNDRED), left);
    return { lines: [[t('Before'), tell.n(value)]], steps: [t`${tell.n(n)} is ${tell.n(left)}% of the number before.`, t`One percent is ${tell.n(n)} / ${tell.n(left)} ${tell.is(divide(n, left))}`, t`100 percent ${tell.is(value)}`] };
  } },
  { id: 'markup', label: t('Markup and margin'), fields: [{ name: 'cost', label: t('Cost'), start: '50' }, { name: 'p', label: t('Markup in percent'), start: '30' }], solve: ({ cost, p }, { tell }) => {
    const gain = divide(multiply(cost, p), HUNDRED);
    const price = add(cost, gain);
    return { lines: [[t('Selling price'), tell.n(price)], [t('Profit'), tell.n(gain)], [t('Margin'), isZero(price) ? '–' : `${tell.n(multiply(divide(gain, price), HUNDRED), 2)}%`]], note: t('The markup is a part of the cost. The margin is a part of the selling price.'), steps: [t`${tell.n(p)}% of ${tell.n(cost)} ${tell.is(gain)}`, `${tell.n(cost)} + ${tell.n(gain)} ${tell.is(price)}`] };
  } },
];

/** @type {import('./forms.js').Mode[]} */
const EQUATIONS = [{ id: 'one', label: t('Equation'), fields: [{ name: 'text', label: t('Equation'), kind: 'text', start: 'x^2 - 5x + 6 = 0', help: t('With one unknown, such as 2x + 3 = 11. Write x² as x^2.') }], solve: ({ text }, { tell, decimal }) => solveEquation(text, decimal(), tell) }];

/** @type {import('./forms.js').Mode[]} */
const SYSTEMS = [
  { id: 'two', label: t('Two unknowns'), fields: [{ name: 'a', label: t('First equation'), kind: 'text', start: 'x + y = 10' }, { name: 'b', label: t('Second equation'), kind: 'text', start: '2x - y = 5' }], solve: ({ a, b }, { tell, decimal }) => solveSystem([a, b], decimal(), tell) },
  { id: 'three', label: t('Three unknowns'), fields: [{ name: 'a', label: t('First equation'), kind: 'text', start: 'x + y + z = 6' }, { name: 'b', label: t('Second equation'), kind: 'text', start: '2y + 5z = -4' }, { name: 'c', label: t('Third equation'), kind: 'text', start: '2x + 5y - z = 27' }], solve: ({ a, b, c }, { tell, decimal }) => solveSystem([a, b, c], decimal(), tell) },
];

/** @type {import('./forms.js').Mode[]} */
const NUMBERS = [
  { id: 'primes', label: t('Prime factors'), fields: [{ name: 'n', label: t('Whole number'), start: '360' }], solve: ({ n }, { tell }) => {
    if (!isWhole(n)) throw new MathProblem(t('Use a whole number from 2 on.'));
    const found = primesOf(n.n);
    const text = found.map(([prime, times]) => `${tell.n(whole(Number(prime)))}${times > 1 ? [...String(times)].map(digit => '⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(digit)]).join('') : ''}`).join(' × ');
    const prime = found.length === 1 && found[0][1] === 1;
    const divisors = found.reduce((product, [, times]) => product * (times + 1), 1);
    return { lines: [[prime ? t('This is a prime number') : t('Prime factors'), text], [t('Numbers that divide it'), tell.n(whole(divisors))]] };
  } },
  { id: 'common', label: t('Common divisor and multiple'), fields: [{ name: 'list', label: t('Whole numbers'), kind: 'text', start: '12 18', help: t('With spaces between them.') }], solve: ({ list }, { tell, decimal }) => {
    const values = readList(list, decimal()).map(value => { if (!isWhole(value)) throw new MathProblem(t('Use whole numbers from 1 on.')); return value.n; });
    if (values.length < 2 || values.length > 20) throw new MathProblem(t('Use between 2 and 20 numbers.'));
    const { divisor, multiple } = commonOf(values);
    return { lines: [[t('Greatest common divisor (GCD)'), tell.n({ n: divisor, d: 1n })], [t('Least common multiple (LCM)'), tell.n({ n: multiple, d: 1n })]],
      steps: values.length === 2 ? [t('Divide the larger number by the smaller one. Go on with the smaller one and the rest until nothing is left:'), ...euclid(values[0], values[1]), t`The last divisor is ${divisor}. That is the GCD.`, `LCM = ${values[0]} × ${values[1]} / ${divisor} = ${multiple}`] : [] };
  } },
];

/** @type {import('./forms.js').Mode[]} */
const FRACTIONS = [{ id: 'one', label: t('Fraction'), text: t('Type a fraction, a decimal number or a calculation with both.'), fields: [{ name: 'n', label: t('Number'), start: '18/24', help: t('For example 18/24, 0.125 or 1/2 + 1/3. Write 2 1/4 as 2 + 1/4.') }], solve: ({ n }, { tell, decimal }) => {
  if (!isExact(n)) throw new MathProblem(t('This number cannot be written as a fraction. Its digits never end and never repeat.'));
  const minus = n.n < 0n;
  const top = minus ? -n.n : n.n;
  const sign = minus ? '−' : '';
  const digits = repeating(n);
  const front = `${sign}${top / n.d}`;
  const mixed = n.d > 1n && top > n.d ? `${front} ${top % n.d}/${n.d}` : '';
  /** @type {[string, string][]} */
  const lines = [[t('Simplest fraction'), n.d === 1n ? front : `${sign}${top}/${n.d}`]];
  if (mixed) lines.push([t('Mixed number'), mixed]);
  lines.push([t('Decimal number'), digits ? `${front}${digits.start || digits.repeating ? decimal() : ''}${digits.start}${digits.repeating ? `(${digits.repeating})` : ''}` : tell.n(n)], [t('Percent'), `${tell.n(multiply(n, HUNDRED))}%`]);
  return { lines, note: digits?.repeating ? t('The digits in brackets repeat for ever.') : undefined };
} }];

/** @type {import('./forms.js').Mode[]} */
const STATISTICS = [{ id: 'one', label: t('Statistics'), fields: [{ name: 'list', label: t('Numbers'), kind: 'lines', placeholder: '4 8 15 16 23 42', help: t('Type or paste them with spaces, lines or semicolons between them.') }], solve: ({ list }, { tell, decimal }) => {
  const found = statistics(readList(list, decimal()));
  return { lines: [
    [t('Average (mean)'), tell.n(found.mean)], [t('Middle (median)'), tell.n(found.median)],
    [t('Most frequent (mode)'), found.modes.length ? many(found.times, '{0} ({n} time)', '{0} ({n} times)', `${found.modes.slice(0, 5).map(value => tell.n(value)).join('; ')}${found.modes.length > 5 ? ' …' : ''}`) : t('Each number is there once')],
    [t('How many'), tell.n(whole(found.count))], [t('Sum'), tell.n(found.sum)], [t('Smallest'), tell.n(found.least)], [t('Lower quartile'), tell.n(found.low)], [t('Upper quartile'), tell.n(found.high)], [t('Largest'), tell.n(found.most)],
    [t('Standard deviation (all)'), tell.n(found.deviation)], [t('Variance (all)'), tell.n(found.variance)],
    ...(found.sample !== null && found.sampleDeviation !== null ? /** @type {[string, string][]} */ ([[t('Standard deviation (sample)'), tell.n(found.sampleDeviation)], [t('Variance (sample)'), tell.n(found.sample)]]) : []),
  ], note: t('Use “all” if these are all the numbers there are, and “sample” if they are only some of them. Quartiles are worked out as in most spreadsheets.') };
} }];

/** @type {import('./forms.js').Mode[]} */
const CHANCES = [
  { id: 'choose', label: t('Choose some of many'), fields: [{ name: 'n', label: t('How many are there?'), start: '49' }, { name: 'k', label: t('How many are chosen?'), start: '6' }], solve: ({ n, k }, { tell }) => {
    const [all, taken] = [count(n, t('How many are there?')), count(k, t('How many are chosen?'))];
    const free = choices(all, taken, false);
    return { lines: [[t('Combinations, order does not matter (nCr)'), tell.n(free)], [t('Permutations, order matters (nPr)'), tell.n(choices(all, taken, true))], ...(isZero(free) ? [] : [/** @type {[string, string]} */ ([t('Chance of one certain combination'), t`1 in ${tell.n(free)}`])])], steps: [t`nCr = n! / (r! × (n − r)!), with n = ${all} and r = ${taken}`, t`nPr = n! / (n − r)!, so it is nCr × ${taken}!`] };
  } },
  { id: 'order', label: t('Put in order'), fields: [{ name: 'n', label: t('How many things?'), start: '5' }], solve: ({ n }, { tell }) => ({ lines: [[t('Ways to order them (n!)'), tell.n(factorial(count(n, t('How many things?'), 3000)))]] }) },
  { id: 'once', label: t('At least once'), text: t('How likely is it that something happens at least once in several tries?'), fields: [{ name: 'p', label: t('Chance of one try, in percent'), start: '10' }, { name: 'n', label: t('Tries'), start: '10' }], solve: ({ p, n }, { tell }) => {
    if (isNegative(p) || compare(p, HUNDRED) > 0) throw new MathProblem(t('A chance is between 0 and 100 percent.'));
    const tries = count(n, t('Tries'));
    const value = atLeastOnce(divide(p, HUNDRED), whole(Number(tries)));
    /** @param {Num} part */
    const percent = part => `${tell.n(multiply(part, HUNDRED), 4)}%`;
    return { lines: [[t('At least once'), percent(value)], [t('Never'), percent(subtract(ONE, value))]], steps: [t`One try fails with ${tell.n(subtract(HUNDRED, p))}%.`, t`All ${tries} fail with (${tell.n(divide(subtract(HUNDRED, p), HUNDRED))})^${tries}. The rest is “at least once”.`] };
  } },
];

const BASE_CHOICES = BASES.map(([base, name]) => /** @type {[string, string]} */ ([String(base), name]));

/** @type {import('./forms.js').Mode[]} */
const NUMBER_BASES = [
  { id: 'convert', label: t('Convert'), fields: [{ name: 'base', label: t('Type of number'), kind: 'choice', options: BASE_CHOICES, start: '10' }, { name: 'text', label: t('Number'), kind: 'text', start: '255' }], solve: ({ base, text }) => {
    const value = readBase(text, Number(base));
    const others = BASES.filter(([own]) => own !== Number(base));
    others.sort((a, b) => Number(b[0] === 16) - Number(a[0] === 16));
    return { lines: others.map(([own, name]) => [name, writeBase(value, own)]) };
  } },
  { id: 'bits', label: t('Bit by bit'), fields: [
    { name: 'base', label: t('Type of number'), kind: 'choice', options: BASE_CHOICES, start: '10' }, { name: 'a', label: t('First number'), kind: 'text', start: '12' },
    { name: 'work', label: t('What to do'), kind: 'choice', options: [['and', 'AND'], ['or', 'OR'], ['xor', 'XOR'], ['not', 'NOT'], ['left', t('Shift left')], ['right', t('Shift right')]] },
    { name: 'b', label: t('Second number'), kind: 'text', start: '10', only: ({ work }) => work !== 'not' }, { name: 'bits', label: t('Size'), kind: 'choice', options: [['8', '8 bits'], ['16', '16 bits'], ['32', '32 bits'], ['64', '64 bits']], start: '32' }],
  solve: ({ base, a, b = '0', work, bits }) => {
    const { value, signed } = bitwise(work, readBase(a, Number(base)), readBase(b, Number(base)), Number(bits));
    const all = value.toString(2).padStart(Number(bits), '0').replaceAll(/\B(?=(\d{4})+$)/g, ' ');
    return { lines: [[t('Decimal'), writeBase(value, 10)], ...(signed === value ? [] : [/** @type {[string, string]} */ ([t('Decimal, with a sign'), writeBase(signed, 10)])]), [t('Hexadecimal'), writeBase(value, 16)], [t('Binary'), all], [t('Octal'), writeBase(value, 8)]] };
  } },
];

/** @param {import('./forms.js').Mode[]} modes @returns {(desk: Desk) => import('./parts.js').Tool} */
const form = modes => desk => formTool(desk, modes);

/** @type {ToolInfo[]} */
export const TOOLS = [
  { id: 'calculator', name: t('Calculator'), icon: 'calculator', text: t('Whole calculations with brackets, roots, names and a history.'), start: createCalculator },
  { id: 'three', name: t('Rule of three'), icon: 'proportions', text: t('If 3 cost 12, what do 5 cost? Direct or inverse.'), start: createThree },
  { id: 'compound', name: t('Compound rule of three'), icon: 'layers', text: t('The same with as many quantities as you need.'), start: createCompound },
  { id: 'percent', name: t('Percentages'), icon: 'percent', text: t('Parts, changes, discounts, markups and the number before.'), start: form(PERCENT) },
  { id: 'units', name: t('Unit converter'), icon: 'ruler', text: t('Length, weight, temperature, kitchen, speed, storage and more.'), start: createUnits },
  { id: 'equations', name: t('Equations'), icon: 'equal', text: t('Find x, also with x², and see every step.'), start: form(EQUATIONS) },
  { id: 'systems', name: t('Systems of equations'), icon: 'square-function', text: t('Two or three equations that belong together.'), start: form(SYSTEMS) },
  { id: 'numbers', name: t('Whole numbers'), icon: 'grid-3x3', text: t('Prime factors, common divisors and multiples.'), start: form(NUMBERS) },
  { id: 'fractions', name: t('Fractions'), icon: 'divide', text: t('Simplify them, and turn decimal numbers into fractions.'), start: form(FRACTIONS) },
  { id: 'statistics', name: t('Statistics'), icon: 'chart-column', text: t('Average, median, spread and more of a list of numbers.'), start: form(STATISTICS) },
  { id: 'chances', name: t('Combinations and chances'), icon: 'shuffle', text: t('In how many ways, and how likely?'), start: form(CHANCES) },
  { id: 'bases', name: t('Binary and hexadecimal'), icon: 'binary', text: t('Convert numbers for computers, and work bit by bit.'), start: form(NUMBER_BASES) },
  ...EVERYDAY.map(({ modes, ...info }) => ({ ...info, start: form(modes), ...(info.id === 'dates' ? { beside: 'dates/until' } : {}) })),
];
