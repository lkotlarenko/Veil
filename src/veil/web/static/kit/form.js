/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Builds a form from the settings that an addon declares.

import { api } from './api.js';
import { button, explain, fill, h, icon } from './dom.js';
import { pickFolder } from './folders.js';
import { LOCALE, t } from './i18n.js';

/**
 * @typedef {{ name: string, kind: 'switch' | 'number' | 'text' | 'choice' | 'folders' | 'secret' | 'service', label: string,
 *   help: string, choices: string[], labels?: string[], minimum: number, maximum: number, presets: number[], unit: string, needs?: string }} Setting
 */

let fields = 0;

/** Help belongs to a field, but not to its name. @param {string} [help] */
function helpText(help) {
  fields += 1;
  const id = `field-${fields}`;
  return { id, note: help ? h('span', { class: 'soft small', id: `${id}-help` }, help) : null };
}

/** @param {HTMLInputElement} input @param {string} about @param {1 | -1} way */
function stepButton(input, about, way) {
  return button({ label: way > 0 ? t('More') : t('Less'), about, icon: way > 0 ? 'plus' : 'minus', iconOnly: true, disabled: input.disabled, onClick: () => {
    if (way > 0) input.stepUp(); else input.stepDown();
    for (const kind of ['input', 'change']) input.dispatchEvent(new Event(kind, { bubbles: true }));
  } });
}

/**
 * A text field with its label. ``steps`` adds buttons for less and more to a number.
 * @param {{ label: string, help?: string, first?: boolean, multiline?: boolean, steps?: boolean } & Record<string, any>} options
 */
export function textField({ label, help, first, multiline, steps, ...options }) {
  const { id, note } = helpText(help);
  const input = h(multiline ? 'textarea' : 'input', { class: 'input', id, 'aria-describedby': note && `${id}-help`, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', dir: 'auto', data: first ? { first: '' } : {}, ...options });
  return { input, element: h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: id }, label), steps && input instanceof HTMLInputElement ? h('div', { class: 'stepper' }, input, stepButton(input, label, -1), stepButton(input, label, 1)) : input, note) };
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
 * @param {import('./folders.js').Folder[]} value
 */
function foldersField({ label, help, maximum }, value) {
  let folders = value;
  let ids = folders.map(folder => folder.id);
  const { id, note } = helpText(help);
  const list = h('ul', { class: 'stack stack-tight' });
  const add = button({ label: maximum === 1 ? t('Choose folder') : t('Add folder'), icon: 'plus', onClick: async () => {
    const folder = await pickFolder();
    if (folder && !ids.includes(folder.id)) change(maximum === 1 ? [folder] : [...folders, folder]);
    add.focus();
  } });
  /** @param {import('./folders.js').Folder[]} next */
  const change = next => { folders = next; ids = next.map(folder => folder.id); draw(); };
  const draw = () => {
    fill(list, folders.map(folder => h('li', { class: 'row row-apart' },
      h('span', { class: 'row grow' }, icon(folder.missing ? 'triangle-exclamation-point' : 'folder'), h('span', {}, folder.name, folder.missing && h('span', { class: 'soft small' }, ` – ${t('cannot be opened now')}`))),
      button({ label: t`Remove ${folder.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { change(folders.filter(item => item !== folder)); add.focus(); } }))));
    add.hidden = maximum > 1 && folders.length >= maximum;
  };
  draw();
  return { element: h('div', { class: 'field', role: 'group', 'aria-labelledby': id, 'aria-describedby': note && `${id}-help` }, h('span', { class: 'label', id }, label), list, h('div', {}, add), note), read: () => ids };
}

/** A number with buttons for the usual values. @param {Setting} setting @param {number} value */
function presetNumber({ label, help, minimum, maximum, presets, unit }, value) {
  let chosen = presets.includes(value) ? String(value) : '';
  const other = textField({ label: t`${label} in ${unit}`, help: t`From ${minimum} to ${maximum.toLocaleString(LOCALE)}.`, type: 'number', inputMode: 'numeric', steps: true, min: minimum, max: maximum, value });
  other.element.hidden = !!chosen;
  const { id, note } = helpText(help);
  const choice = choiceField({ label, options: [...presets.map(preset => /** @type {[string, string]} */ ([String(preset), `${preset} ${unit}`])), ['', t('Other')]], value: chosen, onChange: next => { chosen = next; other.element.hidden = !!next; } });
  if (note) { choice.append(note); choice.querySelector('[role=group]')?.setAttribute('aria-describedby', `${id}-help`); }
  return { element: h('div', { class: 'stack stack-tight fill' }, choice, other.element), read: () => Number(chosen || other.input.value) };
}

/** This computer, or one of the services that the owner connected. @param {Setting} setting @param {string} value @param {() => void} changed */
function serviceField({ label, help }, value, changed) {
  const { id, note } = helpText(help);
  const select = h('select', { class: 'input', id, 'aria-describedby': note && `${id}-help`, on: { change: changed } }, h('option', { value: '' }, t('On this computer')), value && h('option', { value }, t('The chosen service')));
  select.value = value;
  void api('/api/services').then(({ services }) => {
    const chosen = select.value;
    fill(select, h('option', { value: '' }, t('On this computer')), services.filter((/** @type {{ purpose: string }} */ { purpose }) => purpose === 'storage').map((/** @type {{ id: string, name: string }} */ service) => h('option', { value: service.id }, service.name)));
    select.value = chosen;
  }).catch(() => {}); // What is chosen stays.
  return { element: h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: id }, label), select, note, h('div', {}, h('a', { class: 'button', href: '#/settings/services' }, icon('cloud'), t('Connect a cloud or a device at home')))), read: () => select.value };
}

/**
 * @param {Setting} setting
 * @param {any} value
 * @param {() => void} changed
 * @returns {{ element: HTMLElement, read: () => unknown }}
 */
function field(setting, value, changed) {
  const { label, help } = setting;
  if (setting.kind === 'service') return serviceField(setting, value || '', changed);
  if (setting.kind === 'switch') {
    const { input, element } = switchField({ label, help, checked: !!value, onChange: changed });
    return { element, read: () => input.checked };
  }
  if (setting.kind === 'choice') {
    let chosen = String(value);
    const { id, note } = helpText(help);
    const element = choiceField({ label, options: setting.choices.map((choice, index) => [choice, setting.labels?.[index] || choice]), value: chosen, onChange: next => { chosen = next; changed(); } });
    if (note) { element.append(note); element.querySelector('[role=group]')?.setAttribute('aria-describedby', `${id}-help`); }
    return { element, read: () => chosen };
  }
  if (setting.kind === 'number' && setting.presets.length) return presetNumber(setting, value);
  if (setting.kind === 'folders') return foldersField(setting, value || []);
  const { input, element } = textField({
    label, help,
    type: { number: 'number', secret: 'password' }[/** @type {string} */ (setting.kind)] || 'text',
    ...(setting.kind === 'number' ? { min: setting.minimum, max: setting.maximum, inputMode: 'numeric', steps: true } : {}),
    placeholder: setting.kind === 'secret' && value ? t('Saved. Enter a new value to change it.') : '',
    value: setting.kind === 'secret' ? '' : value ?? '',
  });
  return { element, read: () => (setting.kind === 'number' ? Number(input.value) : input.value) };
}

/**
 * @typedef {{ element: HTMLElement, show: (values: Record<string, any>) => void, after?: string }} Extra something that an addon adds to its settings. ``show`` gets what is chosen now, also before it is saved.
 *   It stands behind the setting ``after``.
 * @param {{ settings: Setting[], values: Record<string, any>, save: (changes: Record<string, unknown>) => Promise<unknown>, extra?: () => Promise<Extra> }} options
 */
export function settingsForm({ settings, values, save, extra }) {
  /** @type {Extra | undefined} */
  let more;
  const fields = settings.map(setting => ({ name: setting.name, needs: setting.needs, ...field(setting, values[setting.name], () => arrange()) }));
  for (const item of fields) item.element.dataset.setting = item.name;
  const tell = () => more?.show({ ...values, ...Object.fromEntries(fields.map(item => [item.name, item.read()])) });
  /** Some settings only matter together with another one. */
  const arrange = () => {
    for (const item of fields) { // What is needed stands above, so a setting that is hidden hides those that need it.
      const other = item.needs && fields.find(one => one.name === item.needs);
      if (other) item.element.hidden = other.element.hidden || !other.read();
    }
    tell();
  };
  arrange();
  let before = fields.map(item => item.read());
  const problem = h('p', { class: 'problem', role: 'alert' });
  const submit = button({ label: t('Save'), type: 'submit', kind: 'primary' });
  void extra?.().then(found => {
    more = found;
    const behind = fields.find(item => item.name === found.after)?.element;
    if (behind) behind.after(found.element); else problem.before(found.element);
    tell();
  }, () => {}); // The settings work without it.
  return h('form', {
    class: 'stack fill', noValidate: true,
    on: {
      submit: async (/** @type {SubmitEvent} */ event) => {
        event.preventDefault();
        const now = fields.map(item => item.read());
        const changes = Object.fromEntries(fields.map((item, index) => [item.name, now[index]]).filter((_, index) => now[index] !== before[index]));
        fill(problem);
        submit.disabled = true;
        try { await save(changes); before = now; tell(); } catch (error) { fill(problem, explain(error)); } finally { submit.disabled = false; }
      },
    },
  }, fields.map(item => item.element), problem, h('div', {}, submit));
}
