/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tools that are a few fields and a result. What they ask and how they answer is in ``tools.js`` and ``everyday.js``.

import { t } from '../../kit/i18n.js';

/**
 * ``number`` fields arrive as numbers and all others as texts. Empty optional fields are null.
 * @typedef {{ name: string, label: string, kind?: 'number' | 'text' | 'lines' | 'choice', start?: string, help?: string, options?: [string, string][], optional?: boolean, placeholder?: string,
 *   only?: (values: Record<string, any>) => boolean }} Field ``only`` hides a field that means nothing with the other choices
 * @typedef {{ id: string, label: string, text?: string, fields: Field[], solve: (values: Record<string, any>, desk: import('./parts.js').Desk) => import('./parts.js').Answer }} Mode
 */

/** @param {import('./parts.js').Desk} desk @param {Mode[]} modes @returns {import('./parts.js').Tool} */
export function formTool(desk, modes) {
  const { host } = desk;
  const { h, fill } = host;
  const place = h('div', { class: 'stack fill mt-tool' });
  /** @type {Map<string, { element: HTMLElement, work: () => void }>} */
  const views = new Map();
  let current = modes[0].id;

  /** @param {Mode} mode */
  const make = mode => {
    const card = desk.answerCard();
    /** @type {Record<string, string>} */
    const chosen = {};
    /** @type {{ field: Field, element: HTMLElement, read: () => unknown }[]} */
    const fields = mode.fields.map((field, index) => {
      const { name, label, kind = 'number', start = '', help, options = [], placeholder } = field;
      if (kind === 'choice') {
        chosen[name] = start || options[0][0];
        return { field, element: host.choiceField({ label, options, value: chosen[name], onChange: value => { chosen[name] = value; work(); } }), read: () => chosen[name] };
      }
      const more = { label, help, placeholder, value: start.replace('.', desk.decimal()), first: index === 0 && matchMedia('(pointer: fine)').matches };
      if (kind === 'number') { const made = desk.numberField({ ...more, changed: () => { work(); } }); return { field, element: made.element, read: made.read }; }
      const { input, element } = host.textField({ ...more, value: start, multiline: kind === 'lines', maxLength: kind === 'lines' ? 200_000 : 1000, on: { input: () => { work(); } } });
      return { field, element, read: () => input.value.trim() || null };
    });
    const work = () => {
      for (const { field, element } of fields) if (field.only) element.hidden = !field.only(chosen);
      desk.present(card, () => {
        const shown = fields.filter(({ element }) => !element.hidden);
        const values = Object.fromEntries(shown.map(({ field, read }) => [field.name, read()]));
        return shown.some(({ field }) => !field.optional && values[field.name] === null) ? null : mode.solve(values, desk);
      }, t('Fill in the fields to see the result.'));
    };
    const element = h('div', { class: 'mt-work' }, h('form', { class: 'stack fill mt-fields', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); } } }, mode.text && h('p', { class: 'soft' }, mode.text), fields.map(field => field.element)), card.element);
    work();
    return { element, work };
  };

  const draw = () => {
    let view = views.get(current);
    if (!view) { view = make(/** @type {Mode} */ (modes.find(mode => mode.id === current))); views.set(current, view); }
    fill(area, view.element);
  };
  const area = h('div');
  fill(place, modes.length > 1 && host.choiceField({ label: t('What do you want to know?'), options: modes.map(mode => /** @type {[string, string]} */ ([mode.id, mode.label])), value: current, onChange: next => { current = next; draw(); } }), area);
  draw();
  return { element: place, changed: () => { views.forEach(view => { view.work(); }); } };
}
