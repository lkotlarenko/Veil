/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Turns Markdown, HTML and plain text into each other. HTML is read in a document of its own, in which nothing runs or
// loads. What comes out is written new from a fixed list of elements, so nothing else can be in it.

import { LOCALE, t } from '../../kit/i18n.js';
import { TextProblem } from './convert.js';
import { writer } from './values.js';

const MOST = 400_000; // Characters. The browser itself reads this, so it cannot be stopped.
const DEEPEST = 200;
const DEEP = t('There are too many elements inside each other.');
const GONE = new Set('script style noscript template iframe object embed svg math canvas audio video head title select textarea button frame frameset'.split(' '));
/** Elements that people may leave open, or that never have an end. */
const LOOSE = new Set('p li dt dd tr td th thead tbody tfoot option optgroup br hr img input meta link area base col colgroup embed source track wbr rp rt caption body html head'.split(' '));
const MOST_OPEN = 2000;
const HEADINGS = /^h[1-6]$/;
const BLOCKS = new Set('address article aside blockquote body dd details div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section summary table ul center'.split(' '));
/** Elements that stay in clean HTML, and what they are called there. @type {Record<string, string>} */
const KEPT = { p: 'p', blockquote: 'blockquote', ul: 'ul', ol: 'ol', li: 'li', pre: 'pre', code: 'code', kbd: 'code', samp: 'code', strong: 'strong', b: 'strong', em: 'em', i: 'em', s: 'del', strike: 'del', del: 'del', a: 'a', h1: 'h1', h2: 'h2', h3: 'h3', h4: 'h4', h5: 'h5', h6: 'h6', sub: 'sub', sup: 'sup', table: 'table', thead: 'thead', tbody: 'tbody', tr: 'tr', th: 'th', td: 'td' };

/** @param {string} text @returns {Element} */
export function readHtml(text) {
  if (text.length > MOST) throw new TextProblem(t`This works with up to ${MOST.toLocaleString(LOCALE)} characters.`);
  // Browsers need very long for thousands of elements inside each other, so this counts them before.
  let open = 0;
  for (const [, end, name] of text.matchAll(/<(\/?)([a-z][a-z0-9]{0,20})/gi)) if (!LOOSE.has(name.toLowerCase())) open = Math.max(0, open + (end ? -1 : 1));
  if (open > MOST_OPEN) throw new TextProblem(DEEP);
  return new DOMParser().parseFromString(text, 'text/html').body;
}
/** @param {string} text */
const escaped = text => text.replace(/[&<>"]/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[char] || '&quot;');
/** Only addresses that lead to a website or write an e-mail. @param {Element} element */
function target(element) {
  const text = (element.getAttribute('href') || '').trim();
  if (/^mailto:[^\s<>"'()]{3,300}$/i.test(text)) return text;
  try { const url = new URL(text); return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : ''; } catch { return ''; }
}
const nameOf = (/** @type {Node} */ node) => (node instanceof Element || node.nodeType === 1 ? /** @type {Element} */ (node).localName : '');
const isBlock = (/** @type {Node} */ node) => BLOCKS.has(nameOf(node));
/** @param {number} depth */
const check = depth => { if (depth > DEEPEST) throw new TextProblem(DEEP); };
/** @param {Element} box */
const boxSign = box => (box.hasAttribute('checked') || /** @type {HTMLInputElement} */ (box).checked ? '\u2611 ' : '\u2610 ');
const isBox = (/** @type {Node} */ node) => nameOf(node) === 'input' && /** @type {Element} */ (node).getAttribute('type') === 'checkbox';

/** @param {Element} root */
export function toHtml(root) {
  const out = writer();
  let fresh = true; // Spaces at the beginning of a line mean nothing.
  const put = (/** @type {string} */ text) => { if (text) { out.put(text); fresh = text.endsWith('\n'); } };
  /** @param {Node} node @param {number} depth @param {boolean} exact whether spaces count */
  const write = (node, depth, exact) => {
    check(depth);
    if (node.nodeType === 3) { const text = node.textContent || ''; put(escaped(exact ? text : fresh ? text.replace(/\s+/g, ' ').trimStart() : text.replace(/\s+/g, ' '))); return; }
    const name = nameOf(node);
    if (!name || GONE.has(name)) return;
    if (name === 'br') { put('<br>'); return; }
    if (name === 'hr') { put('<hr>\n'); return; }
    if (name === 'img') { put(escaped(/** @type {Element} */ (node).getAttribute('alt') || '')); return; }
    if (isBox(node)) { put(boxSign(/** @type {Element} */ (node))); return; }
    const element = /** @type {Element} */ (node);
    // A box without a meaning becomes a paragraph if there is only text in it.
    const loose = !KEPT[name] && isBlock(node) && ![...element.childNodes].some(isBlock) && !!element.textContent?.trim();
    const tag = KEPT[name] || (loose && name !== 'body' ? 'p' : '');
    const link = tag === 'a' ? target(element) : '';
    if (tag && (tag !== 'a' || link)) put(`<${tag}${link && ` href="${escaped(link)}"`}${tag === 'ol' && /^\d{1,6}$/.test(element.getAttribute('start') || '') ? ` start="${element.getAttribute('start')}"` : ''}>`);
    const many = ['ul', 'ol', 'table', 'thead', 'tbody', 'tr'].includes(name); // Between their parts, spaces mean nothing.
    if (['ul', 'ol', 'table', 'thead', 'tbody', 'blockquote'].includes(name)) put('\n');
    for (const child of element.childNodes) if (!many || child.nodeType !== 3 || child.textContent?.trim()) write(child, depth + 1, exact || name === 'pre');
    if (tag && (tag !== 'a' || link)) put(`</${tag}>${isBlock(node) || ['tr', 'thead', 'tbody'].includes(name) ? '\n' : ''}`);
  };
  write(root, 0, false);
  return `${out.text().trim()}\n`;
}

/** @param {string} text */
const signs = text => text.replace(/[\\`*_[\]<]/g, '\\$&').replace(/~~/g, '\\~~');
/** What would mean something at the beginning of a line. @param {string} text */
const begun = text => text.replace(/^(\s*)([-+>#]|\d{1,9}[.)])(?=\s|$)/, (_, space, sign) => space + (sign.length > 1 ? `${sign.slice(0, -1)}\\${sign.slice(-1)}` : `\\${sign}`)).replace(/^(={3,}|-{3,}|#{2,6}(?=\s))/, '\\$1');

/** @param {Element} root @param {boolean} plain without the signs of Markdown */
export function toMarkdown(root, plain = false) {
  /** @param {Node} node @param {number} depth @returns {string} */
  const inline = (node, depth) => {
    check(depth);
    if (node.nodeType === 3) { const text = (node.textContent || '').replace(/\s+/g, ' '); return plain ? text : signs(text); }
    const name = nameOf(node);
    if (!name || GONE.has(name)) return '';
    const element = /** @type {Element} */ (node);
    if (name === 'br') return '\n';
    if (name === 'img') return plain ? element.getAttribute('alt') || '' : signs(element.getAttribute('alt') || '');
    if (isBox(node)) return plain ? boxSign(element) : `[${boxSign(element) === '\u2611 ' ? 'x' : ' '}] `;
    if (!plain && ['code', 'kbd', 'samp'].includes(name)) {
      const text = (element.textContent || '').replace(/\s+/g, ' ');
      if (!text.trim()) return text;
      const fence = '`'.repeat(Math.max(0, ...[...text.matchAll(/`+/g)].map(([run]) => run.length)) + 1);
      return fence + (/^`|`$/.test(text) ? ` ${text} ` : text) + fence;
    }
    const text = [...node.childNodes].map(child => inline(child, depth + 1)).join('');
    const inside = text.trim();
    if (!inside) return text;
    // The signs must touch the words, so spaces go outside.
    const around = (/** @type {string} */ sign) => text.replace(inside, () => `${sign}${inside}${sign}`);
    if (name === 'a') { const link = target(element); return !link || inside === link || inside === signs(link) ? (link && !plain ? link : text) : plain ? `${text} (${link})` : text.replace(inside, () => `[${inside}](${link.replace(/[()]/g, encodeURIComponent).replace(/\(/g, '%28').replace(/\)/g, '%29')})`); }
    if (plain) return text;
    if (name === 'strong' || name === 'b') return around('**');
    if (name === 'em' || name === 'i') return around('*');
    if (['s', 'strike', 'del'].includes(name)) return around('~~');
    return text;
  };
  /** @param {string} text */
  const paragraph = text => text.replace(/ {2,}/g, ' ').split('\n').map(line => (plain ? line.trim() : begun(line.trim()))).join(plain ? '\n' : '  \n').trim();
  /** @param {Element} element @param {number} depth @returns {string[]} */
  const blocks = (element, depth) => {
    check(depth);
    /** @type {string[]} */
    const all = [];
    let row = '';
    const end = () => { const text = paragraph(row); if (text) all.push(text); row = ''; };
    for (const node of element.childNodes) {
      const name = nameOf(node);
      if (!isBlock(node)) { row += [...node.childNodes].some(isBlock) && !GONE.has(name) ? (end(), all.push(...blocks(/** @type {Element} */ (node), depth + 1)), '') : inline(node, depth); continue; }
      end();
      const child = /** @type {Element} */ (node);
      if (HEADINGS.test(name)) { const text = inline(child, depth).replace(/\s+/g, ' ').trim(); if (text) all.push(plain ? text : `${'#'.repeat(Number(name[1]))} ${text}`); }
      else if (name === 'hr') { if (!plain) all.push('---'); }
      else if (name === 'pre') {
        const text = (child.textContent || '').replace(/\n$/, '');
        const fence = '`'.repeat(Math.max(3, ...[...text.matchAll(/`+/g)].map(([run]) => run.length + 1)));
        const language = /\blanguage-([\w+#-]{1,30})/.exec(child.querySelector('code')?.className || child.className)?.[1] || '';
        all.push(plain ? text : `${fence}${language}\n${text}\n${fence}`);
      } else if (name === 'ul' || name === 'ol') {
        const first = /^\d{1,6}$/.test(child.getAttribute('start') || '') ? Number(child.getAttribute('start')) : 1;
        const items = [...child.children].filter(item => !GONE.has(item.localName)).map((item, index) => {
          const sign = name === 'ol' ? `${first + index}. ` : plain ? '\u2022 ' : '- ';
          const parts = item.localName === 'li' ? blocks(item, depth + 1) : blocks(/** @type {any} */ ({ childNodes: [item] }), depth + 1);
          // Lists inside of a list follow without an empty line.
          return sign + parts.reduce((text, part) => `${text}${text && (/^(?:[-\u2022]|\d+\.) /.test(part) ? '\n' : '\n\n')}${part}`, '').replace(/\n(?=[^\n])/g, `\n${' '.repeat(sign.length)}`);
        });
        if (items.length) all.push(items.join('\n'));
      } else if (name === 'blockquote') { const text = blocks(child, depth + 1).join('\n\n'); if (text) all.push(plain ? text : text.replace(/^/gm, '> ').replace(/ +$/gm, '')); }
      else if (name === 'table') {
        const rows = [...child.querySelectorAll('tr')].filter(item => item.closest('table') === child).map(item => [...item.children].map(cell => inline(cell, depth + 1).replace(/\s+/g, ' ').trim()));
        const width = Math.max(0, ...rows.map(cells => cells.length));
        if (width && plain) all.push(rows.map(cells => cells.join('\t')).join('\n'));
        else if (width) {
          const line = (/** @type {string[]} */ cells) => `| ${Array.from({ length: width }, (_, at) => (cells[at] || '').replace(/\|/g, '\\|')).join(' | ')} |`;
          all.push([line(rows[0]), `|${' --- |'.repeat(width)}`, ...rows.slice(1).map(line)].join('\n'));
        }
      } else all.push(...blocks(child, depth + 1));
    }
    end();
    return all;
  };
  const out = writer();
  out.put(`${blocks(root, 0).join('\n\n')}\n`);
  return out.text();
}
