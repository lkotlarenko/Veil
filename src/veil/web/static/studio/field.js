/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The dialog for one setting of a planned addon.

import { openDialog } from '../kit/dialog.js';
import { button, fill, h } from '../kit/dom.js';
import { choiceField, textField } from '../kit/form.js';

/** @typedef {import('./plan.js').Field} Field */

/** @type {[import('./plan.js').FieldKind, string][]} */
export const KINDS = [['switch', 'Switch'], ['number', 'Number'], ['text', 'Text'], ['choice', 'Choice'], ['secret', 'Secret']];
const NOTES = { switch: 'On or off.', number: 'A whole number within limits.', text: 'Any short text.', choice: 'One of several.', secret: 'Such as an API key. It is stored encrypted, and only the program gets it.' };

/** Resolves to the setting, or to null if nothing should change. @param {Field} [known] @returns {Promise<Field | null>} */
export async function askField(known) {
  /** @type {Field} */
  const field = { kind: 'switch', label: '', help: '', usual: '', least: '0', most: '100', choices: [], ...known };
  let done = false;
  const label = textField({ label: 'Name', value: field.label, maxLength: 80, first: true });
  const help = textField({ label: 'Explanation', value: field.help, maxLength: 300, help: 'Can stay empty.' });
  const numbers = { least: textField({ label: 'Smallest', type: 'number', value: field.least }), most: textField({ label: 'Largest', type: 'number', value: field.most }), usual: textField({ label: 'At the beginning', type: 'number', value: field.kind === 'number' ? field.usual : '0' }) };
  const text = textField({ label: 'At the beginning', value: field.kind === 'text' ? field.usual : '', maxLength: 200, help: 'Can stay empty.' });
  const choices = textField({ label: 'One in each line', multiline: true, value: field.choices.join('\n'), maxLength: 5000, help: 'The first one is chosen at the beginning.' });
  let on = field.kind === 'switch' && field.usual === 'on' ? 'on' : 'off';
  /** @type {[string, string][]} */
  const sides = [['off', 'Off'], ['on', 'On']];
  const parts = { switch: choiceField({ label: 'At the beginning', options: sides, value: on, onChange: value => { on = value; } }), number: h('div', { class: 'studio-two' }, numbers.least.element, numbers.most.element, numbers.usual.element), text: text.element, choice: choices.element, secret: null };
  const place = h('div', { class: 'stack fill' });
  const draw = () => fill(place, h('p', { class: 'soft small' }, NOTES[field.kind]), parts[field.kind]);
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = openDialog({ title: known ? 'Change the setting' : 'Add a setting', content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => {
    event.preventDefault();
    const lines = [...new Set(choices.input.value.split('\n').map(line => line.trim()).filter(Boolean))];
    const [least, most, usual] = [numbers.least, numbers.most, numbers.usual].map(item => Math.round(Number(item.input.value)));
    const wrong = !label.input.value.trim() ? 'Give the setting a name.' : field.kind === 'choice' && lines.length < 2 ? 'Write at least two choices.'
      : field.kind === 'number' && !(least <= usual && usual <= most) ? 'The number at the beginning has to lie between the smallest and the largest.' : '';
    fill(problem, wrong);
    if (wrong) return;
    Object.assign(field, { label: label.input.value.trim(), help: help.input.value.trim(), least: String(least), most: String(most), choices: lines, usual: { switch: on, number: String(usual), text: text.input.value.trim(), choice: lines[0] || '', secret: '' }[field.kind] });
    done = true;
    dialog.close();
  } } }, label.element, choiceField({ label: 'Kind', options: KINDS, value: field.kind, onChange: kind => { field.kind = kind; draw(); } }), place, help.element, problem,
  h('div', { class: 'dialog-actions' }, button({ label: 'Cancel', onClick: () => dialog.close() }), button({ label: known ? 'Change' : 'Add', type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  draw();
  await dialog.closed;
  return done ? field : null;
}
