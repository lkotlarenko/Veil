/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Numbers. A fraction is exact, however long it is. Only what no fraction can hold, such as a root, is an ordinary number.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {{ n: bigint, d: bigint }} Fraction reduced, with d above 0
 * @typedef {Fraction | number} Num
 */

/** Something that a person can correct. Its message is shown as it is. */
export class MathProblem extends Error {}

/** About 12,000 digits. Longer numbers only cost time. */
const MAX_BITS = 40_000;
const MAX_EXPONENT = 100_000n;
const TOO_LONG = t('This number is too large.');

/** @param {bigint} value */
const size = value => (value < 0n ? -value : value);
/** @param {bigint} value */
export const bits = value => (value === 0n ? 0 : size(value).toString(16).length * 4);

/** @param {bigint} a @param {bigint} b */
export function gcd(a, b) {
  let [x, y] = [size(a), size(b)];
  while (y) [x, y] = [y, x % y];
  return x;
}

/** @param {bigint} n @param {bigint} [d] @returns {Fraction} */
export function fraction(n, d = 1n) {
  if (d === 0n) throw new MathProblem(t('Nothing can be divided by zero.'));
  if (bits(n) > MAX_BITS || bits(d) > MAX_BITS) throw new MathProblem(TOO_LONG);
  if (d === 1n) return { n, d };
  const common = d < 0n ? -gcd(n, d) : gcd(n, d);
  return { n: n / common, d: d / common };
}

/** @param {number} value whole */
export const whole = value => fraction(BigInt(value));
export const ZERO = whole(0);
export const ONE = whole(1);
export const HUNDRED = whole(100);

/** @param {Num} value @returns {value is Fraction} */
export const isExact = value => typeof value !== 'number';
/** @param {Num} value @returns {value is Fraction} */
export const isWhole = value => isExact(value) && value.d === 1n;

/** Read a number such as 12, 0.5 or 1.5e3, always with a point. @param {string} text */
export function read(text) {
  const parts = /^(\d*)(?:\.(\d*))?(?:e([+-]?\d{1,6}))?$/i.exec(text);
  if (!parts || !(parts[1] || parts[2])) throw new MathProblem(t('This is not a number.'));
  const digits = BigInt(parts[1] + (parts[2] || '') || '0');
  const exponent = BigInt(parts[3] || 0) - BigInt((parts[2] || '').length);
  if (size(exponent) > 12_000n) throw new MathProblem(TOO_LONG);
  return exponent >= 0n ? fraction(digits * 10n ** exponent) : fraction(digits, 10n ** -exponent);
}

/** @param {Num} value @returns {number} */
export function toNumber(value) {
  if (!isExact(value)) return value;
  const long = Math.max(bits(value.n), bits(value.d));
  if (long <= 1000) return Number(value.n) / Number(value.d);
  // Both parts are too long for an ordinary number, but what they make may fit.
  const away = BigInt(Math.max(0, Math.min(bits(value.n), bits(value.d)) - 200));
  return Number(value.n >> away) / Number(value.d >> away);
}

/** An ordinary number that is one. @param {number} value */
export function sound(value) {
  if (Number.isNaN(value)) throw new MathProblem(t('This has no result among the real numbers.'));
  if (!Number.isFinite(value)) throw new MathProblem(TOO_LONG);
  return value;
}

/** @param {(a: Fraction, b: Fraction) => Fraction} exact @param {(a: number, b: number) => number} rough @returns {(a: Num, b: Num) => Num} */
const both = (exact, rough) => (a, b) => (isExact(a) && isExact(b) ? exact(a, b) : sound(rough(toNumber(a), toNumber(b))));

export const add = both((a, b) => (a.d === b.d ? fraction(a.n + b.n, a.d) : fraction(a.n * b.d + b.n * a.d, a.d * b.d)), (a, b) => a + b);
export const subtract = both((a, b) => fraction(a.n * b.d - b.n * a.d, a.d * b.d), (a, b) => a - b);
export const multiply = both((a, b) => fraction(a.n * b.n, a.d * b.d), (a, b) => a * b);
/** @param {Num} a @param {Num} b @returns {Num} */
export const divide = (a, b) => {
  if (isZero(b)) throw new MathProblem(t('Nothing can be divided by zero.'));
  return isExact(a) && isExact(b) ? fraction(a.n * b.d, a.d * b.n) : sound(toNumber(a) / toNumber(b));
};
/** @param {Num} value @returns {Num} */
export const negate = value => (isExact(value) ? { n: -value.n, d: value.d } : -value);
/** @param {Num} value */
export const isZero = value => (isExact(value) ? value.n === 0n : value === 0);
/** @param {Num} value */
export const isNegative = value => (isExact(value) ? value.n < 0n : value < 0);
/** Below 0 if the first one is smaller. @param {Num} a @param {Num} b */
export const compare = (a, b) => { const gap = subtract(a, b); return isZero(gap) ? 0 : isNegative(gap) ? -1 : 1; };

/** The whole root of a whole number, or null. @param {bigint} value @param {bigint} degree */
function wholeRoot(value, degree) {
  if (value < 2n) return value;
  const count = Number(degree);
  let guess = 1n << BigInt(Math.ceil(bits(value) / count) + 1);
  for (;;) {
    const next = ((degree - 1n) * guess + value / guess ** (degree - 1n)) / degree;
    if (next >= guess) break;
    guess = next;
  }
  return guess ** degree === value ? guess : null;
}

/** @param {Num} value @param {bigint} [degree] @returns {Num} */
export function root(value, degree = 2n) {
  if (degree < 1n || degree > 1000n) throw new MathProblem(t('A root needs a whole number between 1 and 1000.'));
  const odd = degree % 2n === 1n;
  if (isNegative(value) && !odd) throw new MathProblem(t('A negative number has no such root among the real numbers.'));
  if (isExact(value) && Math.max(bits(value.n), bits(value.d)) < 4000) {
    const [top, bottom] = [wholeRoot(size(value.n), degree), wholeRoot(value.d, degree)];
    if (top !== null && bottom !== null) return fraction(value.n < 0n ? -top : top, bottom);
  }
  const number = toNumber(value);
  const result = degree === 2n ? Math.sqrt(number) : degree === 3n ? Math.cbrt(number) : Math.sign(number) * Math.abs(number) ** (1 / Number(degree));
  return sound(result);
}

/** @param {Num} base @param {Num} exponent @returns {Num} */
export function power(base, exponent) {
  if (isExact(base) && isExact(exponent)) {
    if (exponent.n === 0n) return ONE; // As everywhere, 0 to the power of 0 is 1.
    if (base.n === 0n && exponent.n < 0n) throw new MathProblem(t('Nothing can be divided by zero.'));
    if (exponent.d === 1n) {
      const times = size(exponent.n);
      const long = Math.max(bits(base.n), bits(base.d));
      if (long > 4 || size(base.n) > 1n || base.d > 1n) {
        if (times > MAX_EXPONENT || BigInt(long) * times > BigInt(MAX_BITS) * 2n) return rough(toNumber(base), toNumber(exponent));
      } else return fraction(base.n < 0n && times % 2n === 1n ? -1n : size(base.n));
      return exponent.n > 0n ? fraction(base.n ** times, base.d ** times) : fraction(base.d ** times, base.n ** times);
    }
    if (exponent.d <= 1000n && size(exponent.n) <= 1000n) return power(root(base, exponent.d), fraction(exponent.n));
  }
  return rough(toNumber(base), toNumber(exponent));
}

/** @param {number} base @param {number} exponent */
const rough = (base, exponent) => sound(base ** exponent);

/** @param {bigint} count */
export function factorial(count) {
  if (count < 0n || count > 3000n) throw new MathProblem(t('A factorial needs a whole number between 0 and 3000.'));
  let result = 1n;
  for (let step = 2n; step <= count; step += 1n) result *= step;
  return fraction(result);
}

/** In how many ways ``taken`` things can be chosen. @param {bigint} all @param {bigint} taken @param {boolean} ordered */
export function choices(all, taken, ordered) {
  if (all < 0n || taken < 0n) throw new MathProblem(t('Use whole numbers from 0 on.'));
  if (taken > all) return ZERO;
  const steps = ordered || taken < all - taken ? taken : all - taken;
  if (steps > 5000n) throw new MathProblem(TOO_LONG);
  let result = 1n;
  for (let step = 1n; step <= steps; step += 1n) {
    result = ordered ? result * (all - step + 1n) : result * (all - steps + step) / step;
    if (bits(result) > MAX_BITS) throw new MathProblem(TOO_LONG);
  }
  return fraction(result);
}

/** The next whole number towards a side. @param {Num} value @param {'down' | 'up' | 'near'} way @returns {Num} */
export function round(value, way) {
  if (!isExact(value)) return way === 'down' ? Math.floor(value) : way === 'up' ? Math.ceil(value) : Math.sign(value) * Math.round(Math.abs(value));
  const { n, d } = value;
  if (d === 1n) return value;
  const down = n / d - (n < 0n ? 1n : 0n);
  if (way === 'down') return fraction(down);
  if (way === 'up') return fraction(down + 1n);
  // Half goes away from zero, as at school.
  const half = (size(n) * 2n + d) / (d * 2n);
  return fraction(n < 0n ? -half : half);
}

/** Round to so many places after the point. @param {Num} value @param {number} places */
export function roundTo(value, places) {
  const step = fraction(10n ** BigInt(places));
  return divide(round(multiply(value, step), 'near'), step);
}
