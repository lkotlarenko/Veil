/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Creates elements. Text always goes in as text, never as HTML.

import { t } from './i18n.js';
import { ICONS } from './icons.js';

/** @typedef {Node | string | number | null | undefined | false} Child */

/**
 * Create an element. ``on`` holds event handlers and ``data`` data attributes.
 * Known properties are set as such, everything else becomes an attribute.
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {Record<string, any>} [options]
 * @param {...(Child | Child[])} children
 * @returns {HTMLElementTagNameMap[K]}
 */
export function h(tag, options = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(options)) {
    if (value === undefined || value === null) continue;
    if (name === 'on') for (const [event, handler] of Object.entries(value)) element.addEventListener(event, handler);
    else if (name === 'data') Object.assign(element.dataset, value);
    else if (name === 'class') element.className = value;
    else if (name in element && !name.startsWith('aria')) /** @type {any} */ (element)[name] = value;
    else element.setAttribute(name, String(value));
  }
  fill(element, ...children);
  return element;
}

/**
 * Replace everything inside an element.
 * @param {Element} element
 * @param {...(Child | Child[])} children
 */
export function fill(element, ...children) {
  element.replaceChildren(...children.flat().filter(child => child !== null && child !== undefined && child !== false).map(child => (child instanceof Node ? child : String(child))));
}

const SVG = 'http://www.w3.org/2000/svg';

/**
 * @param {string} name
 * @param {Record<string, string>} attributes
 */
export function svg(name, attributes) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  return element;
}

/**
 * @param {string} name of a Lucide icon
 * @param {string} [extra] more classes
 */
export function icon(name, extra = '') {
  const element = svg('svg', { viewBox: '0 0 24 24', class: `icon ${extra}`, 'aria-hidden': 'true' });
  element.append(...(ICONS[name] || ICONS.blocks).map(([tag, attributes]) => svg(tag, attributes)));
  return element;
}

/**
 * A button with an icon, a text, or both. ``iconOnly`` hides the text of a
 * button from the eye, but not from a screen reader. ``about`` tells a screen reader which one of several is meant.
 * @param {{ label: string, icon?: string, iconOnly?: boolean, kind?: string, type?: 'button' | 'submit', pressed?: boolean, first?: boolean, disabled?: boolean, about?: string, onClick?: (event: MouseEvent) => void }} options
 */
export function button(options) {
  const { label, icon: name, iconOnly, kind = '', type = 'button', pressed, first, disabled, about, onClick } = options;
  return h('button', {
    type, class: `button ${kind} ${iconOnly ? 'icon-only' : ''}`, disabled, 'aria-pressed': pressed,
    'aria-label': about ? `${label}: ${about}` : iconOnly ? label : null, title: iconOnly ? label : undefined,
    data: first ? { first: '' } : {}, on: onClick ? { click: onClick } : {},
  }, name && icon(name), !iconOnly && label);
}

/** Load a stylesheet once. @param {string} href @returns {Promise<void>} */
export function loadStyle(href) {
  if (document.querySelector(`link[href="${href}"]`)) return Promise.resolve();
  return new Promise(resolve => {
    document.head.append(h('link', { rel: 'stylesheet', href, on: { load: () => resolve(), error: () => resolve() } }));
  });
}

/** What went wrong, in words for people. Faults of the program, such as a TypeError, have no such words. @param {unknown} problem */
export function explain(problem) {
  return problem instanceof Error && problem.name === 'Error' ? problem.message : t('Something went wrong. Please try again.');
}
