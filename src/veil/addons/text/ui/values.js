/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What JSON, YAML, TOML and tables have in common: values. Numbers stay as they were written, because reading and
// writing them again would change long ones. Names are in a Map, so none of them can mean something to the browser.

import { t } from '../../kit/i18n.js';
import { formatJson, MAX_TEXT, TOO_LONG, TextProblem } from './convert.js';

/** A number as JSON would write it, or “inf”, “-inf” and “nan”. */
export class Num {
  /** @param {string} text */
  constructor(text) { this.text = text; }
}
/** A date or time. */
export class Stamp {
  /** @param {string} text */
  constructor(text) { this.text = text; }
}

/** @typedef {null | boolean | string | Num | Stamp | Value[] | Map<string, Value>} Value */
/** @typedef {Map<string, any>} Names in truth of values, but a type cannot contain itself this way */

export const DEEPEST = 100;
export const isEndless = (/** @type {Num} */ value) => !/\d/.test(value.text);
export const isStamp = (/** @type {string} */ text) => /^\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?:[Tt ](?:[01]\d|2[0-3]):[0-5]\d:(?:[0-5]\d|60)(?:\.\d{1,9})?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?$/.test(text) && realDate(text);
/** @param {string} text */
const realDate = text => { const [year, month, day] = text.slice(0, 10).split('-').map(Number); return day <= new Date(Date.UTC(2000 + (year % 400), month, 0)).getUTCDate(); };

/** Collects a result, and stops when it no longer fits. */
export function writer() {
  /** @type {string[]} */
  const parts = [];
  let size = 0;
  return {
    /** @param {string} part */
    put: part => { size += part.length; if (size > MAX_TEXT) throw new TextProblem(TOO_LONG); parts.push(part); },
    text: () => parts.join(''),
  };
}

/** Add something under a name, but never replace something quietly. @param {Map<string, any>} map @param {string} key @param {Value} value @param {string} [where] */
export function add(map, key, value, where = '') {
  if (map.has(key)) throw new TextProblem(t`The name “${key.slice(0, 60)}” is there twice.${where}`);
  map.set(key, value);
}

const PIECE = /[\s,:]*(?:([{}[\]])|("(?:[^"\\]|\\.)*")|([^\s,:{}[\]"]+))/y;

/** @param {string} text @returns {Value} */
export function readJson(text) {
  const checked = formatJson(text, ''); // This finds every mistake, and says in which line it is.
  PIECE.lastIndex = 0;
  const next = () => { const found = /** @type {RegExpExecArray} */ (PIECE.exec(checked)); return { sign: found[1], string: found[2], other: found[3] }; };
  /** @param {ReturnType<typeof next>} piece @param {number} depth @returns {Value} */
  const value = (piece, depth) => {
    if (depth > DEEPEST) throw new TextProblem(t('There are too many brackets inside each other.'));
    if (piece.string) return JSON.parse(piece.string);
    if (piece.other) return piece.other === 'null' ? null : piece.other === 'true' ? true : piece.other === 'false' ? false : new Num(piece.other);
    if (piece.sign === '[') {
      const list = [];
      for (let item = next(); item.sign !== ']'; item = next()) list.push(value(item, depth + 1));
      return list;
    }
    /** @type {Map<string, any>} */
    const map = new Map();
    for (let key = next(); key.sign !== '}'; key = next()) add(map, JSON.parse(key.string), value(next(), depth + 1));
    return map;
  };
  return value(next(), 0);
}

/** @param {Value} value @param {string} [indent] */
export function writeJson(value, indent = '  ') {
  const out = writer();
  /** @param {Value} item @param {string} margin */
  const write = (item, margin) => {
    const inside = margin + indent;
    const [open, close] = indent ? [`\n${inside}`, `\n${margin}`] : ['', ''];
    if (item instanceof Num) { if (isEndless(item)) throw new TextProblem(t`JSON has no way to write “${item.text}”.`); out.put(item.text); }
    else if (item instanceof Stamp) out.put(JSON.stringify(item.text));
    else if (Array.isArray(item)) {
      if (!item.length) { out.put('[]'); return; }
      item.forEach((part, index) => { out.put((index ? ',' : '[') + open); write(part, inside); });
      out.put(`${close}]`);
    } else if (item instanceof Map) {
      if (!item.size) { out.put('{}'); return; }
      let first = true;
      for (const [key, part] of item) { out.put(`${first ? '{' : ','}${open}${JSON.stringify(key)}:${indent && ' '}`); write(part, inside); first = false; }
      out.put(`${close}}`);
    } else out.put(JSON.stringify(item));
  };
  write(value, '');
  return out.text();
}
