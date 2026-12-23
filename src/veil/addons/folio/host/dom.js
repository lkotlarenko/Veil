/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Web pages as extensions see them. parse5 reads the page, and the rest works like jsoup and SwiftSoup.

import { parse as parsePage, parseFragment, serialize, serializeOuter } from './parse5.js';

/**
 * @typedef {{ nodeName: string, childNodes: Node[], parentNode: Element | null, base?: string }} Document
 * @typedef {{ nodeName: string, tagName: string, attrs: { name: string, value: string }[], childNodes: Node[], parentNode: any, content?: any }} Element
 * @typedef {{ nodeName: string, value?: string, data?: string, parentNode: any }} Leaf
 * @typedef {Element | Leaf} Node
 */

const BLOCKS = new Set(('html head body frameset script noscript style meta link title frame noframes section nav aside hgroup header footer p h1 h2 h3 h4 h5 h6 ul ol pre div'
  + ' blockquote hr address figure figcaption form fieldset ins del dl dt dd li table caption thead tfoot tbody colgroup col tr th td video audio canvas details menu plaintext'
  + ' template article main svg math center').split(' '));
const RAW = new Set(['script', 'style']);

/** @param {any} node @returns {node is Element} */
export const isElement = node => !!node && 'tagName' in node;
/** @param {any} node */
export const isRaw = node => node.nodeName === '#text' && RAW.has(node.parentNode?.tagName);

/** The parts of a template are its children, as in jsoup. @param {any} root */
function open(root) {
  const nodes = [root];
  while (nodes.length) {
    const node = nodes.pop();
    if (node.content) { node.childNodes = node.content.childNodes; for (const child of node.childNodes) child.parentNode = node; }
    if (node.childNodes) nodes.push(...node.childNodes);
  }
  return root;
}

/** @param {string} html @param {string} base @returns {any} */
export function parse(html, base) {
  const page = open(parsePage(html, { scriptingEnabled: false }));
  page.base = base;
  return page;
}

/** A page whose body is ``html``. @param {string} html @param {string} base */
export function parseBody(html, base) {
  const page = parse('', base);
  const body = page.childNodes[0].childNodes[1];
  insert(body, html, 0);
  return page;
}

/** @param {Element} element @param {string} html @param {number} at */
export function insert(element, html, at) {
  const context = { ...element, childNodes: [], parentNode: null };
  const nodes = open(parseFragment(/** @type {any} */ (context), html, { scriptingEnabled: false })).childNodes;
  for (const node of nodes) node.parentNode = element;
  element.childNodes.splice(at, 0, ...nodes);
}

/** @param {any} node @returns {any} */
function pageOf(node) { let top = node; while (top.parentNode) top = top.parentNode; return top; }

/** The address against which others in this page are read. @param {any} node */
export function baseOf(node) {
  const page = pageOf(node);
  if (page.found === undefined) {
    page.found = page.base || '';
    const open_ = [...page.childNodes];
    while (open_.length) {
      const item = open_.shift();
      if (item.tagName === 'body') break;
      if (item.tagName === 'base') { const link = item.attrs.find((/** @type {any} */ entry) => entry.name === 'href'); if (link) { page.found = complete(link.value, page.base || '') || page.found; break; } }
      if (item.childNodes) open_.unshift(...item.childNodes);
    }
  }
  return page.found;
}

/** @param {string} address @param {string} base */
export function complete(address, base) {
  try { return (base ? new URL(address, base) : new URL(address)).href; } catch { return ''; }
}

/** @param {Element} element @param {string} name @returns {string | null} */
export function attribute(element, name) {
  const lower = name.toLowerCase();
  if (lower.startsWith('abs:')) { const value = attribute(element, lower.slice(4)); return value === null ? null : complete(value, baseOf(element)) || null; }
  return element.attrs.find(item => item.name.toLowerCase() === lower)?.value ?? null;
}

/** @param {Element} element @param {string} name @param {string | null} value */
export function setAttribute(element, name, value) {
  const lower = name.toLowerCase();
  const known = element.attrs.find(item => item.name.toLowerCase() === lower);
  if (value === null) element.attrs = element.attrs.filter(item => item !== known);
  else if (known) known.value = value;
  else element.attrs.push({ name: lower, value });
}

/** @param {Element} element */
export const classes = element => (attribute(element, 'class') || '').split(/\s+/).filter(Boolean);

/** @param {any} element @returns {Element[]} */
export const elements = element => element.childNodes.filter(isElement);
/** All elements next to an element, and itself. @param {any} element @returns {Element[]} */
export const siblings = element => (element.parentNode ? elements(element.parentNode) : [element]);
/** @param {Element} element */
export const position = element => siblings(element).indexOf(element);

// --- Texts ---

/** @param {any} start @param {boolean} tidy whether to join spaces */
export function textOf(start, tidy = true) {
  let found = '';
  const space = () => { if (found && !/\s$/.test(found)) found += ' '; };
  /** @param {any} node */
  const visit = node => {
    if (node.nodeName === '#text') {
      if (isRaw(node)) return;
      if (tidy && !['pre', 'textarea'].includes(node.parentNode?.tagName)) { const text = node.value.replace(/[\s\u00a0]+/g, ' '); found += /\s$/.test(found) || !found ? text.replace(/^ /, '') : text; } else found += node.value;
      return;
    }
    if (!node.childNodes) return;
    const block = node.tagName === 'br' || BLOCKS.has(node.tagName);
    if (block) space();
    node.childNodes.forEach(visit);
    if (block) space();
  };
  visit(start);
  return tidy ? found.trim() : found;
}

/** @param {any} element */
export const ownText = element => element.childNodes.map((/** @type {any} */ node) => (node.nodeName === '#text' && !isRaw(node) ? node.value : node.tagName === 'br' ? ' ' : '')).join('').replace(/[\s\u00a0]+/g, ' ').trim();
/** @param {any} node @returns {string} */
export const wholeText = node => (node.nodeName === '#text' ? (isRaw(node) ? '' : node.value) : (node.childNodes || []).map(wholeText).join(''));
/** What stands in scripts, styles and comments. @param {any} node @returns {string} */
export const data = node => (node.nodeName === '#comment' ? node.data : isRaw(node) ? node.value : (node.childNodes || []).map(data).join(''));

/** @param {any} node */
export const inner = node => serialize(node);
/** @param {any} node */
export const outer = node => (node.nodeName === '#document' ? serialize(node) : serializeOuter(node));

// --- Changes ---

/** @param {any} node */
export function detach(node) {
  const parent = node.parentNode;
  if (!parent) return;
  parent.childNodes.splice(parent.childNodes.indexOf(node), 1);
  node.parentNode = null;
}

/** @param {Element} element */
export function clear(element) { element.childNodes.splice(0); }

/** @param {Element} element @param {string} value */
export function setText(element, value) { clear(element); element.childNodes.push({ nodeName: '#text', value, parentNode: element }); }

/** @param {string} text */
export const escape = text => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
/** @param {string} text */
export const unescape = text => /** @type {any[]} */ (parseFragment(text.replaceAll('<', '&lt;')).childNodes).map(node => node.value ?? '').join('');
