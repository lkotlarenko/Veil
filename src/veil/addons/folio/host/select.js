/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Finds elements with CSS selectors, the way jsoup and SwiftSoup do: extensions are written for those.

import { attribute, classes, data, isElement, ownText, position, siblings, wholeText, textOf } from './dom.js';

/**
 * @typedef {import('./dom.js').Element} Element
 * @typedef {(element: Element, root: Element | null) => boolean} Test
 * @typedef {{ tests: Test[], joint: string }[]} Chain ``joint`` is what stands before a part
 */

const NAME = /^(?:[\w\u0080-\uffff-]|\\.)+/;
const MAX_QUERY = 10_000;

/** @param {string} text */
const plain = text => text.replace(/\\(.)/g, '$1');
/** @param {string} text */
const tidy = text => text.replace(/\s+/g, ' ').trim().toLowerCase();
/** @param {string} text */
const unquoted = text => { const inner = text.trim(); return /^(["']).*\1$/s.test(inner) && inner.length > 1 ? inner.slice(1, -1) : inner; };
/** Patterns are written for Java. @param {string} text */
const pattern = text => { const loose = /^\(\?([a-z]+)\)/.exec(text); return new RegExp(loose ? text.slice(loose[0].length) : text, loose?.[1].includes('i') ? 'iu' : 'u'); };

class Query {
  /** @param {string} text */
  constructor(text) { this.rest = text; }

  /** @param {RegExp} expression */
  take(expression) { const found = expression.exec(this.rest); if (found) this.rest = this.rest.slice(found[0].length); return found?.[0]; }

  name() { const found = this.take(NAME); if (!found) throw new Error('A name is missing.'); return plain(found); }

  /** What stands between two brackets, which may contain others. @param {string} open @param {string} close */
  inner(open, close) {
    let depth = 0;
    let quote = '';
    for (let at = 0; at < this.rest.length; at += 1) {
      const letter = this.rest[at];
      if (letter === '\\') at += 1;
      else if (quote) { if (letter === quote) quote = ''; } else if ((letter === '"' || letter === "'") && this.rest.indexOf(letter, at + 1) > 0) quote = letter;
      else if (letter === open) depth += 1;
      else if (letter === close && !(depth -= 1)) { const found = this.rest.slice(1, at); this.rest = this.rest.slice(at + 1); return found; }
    }
    throw new Error('A bracket is missing.');
  }
}

/** @param {string} text @returns {(place: number) => boolean} */
function nth(text) {
  const rule = text.replace(/\s+/g, '').toLowerCase();
  if (rule === 'odd') return place => place % 2 === 1;
  if (rule === 'even') return place => place % 2 === 0;
  const found = /^([+-]?\d*)n([+-]\d+)?$/.exec(rule);
  if (!found) { const only = Number.parseInt(rule, 10); if (Number.isNaN(only)) throw new Error('A number is missing.'); return place => place === only; }
  const step = /^[+-]?$/.test(found[1]) ? Number(`${found[1]}1`) : Number(found[1]);
  const start = Number(found[2] || 0);
  return place => (step === 0 ? place === start : (place - start) % step === 0 && (place - start) / step >= 0);
}

/** @param {string} inside @returns {Test} */
function attributeTest(inside) {
  const found = /^\s*(\^?(?:[^=!^$*~\s\\]|\\.)*)\s*(?:([!^$*~]?=)(.*))?$/s.exec(inside);
  if (!found || !found[1]) throw new Error('An attribute is missing.');
  const name = plain(found[1]).toLowerCase();
  const [, , how] = found;
  if (!how) {
    if (name === '*') return element => element.attrs.length > 0;
    if (name.startsWith('^')) return element => element.attrs.some(item => item.name.startsWith(name.slice(1)));
    return element => attribute(element, name) !== null;
  }
  if (how === '~=') { const expression = pattern(unquoted(found[3])); return element => { const value = attribute(element, name); return value !== null && expression.test(value); }; }
  const wanted = plain(unquoted(found[3])).trim().toLowerCase();
  /** @param {(value: string) => boolean} test @returns {Test} */
  const compare = test => element => { const value = attribute(element, name); return value !== null && test(value.toLowerCase()); };
  switch (how) {
    case '=': return compare(value => value.trim() === wanted);
    case '!=': return element => attribute(element, name)?.trim().toLowerCase() !== wanted;
    case '^=': return compare(value => value.startsWith(wanted));
    case '$=': return compare(value => value.endsWith(wanted));
    default: return compare(value => value.includes(wanted));
  }
}

/** @type {Record<string, (inside: string) => Test>} */
const WITH_INSIDE = {
  has: inside => { const chains = compile(inside); return element => { let found = false; walk(element, item => { found ||= item !== element && chains.some(chain => fits(item, chain, element)); return !found; }); return found; }; },
  not: inside => { const chains = compile(inside); return (element, root) => !chains.some(chain => fits(element, chain, root)); },
  is: inside => { const chains = compile(inside); return (element, root) => chains.some(chain => fits(element, chain, root)); },
  contains: inside => { const wanted = tidy(plain(unquoted(inside))); return element => textOf(element).toLowerCase().includes(wanted); },
  containsown: inside => { const wanted = tidy(plain(unquoted(inside))); return element => ownText(element).toLowerCase().includes(wanted); },
  containsdata: inside => { const wanted = plain(unquoted(inside)).toLowerCase(); return element => data(element).toLowerCase().includes(wanted); },
  containswholetext: inside => { const wanted = plain(unquoted(inside)); return element => wholeText(element).includes(wanted); },
  matches: inside => { const wanted = pattern(inside); return element => wanted.test(textOf(element)); },
  matchesown: inside => { const wanted = pattern(inside); return element => wanted.test(ownText(element)); },
  matcheswholetext: inside => { const wanted = pattern(inside); return element => wanted.test(wholeText(element)); },
  eq: inside => { const wanted = Number.parseInt(inside, 10); return element => position(element) === wanted; },
  lt: inside => { const wanted = Number.parseInt(inside, 10); return element => position(element) < wanted; },
  gt: inside => { const wanted = Number.parseInt(inside, 10); return element => position(element) > wanted; },
  'nth-child': inside => { const test = nth(inside); return element => test(position(element) + 1); },
  'nth-last-child': inside => { const test = nth(inside); return element => test(siblings(element).length - position(element)); },
  'nth-of-type': inside => { const test = nth(inside); return element => test(alike(element).indexOf(element) + 1); },
  'nth-last-of-type': inside => { const test = nth(inside); return element => { const found = alike(element); return test(found.length - found.indexOf(element)); }; },
};
/** @param {Element} element */
const alike = element => siblings(element).filter(item => item.tagName === element.tagName);
/** @type {Record<string, Test>} */
const ALONE = {
  'first-child': element => position(element) === 0,
  'last-child': element => position(element) === siblings(element).length - 1,
  'only-child': element => siblings(element).length === 1,
  'first-of-type': element => alike(element)[0] === element,
  'last-of-type': element => alike(element).at(-1) === element,
  'only-of-type': element => alike(element).length === 1,
  empty: element => element.childNodes.every(node => node.nodeName === '#comment' || (node.nodeName === '#text' && !(/** @type {any} */ (node).value.trim()))),
  root: element => element.parentNode?.nodeName === '#document',
};

/** @param {Query} query @returns {Test[]} */
function part(query) {
  /** @type {Test[]} */
  const tests = [];
  for (;;) {
    if (query.take(/^#/)) { const id = query.name(); tests.push(element => attribute(element, 'id') === id); } else if (query.take(/^\./)) { const name = query.name().toLowerCase(); tests.push(element => classes(element).some(item => item.toLowerCase() === name)); } else if (query.rest.startsWith('[')) tests.push(attributeTest(query.inner('[', ']')));
    else if (query.take(/^::?/)) {
      const name = query.name().toLowerCase();
      if (query.rest.startsWith('(')) { const make = WITH_INSIDE[name]; if (!Object.hasOwn(WITH_INSIDE, name)) throw new Error(`:${name}() is not known.`); tests.push(make(query.inner('(', ')'))); } else if (Object.hasOwn(ALONE, name)) tests.push(ALONE[name]);
      else throw new Error(`:${name} is not known.`);
    } else if (query.take(/^\*\|/)) { const name = query.name().toLowerCase(); tests.push(element => element.tagName.toLowerCase() === name || element.tagName.toLowerCase().endsWith(`:${name}`)); } else if (query.take(/^\*/)) tests.push(() => true);
    else if (!tests.length && NAME.test(query.rest)) { let name = query.name().toLowerCase(); if (query.take(/^\|/)) name += `:${query.name().toLowerCase()}`; tests.push(element => element.tagName.toLowerCase() === name); } else break;
  }
  if (!tests.length) throw new Error('This selector is not understood.');
  return tests;
}

/** @param {string} text @returns {Chain[]} */
export function compile(text) {
  if (text.length > MAX_QUERY) throw new Error('This selector is too long.');
  const query = new Query(text.trim());
  /** @type {Chain[]} */
  const chains = [];
  do {
    /** @type {Chain} */
    const chain = [];
    query.take(/^\s+/);
    let joint = query.take(/^[>+~]\s*/)?.trim() || '';
    do { chain.push({ tests: part(query), joint }); joint = query.take(/^\s*[>+~]\s*|^\s+(?![,\s]|$)/) ?? ','; joint = joint.trim() || (joint === ',' ? ',' : ' '); } while (joint !== ',');
    chains.push(chain);
  } while (query.take(/^\s*,/));
  if (query.rest.trim()) throw new Error('This selector is not understood.');
  return chains;
}

/** @param {Element} element @param {Chain} chain @param {Element | null} root @param {number} [at] @returns {boolean} */
function fits(element, chain, root, at = chain.length - 1) {
  const { tests, joint } = chain[at];
  if (!tests.every(test => test(element, root))) return false;
  if (!joint) return true;
  const parent = element.parentNode;
  if (at === 0) return joint === '>' ? parent === root : false; // Relative to where the search began.
  if (element === root) return false; // Nothing above that place counts.
  if (joint === '>') return isElement(parent) && fits(parent, chain, root, at - 1);
  if (joint === ' ') { for (let item = parent; isElement(item); item = item === root ? null : item.parentNode) if (fits(item, chain, root, at - 1)) return true; return false; }
  const before = siblings(element).slice(0, position(element));
  return joint === '+' ? before.length > 0 && fits(/** @type {Element} */ (before.at(-1)), chain, root, at - 1) : before.some(item => fits(item, chain, root, at - 1));
}

/** Visit an element and everything in it, in order, until ``visit`` says no. @param {any} start @param {(element: Element) => boolean} visit */
function walk(start, visit) {
  const open = [start];
  while (open.length) {
    const node = open.pop();
    if (isElement(node) && !visit(node)) return;
    const { childNodes } = node;
    for (let at = childNodes.length - 1; at >= 0; at -= 1) if ('childNodes' in childNodes[at]) open.push(childNodes[at]);
  }
}

/** @param {any} root an element or a document @param {Chain[]} chains @param {boolean} [first] @returns {Element[]} */
export function select(root, chains, first = false) {
  /** @type {Element[]} */
  const found = [];
  walk(root, element => { if (chains.some(chain => fits(element, chain, root))) found.push(element); return !(first && found.length); });
  return found;
}
