/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Several of a few options, such as languages. Each one is a button that stays pressed.

import { h, icon } from '../kit/dom.js';

/**
 * With ``one``, a new choice replaces the old one. ``onChange`` gets the values in the order of the options.
 * @param {{ label: string, options: { value: string, label: string, note?: string }[], chosen: string[], one?: boolean, first?: boolean, onChange: (chosen: string[]) => void }} options
 */
export function manyField({ label, options, chosen, one = false, first = false, onChange }) {
  const now = new Set(chosen);
  const buttons = options.map((option, at) => h('button', { type: 'button', class: 'chip', 'aria-pressed': 'false', data: first && !at ? { first: '' } : {}, on: { click: () => {
    if (one) now.clear();
    if (now.has(option.value)) now.delete(option.value); else now.add(option.value);
    draw();
    onChange(options.map(({ value }) => value).filter(value => now.has(value)));
  } } }, icon('check'), h('span', {}, option.label), option.note && h('span', { class: 'soft small' }, option.note)));
  const draw = () => buttons.forEach((element, at) => {
    const pressed = now.has(options[at].value);
    element.setAttribute('aria-pressed', String(pressed));
    element.classList.toggle('chosen', pressed);
    /** @type {SVGElement} */ (element.querySelector('.icon')).toggleAttribute('hidden', !pressed);
  });
  draw();
  return h('div', { class: 'field wide' }, h('span', { class: 'label' }, label), h('div', { class: 'chips', role: 'group', 'aria-label': label }, buttons));
}
