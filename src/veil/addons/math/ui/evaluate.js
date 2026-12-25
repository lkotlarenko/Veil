/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Works out what a tree means, and writes numbers for people.

import { t } from '../../kit/i18n.js';
import { add, bits, choices, compare, divide, factorial, fraction, gcd, HUNDRED, isExact, isNegative, isWhole, isZero, MathProblem, multiply, negate, power, root, round, roundTo, sound, subtract, toNumber, whole, ZERO } from './exact.js';
import { parse } from './parse.js';

/**
 * @typedef {import('./exact.js').Num} Num
 * @typedef {import('./parse.js').Tree} Tree
 * @typedef {{ names?: Record<string, Num>, degrees?: boolean }} Setting
 */

/** Milliseconds. Nothing that a person types needs longer. */
const PATIENCE = 400;
const FULL = 360;
/** @type {Record<string, number>} */
const CONSTANT = { pi: Math.PI, e: Math.E, tau: Math.PI * 2, phi: (1 + Math.sqrt(5)) / 2 };

/** @param {Num} value @param {string} what @returns {bigint} */
function wholeOf(value, what) {
  if (!isWhole(value)) throw new MathProblem(t`${what} needs whole numbers.`);
  return value.n;
}

/** Sine of whole parts of a circle, which are exact. @param {number} degrees @returns {Num | null} */
function known(degrees) {
  const angle = ((degrees % FULL) + FULL) % FULL;
  const half = fraction(1n, 2n);
  /** @type {Record<number, Num>} */
  const exact = { 0: ZERO, 30: half, 90: whole(1), 150: half, 180: ZERO, 210: negate(half), 270: whole(-1), 330: negate(half) };
  return exact[angle] ?? null;
}

/** @param {'sin' | 'cos' | 'tan'} name @param {Num} value @param {boolean} degrees @returns {Num} */
function circle(name, value, degrees) {
  const number = toNumber(value);
  if (!degrees) {
    const result = sound(Math[name](number));
    // π itself does not fit into a number, so its sine would be a tiny bit beside 0.
    return Math.abs(number) >= 1 && Math.abs(result) < Math.abs(number) * 4 * Number.EPSILON ? ZERO : result;
  }
  const angle = number % FULL;
  const sine = known(angle);
  const cosine = known(angle + 90);
  if (name === 'tan') {
    if (cosine && isZero(cosine)) throw new MathProblem(t('The tangent has no value here.'));
    if (angle % 45 === 0) return angle % 180 === 0 ? ZERO : whole((((angle % 180) + 180) % 180) === 45 ? 1 : -1);
  }
  const found = name === 'sin' ? sine : name === 'cos' ? cosine : null;
  return found ?? sound(Math[name](angle * Math.PI / 180));
}

/** @type {Record<string, (parts: Num[], degrees: boolean) => Num>} */
const CALLS = {
  sqrt: ([value]) => root(value),
  cbrt: ([value]) => root(value, 3n),
  root: ([value, degree]) => root(value, wholeOf(degree, t('A root'))),
  abs: ([value]) => (isNegative(value) ? negate(value) : value),
  sin: ([value], degrees) => circle('sin', value, degrees),
  cos: ([value], degrees) => circle('cos', value, degrees),
  tan: ([value], degrees) => circle('tan', value, degrees),
  asin: ([value], degrees) => sound(Math.asin(toNumber(value)) * (degrees ? 180 / Math.PI : 1)),
  acos: ([value], degrees) => sound(Math.acos(toNumber(value)) * (degrees ? 180 / Math.PI : 1)),
  atan: ([value], degrees) => sound(Math.atan(toNumber(value)) * (degrees ? 180 / Math.PI : 1)),
  sinh: ([value]) => sound(Math.sinh(toNumber(value))),
  cosh: ([value]) => sound(Math.cosh(toNumber(value))),
  tanh: ([value]) => sound(Math.tanh(toNumber(value))),
  ln: ([value]) => logarithm(value, Math.log, 0n),
  log2: ([value]) => logarithm(value, Math.log2, 2n),
  log: ([value, base]) => {
    if (!base) return logarithm(value, Math.log10, 10n);
    if (isWhole(base) && base.n > 1n) return logarithm(value, number => Math.log(number) / Math.log(toNumber(base)), base.n);
    const bottom = toNumber(logarithm(base, Math.log, 0n));
    if (!bottom) throw new MathProblem(t('A logarithm cannot have the base 1.'));
    return sound(toNumber(logarithm(value, Math.log, 0n)) / bottom);
  },
  exp: ([value]) => (isZero(value) ? whole(1) : sound(Math.exp(toNumber(value)))),
  floor: ([value]) => round(value, 'down'),
  ceil: ([value]) => round(value, 'up'),
  round: ([value, places]) => {
    const count = places ? wholeOf(places, t('Rounding')) : 0n;
    if (count < 0n || count > 100n) throw new MathProblem(t('Round to between 0 and 100 places.'));
    return roundTo(value, Number(count));
  },
  min: parts => parts.reduce((least, value) => (compare(value, least) < 0 ? value : least)),
  max: parts => parts.reduce((most, value) => (compare(value, most) > 0 ? value : most)),
  sum: parts => parts.reduce(add),
  mean: parts => divide(parts.reduce(add), whole(parts.length)),
  gcd: parts => fraction(parts.map(value => wholeOf(value, t('The greatest common divisor'))).reduce(gcd)),
  lcm: parts => fraction(parts.map(value => wholeOf(value, t('The least common multiple'))).reduce((a, b) => { if (!a || !b) return 0n; const found = a / gcd(a, b) * b; return fraction(found < 0n ? -found : found).n; })),
  ncr: ([all, taken]) => choices(wholeOf(all, t('This')), wholeOf(taken, t('This')), false),
  npr: ([all, taken]) => choices(wholeOf(all, t('This')), wholeOf(taken, t('This')), true),
  fact: ([value]) => factorial(wholeOf(value, t('A factorial'))),
};

/** Whole powers of the base stay exact. @param {Num} value @param {(value: number) => number} rough @param {bigint} base @returns {Num} */
function logarithm(value, rough, base) {
  if (isZero(value) || isNegative(value)) throw new MathProblem(t('Only numbers above 0 have a logarithm.'));
  if (isExact(value) && compare(value, whole(1)) === 0) return ZERO;
  // A long whole number does not fit into an ordinary one, but the logarithm of its parts does.
  const long = isExact(value) ? Math.max(0, bits(value.n) - 1000) : 0;
  const number = long && isExact(value) ? sound(rough(Number(value.n >> BigInt(long)) / Number(value.d)) + long * rough(2)) : sound(rough(toNumber(value)));
  const near = Math.round(number);
  if (base > 1n && isExact(value) && Math.abs(near) < 3000 && Math.abs(number - near) < 1e-9) {
    const exact = power(fraction(base), whole(near));
    if (isExact(exact) && compare(exact, value) === 0) return whole(near);
  }
  return number;
}

/** @param {Tree} tree @param {Setting} [setting] @returns {Num} */
export function evaluate(tree, { names = {}, degrees = true } = {}) {
  const end = performance.now() + PATIENCE;
  /** @param {Tree} part @returns {Num} */
  const work = part => {
    if (performance.now() > end) throw new MathProblem(t('This takes too long to work out.'));
    switch (part.kind) {
      case 'number': return part.value;
      case 'name':
        if (Object.hasOwn(names, part.name)) return names[part.name];
        if (Object.hasOwn(CONSTANT, part.name)) return CONSTANT[part.name];
        throw new MathProblem(part.name === 'ans' ? t('There is no last result yet.') : t`Veil does not know “${part.name}”.`);
      case 'call': return CALLS[part.name](part.parts.map(work), degrees);
      case 'negate': return negate(work(part.part));
      case 'percent': return divide(work(part.part), HUNDRED);
      case 'factorial': return factorial(wholeOf(work(part.part), t('A factorial')));
      case '+': case '-': {
        const left = work(part.left);
        // 200 + 10% means 10% of the 200, as on every pocket calculator.
        const right = part.right.kind === 'percent' ? multiply(left, work(part.right)) : work(part.right);
        return part.kind === '+' ? add(left, right) : subtract(left, right);
      }
      case '*': return multiply(work(part.left), work(part.right));
      case '/': return divide(work(part.left), work(part.right));
      case '^': return power(work(part.left), work(part.right));
      case 'mod': {
        const [left, right] = [work(part.left), work(part.right)];
        if (isZero(right)) throw new MathProblem(t('Nothing can be divided by zero.'));
        return subtract(left, multiply(right, round(divide(left, right), 'down')));
      }
    }
  };
  return work(tree);
}

/** Read and work out a text at once. @param {string} text @param {Setting & { decimal?: '.' | ',' }} [setting] @returns {Num} */
export function calculate(text, { decimal = '.', ...setting } = {}) {
  const { name, tree } = parse(text, decimal);
  if (name) throw new MathProblem(t('A name only works in the calculator.'));
  return evaluate(tree, setting);
}

/**
 * The coefficients of an expression in one unknown, starting with the one that stands alone.
 * @param {Tree} tree @param {string} unknown @returns {Num[]}
 */
export function polynomial(tree, unknown) {
  /** @param {Num[]} list */
  const short = list => { while (list.length > 1 && isZero(list[list.length - 1])) list.pop(); return list; };
  /** @param {Num[]} a @param {Num[]} b @param {typeof add} join */
  const joined = (a, b, join) => short(Array.from({ length: Math.max(a.length, b.length) }, (_, index) => join(a[index] ?? ZERO, b[index] ?? ZERO)));
  /** @param {Num[]} a @param {Num[]} b */
  const product = (a, b) => {
    if (a.length + b.length > 12) throw new MathProblem(t('The power of the unknown is too high.'));
    /** @type {Num[]} */
    const out = Array.from({ length: a.length + b.length - 1 }, () => ZERO);
    a.forEach((left, i) => b.forEach((right, j) => { out[i + j] = add(out[i + j], multiply(left, right)); }));
    return short(out);
  };
  /** @param {Tree} part */
  const has = part => {
    /** @type {Tree[]} */
    const rest = [part];
    for (let next = rest.pop(); next; next = rest.pop()) {
      if (next.kind === 'name' && next.name === unknown) return true;
      if ('left' in next) rest.push(next.left, next.right); else if ('part' in next) rest.push(next.part); else if ('parts' in next) rest.push(...next.parts);
    }
    return false;
  };
  /** @param {Tree} part @returns {Num[]} */
  const work = part => {
    if (part.kind === 'name' && part.name === unknown) return [ZERO, whole(1)];
    if (!has(part)) return [evaluate(part)];
    if (part.kind === 'negate') return work(part.part).map(negate);
    if (part.kind === '+') return joined(work(part.left), work(part.right), add);
    if (part.kind === '-') return joined(work(part.left), work(part.right), subtract);
    if (part.kind === '*') return product(work(part.left), work(part.right));
    if (part.kind === '/' && !has(part.right)) { const bottom = evaluate(part.right); return work(part.left).map(value => divide(value, bottom)); }
    if (part.kind === '^' && !has(part.right)) {
      const times = evaluate(part.right);
      if (isWhole(times) && times.n >= 0n && times.n <= 10n) { const base = work(part.left); return Array.from({ length: Number(times.n) }).reduce((/** @type {Num[]} */ out) => product(out, base), [whole(1)]); }
    }
    throw new MathProblem(t`Veil can only solve equations in which ${unknown} is added, multiplied or raised to a whole power.`);
  };
  return work(tree);
}

// --- Writing ---

const NARROW = '\u202f';
const DIGITS = 12;
/** @type {Record<string, string>} */
const RAISED_DIGITS = { '-': '⁻', 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹' };

/** @param {string} digits */
const grouped = digits => (digits.length > 4 ? digits.replaceAll(/\B(?=(\d{3})+(?!\d))/g, NARROW) : digits);

/**
 * Write a number for people. ``exact`` tells whether the text is the whole truth.
 * @param {Num} value @param {{ decimal?: '.' | ',', places?: number }} [options] with ``places``, always so many after the point
 * @returns {{ text: string, exact: boolean }}
 */
export function write(value, { decimal = '.', places } = {}) {
  const sign = isNegative(value) ? '−' : '';
  /** @param {string} digits such as 123.45 */
  const plain = digits => { const [front, back] = digits.split('.'); return `${sign}${grouped(front)}${back ? decimal + back : ''}`; };
  if (places !== undefined) {
    const near = roundTo(isExact(value) ? value : exactly(value), places);
    const { n, d } = /** @type {import('./exact.js').Fraction} */ (near);
    const all = ((n < 0n ? -n : n) * 10n ** BigInt(places) / d).toString().padStart(places + 1, '0');
    const front = all.slice(0, all.length - places);
    const text = plain(places ? `${front}.${all.slice(all.length - places)}` : front);
    return { text: n === 0n ? text.replace('−', '') : text, exact: isExact(value) && compare(value, near) === 0 };
  }
  if (isExact(value)) {
    const { n, d } = value;
    const top = n < 0n ? -n : n;
    if (d === 1n) {
      const digits = top.toString();
      if (digits.length <= 30) return { text: plain(digits), exact: true };
      return { text: sign + long(top, d, decimal), exact: /^\d{1,12}0*$/.test(digits) };
    }
    // Only fractions of twos and fives end after some places.
    let rest = d;
    let end = 0;
    while (rest % 10n === 0n) { rest /= 10n; end += 1; }
    const [two, five] = [2n, 5n].map(prime => { let count = 0; while (rest % prime === 0n && count < 40) { rest /= prime; count += 1; } return count; });
    end += Math.max(two, five);
    if (rest === 1n && end <= DIGITS + 8 && top / d < 10n ** 15n) {
      const all = (top * 10n ** BigInt(end) / d).toString().padStart(end + 1, '0');
      return { text: plain(`${all.slice(0, -end)}.${all.slice(-end)}`), exact: true };
    }
  }
  const number = Math.abs(toNumber(value));
  if (isExact(value) && (number < 1e-300 || number > 1e300)) return { text: sign + long(value.n < 0n ? -value.n : value.n, value.d, decimal), exact: false };
  if (number === 0) return { text: '0', exact: false };
  const [digits, exponent] = number.toExponential(DIGITS - 1).split('e');
  const power10 = Number(exponent);
  const kept = digits.replace('.', '').replace(/0+$/, '') || '0';
  if (power10 >= 15 || power10 < -6) return { text: sign + scientific(kept.padEnd(1, '0'), power10, decimal), exact: false };
  const text = power10 >= 0 ? `${kept.slice(0, power10 + 1).padEnd(power10 + 1, '0')}${kept.length > power10 + 1 ? `.${kept.slice(power10 + 1)}` : ''}` : `0.${'0'.repeat(-power10 - 1)}${kept}`;
  return { text: plain(text), exact: false };
}

/** @param {string} digits @param {number} exponent @param {string} decimal */
function scientific(digits, exponent, decimal) {
  const kept = digits.slice(0, DIGITS).replace(/0+$/, '') || '0';
  return `${kept[0]}${kept.length > 1 ? decimal + kept.slice(1) : ''} × 10${[...String(exponent)].map(sign => RAISED_DIGITS[sign]).join('')}`;
}

/** Write a fraction that no ordinary number can hold. @param {bigint} top @param {bigint} bottom @param {string} decimal */
function long(top, bottom, decimal) {
  const guess = top.toString().length - bottom.toString().length;
  const shift = DIGITS + 3 - guess;
  const all = shift >= 0 ? top * 10n ** BigInt(shift) / bottom : top / (bottom * 10n ** BigInt(-shift));
  const cut = all.toString().length - DIGITS;
  const digits = ((all + 5n * 10n ** BigInt(cut - 1)) / 10n ** BigInt(cut)).toString();
  return scientific(digits, digits.length - 1 + cut - shift, decimal);
}

/** An ordinary number as the fraction that people mean by it, such as 0.1. @param {number} value */
export function exactly(value) {
  const [digits, exponent] = Math.abs(value).toExponential(14).split('e');
  const [front, back] = digits.split('.');
  const shift = Number(exponent) - back.length;
  const n = BigInt(front + back) * (value < 0 ? -1n : 1n);
  return shift >= 0 ? fraction(n * 10n ** BigInt(shift)) : fraction(n, 10n ** BigInt(-shift));
}

/** Write a fraction such as 3/4, or nothing if it is long or whole. @param {Num} value */
export function writeFraction(value) {
  if (!isExact(value) || value.d === 1n || value.d > 9999n || bits(value.n) > 60) return '';
  return `${value.n < 0n ? '−' : ''}${value.n < 0n ? -value.n : value.n}/${value.d}`;
}
