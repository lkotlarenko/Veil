/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads what somebody typed, and makes a tree of it. Nothing is ever run as code: the tree only knows the few kinds below.

import { t } from '../../kit/i18n.js';
import { MathProblem, read } from './exact.js';

/**
 * @typedef {{ kind: 'number', value: import('./exact.js').Fraction }
 *   | { kind: 'name', name: string }
 *   | { kind: 'call', name: string, parts: Tree[] }
 *   | { kind: 'negate' | 'percent' | 'factorial', part: Tree }
 *   | { kind: '+' | '-' | '*' | '/' | '^' | 'mod', left: Tree, right: Tree }} Tree
 * @typedef {{ type: 'number' | 'name' | 'sign', text: string, at: number, end: number }} Token
 */

export const MAX_LENGTH = 1000;
const MAX_DEPTH = 100;
/** Each name of a function, and how many values it takes. @type {Record<string, [number, number]>} */
export const FUNCTIONS = {
  sqrt: [1, 1], cbrt: [1, 1], root: [2, 2], abs: [1, 1], sin: [1, 1], cos: [1, 1], tan: [1, 1], asin: [1, 1], acos: [1, 1], atan: [1, 1],
  sinh: [1, 1], cosh: [1, 1], tanh: [1, 1], ln: [1, 1], log: [1, 2], log2: [1, 1], exp: [1, 1], floor: [1, 1], ceil: [1, 1], round: [1, 2],
  min: [1, 50], max: [1, 50], sum: [1, 50], mean: [1, 50], gcd: [2, 50], lcm: [2, 50], ncr: [2, 2], npr: [2, 2], fact: [1, 1],
};
export const CONSTANTS = ['pi', 'e', 'tau', 'phi'];
/** Different signs with the same meaning. @type {Record<string, string>} */
const SAME = { '×': '*', '·': '*', '⋅': '*', '∙': '*', '÷': '/', ':': '/', '−': '-', '–': '-', '[': '(', ']': ')', '{': '(', '}': ')', π: 'pi', τ: 'tau', φ: 'phi' };
/** @type {Record<string, string>} */
const RAISED = { '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9' };

/**
 * Cut a text into numbers, names and signs.
 * @param {string} text @param {'.' | ','} decimal
 */
export function tokens(text, decimal) {
  if (text.length > MAX_LENGTH) throw new MathProblem(t`This is too long. Use up to ${MAX_LENGTH} characters.`);
  /** @type {Token[]} */
  const found = [];
  const group = decimal === '.' ? ',' : '.';
  // 12  12.5  .5  1 234 567,8  1,234.5  2e3 – the spaces between groups are the narrow ones that Veil writes.
  const pattern = new RegExp(`(?:\\d{1,3}(?:[\\u202f\\u00a0]\\d{3})+|\\d{1,3}(?:\\${group}\\d{3})+(?![\\d${group}])|\\d+)(?:\\${decimal}\\d*)?(?:e[+-]?\\d+)?|\\${decimal}\\d+(?:e[+-]?\\d+)?`, 'iy');
  /** How deep in brackets of a function the reading is. There, a comma can part values. @type {boolean[]} */
  const inside = [];
  let at = 0;
  while (at < text.length) {
    const sign = text[at];
    if (/\s/.test(sign)) { at += 1; continue; }
    if (/\d/.test(sign) || (sign === decimal && /\d/.test(text[at + 1] || ''))) {
      pattern.lastIndex = at;
      let number = pattern.exec(text)?.[0] || sign;
      // max(1,234) are two values.
      if (group === ',' && inside.some(Boolean) && number.includes(',')) number = number.slice(0, number.indexOf(','));
      found.push({ type: 'number', text: number.replaceAll(/[\u202f\u00a0]/g, '').replaceAll(group, '').replace(decimal, '.'), at, end: at + number.length });
      at += number.length;
    } else if (/[a-z]/i.test(sign)) {
      const name = /** @type {RegExpExecArray} */ (/^[a-z][a-z0-9_]*/i.exec(text.slice(at)))[0];
      found.push({ type: 'name', text: name.toLowerCase(), at, end: at + name.length });
      at += name.length;
    } else if (RAISED[sign] || (sign === '⁻' && RAISED[text[at + 1]])) {
      let digits = '';
      const start = at;
      if (sign === '⁻') at += 1;
      while (RAISED[text[at]]) { digits += RAISED[text[at]]; at += 1; }
      found.push({ type: 'sign', text: '^', at: start, end: at });
      if (sign === '⁻') found.push({ type: 'sign', text: '-', at: start, end: at });
      found.push({ type: 'number', text: digits, at: start, end: at });
    } else {
      const known = SAME[sign] || sign;
      if (/^[a-z]+$/.test(known)) found.push({ type: 'name', text: known, at, end: at + 1 });
      else if ('+-*/^()%!=;,√'.includes(known)) {
        const before = found.at(-1);
        if (known === '(') inside.push(before?.type === 'name' && Object.hasOwn(FUNCTIONS, before.text));
        if (known === ')') inside.pop();
        found.push({ type: 'sign', text: known, at, end: at + 1 });
      } else throw new MathProblem(t`Veil does not know the sign “${sign}” here.`);
      at += 1;
    }
  }
  return found;
}

/** Write a calculation with another decimal sign. Values of a function are parted by “;” then. @param {string} text @param {'.' | ','} from @param {'.' | ','} to */
export function translate(text, from, to) {
  let out = '';
  let done = 0;
  for (const token of tokens(text, from)) {
    const number = token.type === 'number' && !RAISED[text[token.end - 1]];
    if (!number && token.text !== ',') continue;
    out += text.slice(done, token.at) + (number ? token.text.replace('.', to) : ';');
    done = token.end;
  }
  return out + text.slice(done);
}

/**
 * Read a calculation. ``name = …`` gives the result a name.
 * @param {string} text @param {'.' | ','} [decimal] @returns {{ name: string, tree: Tree }}
 */
export function parse(text, decimal = '.') {
  const list = tokens(text, decimal);
  if (!list.length) throw new MathProblem(t('Type a calculation.'));
  let at = 0;
  let name = '';
  if (list[0].type === 'name' && list[1]?.text === '=') {
    name = list[0].text;
    if (CONSTANTS.includes(name) || name === 'ans' || name === 'mod' || Object.hasOwn(FUNCTIONS, name)) throw new MathProblem(t`“${name}” has a meaning already. Choose another name.`);
    if (name.length > 20) throw new MathProblem(t('A name can have up to 20 letters.'));
    at = 2;
  }
  const now = () => list[at];
  /** @param {string} sign */
  const is = sign => now()?.type === 'sign' && now().text === sign;
  /** @param {string} sign */
  const take = sign => { if (!is(sign)) return false; at += 1; return true; };
  /** @param {number} depth */
  const deeper = depth => { if (depth > MAX_DEPTH) throw new MathProblem(t('There are too many brackets in each other.')); return depth + 1; };
  const surprise = () => {
    const token = now();
    if (!token) return new MathProblem(t('Something is missing at the end.'));
    if (token.text === ')' && list[at - 1]?.text === '(') return new MathProblem(t('There is nothing between the brackets.'));
    return new MathProblem(token.text === ')' ? t('There is a closing bracket too many.') : token.text === '=' ? t('Only a name can stand in front of “=”. For equations, use the tool Equations.') : t`Something is missing before “${text[token.at]}”.`);
  };

  /** @param {number} depth @returns {Tree} */
  const sum = depth => {
    let left = product(deeper(depth));
    for (;;) {
      const kind = is('+') ? '+' : is('-') ? '-' : null;
      if (!kind) return left;
      at += 1;
      left = { kind, left, right: product(deeper(depth)) };
    }
  };
  /** @param {number} depth @returns {Tree} */
  const product = depth => {
    let left = signed(deeper(depth));
    for (;;) {
      const token = now();
      if (!token) return left;
      if (is('*') || is('/')) { at += 1; left = { kind: token.text === '*' ? '*' : '/', left, right: signed(deeper(depth)) }; }
      else if (token.type === 'name' && token.text === 'mod') { at += 1; left = { kind: 'mod', left, right: signed(deeper(depth)) }; }
      // 2π and 3(4 + 5): the sign between them is often left out. Two numbers in a row are a mistake.
      else if (token.type === 'name' || is('(') || is('√')) left = { kind: '*', left, right: raised(deeper(depth)) };
      else if (token.type === 'number') throw new MathProblem(t('There is no sign between two numbers.'));
      else return left;
    }
  };
  /** @param {number} depth @returns {Tree} */
  const signed = depth => {
    if (take('-')) return { kind: 'negate', part: signed(deeper(depth)) };
    if (take('+')) return signed(deeper(depth));
    return raised(deeper(depth));
  };
  /** @param {number} depth @returns {Tree} */
  const raised = depth => {
    const base = finished(deeper(depth));
    return take('^') ? { kind: '^', left: base, right: signed(deeper(depth)) } : base;
  };
  /** @param {number} depth @returns {Tree} */
  const finished = depth => {
    let part = single(deeper(depth));
    for (;;) {
      if (take('!')) part = { kind: 'factorial', part };
      else if (take('%')) part = { kind: 'percent', part };
      else return part;
    }
  };
  /** @param {number} depth @returns {Tree} */
  const single = depth => {
    const token = now();
    if (!token) throw surprise();
    if (token.type === 'number') { at += 1; return { kind: 'number', value: read(token.text) }; }
    if (take('(')) {
      const part = sum(deeper(depth));
      if (!take(')')) { if (now()) throw surprise(); } // A missing bracket at the end is clear enough.
      return part;
    }
    if (take('√')) return { kind: 'call', name: 'sqrt', parts: [finished(deeper(depth))] };
    if (token.type !== 'name' || token.text === 'mod') throw surprise();
    at += 1;
    if (!Object.hasOwn(FUNCTIONS, token.text)) return { kind: 'name', name: token.text };
    /** @type {Tree[]} */
    const parts = [];
    if (take('(')) {
      do parts.push(sum(deeper(depth))); while (take(';') || take(','));
      if (!take(')') && now()) throw surprise();
    } else parts.push(raised(deeper(depth))); // sin 30
    const [least, most] = FUNCTIONS[token.text];
    if (parts.length < least || parts.length > most) throw new MathProblem(least === most ? t`“${token.text}” needs ${least === 1 ? t('one value') : t`${least} values, with “;” between them`}.` : t`“${token.text}” needs between ${least} and ${most} values, with “;” between them.`);
    return { kind: 'call', name: token.text, parts };
  };

  const tree = sum(0);
  if (now()) throw surprise();
  return { name, tree };
}
