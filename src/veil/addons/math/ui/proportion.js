/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The rule of three, simple and compound, with the way to the result in plain words.

import { t } from '../../kit/i18n.js';
import { compare, divide, isZero, MathProblem, multiply, ONE } from './exact.js';

/**
 * @typedef {import('./exact.js').Num} Num
 * @typedef {{ n: (value: Num, places?: number) => string, is: (value: Num, places?: number) => string }} Tell writes a number, alone or with “=” or “≈” in front
 */

const NO_ANSWER = t('With 0 in this place, there is no answer. Use another number.');

/**
 * a belongs to b, and c belongs to d. One of them is null and is worked out.
 * @param {(Num | null)[]} boxes a, b, c and d @param {boolean} direct @param {Tell} tell
 * @returns {{ value: Num, place: number, steps: string[] }}
 */
export function threeOf(boxes, direct, tell) {
  const place = boxes.indexOf(null);
  if (place < 0 || boxes.lastIndexOf(null) !== place) throw new MathProblem(t('Leave exactly one box empty. Veil works it out.'));
  const names = boxes.map(value => (value === null ? 'x' : tell.n(value)));
  const [a, b, c, d] = names;
  // Direct: a · d = b · c. Inverse: a · b = c · d. The partner of x is divided by.
  const partner = direct ? 3 - place : place ^ 1;
  const rest = [0, 1, 2, 3].filter(index => index !== place && index !== partner);
  const bottom = /** @type {Num} */ (boxes[partner]);
  if (isZero(bottom)) throw new MathProblem(NO_ANSWER);
  const [left, right] = rest.map(index => /** @type {Num} */ (boxes[index]));
  const top = multiply(left, right);
  const value = divide(top, bottom);
  const [one, two] = rest.map(index => names[index]);
  return { value, place, steps: [
    direct ? t('Direct: when one side grows, the other side grows in the same way. Twice as much here is twice as much there.') : t('Inverse: when one side grows, the other side shrinks in the same way. Twice as much here is half as much there.'),
    direct ? t`Both pairs have the same ratio: ${a} / ${b} = ${c} / ${d}` : t`Both pairs have the same product: ${a} × ${b} = ${c} × ${d}`,
    direct ? t`Multiply crosswise: ${a} × ${d} = ${b} × ${c}` : t`The side without x is ${one} × ${two} ${tell.is(top)}`,
    t`Divide by ${names[partner]}: x = ${one} × ${two} / ${names[partner]} = ${tell.n(top)} / ${names[partner]}`,
    `x ${tell.is(value)}`,
  ] };
}

/**
 * @typedef {{ name: string, known: Num, asked: Num, direct: boolean }} Quantity
 */

/**
 * The known result changes with every quantity, one after another.
 * @param {string} name of what is asked for @param {Num} known its value in the known case @param {Quantity[]} quantities @param {Tell} tell
 * @returns {{ value: Num, steps: string[] }}
 */
export function compoundOf(name, known, quantities, tell) {
  if (!quantities.length) throw new MathProblem(t('Add at least one quantity.'));
  /** @type {Num} */
  let factor = ONE;
  const steps = [t`In the known case, “${name}” is ${tell.n(known)}. Each quantity changes this number, one after another.`];
  const parts = quantities.map(({ name: own, known: before, asked, direct }) => {
    const [top, bottom] = direct ? [asked, before] : [before, asked];
    if (isZero(bottom)) throw new MathProblem(NO_ANSWER);
    const change = divide(top, bottom);
    factor = multiply(factor, change);
    const way = compare(change, ONE);
    steps.push(`${direct ? t`${own}: from ${tell.n(before)} to ${tell.n(asked)}. Direct, so multiply by ${tell.n(top)} / ${tell.n(bottom)}.` : t`${own}: from ${tell.n(before)} to ${tell.n(asked)}. Inverse, so multiply by ${tell.n(top)} / ${tell.n(bottom)}.`} ${way === 0 ? t('Nothing changes.') : way > 0 ? t`“${name}” gets larger.` : t`“${name}” gets smaller.`}`);
    return `${tell.n(top)} / ${tell.n(bottom)}`;
  });
  const value = multiply(known, factor);
  steps.push(t`All together: x = ${[tell.n(known), ...parts].join(' × ')}`, `x ${tell.is(value)}`);
  return { value, steps };
}
