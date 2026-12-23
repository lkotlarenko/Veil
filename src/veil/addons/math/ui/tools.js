/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All tools of Math, in their usual order. Those that need more than fields and a result have a file of their own.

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
 * @typedef {{ id: string, name: string, icon: string, text: string, start: (desk: Desk) => import('./parts.js').Tool }} ToolInfo
 */

/** @param {Num} value @param {string} name @param {number} [most] */
function count(value, name, most = 1_000_000) {
  if (!isWhole(value) || value.n < 0n || value.n > BigInt(most)) throw new MathProblem(`“${name}” needs a whole number between 0 and ${most.toLocaleString()}.`);
  return value.n;
}

const NOT_ZERO = 'This does not work with 0. Use another number.';

/** @type {import('./forms.js').Mode[]} */
const PERCENT = [
  { id: 'of', label: 'Part of a number', fields: [{ name: 'p', label: 'Percent', start: '15' }, { name: 'n', label: 'Of this number', start: '200' }], solve: ({ p, n }, { tell }) => {
    const value = divide(multiply(p, n), HUNDRED);
    return { lines: [[`${tell.n(p)}% of ${tell.n(n)}`, tell.n(value)]], steps: [`One percent of ${tell.n(n)} is ${tell.n(n)} / 100 ${tell.is(divide(n, HUNDRED))}`, `${tell.n(p)} percent: ${tell.n(divide(n, HUNDRED))} × ${tell.n(p)} ${tell.is(value)}`] };
  } },
  { id: 'share', label: 'How many percent', fields: [{ name: 'part', label: 'This number', start: '30' }, { name: 'n', label: 'Of this number', start: '120' }], solve: ({ part, n }, { tell }) => {
    if (isZero(n)) throw new MathProblem(NOT_ZERO);
    const value = multiply(divide(part, n), HUNDRED);
    return { lines: [[`${tell.n(part)} of ${tell.n(n)}`, `${tell.n(value)}%`]], steps: [`Divide the part by the whole: ${tell.n(part)} / ${tell.n(n)} ${tell.is(divide(part, n))}`, `Multiply by 100: ${tell.n(value)}%`] };
  } },
  { id: 'change', label: 'More or less', fields: [{ name: 'a', label: 'Before', start: '80' }, { name: 'b', label: 'After', start: '100' }], solve: ({ a, b }, { tell }) => {
    if (isZero(a)) throw new MathProblem(NOT_ZERO);
    const gap = subtract(b, a);
    const value = multiply(divide(gap, isNegative(a) ? negate(a) : a), HUNDRED);
    const size = isNegative(value) ? negate(value) : value;
    return { lines: [['Change', isZero(value) ? 'No change' : `${tell.n(size)}% ${isNegative(value) ? 'less' : 'more'}`], ['Difference', tell.n(gap)]], steps: [`The difference is ${tell.n(b)} − ${tell.n(a)} ${tell.is(gap)}`, `Divide it by the number before: ${tell.n(gap)} / ${tell.n(a)} ${tell.is(divide(gap, a))}`, 'Multiply by 100 to get percent.'] };
  } },
  { id: 'add', label: 'Add or take off', fields: [{ name: 'n', label: 'Price or number', start: '50' }, { name: 'way', label: 'What happens?', kind: 'choice', options: [['less', 'Discount'], ['more', 'Increase']] }, { name: 'p', label: 'Percent', start: '20' }], solve: ({ n, way, p }, { tell }) => {
    const part = divide(multiply(n, p), HUNDRED);
    const value = way === 'less' ? subtract(n, part) : add(n, part);
    return { lines: [[way === 'less' ? 'After the discount' : 'After the increase', tell.n(value)], [way === 'less' ? 'You save' : 'Added', tell.n(part)]], steps: [`${tell.n(p)}% of ${tell.n(n)} ${tell.is(part)}`, `${tell.n(n)} ${way === 'less' ? '−' : '+'} ${tell.n(part)} ${tell.is(value)}`] };
  } },
  { id: 'back', label: 'Number before', text: 'You know the number after a discount or an increase, and want the one before.', fields: [{ name: 'n', label: 'Number after the change', start: '40' }, { name: 'way', label: 'What happened?', kind: 'choice', options: [['less', 'Discount'], ['more', 'Increase']] }, { name: 'p', label: 'Percent', start: '20' }], solve: ({ n, way, p }, { tell }) => {
    const left = way === 'less' ? subtract(HUNDRED, p) : add(HUNDRED, p);
    if (isZero(left)) throw new MathProblem('After a discount of 100% nothing is left, so the number before cannot be found.');
    const value = divide(multiply(n, HUNDRED), left);
    return { lines: [['Before', tell.n(value)]], steps: [`${tell.n(n)} is ${tell.n(left)}% of the number before.`, `One percent is ${tell.n(n)} / ${tell.n(left)} ${tell.is(divide(n, left))}`, `100 percent ${tell.is(value)}`] };
  } },
  { id: 'markup', label: 'Markup and margin', fields: [{ name: 'cost', label: 'Cost', start: '50' }, { name: 'p', label: 'Markup in percent', start: '30' }], solve: ({ cost, p }, { tell }) => {
    const gain = divide(multiply(cost, p), HUNDRED);
    const price = add(cost, gain);
    return { lines: [['Selling price', tell.n(price)], ['Profit', tell.n(gain)], ['Margin', isZero(price) ? '–' : `${tell.n(multiply(divide(gain, price), HUNDRED), 2)}%`]], note: 'The markup is a part of the cost. The margin is a part of the selling price.', steps: [`${tell.n(p)}% of ${tell.n(cost)} ${tell.is(gain)}`, `${tell.n(cost)} + ${tell.n(gain)} ${tell.is(price)}`] };
  } },
];

/** @type {import('./forms.js').Mode[]} */
const EQUATIONS = [{ id: 'one', label: 'Equation', fields: [{ name: 'text', label: 'Equation', kind: 'text', start: 'x^2 - 5x + 6 = 0', help: 'With one unknown, such as 2x + 3 = 11. Write x² as x^2.' }], solve: ({ text }, { tell, decimal }) => solveEquation(text, decimal(), tell) }];

/** @type {import('./forms.js').Mode[]} */
const SYSTEMS = [
  { id: 'two', label: 'Two unknowns', fields: [{ name: 'a', label: 'First equation', kind: 'text', start: 'x + y = 10' }, { name: 'b', label: 'Second equation', kind: 'text', start: '2x - y = 5' }], solve: ({ a, b }, { tell, decimal }) => solveSystem([a, b], decimal(), tell) },
  { id: 'three', label: 'Three unknowns', fields: [{ name: 'a', label: 'First equation', kind: 'text', start: 'x + y + z = 6' }, { name: 'b', label: 'Second equation', kind: 'text', start: '2y + 5z = -4' }, { name: 'c', label: 'Third equation', kind: 'text', start: '2x + 5y - z = 27' }], solve: ({ a, b, c }, { tell, decimal }) => solveSystem([a, b, c], decimal(), tell) },
];

/** @type {import('./forms.js').Mode[]} */
const NUMBERS = [
  { id: 'primes', label: 'Prime factors', fields: [{ name: 'n', label: 'Whole number', start: '360' }], solve: ({ n }, { tell }) => {
    if (!isWhole(n)) throw new MathProblem('Use a whole number from 2 on.');
    const found = primesOf(n.n);
    const text = found.map(([prime, times]) => `${tell.n(whole(Number(prime)))}${times > 1 ? [...String(times)].map(digit => '⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(digit)]).join('') : ''}`).join(' × ');
    const prime = found.length === 1 && found[0][1] === 1;
    const divisors = found.reduce((product, [, times]) => product * (times + 1), 1);
    return { lines: [[prime ? 'This is a prime number' : 'Prime factors', text], ['Numbers that divide it', tell.n(whole(divisors))]] };
  } },
  { id: 'common', label: 'Common divisor and multiple', fields: [{ name: 'list', label: 'Whole numbers', kind: 'text', start: '12 18', help: 'With spaces between them.' }], solve: ({ list }, { tell, decimal }) => {
    const values = readList(list, decimal()).map(value => { if (!isWhole(value)) throw new MathProblem('Use whole numbers from 1 on.'); return value.n; });
    if (values.length < 2 || values.length > 20) throw new MathProblem('Use between 2 and 20 numbers.');
    const { divisor, multiple } = commonOf(values);
    return { lines: [['Greatest common divisor (GCD)', tell.n({ n: divisor, d: 1n })], ['Least common multiple (LCM)', tell.n({ n: multiple, d: 1n })]],
      steps: values.length === 2 ? ['Divide the larger number by the smaller one. Go on with the smaller one and the rest until nothing is left:', ...euclid(values[0], values[1]), `The last divisor is ${divisor}. That is the GCD.`, `LCM = ${values[0]} × ${values[1]} / ${divisor} = ${multiple}`] : [] };
  } },
];

/** @type {import('./forms.js').Mode[]} */
const FRACTIONS = [{ id: 'one', label: 'Fraction', text: 'Type a fraction, a decimal number or a calculation with both.', fields: [{ name: 'n', label: 'Number', start: '18/24', help: 'For example 18/24, 0.125 or 1/2 + 1/3. Write 2 1/4 as 2 + 1/4.' }], solve: ({ n }, { tell, decimal }) => {
  if (!isExact(n)) throw new MathProblem('This number cannot be written as a fraction. Its digits never end and never repeat.');
  const minus = n.n < 0n;
  const top = minus ? -n.n : n.n;
  const sign = minus ? '−' : '';
  const digits = repeating(n);
  const front = `${sign}${top / n.d}`;
  const mixed = n.d > 1n && top > n.d ? `${front} ${top % n.d}/${n.d}` : '';
  /** @type {[string, string][]} */
  const lines = [['Simplest fraction', n.d === 1n ? front : `${sign}${top}/${n.d}`]];
  if (mixed) lines.push(['Mixed number', mixed]);
  lines.push(['Decimal number', digits ? `${front}${digits.start || digits.repeating ? decimal() : ''}${digits.start}${digits.repeating ? `(${digits.repeating})` : ''}` : tell.n(n)], ['Percent', `${tell.n(multiply(n, HUNDRED))}%`]);
  return { lines, note: digits?.repeating ? 'The digits in brackets repeat for ever.' : undefined };
} }];

/** @type {import('./forms.js').Mode[]} */
const STATISTICS = [{ id: 'one', label: 'Statistics', fields: [{ name: 'list', label: 'Numbers', kind: 'lines', placeholder: '4 8 15 16 23 42', help: 'Type or paste them with spaces, lines or semicolons between them.' }], solve: ({ list }, { tell, decimal }) => {
  const found = statistics(readList(list, decimal()));
  return { lines: [
    ['Average (mean)', tell.n(found.mean)], ['Middle (median)', tell.n(found.median)],
    ['Most frequent (mode)', found.modes.length ? `${found.modes.slice(0, 5).map(value => tell.n(value)).join('; ')}${found.modes.length > 5 ? ' …' : ''} (${found.times} times)` : 'Each number is there once'],
    ['How many', tell.n(whole(found.count))], ['Sum', tell.n(found.sum)], ['Smallest', tell.n(found.least)], ['Lower quartile', tell.n(found.low)], ['Upper quartile', tell.n(found.high)], ['Largest', tell.n(found.most)],
    ['Standard deviation (all)', tell.n(found.deviation)], ['Variance (all)', tell.n(found.variance)],
    ...(found.sample !== null && found.sampleDeviation !== null ? /** @type {[string, string][]} */ ([['Standard deviation (sample)', tell.n(found.sampleDeviation)], ['Variance (sample)', tell.n(found.sample)]]) : []),
  ], note: 'Use “all” if these are all the numbers there are, and “sample” if they are only some of them. Quartiles are worked out as in most spreadsheets.' };
} }];

/** @type {import('./forms.js').Mode[]} */
const CHANCES = [
  { id: 'choose', label: 'Choose some of many', fields: [{ name: 'n', label: 'How many are there?', start: '49' }, { name: 'k', label: 'How many are chosen?', start: '6' }], solve: ({ n, k }, { tell }) => {
    const [all, taken] = [count(n, 'How many are there?'), count(k, 'How many are chosen?')];
    const free = choices(all, taken, false);
    return { lines: [['Combinations, order does not matter (nCr)', tell.n(free)], ['Permutations, order matters (nPr)', tell.n(choices(all, taken, true))], ...(isZero(free) ? [] : [/** @type {[string, string]} */ (['Chance of one certain combination', `1 in ${tell.n(free)}`])])], steps: [`nCr = n! / (r! × (n − r)!), with n = ${all} and r = ${taken}`, `nPr = n! / (n − r)!, so it is nCr × ${taken}!`] };
  } },
  { id: 'order', label: 'Put in order', fields: [{ name: 'n', label: 'How many things?', start: '5' }], solve: ({ n }, { tell }) => ({ lines: [['Ways to order them (n!)', tell.n(factorial(count(n, 'How many things?', 3000)))]] }) },
  { id: 'once', label: 'At least once', text: 'How likely is it that something happens at least once in several tries?', fields: [{ name: 'p', label: 'Chance of one try, in percent', start: '10' }, { name: 'n', label: 'Tries', start: '10' }], solve: ({ p, n }, { tell }) => {
    if (isNegative(p) || compare(p, HUNDRED) > 0) throw new MathProblem('A chance is between 0 and 100 percent.');
    const tries = count(n, 'Tries');
    const value = atLeastOnce(divide(p, HUNDRED), whole(Number(tries)));
    /** @param {Num} part */
    const percent = part => `${tell.n(multiply(part, HUNDRED), 4)}%`;
    return { lines: [['At least once', percent(value)], ['Never', percent(subtract(ONE, value))]], steps: [`One try fails with ${tell.n(subtract(HUNDRED, p))}%.`, `All ${tries} fail with (${tell.n(divide(subtract(HUNDRED, p), HUNDRED))})^${tries}. The rest is “at least once”.`] };
  } },
];

const BASE_CHOICES = BASES.map(([base, name]) => /** @type {[string, string]} */ ([String(base), name]));

/** @type {import('./forms.js').Mode[]} */
const NUMBER_BASES = [
  { id: 'convert', label: 'Convert', fields: [{ name: 'base', label: 'Type of number', kind: 'choice', options: BASE_CHOICES, start: '10' }, { name: 'text', label: 'Number', kind: 'text', start: '255' }], solve: ({ base, text }) => {
    const value = readBase(text, Number(base));
    const others = BASES.filter(([own]) => own !== Number(base));
    others.sort((a, b) => Number(b[0] === 16) - Number(a[0] === 16));
    return { lines: others.map(([own, name]) => [name, writeBase(value, own)]) };
  } },
  { id: 'bits', label: 'Bit by bit', fields: [
    { name: 'base', label: 'Type of number', kind: 'choice', options: BASE_CHOICES, start: '10' }, { name: 'a', label: 'First number', kind: 'text', start: '12' },
    { name: 'work', label: 'What to do', kind: 'choice', options: [['and', 'AND'], ['or', 'OR'], ['xor', 'XOR'], ['not', 'NOT'], ['left', 'Shift left'], ['right', 'Shift right']] },
    { name: 'b', label: 'Second number', kind: 'text', start: '10', only: ({ work }) => work !== 'not' }, { name: 'bits', label: 'Size', kind: 'choice', options: [['8', '8 bits'], ['16', '16 bits'], ['32', '32 bits'], ['64', '64 bits']], start: '32' }],
  solve: ({ base, a, b = '0', work, bits }) => {
    const { value, signed } = bitwise(work, readBase(a, Number(base)), readBase(b, Number(base)), Number(bits));
    const all = value.toString(2).padStart(Number(bits), '0').replaceAll(/\B(?=(\d{4})+$)/g, ' ');
    return { lines: [['Decimal', writeBase(value, 10)], ...(signed === value ? [] : [/** @type {[string, string]} */ (['Decimal, with a sign', writeBase(signed, 10)])]), ['Hexadecimal', writeBase(value, 16)], ['Binary', all], ['Octal', writeBase(value, 8)]] };
  } },
];

/** @param {import('./forms.js').Mode[]} modes @returns {(desk: Desk) => import('./parts.js').Tool} */
const form = modes => desk => formTool(desk, modes);

/** @type {ToolInfo[]} */
export const TOOLS = [
  { id: 'calculator', name: 'Calculator', icon: 'calculator', text: 'Whole calculations with brackets, roots, names and a history.', start: createCalculator },
  { id: 'three', name: 'Rule of three', icon: 'proportions', text: 'If 3 cost 12, what do 5 cost? Direct or inverse.', start: createThree },
  { id: 'compound', name: 'Compound rule of three', icon: 'layers', text: 'The same with as many quantities as you need.', start: createCompound },
  { id: 'percent', name: 'Percentages', icon: 'percent', text: 'Parts, changes, discounts, markups and the number before.', start: form(PERCENT) },
  { id: 'units', name: 'Unit converter', icon: 'ruler', text: 'Length, weight, temperature, kitchen, speed, storage and more.', start: createUnits },
  { id: 'equations', name: 'Equations', icon: 'equal', text: 'Find x, also with x², and see every step.', start: form(EQUATIONS) },
  { id: 'systems', name: 'Systems of equations', icon: 'square-function', text: 'Two or three equations that belong together.', start: form(SYSTEMS) },
  { id: 'numbers', name: 'Whole numbers', icon: 'grid-3x3', text: 'Prime factors, common divisors and multiples.', start: form(NUMBERS) },
  { id: 'fractions', name: 'Fractions', icon: 'divide', text: 'Simplify them, and turn decimal numbers into fractions.', start: form(FRACTIONS) },
  { id: 'statistics', name: 'Statistics', icon: 'chart-column', text: 'Average, median, spread and more of a list of numbers.', start: form(STATISTICS) },
  { id: 'chances', name: 'Combinations and chances', icon: 'shuffle', text: 'In how many ways, and how likely?', start: form(CHANCES) },
  { id: 'bases', name: 'Binary and hexadecimal', icon: 'binary', text: 'Convert numbers for computers, and work bit by bit.', start: form(NUMBER_BASES) },
  ...EVERYDAY.map(({ modes, ...info }) => ({ ...info, start: form(modes) })),
];
