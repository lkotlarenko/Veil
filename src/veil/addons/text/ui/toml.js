/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads and writes TOML 1.0.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { DEEPEST, isStamp, Num, Stamp, writer } from './values.js';

/** @typedef {import('./values.js').Value} Value */

const BARE = /[A-Za-z0-9_-]+/y;
const TIME = /^(?:[01]\d|2[0-3]):[0-5]\d:(?:[0-5]\d|60)(?:\.\d{1,9})?$/;
/** @type {Record<string, string>} */
const ESCAPES = { b: '\b', t: '\t', n: '\n', f: '\f', r: '\r', '"': '"', '\\': '\\' };

/** @param {string} text @returns {Value} */
export function readToml(text) {
  let at = 0;
  const fail = (/** @type {string} */ what) => new TextProblem(t`${what} Look at line ${text.slice(0, at).split('\n').length}.`);
  const space = () => { while (text[at] === ' ' || text[at] === '\t') at += 1; };
  const comment = () => {
    if (text[at] !== '#') return;
    const end = text.indexOf('\n', at);
    if (/[\0-\x08\x0b-\x1f\x7f]/.test(text.slice(at, end < 0 ? text.length : end))) throw fail(t('There is a character that is not allowed.'));
    at = end < 0 ? text.length : end;
  };
  /** Also over line breaks and comments. */
  const gap = () => { for (;;) { space(); comment(); if (text[at] !== '\n') return; at += 1; } };
  const lineEnd = () => { space(); comment(); if (at < text.length && text[at] !== '\n') throw fail(t('There is something after the value.')); at += 1; };

  const string = () => {
    const quote = text[at];
    const long = text.startsWith(quote.repeat(3), at);
    at += long ? 3 : 1;
    if (long && text[at] === '\n') at += 1;
    let result = '';
    for (;;) {
      const char = text[at];
      if (char === undefined || (char === '\n' && !long)) throw fail(t('A quote is not closed.'));
      if (char === quote) {
        if (!long) { at += 1; return result; }
        const run = /^(?:"+|'+)/.exec(text.slice(at, at + 6))?.[0].length || 0;
        if (run >= 3) { // Up to two quotes may be a part of the text.
          const more = Math.min(run, 5) - 3;
          at += 3 + more;
          return result + quote.repeat(more);
        }
      }
      if (char === '\\' && quote === '"') {
        const sign = text[at + 1];
        if (sign === 'u' || sign === 'U') {
          const size = sign === 'u' ? 4 : 8;
          const code = text.slice(at + 2, at + 2 + size);
          const value = parseInt(code, 16);
          if (!new RegExp(`^[0-9a-fA-F]{${size}}$`).test(code) || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff)) throw fail(t('A character after “\\u” is not complete.'));
          result += String.fromCodePoint(value);
          at += 2 + size;
        } else if (Object.hasOwn(ESCAPES, sign ?? '')) { result += ESCAPES[sign]; at += 2; }
        else {
          const rest = long ? /^\\[ \t]*\n\s*/.exec(text.slice(at, at + 10_000))?.[0] : '';
          if (!rest) throw fail(t('A “\\” must be written twice if you mean the sign itself.'));
          at += rest.length;
        }
        continue;
      }
      if (/[\0-\x08\x0b-\x1f\x7f]/.test(char)) throw fail(t('There is a character that is not allowed.'));
      result += char;
      at += 1;
    }
  };
  /** @returns {string[]} */
  const key = () => {
    const names = [];
    for (;;) {
      space();
      if (text[at] === '"' || text[at] === "'") {
        if (text.startsWith(text[at].repeat(3), at)) throw fail(t('A name cannot have three quotes.'));
        names.push(string());
      } else {
        BARE.lastIndex = at;
        const found = BARE.exec(text)?.[0];
        if (!found) throw fail(t('A name is missing, or it needs quotes.'));
        names.push(found);
        at += found.length;
      }
      space();
      if (text[at] !== '.') return names;
      at += 1;
    }
  };
  /** @param {string} word @returns {Value} */
  const plain = word => {
    if (word === 'true' || word === 'false') return word === 'true';
    if (/^[+-]?(?:inf|nan)$/.test(word)) return new Num(word.endsWith('nan') ? 'nan' : word.replace('+', ''));
    if (/^0x[0-9a-fA-F]+(?:_[0-9a-fA-F]+)*$|^0o[0-7]+(?:_[0-7]+)*$|^0b[01]+(?:_[01]+)*$/.test(word)) return new Num(BigInt(word.replace(/_/g, '')).toString());
    if (/^[+-]?(?:0|[1-9]\d*(?:_\d+)*)(?:\.\d+(?:_\d+)*)?(?:[eE][+-]?\d+(?:_\d+)*)?$/.test(word)) return new Num(word.replace(/_|^\+/g, ''));
    if (isStamp(word) || TIME.test(word)) return new Stamp(word);
    throw fail(word ? t`“${word.slice(0, 40)}” is no value. A text needs quotes.` : t('A value is missing.'));
  };
  /** Tables in one line can never be continued. @type {Set<Map<string, any>>} */
  const closed = new Set();
  /** Tables that came from names with dots. @type {Map<Map<string, any>, unknown>} */
  const dotted = new Map();
  /** @type {Set<Map<string, any>>} */
  const named = new Set();
  /** @type {Set<Value[]>} */
  const rows = new Set();

  /** @param {number} depth @returns {Value} */
  const value = depth => {
    if (depth > DEEPEST) throw fail(t('There are too many brackets inside each other.'));
    const char = text[at];
    if (char === '"' || char === "'") return string();
    if (char === '[') {
      const list = [];
      at += 1;
      for (gap(); text[at] !== ']'; gap()) {
        list.push(value(depth + 1));
        gap();
        if (text[at] === ',') at += 1; else if (text[at] !== ']') throw fail(t('A comma or “]” is missing.'));
      }
      at += 1;
      return list;
    }
    if (char === '{') {
      /** @type {Map<string, any>} */
      const map = new Map();
      at += 1;
      space();
      if (text[at] === '}') at += 1;
      else for (;;) {
        assign(map, depth + 1, map);
        space();
        if (text[at] === '}') { at += 1; break; }
        if (text[at] !== ',') throw fail(t('A comma or “}” is missing.'));
        at += 1;
      }
      close(map);
      return map;
    }
    // A date may have a space before the time.
    const word = /^\d{4}-\d\d-\d\d \d\d:[^\s,\]}#]*|^[^\s,\]}#]*/.exec(text.slice(at, at + 400))?.[0] || '';
    const found = plain(word);
    at += word.length;
    return found;
  };
  /** @param {Map<string, any>} map */
  const close = map => { closed.add(map); for (const item of map.values()) if (item instanceof Map) close(item); };
  /** @param {Map<string, any>} table @param {number} depth @param {unknown} owner names with dots can only continue what the same table began */
  const assign = (table, depth, owner) => {
    const names = key();
    if (text[at] !== '=') throw fail(t('A “=” is missing after the name.'));
    at += 1;
    space();
    const last = /** @type {string} */ (names.pop());
    let target = table;
    if (names.length > DEEPEST) throw fail(t('A name has too many dots.'));
    for (const name of names) {
      let next = target.get(name);
      if (next === undefined) { next = new Map(); dotted.set(next, owner); target.set(name, next); }
      if (!(next instanceof Map) || closed.has(next) || dotted.get(next) !== owner) throw fail(t`“${name.slice(0, 60)}” already has a value.`);
      target = next;
    }
    if (target.has(last)) throw fail(t`The name “${last.slice(0, 60)}” is there twice.`);
    target.set(last, value(depth));
  };

  /** @type {Map<string, any>} */
  const top = new Map();
  let table = top;
  if (text[0] === '\ufeff') at = 1;
  while (at < text.length) {
    gap();
    if (at >= text.length) break;
    if (text[at] !== '[') { assign(table, 0, table); lineEnd(); continue; }
    const list = text[at + 1] === '[';
    at += list ? 2 : 1;
    const names = key();
    if (!text.startsWith(list ? ']]' : ']', at)) throw fail(t('A “]” is missing.'));
    at += list ? 2 : 1;
    if (names.length > DEEPEST) throw fail(t('A name has too many dots.'));
    const last = /** @type {string} */ (names.pop());
    let target = top;
    for (const name of names) {
      let next = target.get(name);
      if (next === undefined) { next = new Map(); target.set(name, next); }
      if (Array.isArray(next) && rows.has(next)) next = next[next.length - 1];
      if (!(next instanceof Map) || closed.has(next)) throw fail(t`“${name.slice(0, 60)}” already has a value.`);
      target = next;
    }
    const old = target.get(last);
    if (list) {
      if (old !== undefined && !(Array.isArray(old) && rows.has(old))) throw fail(t`“${last.slice(0, 60)}” already has a value.`);
      table = new Map();
      if (old) old.push(table); else { const made = [table]; rows.add(made); target.set(last, made); }
    } else {
      if (old !== undefined && (!(old instanceof Map) || closed.has(old) || named.has(old) || dotted.has(old))) throw fail(t`“${last.slice(0, 60)}” is there twice.`);
      table = old || new Map();
      named.add(table);
      target.set(last, table);
    }
    lineEnd();
  }
  return top;
}

/** @param {string} text */
const quoted = text => JSON.stringify(text.replace(/[\ud800-\udfff]/gu, '\ufffd')).replace(/\x7f/g, '\\u007f');
/** @param {string} name */
const written = name => (/^[A-Za-z0-9_-]+$/.test(name) ? name : quoted(name));

/** @param {Value} value */
export function writeToml(value) {
  if (!(value instanceof Map)) throw new TextProblem(t('TOML needs a name for everything at the top. A list alone cannot be written.'));
  const out = writer();
  /** @param {Value} item @param {string} name @param {number} depth */
  const inline = (item, name, depth) => {
    if (depth > DEEPEST) throw new TextProblem(t('There are too many levels inside each other.'));
    if (item === null) throw new TextProblem(t`TOML has no way to write an empty value. “${name.slice(0, 60)}” has one.`);
    if (item instanceof Num) out.put(item.text); else if (item instanceof Stamp) out.put(item.text);
    else if (Array.isArray(item)) { out.put('['); item.forEach((part, index) => { if (index) out.put(', '); inline(part, name, depth + 1); }); out.put(']'); }
    else if (item instanceof Map) {
      if (!item.size) { out.put('{}'); return; }
      let sign = '{ ';
      for (const [key, part] of item) { out.put(`${sign}${written(key)} = `); inline(part, key, depth + 1); sign = ', '; }
      out.put(' }');
    } else out.put(typeof item === 'string' ? quoted(item) : String(item));
  };
  const isTables = (/** @type {Value} */ item) => Array.isArray(item) && item.length > 0 && item.every(part => part instanceof Map);
  let begun = false;
  /** @param {Map<string, any>} map @param {string} path */
  const table = (map, path) => {
    for (const [key, item] of map) if (!(item instanceof Map) && !isTables(item)) { out.put(`${written(key)} = `); inline(item, key, 0); out.put('\n'); begun = true; }
    for (const [key, item] of map) {
      const name = path + written(key);
      if (name.length > 20_000) throw new TextProblem(t('There are too many levels inside each other.'));
      for (const part of item instanceof Map ? [item] : isTables(item) ? item : []) {
        // A table that only holds other tables needs no line of its own.
        const needed = !(item instanceof Map) || !part.size || [...part.values()].some(inside => !(inside instanceof Map) && !isTables(inside));
        if (needed) { out.put(`${begun ? '\n' : ''}${item instanceof Map ? `[${name}]` : `[[${name}]]`}\n`); begun = true; }
        table(part, `${name}.`);
      }
    }
  };
  table(value, '');
  return out.text();
}
