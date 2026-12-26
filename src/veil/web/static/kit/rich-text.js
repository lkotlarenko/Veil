/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows formatted texts, such as books and documents. They come as the plain pieces of core/text/blocks.py. This only
// creates elements of a fixed list and never reads a text as HTML, so nothing in a book can run, load anything or
// change the page.

import { h } from './dom.js';
import { t } from './i18n.js';
import { webAddress } from './markdown.js';

/**
 * @typedef {string | { x?: string, b?: 1, i?: 1, u?: 1, s?: 1, sup?: 1, sub?: 1, code?: 1, sc?: 1, c?: string, m?: string, href?: string, to?: [number, string], ruby?: string, br?: 1, img?: string, alt?: string, w?: number, h?: number }} Run
 * @typedef {{ b: Block[], on?: number, h?: number, cs?: number, rs?: number }} Holder
 * @typedef {{ t: string, r?: Run[], n?: number, k?: string, start?: number, items?: Holder[], b?: Block[], rows?: Holder[][], x?: string, src?: string, alt?: string, w?: number, h?: number, al?: string, ids?: string[] }} Block
 * ``picture`` returns the address of a picture. ``link`` leads to another place in the same text: ``address`` is what the browser shows for it.
 * @typedef {{ picture?: (key: string) => string, link?: { address: (to: [number, string]) => string, open: (to: [number, string]) => void }, top?: number }} Options
 */

const COLOURS = new Set(['red', 'orange', 'yellow', 'green', 'teal', 'blue', 'purple', 'pink', 'gray']);
const PAINTS = new Set(['yellow', 'green', 'blue', 'pink', 'purple']);
const ALIGNED = new Set(['left', 'center', 'right', 'justify']);
/** @type {[keyof Exclude<Run, string>, 'strong' | 'em' | 'u' | 's' | 'sup' | 'sub' | 'code'][]} */
const LOOKS = [['b', 'strong'], ['i', 'em'], ['u', 'u'], ['s', 's'], ['sup', 'sup'], ['sub', 'sub'], ['code', 'code']];
const DEEP = 16;

/** Keep the room for a picture until it is there, so that nothing jumps. @param {string} source @param {{ alt?: string, w?: number, h?: number }} about @param {string} className */
const image = (source, { alt, w, h: height }, className) => h('img', { class: className, src: source, alt: alt || '', width: w || undefined, height: height || undefined, decoding: 'async', draggable: false, on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).classList.add('rt-lost') } });

/** @param {Run} run @param {Options} options @returns {Node} */
function runOf(run, options) {
  if (typeof run === 'string') return document.createTextNode(run);
  if (run.br) return h('br');
  if (run.img) return image(options.picture?.(run.img) || '', run, 'rt-small');
  /** @type {Node} */
  let node = document.createTextNode(run.x || '');
  if (run.ruby) node = h('ruby', {}, node, h('rt', {}, run.ruby));
  for (const [look, tag] of LOOKS) if (run[look]) node = h(tag, {}, node);
  if (run.sc) node = h('span', { class: 'rt-capitals' }, node);
  if (run.c && COLOURS.has(run.c)) node = h('span', { class: `rt-colour-${run.c}` }, node);
  if (run.m && PAINTS.has(run.m)) node = h('mark', { class: `rt-paint-${run.m}` }, node);
  const { to, href } = run;
  if (to && options.link) {
    const { link } = options;
    return h('a', { href: link.address(to), on: { click: (/** @type {Event} */ event) => { event.preventDefault(); link.open(to); } } }, node);
  }
  const address = href ? /^mailto:[^\s<>"']+$/i.test(href) ? href : webAddress(href) : '';
  return address ? h('a', { href: address, target: '_blank', rel: 'noopener noreferrer' }, node) : node;
}

/** @param {Block[]} blocks @param {Options} options @param {number} depth @returns {HTMLElement[]} */
function blocksOf(blocks, options, depth) {
  if (depth > DEEP) return [];
  /** @param {Holder} holder */
  const inside = holder => {
    // One paragraph alone in a cell or an item needs no space around it.
    const parts = blocksOf(holder.b, options, depth + 1);
    parts.forEach((part, index) => { if (holder.b[index].t === 'p') part.classList.add('rt-close'); });
    return parts;
  };
  return blocks.map(block => {
    const element = blockOf(block);
    if (block.al && ALIGNED.has(block.al)) element.classList.add(`rt-${block.al}`);
    if (block.ids) element.dataset.names = JSON.stringify(block.ids);
    return element;
  });

  /** @param {Block} block @returns {HTMLElement} */
  function blockOf(block) {
    const runs = () => (block.r || []).map(run => runOf(run, options));
    switch (block.t) {
      case 'h': {
        const level = Math.min(6, Math.max(1, Number(block.n) || 1));
        return h(/** @type {'h2'} */ (`h${Math.min(6, level + (options.top ?? 2) - 1)}`), { class: `rt-title rt-title-${level}` }, runs());
      }
      case 'list': {
        const items = (block.items || []).map(item => h('li', {}, block.k === 'check' && h('input', { type: 'checkbox', class: 'rt-box', checked: !!item.on, disabled: true, 'aria-label': item.on ? t('Done') : t('Not done') }), inside(item)));
        return block.k === 'ol' ? h('ol', { start: Number(block.start) || 1 }, items) : h('ul', { class: block.k === 'check' ? 'rt-checks' : '' }, items);
      }
      case 'quote': return h('blockquote', {}, blocksOf(block.b || [], options, depth + 1));
      case 'note': return h('aside', { class: 'rt-note' }, blocksOf(block.b || [], options, depth + 1));
      case 'table': return h('div', { class: 'rt-table', tabIndex: 0, role: 'group', 'aria-label': t('Table') }, h('table', {}, h('tbody', {}, (block.rows || []).map(row => h('tr', {}, row.map(cell => h(cell.h ? 'th' : 'td', { colSpan: cell.cs || 1, rowSpan: cell.rs || 1 }, inside(cell))))))));
      case 'pre': return h('pre', {}, block.x || '');
      case 'img': return h('figure', { class: 'rt-picture' }, image(options.picture?.(block.src || '') || '', block, ''));
      case 'hr': return h('hr');
      case 'page': return h('div', { class: 'rt-page' });
      default: return h('p', {}, runs());
    }
  }
}

/** The elements for some blocks. @param {Block[]} blocks @param {Options} [options] @returns {HTMLElement[]} */
export const richText = (blocks, options = {}) => blocksOf(blocks, options, 0);

/** The element with a name of its own to which links lead. @param {Element} root @param {string} name @returns {HTMLElement | null} */
export function named(root, name) {
  for (const element of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll('[data-names]'))) if (JSON.parse(element.dataset.names || '[]').includes(name)) return element;
  return null;
}
