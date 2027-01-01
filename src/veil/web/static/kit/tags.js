/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A text field that collects several tags.

import { fill, h, icon } from './dom.js';
import { t } from './i18n.js';
import { searchBox } from './speak.js';

/**
 * With ``spaces``, a tag can have several words. Otherwise they are joined with a line.
 * @param {{ label: string, placeholder?: string, avoid?: boolean, search?: boolean, spaces?: boolean, onChange?: (tags: string[]) => void }} options
 */
export function tagInput({ label, placeholder = '', avoid = false, search = false, spaces = false, onChange }) {
  /** @type {string[]} */
  let tags = [];
  const chips = h('div', { class: 'chips' });
  const input = h('input', { class: 'input', type: 'text', placeholder, 'aria-label': label, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', enterKeyHint: spaces ? 'done' : 'search', data: search ? { search: '' } : {} });
  const draw = () => {
    chips.hidden = !tags.length;
    fill(chips, tags.map(tag => h('button', { type: 'button', class: `chip ${avoid ? 'avoid' : ''}`, 'aria-label': t`Remove ${tag}`, on: { click: () => {
      set(tags.filter(item => item !== tag));
      input.focus();
    } } }, tag, icon('x'))));
  };
  /** @param {string[]} next @param {boolean} [quiet] */
  const set = (next, quiet = false) => {
    tags = [...new Set(next)];
    draw();
    if (!quiet) onChange?.(tags);
  };
  /** Turn the text into tags. Returns whether there was any. */
  const take = () => {
    const found = input.value.split(/[,\n]/).map(tag => tag.trim().replace(/\s+/g, spaces ? ' ' : '_').toLowerCase()).filter(Boolean);
    input.value = '';
    if (found.length) set([...tags, ...found]);
    return found.length > 0;
  };
  input.addEventListener('input', () => { if (input.value.includes(',')) take(); });
  input.addEventListener('keydown', event => {
    if (event.key === 'Backspace' && !input.value && tags.length) { event.preventDefault(); set(tags.slice(0, -1)); }
  });
  draw();
  const element = h('div', { class: 'stack stack-tight fill' }, searchBox(input, '', avoid ? 'ban' : spaces ? 'tag' : 'search'), chips);
  return { element, input, take, set, tags: () => [...tags] };
}
