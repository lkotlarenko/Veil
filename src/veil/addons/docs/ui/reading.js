/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Between the page and the text: reads what a browser made of the page back into blocks, and finds places in it.
// It understands more than Veil draws, because browsers change a page in their own ways while somebody writes.

import { joined } from './model.js';

/** @typedef {import('./model.js').Block} Block @typedef {import('./model.js').Run} Run @typedef {import('./model.js').Holder} Holder */

const LEAVES = 'p, h1, h2, h3, h4, h5, h6, pre, figure, hr, .rt-page';
/** @type {Record<string, string>} */
const MARKS = { B: 'b', STRONG: 'b', I: 'i', EM: 'i', U: 'u', INS: 'u', S: 's', STRIKE: 's', DEL: 's', SUP: 'sup', SUB: 'sub', CODE: 'code' };
const INNER = new Set([...Object.keys(MARKS), 'A', 'SPAN', 'MARK', 'FONT', 'BR', 'LABEL', 'BDI']);
const ALIGN = /\brt-(center|right|justify)\b/;

/** The elements of all leaves, in the order of the text. @param {ParentNode} root @returns {HTMLElement[]} */
export const leafElements = root => /** @type {HTMLElement[]} */ ([...root.querySelectorAll(LEAVES)]);

/** @param {Node} node @param {Record<string, any>} look @param {Run[]} runs */
function readRuns(node, look, runs) {
  for (const child of node.childNodes) {
    if (child instanceof Text) { if (child.data) runs.push({ ...look, x: child.data.replace(/\u00a0/g, ' ') }); continue; }
    if (!(child instanceof HTMLElement)) continue;
    if (child.tagName === 'BR') { runs.push({ br: 1 }); continue; }
    if (child.tagName === 'INPUT') continue;
    const next = { ...look };
    const mark = MARKS[child.tagName];
    if (mark) next[mark] = 1;
    const colour = /\brt-colour-(\w+)/.exec(child.className);
    const paint = /\brt-paint-(\w+)/.exec(child.className);
    if (colour) [, next.c] = colour;
    if (paint) [, next.m] = paint;
    if (child.classList.contains('rt-capitals')) next.sc = 1;
    if (child instanceof HTMLAnchorElement) next.href = child.getAttribute('href') || '';
    readRuns(child, next, runs);
  }
}

/** The runs of an element. A break at its end only keeps the line open. @param {Node} element @returns {Run[]} */
export function runsOf(element) {
  /** @type {Run[]} */
  const runs = [];
  readRuns(element, {}, runs);
  const last = runs.at(-1);
  if (typeof last === 'object' && last.br) runs.pop();
  return joined(runs);
}

/** @param {HTMLElement} element @returns {Block[]} */
export function readBlock(element) {
  const { tagName } = element;
  const al = ALIGN.exec(element.className)?.[1];
  const about = al ? { al } : {};
  if (/^H[1-6]$/.test(tagName)) return [{ t: 'h', n: Number(/\brt-title-([1-6])\b/.exec(element.className)?.[1] || Math.max(1, Number(tagName[1]) - 1)), r: runsOf(element), ...about }];
  switch (tagName) {
    case 'P': return [{ t: 'p', r: runsOf(element), ...about }];
    case 'PRE': return [{ t: 'pre', x: runsOf(element).map(run => (typeof run === 'string' ? run : run.br ? '\n' : run.x || '')).join('') }];
    case 'HR': return [{ t: 'hr' }];
    case 'FIGURE': return element.dataset.block ? [JSON.parse(element.dataset.block)] : [];
    case 'BLOCKQUOTE': return [{ t: 'quote', b: readBlocks(element) }];
    case 'ASIDE': return [{ t: 'note', b: readBlocks(element) }];
    case 'UL':
    case 'OL': {
      const k = tagName === 'OL' ? 'ol' : element.classList.contains('rt-checks') ? 'check' : 'ul';
      const start = element instanceof HTMLOListElement && element.start > 1 ? { start: element.start } : {};
      const items = [...element.children].map(item => {
        const box = item.querySelector(':scope > .rt-box');
        return /** @type {Holder} */ ({ b: readBlocks(/** @type {HTMLElement} */ (item)), ...(box instanceof HTMLInputElement && box.checked && { on: 1 }) });
      });
      return items.length ? [{ t: 'list', k, items, ...start }] : [];
    }
    default:
  }
  if (element.classList.contains('rt-page')) return [{ t: 'page' }];
  const table = element instanceof HTMLTableElement ? element : element.querySelector(':scope > table');
  if (table instanceof HTMLTableElement) {
    const rows = [...table.rows].map(row => [...row.cells].map(cell => ({ b: readBlocks(cell), ...(cell.tagName === 'TH' && { h: 1 }), ...(cell.colSpan > 1 && { cs: cell.colSpan }), ...(cell.rowSpan > 1 && { rs: cell.rowSpan }) }))).filter(row => row.length);
    return rows.length ? [{ t: 'table', rows }] : [];
  }
  return readBlocks(element);
}

/** @param {HTMLElement} holder @returns {Block[]} */
export function readBlocks(holder) {
  /** @type {Block[]} */
  const blocks = [];
  /** @type {Node[]} */
  let loose = []; // Text that a browser put next to the paragraphs.
  const end = () => {
    if (!loose.length) return;
    const box = document.createElement('p');
    box.append(...loose.map(node => node.cloneNode(true)));
    loose = [];
    const r = runsOf(box);
    if (r.length) blocks.push({ t: 'p', r });
  };
  for (const node of holder.childNodes) {
    if (node instanceof HTMLInputElement) continue;
    if (node instanceof Text || (node instanceof HTMLElement && INNER.has(node.tagName))) { loose.push(node); continue; }
    end();
    if (node instanceof HTMLElement) blocks.push(...readBlock(node));
  }
  end();
  return blocks;
}

/** Which letter of a leaf a place on the page is. @param {HTMLElement} leaf @param {Node} node @param {number} offset */
export function letterAt(leaf, node, offset) {
  if (leaf.matches('figure, hr, .rt-page')) return node === leaf || leaf.contains(node) ? Math.min(1, offset) : 0;
  const range = document.createRange();
  range.selectNodeContents(leaf);
  try { range.setEnd(node, offset); } catch { return 0; }
  const before = range.cloneContents();
  return (before.textContent || '').length + before.querySelectorAll('br').length;
}

/** Where a letter of a leaf is on the page. @param {HTMLElement} leaf @param {number} at @returns {[Node, number]} */
export function pointOf(leaf, at) {
  if (leaf.matches('figure, hr, .rt-page')) { const parent = /** @type {HTMLElement} */ (leaf.parentElement); return [parent, [...parent.childNodes].indexOf(leaf) + Math.min(1, at)]; }
  const walker = document.createTreeWalker(leaf, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let left = at;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node instanceof Text) { if (left <= node.length) return [node, left]; left -= node.length; } else if (node instanceof HTMLBRElement) {
      const parent = /** @type {Node} */ (node.parentNode);
      const index = [...parent.childNodes].indexOf(node);
      if (left === 0) return [parent, index];
      left -= 1;
      if (left === 0 && !(node.nextSibling instanceof Text)) return [parent, index + 1];
    }
  }
  return [leaf, leaf.childNodes.length];
}
