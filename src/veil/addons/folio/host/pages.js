/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What extensions can do with web pages: the functions of the module "html".

import * as dom from './dom.js';
import { compile, select } from './select.js';

const [NOTHING_THERE, NO_TEXT, BAD_QUERY, NO_RESULT] = [-1, -2, -4, -5];

/** @param {import('./store.js').Store} store @returns {Record<string, (...values: number[]) => number>} */
export function pageFunctions(store) {
  /** The element or elements behind a number. @param {number} number @returns {any[] | null} */
  const all = number => { const { node, nodes } = store.get(number); return nodes || (node ? [node] : null); };
  /** Work with one node. @param {number} number @param {(node: any) => any} work */
  const one = (number, work) => { const { node } = store.get(number); return node ? work(node) : NOTHING_THERE; };
  /** Keep what was found, or say that there is nothing. @param {any} found */
  const answer = found => (found === null || found === undefined ? NO_RESULT : typeof found === 'string' ? store.keepText(found) : Array.isArray(found) ? store.keep({ nodes: found }) : store.keep({ node: found }));
  /** @param {(element: any) => any} work @returns {(number: number) => number} */
  const asked = work => number => one(number, node => (dom.isElement(node) || node.nodeName === '#document' ? answer(work(node)) : NOTHING_THERE));
  /** Change one element or several. @param {(element: any, text: string) => void} work @returns {(...values: number[]) => number} */
  const changed = work => (number, at, size) => {
    const [found, text] = [all(number), store.text(at, size)];
    if (!found) return NOTHING_THERE;
    if (text === null) return NO_TEXT;
    found.filter(dom.isElement).forEach(element => work(element, text));
    return 0;
  };
  /** @param {(html: string, base: string) => any} read @returns {(...values: number[]) => number} */
  const parsed = read => (at, size, baseAt, baseSize) => { const [html, base] = [store.text(at, size), baseSize ? store.text(baseAt, baseSize) : '']; return html === null ? NO_TEXT : store.keep({ node: read(html, base || '') }); };
  /** @param {(text: string) => string} work @returns {(...values: number[]) => number} */
  const worded = work => (at, size) => { const text = store.text(at, size); return text === null ? NO_TEXT : store.keepText(work(text)); };
  /** @param {any} node @param {number} step */
  const beside = (node, step) => {
    const near = dom.isElement(node) ? dom.siblings(node) : node.parentNode?.childNodes || [];
    return near[near.indexOf(node) + step];
  };
  /** @param {boolean} first @returns {(...values: number[]) => number} */
  const selected = first => (number, at, size) => {
    const [roots, query] = [all(number), store.text(at, size)];
    if (!roots) return NOTHING_THERE;
    if (query === null) return NO_TEXT;
    let chains;
    try { chains = compile(query); } catch { return BAD_QUERY; }
    const found = roots.filter(root => root.childNodes).flatMap(root => select(root, chains, first));
    return answer(first ? found[0] : [...new Set(found)]);
  };
  /** @param {boolean} tidy @returns {(number: number) => number} */
  const texts = tidy => number => {
    const { node, nodes } = store.get(number);
    if (nodes) return store.keepText(nodes.map(item => dom.textOf(item, tidy)).join(' '));
    if (!node) return NOTHING_THERE;
    return node.nodeName === '#text' ? answer(dom.isRaw(node) ? null : node.value) : node.childNodes ? store.keepText(dom.textOf(node, tidy)) : NO_RESULT;
  };
  /** @param {(node: any) => string} work @returns {(number: number) => number} */
  const written = work => number => { const found = all(number); return found ? store.keepText(found.map(work).join('\n')) : NOTHING_THERE; };

  return {
    parse: parsed(dom.parse),
    parse_fragment: parsed(dom.parseBody),
    escape: worded(dom.escape),
    unescape: worded(dom.unescape),
    kind: number => {
      const { node, nodes } = store.get(number);
      if (nodes) return 6;
      if (!node) return NOTHING_THERE;
      if (dom.isElement(node)) return 5;
      return /** @type {Record<string, number>} */ ({ '#text': dom.isRaw(node) ? 3 : 2, '#comment': 4, '#document': 7 })[node.nodeName] || 1;
    },
    child_nodes: number => one(number, node => answer([...(node.childNodes || [])])),
    children: asked(dom.elements),
    has_attr: (number, at, size) => { const [found, name] = [all(number), store.text(at, size)]; return found && name !== null && found.filter(dom.isElement).some(element => dom.attribute(element, name) !== null) ? 1 : 0; },
    set_attr: (number, at, size, valueAt, valueSize) => { const value = store.text(valueAt, valueSize); return value === null ? NO_TEXT : changed((element, name) => dom.setAttribute(element, name, value))(number, at, size); },
    remove_attr: changed((element, name) => dom.setAttribute(element, name, null)),
    set_text: changed(dom.setText),
    set_html: changed((element, html) => { dom.clear(element); dom.insert(element, html, 0); }),
    prepend: changed((element, html) => dom.insert(element, html, 0)),
    append: changed((element, html) => dom.insert(element, html, element.childNodes.length)),
    base_uri: number => one(number, node => answer(dom.baseOf(node))),
    own_text: asked(dom.ownText),
    data: number => one(number, node => answer(dom.data(node))),
    id: asked(element => dom.attribute(element, 'id') || ''),
    tag_name: asked(element => element.tagName || '#root'),
    class_name: asked(element => (dom.attribute(element, 'class') || '').trim()),
    has_class: (number, at, size) => { const [found, name] = [all(number), store.text(at, size)?.toLowerCase()]; return found?.filter(dom.isElement).some(element => dom.classes(element).some(item => item.toLowerCase() === name)) ? 1 : 0; },
    add_class: changed((element, name) => dom.setAttribute(element, 'class', [...new Set([...dom.classes(element), name])].join(' '))),
    remove_class: changed((element, name) => dom.setAttribute(element, 'class', dom.classes(element).filter(item => item !== name).join(' '))),
    first: number => { const { nodes } = store.get(number); return nodes?.length ? answer(nodes[0]) : NOTHING_THERE; },
    last: number => { const { nodes } = store.get(number); return nodes?.length ? answer(nodes.at(-1)) : NOTHING_THERE; },
    get: (number, index) => { const { nodes } = store.get(number); return nodes?.[index] ? answer(nodes[index]) : NOTHING_THERE; },
    size: number => store.get(number).nodes?.length ?? NOTHING_THERE,
    parent: number => one(number, node => answer(node.parentNode)),
    siblings: number => one(number, node => answer((dom.isElement(node) ? dom.siblings(node) : node.parentNode?.childNodes || []).filter((/** @type {any} */ item) => item !== node))),
    next: number => one(number, node => answer(beside(node, 1))),
    previous: number => one(number, node => answer(beside(node, -1))),
    attr: (number, at, size) => {
      const [found, name] = [all(number), store.text(at, size)];
      if (!found) return NOTHING_THERE;
      if (name === null) return NO_TEXT;
      for (const element of found) { const value = dom.isElement(element) ? dom.attribute(element, name) : null; if (value !== null) return store.keepText(value); }
      return NO_RESULT;
    },
    outer_html: written(dom.outer),
    html: written(node => (node.childNodes ? dom.inner(node) : '')),
    remove: number => { const found = all(number); found?.forEach(dom.detach); return found ? 0 : NOTHING_THERE; },
    select: selected(false),
    select_first: selected(true),
    text: texts(true),
    untrimmed_text: texts(false),
  };
}
