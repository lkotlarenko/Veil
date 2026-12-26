/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small dialogs that ask for one thing.

import { openDialog, toast } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';
import { textField } from './form.js';
import { longList } from './long-list.js';

/**
 * Choose one of several things. Unlike a menu of the browser, a gamepad can use it.
 * @template T
 * @param {string} title
 * @param {{ value: T, label: string, note?: string, icon?: string, sign?: Element | null, danger?: boolean }[]} options
 * @param {T} [current]
 * @returns {Promise<T | undefined>}
 */
export async function choose(title, options, current) {
  /** @type {T | undefined} */
  let chosen;
  const start = Math.max(0, options.findIndex(option => option.value === current));
  const rows = longList({
    items: options, first: start, text: option => `${option.label} ${option.note || ''}`,
    row: (option, index) => h('button', {
      type: 'button', class: `folder ${option.danger ? 'problem' : ''}`, data: index === start ? { first: '' } : {}, 'aria-current': current !== undefined && option.value === current ? 'true' : null,
      on: { click: () => { chosen = option.value; dialog.close(); } },
    }, option.sign || (option.icon && icon(option.icon)), h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, option.label), option.note && h('span', { class: 'soft small' }, option.note)),
    current !== undefined && option.value === current && icon('check')),
  });
  await rows.start();
  const dialog = openDialog({ title, content: [rows.element], ...(rows.search ? { top: [rows.search] } : {}) });
  dialog.body.classList.add('fill');
  await dialog.closed;
  rows.end();
  return chosen;
}

/**
 * Ask for a text. The dialog stays open with an explanation until it can be saved.
 * @param {{ title: string, label: string, value?: string, confirm: string, multiline?: boolean, maxLength?: number, help?: string }} options
 * @param {(text: string) => Promise<unknown>} save
 * @returns {Promise<boolean>} whether it was saved
 */
export async function askText({ title, label, value = '', confirm, multiline, maxLength = 1000, help }, save) {
  const field = textField({ label, value, help, multiline, first: true, maxLength, autocapitalize: 'sentences' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  let done = false;
  const dialog = openDialog({ title, content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    try { await save(field.input.value); done = true; dialog.close(); } catch (error) { fill(problem, explain(error)); }
  } } }, field.element, problem, h('div', { class: 'dialog-actions' }, button({ label: confirm, type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return done;
}

/** Do something and say calmly if it did not work. @param {() => Promise<unknown>} work @returns {Promise<boolean>} whether it worked */
export async function attempt(work) {
  try { await work(); return true; } catch (error) { toast(explain(error), { problem: true }); return false; }
}
