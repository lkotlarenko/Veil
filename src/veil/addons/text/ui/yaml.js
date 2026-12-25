/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads and writes YAML 1.2, without the parts that make programs run something or make small files huge: tags,
// anchors and merging. Whatever this cannot read exactly, it refuses with the line in which it is.

import { t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { DEEPEST, isStamp, Num, Stamp, writer } from './values.js';

/** @typedef {import('./values.js').Value} Value */

/** @type {Record<string, string>} */
const ESCAPES = { 0: '\0', a: '\x07', b: '\b', t: '\t', '\t': '\t', n: '\n', v: '\v', f: '\f', r: '\r', e: '\x1b', ' ': ' ', '"': '"', '/': '/', '\\': '\\', N: '\x85', _: '\xa0', L: '\u2028', P: '\u2029' };
const BLOCK = /^([|>])(?:([1-9])([+-])?|([+-])([1-9])?)?[ \t]*(?:[ \t]#.*)?$/;
const EMPTY = /^[ \t]*(?:#.*)?$/;

/** What a word without quotes means. @param {string} word @returns {Value} */
function meaning(word) {
  if (word === '' || /^(?:~|null|Null|NULL)$/.test(word)) return null;
  if (/^(?:true|True|TRUE)$/.test(word)) return true;
  if (/^(?:false|False|FALSE)$/.test(word)) return false;
  if (/^[-+]?\d+$/.test(word)) return new Num(word.replace(/^\+/, '').replace(/^(-?)0+(?=\d)/, '$1'));
  if (/^0o[0-7]+$|^0x[0-9a-fA-F]+$/.test(word)) return new Num(BigInt(word).toString());
  const number = /^([-+]?)(\d*)(?:\.(\d*))?([eE][-+]?\d+)?$/.exec(word);
  if (number && (number[2] || number[3])) return new Num(`${number[1] === '-' ? '-' : ''}${number[2].replace(/^0+(?=\d)/, '') || '0'}${number[3] === undefined ? '' : `.${number[3] || '0'}`}${number[4] || ''}`);
  if (/^[-+]?\.(?:inf|Inf|INF)$/.test(word)) return new Num(word[0] === '-' ? '-inf' : 'inf');
  if (/^\.(?:nan|NaN|NAN)$/.test(word)) return new Num('nan');
  return isStamp(word) ? new Stamp(word) : word;
}

/** @param {string} text @returns {Value} */
export function readYaml(text) {
  const lines = (text[0] === '\ufeff' ? text.slice(1) : text).split('\n');
  let row = 0;
  let col = 0;
  const fail = (/** @type {string} */ what, line = row) => new TextProblem(t`${what} Look at line ${line + 1}.`);
  if (/[\0-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(text)) throw new TextProblem(t('This holds characters that YAML does not allow. “Hidden” can remove them.'));

  /** How far a line is moved in, or -1 if there is nothing in it. @param {number} at */
  const indentOf = at => {
    const line = lines[at];
    if (EMPTY.test(line)) return -1;
    const indent = /^ */.exec(line)?.[0].length || 0;
    if (line[indent] === '\t') throw fail(t('YAML needs spaces at the beginning of a line, not tabs.'), at);
    return indent;
  };
  const isMark = (/** @type {number} */ at) => /^(?:---|\.\.\.)(?:\s|$)/.test(lines[at]);
  /** Go to the next line with something in it. @returns {number} its indent, or -1 at the end */
  const next = () => {
    while (row < lines.length && !isMark(row)) { const indent = indentOf(row); if (indent >= 0) return indent; row += 1; }
    return -1;
  };
  /** @param {string} rest @param {number} [at] */
  const refuse = (rest, at = row) => {
    if (/^[&*]/.test(rest)) throw fail(t('Veil does not read links inside of YAML, which begin with “&” or “*”.'), at);
    if (rest[0] === '!') throw fail(t('Veil does not read types in YAML, which begin with “!”.'), at);
    if (/^[@`%]/.test(rest) || /^[?](?:\s|$)/.test(rest)) throw fail(t`A value cannot begin with “${rest[0]}”. Put it in quotes.`, at);
  };

  // --- Quotes and brackets: they may go on over several lines ---

  /** The parts of a text in quotes come together with a space, and empty lines are line breaks. @param {string} result */
  const fold = result => {
    let breaks = 0;
    for (;;) {
      row += 1;
      if (row >= lines.length || isMark(row)) throw fail(t('A quote or a bracket is not closed.'), Math.min(row, lines.length) - 1);
      if (lines[row].trim()) break;
      breaks += 1;
    }
    col = /^[ \t]*/.exec(lines[row])?.[0].length || 0;
    return result + (breaks ? '\n'.repeat(breaks) : ' ');
  };
  const quoted = () => {
    const quote = lines[row][col];
    let result = '';
    /** Up to here, spaces were written on purpose. */
    let fixed = 0;
    col += 1;
    for (;;) {
      const line = lines[row];
      if (col >= line.length) { result = fold(result.slice(0, fixed) + result.slice(fixed).replace(/[ \t]+$/, '')); fixed = result.length; continue; }
      const char = line[col];
      if (char === quote) {
        if (quote === "'" && line[col + 1] === "'") { result += "'"; col += 2; continue; }
        col += 1;
        return result;
      }
      if (char !== '\\' || quote === "'") { result += char; col += 1; continue; }
      if (col === line.length - 1) { // The line goes on without a space.
        result = fold(result).replace(/ $/, '');
        fixed = result.length;
        continue;
      }
      const sign = line[col + 1];
      const size = { x: 2, u: 4, U: 8 }[sign];
      if (size) {
        const code = line.slice(col + 2, col + 2 + size);
        const value = parseInt(code, 16);
        if (!/^[0-9a-fA-F]+$/.test(code) || code.length < size || value > 0x10ffff) throw fail(t('A character after a “\\” is not complete.'));
        result += String.fromCodePoint(value);
        col += 2 + size;
      } else if (Object.hasOwn(ESCAPES, sign)) { result += ESCAPES[sign]; col += 2; }
      else throw fail(t('A “\\” must be written twice if you mean the sign itself.'));
      fixed = result.length;
    }
  };
  /** Go to the next sign inside of brackets. */
  const gap = () => {
    for (;;) {
      const line = lines[row];
      while (line[col] === ' ' || line[col] === '\t') col += 1;
      if (col < line.length && !(line[col] === '#' && (col === 0 || /[ \t]/.test(line[col - 1])))) return line[col];
      row += 1;
      col = 0;
      if (row >= lines.length || isMark(row)) throw fail(t('A bracket is not closed.'), Math.min(row, lines.length) - 1);
    }
  };
  /** @param {number} depth @returns {{ value: Value, isText: boolean }} */
  const flow = depth => {
    if (depth > DEEPEST) throw fail(t('There are too many brackets inside each other.'));
    const char = gap();
    if (char === '"' || char === "'") return { value: quoted(), isText: true };
    if (char === '[' || char === '{') {
      const list = /** @type {Value[]} */ ([]);
      /** @type {Map<string, any>} */
      const map = new Map();
      col += 1;
      for (;;) {
        const sign = gap();
        if (sign === (char === '[' ? ']' : '}')) { col += 1; return { value: char === '[' ? list : map, isText: false }; }
        if (sign === ',') throw fail(t('There is a comma too many.'));
        const at = row;
        const { value, isText } = flow(depth + 1);
        const name = isText ? /** @type {string} */ (value) : word;
        const after = gap();
        if (after === ':' && (isText || /[\s,[\]{}]|^$/.test(lines[row][col + 1] ?? ''))) {
          if (value !== null && typeof value === 'object' && !(value instanceof Num) && !(value instanceof Stamp)) throw fail(t('A list cannot be a name here.'));
          if (row !== at && char === '[') throw fail(t('A name must be in the same line as its “:”.'));
          col += 1;
          const inside = gap();
          const item = inside === ',' || inside === ']' || inside === '}' ? null : flow(depth + 1).value;
          put(char === '[' ? (list[list.push(new Map()) - 1]) : map, name, item, isText);
        } else if (char === '[') list.push(value); else put(map, name, null, isText);
        const end = gap();
        if (end === ',') col += 1; else if (end !== (char === '[' ? ']' : '}')) throw fail(t`A comma or “${char === '[' ? ']' : '}'}” is missing.`);
      }
    }
    refuse(lines[row].slice(col));
    // A word goes on until a sign that ends it, also over the end of a line.
    let result = '';
    let breaks = 0;
    for (;;) {
      const line = lines[row];
      const from = col;
      while (col < line.length && !/[,[\]{}]/.test(line[col]) && !(line[col] === ':' && /[\s,[\]{}]|^$/.test(line[col + 1] ?? '')) && !(line[col] === '#' && /[ \t]/.test(line[col - 1] || ' '))) col += 1;
      result += (breaks ? '\n'.repeat(breaks) : result && ' ') + line.slice(from, col).trim();
      if (col < line.length) break;
      const at = row;
      const sign = gap();
      if (/[,[\]{}#:]/.test(sign)) break;
      if (lines.slice(at + 1, row).some(between => between.trim())) throw fail(t('A remark cannot be inside of a text.'));
      breaks = row - at - 1;
    }
    if (!result || /^[-?](?:\s|$)/.test(result)) throw fail(t('A value is missing.'));
    word = result;
    return { value: meaning(result), isText: false };
  };
  /** The last word as it was written, for names such as “1” or “true”. */
  let word = '';

  /** @param {any} map @param {string} key @param {Value} value @param {boolean} isQuoted */
  const put = (map, key, value, isQuoted) => {
    if (key === '<<' && !isQuoted) throw fail(t('Veil does not read YAML that merges with “<<”.'));
    if (map.has(key)) throw fail(t`The name “${key.slice(0, 60)}” is there twice.`);
    map.set(key, value);
  };

  // --- Lines ---

  /** After a value, only a remark may follow. */
  const lineEnd = () => {
    if (!/^(?:[ \t]+#.*|[ \t]*)$/.test(lines[row].slice(col))) throw fail(t('There is something after the value.'));
    row += 1;
    col = 0;
  };
  /** Where the name at the beginning of a text ends. @param {string} rest @param {boolean} [within] whether a text without quotes goes on here @returns {number} the place of the “:”, or -1 */
  const nameEnd = (rest, within = false) => {
    if (!within && (rest[0] === '"' || rest[0] === "'")) {
      const end = (rest[0] === '"' ? /^"(?:[^"\\]|\\.)*"[ \t]*/ : /^'(?:[^']|'')*'[ \t]*/).exec(rest)?.[0].length;
      return end && rest[end] === ':' && /^(?:\s|$)/.test(rest.slice(end + 1)) ? end : -1;
    }
    if (!within && /^[[{]/.test(rest)) return -1;
    for (let at = 0; at < rest.length; at += 1) {
      if (rest[at] === ':' && (at === rest.length - 1 || /[ \t]/.test(rest[at + 1]))) return at;
      if (rest[at] === '#' && at && /[ \t]/.test(rest[at - 1])) return -1;
    }
    return -1;
  };
  const isItem = (/** @type {string} */ rest) => /^-(?:[ \t]|$)/.test(rest);

  /** A text that keeps its lines. @param {RegExpExecArray} head @param {number} parent */
  const block = ([, style, size, sign, other, more], parent) => {
    const keep = sign || other || '';
    let indent = size || more ? Math.max(parent, 0) + Number(size || more) : 0;
    /** @type {string[]} */
    const all = [];
    for (row += 1; row < lines.length; row += 1) {
      const line = lines[row];
      const own = /^ */.exec(line)?.[0].length || 0;
      if (own === line.length && (!indent || own <= indent)) { all.push(''); continue; }
      if (!indent) {
        if (own <= parent) break;
        indent = own;
        if (!indent && isMark(row)) break;
      }
      if (own < indent || (indent === 0 && isMark(row))) break;
      if (line[own] === '\t' && own < indent) throw fail(t('YAML needs spaces at the beginning of a line, not tabs.'));
      all.push(line.slice(indent));
      indent ||= 0;
    }
    col = 0;
    let empty = 0;
    while (all.length && !all[all.length - 1]) { all.pop(); empty += 1; }
    const open = row >= lines.length && !empty; // The text ends without a line break.
    if (row >= lines.length && empty) empty -= 1; // Behind the last line break is no line.
    let result = '';
    if (style === '|') result = all.join('\n');
    else {
      let breaks = 0;
      let before = true; // Whether the line before was moved in further, so that its end stays.
      let first = true;
      for (const line of all) {
        if (!line) { breaks += 1; continue; }
        const inside = /^[ \t]/.test(line);
        result += first ? '\n'.repeat(breaks) : inside || before ? '\n'.repeat(breaks + 1) : breaks ? '\n'.repeat(breaks) : ' ';
        result += line;
        [breaks, before, first] = [0, inside, false];
      }
    }
    if (keep === '-') return result;
    if (keep === '+') return result + '\n'.repeat(empty + (all.length && !open ? 1 : 0));
    return all.length && !open ? `${result}\n` : result;
  };

  /** A value that begins in this line at ``col``. @param {number} parent the indent of what it belongs to @param {number} depth @returns {Value} */
  const inLine = (parent, depth) => {
    const line = lines[row];
    const rest = line.slice(col);
    refuse(rest);
    if (/^["'[{]/.test(rest)) { const { value } = flow(depth); lineEnd(); return value; }
    const head = BLOCK.exec(rest);
    if (head) return block(head, parent);
    if (/^[|>]/.test(rest)) throw fail(t('Veil does not understand what is behind “|” or “>”.'));
    if (/^[\]},]/.test(rest)) throw fail(t`A value cannot begin with “${rest[0]}”. Put it in quotes.`);
    // A text without quotes may go on in lines that are moved in further.
    let result = '';
    let breaks = 0;
    for (let first = true; ; first = false) {
      const part = (first ? rest : lines[row]).replace(/(^|[ \t])#.*$/, (all, before, at, whole) => (first && at === 0 && !before ? whole : '')).trim();
      const cut = part !== (first ? rest : lines[row]).trim();
      if (nameEnd(part, true) >= 0) throw fail(t('There are two names in one line, or a line is moved in too far.'));
      result += (breaks ? '\n'.repeat(breaks) : result && ' ') + part;
      breaks = 0;
      row += 1;
      if (cut) break;
      let ahead = row;
      while (ahead < lines.length && !lines[ahead].trim()) ahead += 1;
      if (ahead >= lines.length || isMark(ahead)) break;
      const indent = indentOf(ahead);
      if (indent <= parent) break;
      breaks = ahead - row;
      row = ahead;
    }
    if (breaks && !result) throw fail(t('A value is missing.'));
    col = 0;
    return meaning(result);
  };

  /** Everything that is moved in further than its parent. @param {number} parent @param {number} depth @returns {Value} */
  const node = (parent, depth) => {
    if (depth > DEEPEST) throw fail(t('There are too many levels inside each other.'));
    const indent = next();
    if (indent <= parent) return null;
    const rest = lines[row].slice(indent);
    if (isItem(rest)) return list(indent, depth);
    if (nameEnd(rest) >= 0) return map(indent, depth);
    col = indent;
    return inLine(parent, depth);
  };
  /** @param {number} indent @param {number} depth */
  const list = (indent, depth) => {
    /** @type {Value[]} */
    const all = [];
    for (let now = next(); now === indent && isItem(lines[row].slice(indent)); now = next()) {
      const rest = lines[row].slice(indent + 1);
      if (EMPTY.test(rest)) { row += 1; all.push(node(indent, depth + 1)); continue; }
      const start = indent + 1 + (/^[ \t]*/.exec(rest)?.[0].length || 0);
      const content = lines[row].slice(start);
      if (isItem(content) || nameEnd(content) >= 0) {
        if (/\t/.test(rest.slice(0, start - indent - 1))) throw fail(t('YAML needs spaces after the “-”, not tabs.'));
        lines[row] = ' '.repeat(start) + content; // Now it looks like something that begins in its own line.
        all.push(node(indent, depth + 1));
      } else { col = start; all.push(inLine(indent, depth + 1)); }
    }
    return all;
  };
  /** @param {number} indent @param {number} depth */
  const map = (indent, depth) => {
    /** @type {Map<string, any>} */
    const all = new Map();
    for (let now = next(); now === indent; now = next()) {
      const rest = lines[row].slice(indent);
      const end = nameEnd(rest);
      refuse(rest);
      if (end < 0 || isItem(rest)) throw fail(isItem(rest) ? t('A list and names cannot be mixed.') : t('A “:” with a space is missing after the name.'));
      if (/^[:,\]}]/.test(rest)) throw fail(t('A name is missing.'));
      let key = rest.slice(0, end).trim();
      if (/^["']/.test(rest)) { col = indent; key = quoted(); }
      const at = row;
      const after = rest.slice(end + 1);
      const keep = (/** @type {Value} */ value) => { const now = row; row = at; put(all, key, value, /^["']/.test(rest)); row = now; }; // A problem is where the name is.
      if (EMPTY.test(after)) {
        row += 1;
        const inside = next();
        // A list may be as far left as the name it belongs to.
        const value = inside === indent && isItem(lines[row].slice(indent)) ? list(indent, depth + 1) : node(indent, depth + 1);
        keep(value);
      } else {
        col = indent + end + 1 + (/^[ \t]*/.exec(after)?.[0].length || 0);
        if (isItem(lines[row].slice(col))) throw fail(t('A list must begin in a line of its own.'));
        const value = inLine(indent, depth + 1);
        keep(value);
      }
    }
    return all;
  };

  // --- The whole text ---

  while (row < lines.length && (EMPTY.test(lines[row]) || /^%YAML /.test(lines[row]))) row += 1;
  if (row < lines.length && lines[row][0] === '%') throw fail(t('Veil does not know this instruction.'));
  if (row < lines.length && /^---(?:\s|$)/.test(lines[row])) {
    lines[row] = `   ${lines[row].slice(3)}`;
    if (EMPTY.test(lines[row])) row += 1;
    else if (nameEnd(lines[row].trim()) >= 0) throw fail(t('Names must begin in a line of their own.'));
  }
  if (next() < 0) throw new TextProblem(t('There is no YAML yet.'));
  const value = node(-1, 0);
  if (next() >= 0) throw fail(t('This line does not belong to what is above. Check how far it is moved in.'));
  if (row < lines.length) {
    const end = /^\.\.\.\s*(?:#.*)?$/.test(lines[row]);
    if (end) row += 1;
    while (row < lines.length && EMPTY.test(lines[row])) row += 1;
    if (row < lines.length) throw fail(t('There is a second document. Veil reads one at a time.'));
  }
  return value;
}

/** Whether a text needs no quotes, also for older programs, for which “no” is a value. @param {string} text */
const isPlain = text => /^[\p{L}_/](?:[\p{L}\p{N} _./()+%@&=?!*,'-]|:(?=[^\s]))*$/u.test(text) && !text.endsWith(' ') && !/^(?:y|n|yes|no|on|off|true|false|null)$/i.test(text) && meaning(text) === text;
/** @param {string} text */
const scalar = text => (isPlain(text) ? text : JSON.stringify(text).replace(/[\x7f-\x9f\u2028\u2029\ufeff]/g, char => `\\u${char.charCodeAt(0).toString(16).padStart(4, '0')}`));
/** Whether a text can be written with its lines. @param {string} text */
const isBlock = text => /^[^\s]/.test(text) && /\n[^\n]/.test(text) && !/[\0-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff\ud800-\udfff]/u.test(text) && !/[ \t](?:\n|$)/.test(text);

/** @param {Value} value */
export function writeYaml(value) {
  const out = writer();
  /** What comes after “name:” or “-”. @param {Value} item @param {number} level @param {boolean} inList */
  const write = (item, level, inList) => {
    const margin = '  '.repeat(level);
    if (Array.isArray(item) && item.length) {
      item.forEach((part, index) => { out.put(index || !inList ? `${level || index ? '\n' : ''}${margin}-` : ' -'); write(part, level + 1, true); });
    } else if (item instanceof Map && item.size) {
      let first = true;
      for (const [key, part] of item) { out.put(first && inList ? ' ' : `${level || !first ? '\n' : ''}${margin}`); out.put(`${scalar(key)}:`); write(part, level + 1, false); first = false; }
    } else if (typeof item === 'string' && isBlock(item)) {
      const end = /\n*$/.exec(item)?.[0].length || 0;
      out.put(`${level ? ' ' : ''}|${end === 0 ? '-' : end === 1 ? '' : '+'}`);
      const inside = '  '.repeat(Math.max(level, 1));
      out.put((end ? item.slice(0, -1) : item).split('\n').map(line => (line ? `\n${inside}${line}` : '\n')).join(''));
    } else {
      out.put(level ? ' ' : '');
      out.put(item === null ? 'null' : item instanceof Num ? item.text.replace(/^(-?)(inf|nan)$/, '$1.$2') : item instanceof Stamp ? item.text : Array.isArray(item) ? '[]' : item instanceof Map ? '{}' : typeof item === 'string' ? scalar(item) : String(item));
    }
  };
  write(value, 0, false);
  return `${out.text()}\n`;
}
