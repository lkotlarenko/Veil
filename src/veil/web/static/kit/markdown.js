/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows Markdown. It only creates elements of a fixed list and never reads a text as HTML, so nothing that
// somebody writes can run, load anything or change the page. Pictures of websites become links, because loading them tells a server
// who reads. Only the page itself can show its own pictures and sounds, which are written as ![Name](image:id) and
// ![Name](sound:id).

import { button, h } from './dom.js';
import { t } from './i18n.js';

/**
 * ``check`` gets the line of a box and whether it is ticked now. Without it, boxes cannot be changed.
 * ``copy`` adds a button to every piece of code.
 * ``picture`` and ``sound`` return what to show for the picture or the sound with an id.
 * @typedef {{ check?: (line: number, done: boolean) => void, copy?: (text: string) => void, picture?: (id: string, name: string) => Child, sound?: (id: string, name: string) => Child, top?: number }} Options
 *   ``top`` is the level of the largest heading. It is 3 usually, because the page and what is shown have titles above it.
 * @typedef {import('./dom.js').Child} Child
 */

const MOST = 400_000; // Characters. The rest is shown as it is.
const DEEP = 8; // How far lists, quotes and emphasis can lie in each other.
const LONG_LINE = 20_000; // Signs in longer lines have no meaning.
const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*))?$/;
const RULE = /^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$/;
const ITEM = /^( {0,3})([-*+]|\d{1,9}[.)])(?:([ \t]+)(.*))?$/;
const BOX = /^\[([ xX])\](?:[ \t]+(.*))?$/;
const QUOTE = /^ {0,3}> ?(.*)$/;
const ADDRESS = /^https?:\/\/[^\s<>"'`]{1,2000}/i;
const WORD = /[\p{L}\p{N}]/u;
const OWN = /^(image|sound):([0-9a-f]{32})$/;

/** Return an address only if it leads to a website. @param {string} text */
export function webAddress(text) {
  try {
    const url = new URL(text.trim());
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : '';
  } catch { return ''; }
}

/** A link that opens outside of Veil. The other side does not learn where it came from. @param {string} address @param {...Child} content */
export const webLink = (address, ...content) => h('a', { href: address, target: '_blank', rel: 'noopener noreferrer' }, ...content);

/** Where an address at the start of a text ends. Signs of the sentence around it do not belong to it. @param {string} text */
function addressAt(text) {
  let found = ADDRESS.exec(text)?.[0] || '';
  for (;;) {
    const last = found.at(-1) || '';
    if ('.,;:!?*_~'.includes(last) && last) found = found.slice(0, -1);
    else if (last === ')' && found.split('(').length < found.split(')').length) found = found.slice(0, -1);
    else return webAddress(found) ? found : '';
  }
}

/** A text in which addresses can be opened. @param {string} text @returns {Child[]} */
export function linked(text) {
  /** @type {Child[]} */
  const parts = [];
  let start = 0;
  for (const { index } of text.matchAll(/https?:\/\//gi)) {
    if (index < start) continue;
    const address = addressAt(text.slice(index, index + 2100));
    if (!address) continue;
    parts.push(text.slice(start, index), webLink(webAddress(address), address));
    start = index + address.length;
  }
  return [...parts, text.slice(start)];
}

/** The signs of one line. Every search for an end goes through the line once at most. @param {string} text @param {Options} [options] @param {number} [depth] @returns {Child[]} */
function inline(text, options = {}, depth = 0) {
  if (depth > DEEP || text.length > LONG_LINE) return linked(text);
  /** @type {Child[]} */
  const parts = [];
  /** Signs without an end. Looking for them again would find nothing either. @type {Set<string>} */
  const open = new Set();
  let plain = '';
  let at = 0;
  const flush = () => { if (plain) parts.push(plain); plain = ''; };
  /** @param {string} sign @param {number} from */
  const end = (sign, from) => {
    if (open.has(sign)) return -1;
    const found = text.indexOf(sign, from);
    if (found < 0) open.add(sign);
    return found;
  };
  /** @param {Child} part @param {number} next */
  const take = (part, next) => { flush(); parts.push(part); at = next; };
  while (at < text.length) {
    const sign = text[at];
    if (sign === '\\' && /[!-/:-@[-`{-~]/.test(text[at + 1] || '')) { plain += text[at + 1]; at += 2; continue; }
    if (sign === '`') {
      const ticks = /^`+/.exec(text.slice(at, at + 40))?.[0] || '`';
      const close = end(ticks, at + ticks.length);
      if (close > 0) { take(h('code', {}, text.slice(at + ticks.length, close).replace(/^ (.*[^ ].*) $/, '$1')), close + ticks.length); continue; }
      plain += ticks;
      at += ticks.length;
      continue;
    }
    if (sign === '[' || (sign === '!' && text[at + 1] === '[')) {
      const from = at + (sign === '!' ? 2 : 1);
      const middle = end('](', from);
      const close = middle > 0 ? end(')', middle) : -1;
      const address = close > 0 && middle - from < 1000 && close - middle < 2100 ? webAddress(text.slice(middle + 2, close).trim().split(/\s/)[0]) : '';
      const name = text.slice(from, middle);
      const own = sign === '!' && close > 0 && middle - from < 1000 ? OWN.exec(text.slice(middle + 2, close)) : null;
      const show = own && (own[1] === 'image' ? options.picture : options.sound);
      if (show && !name.includes('[')) { take(show(own[2], name.trim()), close + 1); continue; }
      if (address && !name.includes('[')) { take(webLink(address, ...(name.trim() ? marks(name, options, depth + 1) : [address])), close + 1); continue; }
    }
    if (sign === 'h' || sign === 'H') {
      const address = WORD.test(text[at - 1] || '') ? '' : addressAt(text.slice(at, at + 2100));
      if (address) { take(webLink(webAddress(address), address), at + address.length); continue; }
    }
    if ('*_~'.includes(sign)) {
      const three = sign !== '~' && text.startsWith(sign.repeat(3), at);
      const two = !three && text[at + 1] === sign;
      const mark = sign.repeat(three ? 3 : two ? 2 : 1);
      const inside = text[at + mark.length] || ' ';
      const starts = !/\s/.test(inside) && inside !== sign && (sign !== '_' || !WORD.test(text[at - 1] || ''));
      let close = starts && (two || sign !== '~') ? end(mark, at + mark.length + 1) : -1;
      // An underline inside of a word, or a space before the end, ends nothing.
      if (close > 0 && (/\s/.test(text[close - 1]) || (sign === '_' && WORD.test(text[close + mark.length] || '')) || (mark.length === 1 && text[close + 1] === sign && text[close + 2] !== sign))) close = -1;
      if (close > 0) {
        const inner = inline(text.slice(at + mark.length, close), options, depth + 1);
        take(three ? h('strong', {}, h('em', {}, inner)) : h(sign === '~' ? 's' : two ? 'strong' : 'em', {}, inner), close + mark.length);
        continue;
      }
      plain += mark;
      at += mark.length;
      continue;
    }
    plain += sign;
    at += 1;
  }
  flush();
  return parts;
}

/** The name of a link can be bold, but has no links of its own. @param {string} text @param {Options} options @param {number} depth @returns {Child[]} */
const marks = (text, options, depth) => (/https?:/i.test(text) ? [text] : inline(text, options, depth));

/** @typedef {{ text: string, line: number }} Line */

/** @param {string} text */
const cells = text => text.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim());

/** @param {Line[]} lines @param {number} depth @param {Options} options @returns {Child[]} */
function blocks(lines, depth, options) {
  /** @type {Child[]} */
  const made = [];
  let at = 0;
  const text = (/** @type {number} */ index) => lines[index]?.text ?? '';
  while (at < lines.length) {
    const line = text(at);
    if (!line.trim()) { at += 1; continue; }
    const fence = FENCE.exec(line);
    if (fence) {
      let last = at + 1;
      while (last < lines.length && !(text(last).trim().startsWith(fence[1]) && !text(last).trim().replaceAll(fence[1][0], ''))) last += 1;
      made.push(code(lines.slice(at + 1, last).map(item => item.text).join('\n'), options));
      at = last + 1;
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      const level = /** @type {'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6'} */ (`h${Math.min(6, heading[1].length + (options.top ?? 3) - 1)}`);
      made.push(h(level, {}, inline((heading[2] || '').replace(/(?:^|[ \t])#+[ \t]*$/, '').trim(), options)));
      at += 1;
      continue;
    }
    if (RULE.test(line)) { made.push(h('hr')); at += 1; continue; }
    if (depth < DEEP && QUOTE.test(line)) {
      /** @type {Line[]} */
      const inside = [];
      for (; at < lines.length && text(at).trim(); at += 1) inside.push({ text: QUOTE.exec(text(at))?.[1] ?? text(at), line: lines[at].line });
      made.push(h('blockquote', {}, blocks(inside, depth + 1, options)));
      continue;
    }
    if (depth < DEEP && ITEM.test(line)) { at = list(lines, at, depth, options, made); continue; }
    if (line.includes('|') && /^[\s|:-]*-[\s|:-]*$/.test(text(at + 1)) && text(at + 1).includes('|') && cells(line).length === cells(text(at + 1)).length) {
      const head = cells(line);
      const rows = [];
      for (at += 2; at < lines.length && text(at).includes('|'); at += 1) rows.push(cells(text(at)).slice(0, head.length));
      made.push(h('div', { class: 'md-table', tabIndex: 0, role: 'group', 'aria-label': t('Table') }, h('table', {}, h('thead', {}, h('tr', {}, head.map(cell => h('th', { scope: 'col' }, inline(cell, options))))),
        h('tbody', {}, rows.map(row => h('tr', {}, head.map((_, index) => h('td', {}, inline(row[index] || '', options)))))))));
      continue;
    }
    const paragraph = [line.trim()];
    for (at += 1; at < lines.length && text(at).trim() && ![FENCE, HEADING, RULE, QUOTE, ITEM].some(sign => sign.test(text(at))); at += 1) paragraph.push(text(at).trim());
    // A new line of the note is a new line here. That is what people expect who do not know Markdown.
    made.push(h('p', {}, paragraph.flatMap((item, index) => [index > 0 && h('br'), ...inline(item, options)])));
  }
  return made;
}

/** @param {string} text @param {Options} options */
function code(text, { copy }) {
  return h('div', { class: 'md-code' }, h('pre', { tabIndex: 0 }, h('code', {}, text)), copy && button({ label: t('Copy code'), icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => copy(text) }));
}

/** @param {Line[]} lines @param {number} at @param {number} depth @param {Options} options @param {Child[]} made @returns {number} the line after the list */
function list(lines, at, depth, options, made) {
  const first = /** @type {RegExpExecArray} */ (ITEM.exec(lines[at].text));
  const numbered = /\d/.test(first[2]);
  /** @type {HTMLLIElement[]} */
  const items = [];
  while (at < lines.length) {
    const found = ITEM.exec(lines[at].text);
    if (!found || /\d/.test(found[2]) !== numbered || RULE.test(lines[at].text)) break;
    const room = found[1].length + found[2].length + Math.min(4, found[3]?.length || 1);
    const { line } = lines[at];
    const box = BOX.exec(found[4] || '');
    const own = box ? box[2] || '' : found[4] || '';
    /** @type {Line[]} */
    const inside = [];
    for (at += 1; at < lines.length; at += 1) {
      const next = lines[at].text;
      const space = next.length - next.trimStart().length;
      if (!next.trim()) {
        const after = lines[at + 1]?.text || '';
        if (after.length - after.trimStart().length < 2) break;
      } else if (space < Math.min(2, room)) break;
      inside.push({ text: next.slice(Math.min(space, room)), line: lines[at].line });
    }
    items.push(h('li', { class: box ? 'md-task' : '' }, box ? task(own, line, box[1] !== ' ', options) : inline(own, options), inside.length > 0 && blocks(inside, depth + 1, options)));
    while (at < lines.length && !lines[at].text.trim() && ITEM.test(lines[at + 1]?.text || '')) at += 1;
  }
  made.push(numbered ? h('ol', { start: Number.parseInt(first[2], 10) }, items) : h('ul', {}, items));
  return at;
}

/** @param {string} text @param {number} line @param {boolean} checked @param {Options} options */
function task(text, line, checked, options) {
  const { check } = options;
  const input = h('input', { type: 'checkbox', class: 'check', checked, disabled: !check, data: { line }, on: { change: () => check?.(line, input.checked) } });
  // Links in the text stay links, because they are not inside of the label.
  return h('div', { class: 'md-check' }, input, h('span', { on: { click: (/** @type {Event} */ event) => { if (check && !(/** @type {Element} */ (event.target).closest('a'))) input.click(); } } }, inline(text, options)));
}

/** Show a text with the signs of Markdown. @param {string} text @param {Options} [options] @returns {HTMLElement} */
export function markdown(text, options = {}) {
  const start = text.slice(0, MOST);
  const lines = start.replace(/\r\n?/g, '\n').split('\n').map((item, line) => ({ text: item.replace(/^\t+/, tabs => '    '.repeat(tabs.length)), line }));
  const element = h('div', { class: 'markdown' }, blocks(lines, 0, options), text.length > MOST && h('pre', {}, text.slice(MOST)));
  for (const input of /** @type {NodeListOf<HTMLInputElement>} */ (element.querySelectorAll('.md-check input'))) input.setAttribute('aria-label', input.nextElementSibling?.textContent || t('Without a text'));
  return element;
}

/** Tick or untick the box in a line of the text. @param {string} text @param {number} line @param {boolean} done */
export function setCheck(text, line, done) {
  const lines = text.split('\n');
  if (lines[line] !== undefined) lines[line] = lines[line].replace(/^([\s>]*(?:[-*+]|\d{1,9}[.)])[ \t]+\[)[ xX](\])/, `$1${done ? 'x' : ' '}$2`);
  return lines.join('\n');
}

/** The text without the signs of Markdown. @param {string} text */
export function plainText(text) {
  return text.replace(/\r\n?/g, '\n').split('\n').filter(line => !FENCE.test(line)).map(line => line
    .replace(HEADING, '$2').replace(QUOTE, '$1').replace(/^(\s*)[-*+][ \t]+\[[xX]\]/, '$1☑').replace(/^(\s*)[-*+][ \t]+\[ \]/, '$1☐').replace(/^(\s*)[-*+][ \t]+/, '$1• ')
    .replace(/!\[([^[\]]{0,1000})\]\((?:image|sound):[0-9a-f]{32}\)/g, '$1').replace(/!?\[([^[\]]{0,1000})\]\((\S{1,2000}?)\)/g, '$1 ($2)').replace(/(\*\*|__|~~)(?=\S)(.{1,2000}?)\1/g, '$2')).join('\n');
}
