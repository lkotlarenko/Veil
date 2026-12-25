/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Equations, systems of them, and what whole numbers are made of.

import { many, t } from '../../kit/i18n.js';
import { add, divide, fraction, gcd, isExact, isNegative, isZero, MathProblem, multiply, negate, ONE, root, subtract, whole, ZERO } from './exact.js';
import { evaluate, polynomial } from './evaluate.js';
import { CONSTANTS, parse } from './parse.js';

/**
 * @typedef {import('./exact.js').Num} Num
 * @typedef {import('./parse.js').Tree} Tree
 * @typedef {import('./proportion.js').Tell} Tell
 */

/** The unknowns of a tree, in the order of the alphabet. @param {Tree[]} trees */
function unknowns(trees) {
  /** @type {Set<string>} */
  const found = new Set();
  const rest = [...trees];
  for (let next = rest.pop(); next; next = rest.pop()) {
    if (next.kind === 'name' && !CONSTANTS.includes(next.name)) found.add(next.name);
    if ('left' in next) rest.push(next.left, next.right); else if ('part' in next) rest.push(next.part); else if ('parts' in next) rest.push(...next.parts);
  }
  return [...found].sort();
}

/** Everything on one side: left − right. @param {string} text @param {'.' | ','} decimal @returns {Tree} */
function sides(text, decimal) {
  const parts = text.split('=');
  if (parts.length !== 2 || !parts[0].trim() || !parts[1].trim()) throw new MathProblem(t('An equation has one “=” with something on both sides, such as 2x + 3 = 11.'));
  const [left, right] = parts.map(part => parse(part, decimal).tree);
  return { kind: '-', left, right };
}

/** @param {Num[]} list from the one that stands alone upwards @param {string} name @param {Tell} tell */
function writeOut(list, name, tell) {
  let out = '';
  for (let power = list.length - 1; power >= 0; power -= 1) {
    const value = list[power];
    if (isZero(value)) continue;
    const size = isNegative(value) ? negate(value) : value;
    const letter = power === 0 ? '' : power === 1 ? name : `${name}²`;
    const number = power && isExact(size) && size.n === 1n && size.d === 1n ? '' : tell.n(size);
    out += `${out ? (isNegative(value) ? ' − ' : ' + ') : isNegative(value) ? '−' : ''}${number}${letter && number && !/^\d+$/.test(number) ? ' ' : ''}${letter}`;
  }
  return out || '0';
}

/**
 * Solve an equation in one unknown, up to its square.
 * @param {string} text @param {'.' | ','} decimal @param {Tell} tell
 * @returns {{ lines: [string, string][], steps: string[] }}
 */
export function solveEquation(text, decimal, tell) {
  const tree = sides(text, decimal);
  const names = unknowns([tree]);
  if (names.length !== 1) throw new MathProblem(names.length ? t`This equation has ${names.length} unknowns: ${names.join(', ')}. Use “Systems of equations”.` : t('There is no unknown in this equation. Use a letter such as x.'));
  const [x] = names;
  const list = polynomial(tree, x);
  if (list.length > 3) throw new MathProblem(t`Veil solves equations up to ${x}². This one has ${x} to the power of ${list.length - 1}.`);
  const steps = [t`Bring everything to one side: ${writeOut(list, x, tell)} = 0`];
  const [c, b = ZERO, a = ZERO] = list;
  if (list.length === 1) {
    return isZero(c) ? { lines: [[x, t('Every number')]], steps: [...steps, t('This is true for every number.')] } : { lines: [[x, t('No solution')]], steps: [...steps, t('This is never true, whatever the number is.')] };
  }
  if (list.length === 2) {
    const value = divide(negate(c), b);
    steps.push(t`Move the number to the other side: ${writeOut([ZERO, b], x, tell)} = ${tell.n(negate(c))}`, t`Divide by ${tell.n(b)}: ${x} ${tell.is(value)}`);
    return { lines: [[x, tell.n(value)]], steps };
  }
  const discriminant = subtract(multiply(b, b), multiply(whole(4), multiply(a, c)));
  const twice = multiply(whole(2), a);
  /** @param {Num} value */
  const inside = value => (isNegative(value) ? `(${tell.n(value)})` : tell.n(value));
  steps.push(t`This is a quadratic equation with a = ${tell.n(a)}, b = ${tell.n(b)} and c = ${tell.n(c)}.`,
    t`The discriminant is D = b² − 4ac = ${inside(b)}² − 4 × ${inside(a)} × ${inside(c)} ${tell.is(discriminant)}`);
  const middle = divide(negate(b), twice);
  if (isZero(discriminant)) {
    steps.push(t('D is 0, so there is exactly one solution.'), `${x} = −b / 2a = ${tell.n(negate(b))} / ${inside(twice)} ${tell.is(middle)}`);
    return { lines: [[x, tell.n(middle)]], steps };
  }
  if (isNegative(discriminant)) {
    const size = root(negate(discriminant));
    const other = divide(size, isNegative(twice) ? negate(twice) : twice);
    /** @param {string} sign */
    const complex = sign => `${isZero(middle) ? '' : `${tell.n(middle)} `}${isZero(middle) ? (sign === '−' ? '−' : '') : `${sign} `}${tell.n(other)}i`;
    steps.push(t('D is below 0, so no real number solves it. There are two complex solutions, with i² = −1.'), `√D = ${tell.n(size)}i, and ${x} = (−b ± √D) / 2a`);
    return { lines: [[`${x}₁`, complex('+')], [`${x}₂`, complex('−')]], steps };
  }
  const size = root(discriminant);
  const found = [divide(subtract(negate(b), size), twice), divide(add(negate(b), size), twice)];
  if (isNegative(twice)) found.reverse();
  steps.push(t('D is above 0, so there are two solutions.'), `√D ${tell.is(size)}`, `${x} = (−b ± √D) / 2a = (${tell.n(negate(b))} ± ${tell.n(size)}) / ${inside(twice)}`);
  return { lines: [[`${x}₁`, tell.n(found[0])], [`${x}₂`, tell.n(found[1])]], steps };
}

/** @param {Num[][]} rows a square of 1 to 3 @returns {Num} */
function determinant(rows) {
  if (rows.length === 1) return rows[0][0];
  return rows[0].reduce((/** @type {Num} */ sum, value, column) => {
    const part = multiply(value, determinant(rows.slice(1).map(row => row.filter((_, index) => index !== column))));
    return column % 2 ? subtract(sum, part) : add(sum, part);
  }, ZERO);
}

/** How many rows say something of their own. @param {Num[][]} rows */
function rank(rows) {
  const left = rows.map(row => [...row]);
  let count = 0;
  for (let column = 0; column < left[0].length && count < left.length; column += 1) {
    const found = left.findIndex((row, index) => index >= count && !isZero(row[column]));
    if (found < 0) continue;
    [left[count], left[found]] = [left[found], left[count]];
    const top = left[count];
    for (let index = count + 1; index < left.length; index += 1) {
      const times = divide(left[index][column], top[column]);
      left[index] = left[index].map((value, place) => subtract(value, multiply(times, top[place])));
    }
    count += 1;
  }
  return count;
}

/**
 * Solve two or three equations together.
 * @param {string[]} texts @param {'.' | ','} decimal @param {Tell} tell
 * @returns {{ lines: [string, string][], steps: string[] }}
 */
export function solveSystem(texts, decimal, tell) {
  const trees = texts.map(text => sides(text, decimal));
  const names = unknowns(trees);
  if (names.length !== trees.length) throw new MathProblem(`${t`${trees.length} equations need ${trees.length} different unknowns.`} ${names.length ? many(names.length, 'Here is only {n}: {0}.', 'Here are {n}: {0}.', names.join(', ')) : t('Here are none.')}`);
  /** @param {Tree} tree @param {Num[]} values */
  const at = (tree, values) => evaluate(tree, { names: Object.fromEntries(names.map((name, index) => [name, values[index]])) });
  /** @type {Num[][]} */
  const rows = [];
  /** @type {Num[]} */
  const ends = [];
  for (const tree of trees) {
    try {
      const alone = at(tree, names.map(() => ZERO));
      const row = names.map((_, index) => subtract(at(tree, names.map((_name, other) => (other === index ? ONE : ZERO))), alone));
      // Only a sum of the unknowns also fits at other places.
      for (const test of [[2, 3, 5], [-7, 11, 4]]) {
        const values = names.map((_, index) => whole(test[index]));
        const wanted = row.reduce((sum, value, index) => add(sum, multiply(value, values[index])), alone);
        const gap = subtract(at(tree, values), wanted);
        if (isExact(gap) ? !isZero(gap) : Math.abs(gap) > 1e-9) throw new MathProblem(t('not a sum'));
      }
      rows.push(row);
      ends.push(negate(alone));
    } catch { throw new MathProblem(t('In a system, unknowns can only be added and multiplied by numbers, such as 2x + 3y = 12.')); }
  }
  const steps = [t('Sort every equation:'), ...rows.map((row, index) => {
    let out = '';
    row.forEach((value, place) => { if (!isZero(value)) { const part = writeOut([ZERO, value], names[place], tell); out += out ? (part.startsWith('−') ? ` − ${part.slice(1)}` : ` + ${part}`) : part; } });
    return `${out || '0'} = ${tell.n(ends[index])}`;
  })];
  const all = determinant(rows);
  if (isZero(all)) {
    const same = rank(rows) === rank(rows.map((row, index) => [...row, ends[index]]));
    steps.push(t('The determinant of the numbers in front of the unknowns is 0.'), same ? t('At least one equation says nothing new, so there are endlessly many solutions.') : t('The equations contradict each other.'));
    return { lines: [[names.join(', '), same ? t('Endlessly many solutions') : t('No solution')]], steps };
  }
  steps.push(t`The determinant of the numbers in front of the unknowns is D ${tell.is(all)}`);
  const lines = names.map((name, place) => {
    const own = determinant(rows.map((row, index) => row.map((value, column) => (column === place ? ends[index] : value))));
    const value = divide(own, all);
    steps.push(t`For ${name}, put the right side in its place: D${name} ${tell.is(own)}, so ${name} = ${tell.n(own)} / ${tell.n(all)} ${tell.is(value)}`);
    return /** @type {[string, string]} */ ([name, tell.n(value)]);
  });
  return { lines, steps };
}

// --- Whole numbers ---

const LARGEST = 10n ** 14n;

/** @param {bigint} value @returns {[bigint, number][]} each prime and how often */
export function primesOf(value) {
  if (value < 2n) throw new MathProblem(t('Use a whole number from 2 on.'));
  if (value > LARGEST) throw new MathProblem(t('Use a number up to 100 000 000 000 000. Larger ones take too long.'));
  let left = Number(value);
  /** @type {[bigint, number][]} */
  const found = [];
  for (let prime = 2; prime * prime <= left; prime += prime === 2 ? 1 : 2) {
    let times = 0;
    while (left % prime === 0) { left /= prime; times += 1; }
    if (times) found.push([BigInt(prime), times]);
  }
  if (left > 1) found.push([BigInt(left), 1]);
  return found;
}

/** The steps of Euclid. @param {bigint} a @param {bigint} b */
export function euclid(a, b) {
  const steps = [];
  let [x, y] = a > b ? [a, b] : [b, a];
  while (y && steps.length < 100) { steps.push(`${x} = ${x / y} × ${y} + ${x % y}`); [x, y] = [y, x % y]; }
  return steps;
}

/** @param {bigint[]} values */
export function commonOf(values) {
  if (values.some(value => value < 1n)) throw new MathProblem(t('Use whole numbers from 1 on.'));
  return { divisor: values.reduce(gcd), multiple: values.reduce((a, b) => fraction(a / gcd(a, b) * b).n) };
}

/** Digits of a fraction after the point, with those that repeat for ever. @param {import('./exact.js').Fraction} value @returns {{ start: string, repeating: string } | null} */
export function repeating({ n, d }) {
  let left = (n < 0n ? -n : n) % d;
  const seen = new Map();
  let digits = '';
  while (left && digits.length <= 60) {
    if (seen.has(left)) return { start: digits.slice(0, seen.get(left)), repeating: digits.slice(seen.get(left)) };
    seen.set(left, digits.length);
    left *= 10n;
    digits += left / d;
    left %= d;
  }
  return left ? null : { start: digits, repeating: '' };
}
