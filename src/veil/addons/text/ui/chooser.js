/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of all tools, with a search. Pinned tools are always one press away.

import { t } from '../../kit/i18n.js';
import { CATALOG, findTools } from './catalog.js';

/** @param {import('./desk.js').Desk} desk @param {{ open: (id: string) => void, pinned: () => string[] }} actions */
export function createChooser(desk, { open, pinned }) {
  const { h, icon, fill, button, attempt } = desk.host;
  const list = h('div', { class: 'stack fill' });
  const status = h('p', { class: 'hidden-label', role: 'status' });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Find a tool'), 'aria-label': t('Find a tool'), autocomplete: 'off', on: {
    input: () => { draw(); fill(status, t`${findTools(field.value).length} tools`); },
    keydown: (/** @type {KeyboardEvent} */ event) => { const [first] = findTools(field.value); if (event.key === 'Enter' && first && field.value.trim()) { event.preventDefault(); open(first.id); } },
  } });
  /** @param {import('./catalog.js').Entry} entry */
  const row = ({ id, label, sign, text }) => {
    const on = pinned().includes(id);
    const pin = button({ label: t('Pin'), about: label, icon: 'pin', iconOnly: true, kind: 'quiet', pressed: on, onClick: async () => {
      const now = pinned();
      await attempt(() => desk.prefer({ pinned: on ? now.filter(item => item !== id) : [...now, id] }));
      draw();
    } });
    pin.dataset.pin = id;
    pin.title = on ? t('Do not pin any more') : t('Pin');
    return h('li', {}, h('button', { type: 'button', class: 'folder grow', data: { tool: id }, on: { click: () => open(id) } }, icon(sign), h('span', { class: 'grow stack stack-none' }, h('strong', {}, label), h('span', { class: 'soft small' }, text))), pin);
  };
  const draw = () => {
    const { pin, tool } = list.contains(document.activeElement) ? /** @type {HTMLElement} */ (document.activeElement).dataset : {};
    const found = findTools(field.value);
    const groups = field.value.trim() ? [''] : [...new Set(CATALOG.map(({ group }) => group))];
    fill(list, found.length ? groups.map(name => h('section', { class: 'stack stack-tight fill' }, name && h('h3', {}, name), h('ul', { class: 'tx-tools' }, found.filter(({ group }) => !name || group === name).map(row))))
      : h('p', { class: 'soft' }, t('No tool fits. Try another word, such as “list” or “json”.')));
    /** @type {HTMLElement | null} */ (pin || tool ? list.querySelector(pin ? `[data-pin="${pin}"]` : `[data-tool="${tool}"]`) : null)?.focus({ preventScroll: true });
  };
  return {
    element: h('div', { class: 'stack fill' }, h('label', { class: 'search fill' }, icon('search'), field), status, list, h('p', { class: 'soft small' }, t('Pinned tools stay above your text, on all your devices.'))),
    show: () => { field.value = ''; draw(); }, draw, field,
  };
}
