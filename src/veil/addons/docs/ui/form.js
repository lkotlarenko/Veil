/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The fields of a form inside a PDF: next to the page as usual fields, and on the page where they belong.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {{ id: string, page: number, kind: 'text' | 'check' | 'radio' | 'choice' | 'list', x: number, y: number, w: number, h: number, name: string, label: string, value: string | boolean, long?: boolean, secret?: boolean, options?: string[] }} Field
 * @typedef {Record<string, string | boolean>} Values
 */

/** @param {import('../../../web/static/shell/host.js').Host} host @param {{ change: (source: string, values: Values, key: string) => void }} options */
export function createForm(host, { change }) {
  const { h, fill } = host;
  /** @type {Map<string, Promise<Field[]>>} */
  const known = new Map();
  const element = h('div', { class: 'stack fill' });
  let shown = '';
  let round = 0;

  /** @param {string} source */
  const fields = source => {
    let found = known.get(source);
    if (!found) {
      found = host.api(`paper/fields?source=${source}`).then(({ fields: list }) => list);
      found.catch(() => known.delete(source));
      known.set(source, found);
    }
    return found;
  };
  /** @param {Field} field @param {Field[]} all @param {number} at */
  const nameOf = (field, all, at) => field.label || field.name.split('.').pop()?.replaceAll('_', ' ').trim() || t`Field ${at + 1} of ${all.length}`;

  /** What was changed is shown on the page. @param {HTMLElement} layer @param {Field[]} list @param {Values} values */
  const paint = (layer, list, values) => fill(layer, list.map(field => {
    const value = values[field.id];
    const fresh = value !== undefined && value !== field.value;
    const mark = h('span', { class: `docs-field ${fresh ? 'fresh' : ''} ${field.long ? 'long' : ''}`, on: { click: () => { const goal = /** @type {HTMLElement | null} */ (element.querySelector(`[data-field="${field.id}"] :is(input, textarea, select)`)); goal?.focus(); if (field.kind === 'check' || field.kind === 'radio') goal?.click(); } } },
      fresh && (typeof value === 'boolean' ? value && '✓' : field.secret ? '•'.repeat(value.length) : value));
    Object.assign(mark.style, { left: `${field.x}px`, top: `${field.y}px`, width: `${field.w}px`, height: `${field.h}px`, fontSize: `${Math.max(5, Math.min(field.long ? 10 : 12, field.h * 0.7))}px` });
    return mark;
  }));

  return {
    element,
    /** @param {{ s: string, at: number }} page @param {boolean} has whether this PDF has a form @param {Values} values @param {HTMLElement} layer @returns {Promise<boolean>} whether this page has fields */
    show: async (page, has, values, layer) => {
      round += 1;
      const now = round;
      if (!page.s || !has) { shown = ''; fill(element); fill(layer); return false; }
      const all = await fields(page.s);
      if (now !== round) return false;
      const list = all.filter(field => field.page === page.at);
      paint(layer, list, values);
      const key = `${page.s}-${page.at}`;
      if (!list.length) { shown = ''; fill(element); return false; }
      // Somebody who writes keeps the cursor. After Undo, the fields are made again.
      if (key === shown && element.contains(document.activeElement)) return true;
      shown = key;
      /** @param {Field} field @param {string | boolean} value */
      const set = (field, value) => {
        /** @type {Values} */
        const next = { [field.id]: value };
        if (field.kind === 'radio' && value) for (const other of all) if (other.kind === 'radio' && other.name === field.name && other.id !== field.id) next[other.id] = false;
        values = { ...values, ...next };
        paint(layer, list, values);
        change(page.s, next, field.id);
      };
      fill(element, h('h2', {}, t('Form')), list.map((field, at) => {
        const label = nameOf(field, list, at);
        const value = values[field.id] ?? field.value;
        const place = (/** @type {Element} */ inside) => h('div', { data: { field: field.id } }, inside);
        if (field.kind === 'text') { const made = host.textField({ label, value: String(value), multiline: field.long, type: field.long ? undefined : field.secret ? 'password' : 'text', autocomplete: 'off', maxLength: 20000, on: { input: () => set(field, made.input.value) } }); return place(made.element); }
        if (field.kind === 'choice' || field.kind === 'list') {
          const options = /** @type {[string, string][]} */ ((field.options || []).map(option => [option, option || '–']));
          if (!options.some(([option]) => option === value)) options.unshift([String(value), String(value) || '–']);
          return place(host.choiceField({ label, value: String(value), options, onChange: next => set(field, next) }));
        }
        const input = h('input', { type: field.kind === 'radio' ? 'radio' : 'checkbox', name: field.kind === 'radio' ? `docs-${field.name}` : null, checked: !!value, on: { change: () => set(field, input.checked) } });
        return place(h('label', {}, input, label));
      }));
      return true;
    },
    forget: () => { round += 1; known.clear(); shown = ''; },
  };
}
