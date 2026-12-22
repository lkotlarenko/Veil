/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Builds a form from the settings that an addon declares.

import { button, explain, fill, h } from './dom.js';

/**
 * @typedef {{ name: string, kind: 'switch' | 'number' | 'text' | 'choice' | 'folder' | 'secret', label: string,
 *   help: string, choices: string[], minimum: number, maximum: number }} Setting
 */

let fields = 0;

/** Help belongs to a field, but not to its name. @param {string} [help] */
function helpText(help) {
  fields += 1;
  const id = `field-${fields}`;
  return { id, note: help ? h('span', { class: 'soft small', id: `${id}-help` }, help) : null };
}

/**
 * A text field with its label.
 * @param {{ label: string, help?: string, first?: boolean, multiline?: boolean } & Record<string, any>} options
 */
export function textField({ label, help, first, multiline, ...options }) {
  const { id, note } = helpText(help);
  const input = h(multiline ? 'textarea' : 'input', { class: 'input', id, 'aria-describedby': note && `${id}-help`, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', data: first ? { first: '' } : {}, ...options });
  return { input, element: h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: id }, label), input, note) };
}

/**
 * @param {{ label: string, help?: string, checked: boolean, disabled?: boolean, onChange?: (checked: boolean) => void }} options
 */
export function switchField({ label, help, checked, disabled, onChange }) {
  const { id, note } = helpText(help);
  const input = h('input', { type: 'checkbox', role: 'switch', 'aria-label': label, 'aria-describedby': note && `${id}-help`, checked, disabled, on: { change: () => onChange?.(input.checked) } });
  return { input, element: h('label', { class: 'switch' }, h('span', { class: 'text' }, h('span', {}, label), note), input) };
}

/**
 * A few options side by side. Unlike a menu of the browser, a gamepad can use it.
 * @template {string} T
 * @param {{ label: string, options: [T, string][], value: T, onChange: (value: T) => void }} options
 */
export function choiceField({ label, options, value, onChange }) {
  const buttons = options.map(([key, text]) => h('button', {
    type: 'button', 'aria-pressed': key === value,
    on: { click: () => { buttons.forEach(item => item.setAttribute('aria-pressed', String(item === buttons[options.findIndex(entry => entry[0] === key)]))); onChange(key); } },
  }, text));
  return h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('div', { class: 'choice', role: 'group', 'aria-label': label }, buttons));
}

/**
 * @param {Setting} setting
 * @param {any} value
 * @returns {{ element: HTMLElement, read: () => unknown }}
 */
function field(setting, value) {
  const { label, help } = setting;
  if (setting.kind === 'switch') {
    const { input, element } = switchField({ label, help, checked: !!value });
    return { element, read: () => input.checked };
  }
  if (setting.kind === 'choice') {
    let chosen = String(value);
    return { element: choiceField({ label, options: setting.choices.map(choice => [choice, choice]), value: chosen, onChange: next => { chosen = next; } }), read: () => chosen };
  }
  const { input, element } = textField({
    label, help,
    type: { number: 'number', secret: 'password' }[/** @type {string} */ (setting.kind)] || 'text',
    ...(setting.kind === 'number' ? { min: setting.minimum, max: setting.maximum, inputMode: 'numeric' } : {}),
    placeholder: setting.kind === 'secret' && value ? 'Saved. Enter a new value to change it.' : setting.kind === 'folder' ? 'For example D:\\Pictures or /media/pictures' : '',
    value: setting.kind === 'secret' ? '' : value ?? '',
  });
  return { element, read: () => (setting.kind === 'number' ? Number(input.value) : input.value) };
}

/**
 * @param {{ settings: Setting[], values: Record<string, any>, save: (changes: Record<string, unknown>) => Promise<unknown> }} options
 */
export function settingsForm({ settings, values, save }) {
  const fields = settings.map(setting => ({ name: setting.name, ...field(setting, values[setting.name]) }));
  let before = fields.map(item => item.read());
  const problem = h('p', { class: 'problem', role: 'alert' });
  const submit = button({ label: 'Save', type: 'submit', kind: 'primary' });
  return h('form', {
    class: 'stack fill', noValidate: true,
    on: {
      submit: async (/** @type {SubmitEvent} */ event) => {
        event.preventDefault();
        const now = fields.map(item => item.read());
        const changes = Object.fromEntries(fields.map((item, index) => [item.name, now[index]]).filter((_, index) => now[index] !== before[index]));
        fill(problem);
        submit.disabled = true;
        try { await save(changes); before = now; } catch (error) { fill(problem, explain(error)); } finally { submit.disabled = false; }
      },
    },
  }, fields.map(item => item.element), problem, h('div', {}, submit));
}
