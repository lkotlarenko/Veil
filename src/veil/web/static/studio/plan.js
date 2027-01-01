/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The addon that somebody is planning, and how it is written in veil-addon.json.

import { t } from '../kit/i18n.js';

/**
 * @typedef {'switch' | 'number' | 'text' | 'choice' | 'secret'} FieldKind
 * @typedef {{ kind: FieldKind, label: string, help: string, usual: string, least: string, most: string, choices: string[] }} Field
 * @typedef {{ name: string, id: string, author: string, license: string, description: string, homepage: string, category: string, icon: string,
 *   program: boolean, rights: string[], hosts: string[], offers: string[], takes: string, kinds: string[], fields: Field[], widgets: string[],
 *   buttons: Record<string, string> }} Plan
 * @typedef {{ sdk: string, sdk_version: number, categories: Record<string, string>, kinds: string[], buttons: string[],
 *   permissions: { name: string, version: number, icon: string, title: string, text: string, risk: 'low' | 'some' | 'high', risk_name: string }[] }} About
 */

const KEY = 'veil.studio';

/** @returns {Plan} */
const emptyPlan = () => ({ name: t('My addon'), id: '', author: '', license: 'AGPL-3.0-or-later', description: t('Says what the addon does, in one sentence.'), homepage: '', category: 'more', icon: 'blocks',
  program: false, rights: [], hosts: [], offers: ['text'], takes: '', kinds: ['text'], fields: [], widgets: [], buttons: {} });

/** The plan of this tab. It is gone when the tab is closed. @returns {Plan} */
export function readPlan() {
  const plan = emptyPlan();
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) || '{}');
    for (const [name, value] of Object.entries(plan)) if (typeof kept?.[name] === typeof value && Array.isArray(kept[name]) === Array.isArray(value)) Object.assign(plan, { [name]: kept[name] });
  } catch { /* Damaged or not allowed. Then it begins anew. */ }
  return plan;
}

/** @param {Plan} plan */
export function keepPlan(plan) {
  try { sessionStorage.setItem(KEY, JSON.stringify(plan)); } catch { /* A private window may refuse. */ }
}

/** A name for programs from one for people. @param {string} text @param {string} joint @param {string} other @param {number} most */
function simple(text, joint, other, most) {
  const plain = text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, joint).replace(/^[^a-z]+/, '').slice(0, most);
  return plain.replace(new RegExp(`\\${joint}+$`), '') || other;
}

/** The same with a number if it is taken. @param {string[]} texts @param {string} other */
function names(texts, other) {
  /** @type {string[]} */
  const found = [];
  for (const text of texts) {
    const name = simple(text, '_', other, 30);
    let next = name;
    for (let count = 2; found.includes(next); count += 1) next = `${name}_${count}`;
    found.push(next);
  }
  return found;
}

/** @param {Plan} plan */
export const idOf = plan => plan.id || simple(plan.name, '-', 'my-addon', 28).padEnd(2, '-0');

/** @param {Field} field @param {string} name */
function setting({ kind, label, help, usual, least, most, choices }, name) {
  /** @type {Record<string, unknown>} */
  const found = { name, kind, label };
  if (help) found.help = help;
  if (kind === 'choice') found.choices = choices;
  if (kind === 'number') Object.assign(found, { minimum: Number(least), maximum: Number(most), default: Number(usual) });
  else if (kind === 'switch') found.default = usual === 'on';
  else if (kind !== 'secret') found.default = kind === 'choice' && !choices.includes(usual) ? choices[0] : usual;
  return found;
}

/** The content of veil-addon.json. @param {Plan} plan @param {About} about */
export function manifestOf(plan, about) {
  const has = (/** @type {string} */ name) => plan.rights.includes(name);
  /** @type {Record<string, unknown>} */
  const permissions = {};
  for (const { name } of about.permissions) if (has(name)) permissions[name] = name === 'network' ? plan.hosts : name === 'offer_files' ? plan.offers : name === 'resolve_links' ? plan.hosts.filter(host => host !== '*') : name === 'programs' ? ['ffmpeg'] : name === 'folders' ? ['folders'] : true;
  const given = [...(has('services') ? [{ name: 'place', kind: 'service', label: t('Where to keep the files') }] : []), ...(has('folders') ? [{ name: 'folders', kind: 'folders', label: t('Folders to look into') }] : [])];
  const fields = names([...given.map(({ name }) => name), ...plan.fields.map(field => field.label)], 'setting');
  const settings = [...given, ...plan.fields.map((field, index) => setting(field, fields[index + given.length]))];
  const pressed = about.buttons.filter(name => plan.buttons[name]);
  const actions = names(pressed.map(name => plan.buttons[name]), 'action');
  const widgets = names(plan.widgets, 'widget');
  return {
    // The oldest one that is enough, so that the addon also works in older versions of Veil.
    sdk_version: Math.max(1, ...about.permissions.filter(({ name }) => has(name)).map(({ version }) => version)), id: idOf(plan), name: plan.name, version: '0.1.0', author: plan.author, license: plan.license, description: plan.description,
    ...(plan.homepage && { homepage: plan.homepage }), category: plan.category, icon: plan.icon, permissions, entry_frontend: 'ui/index.js',
    ...(plan.program && { entry_backend: 'backend.js' }), ...(has('database') && { migrations: ['database/1.sql'] }),
    ...(has('input_files') && plan.takes && { accepts: { action: plan.takes, kinds: plan.kinds } }),
    ...(widgets.length && { widgets: widgets.map((id, index) => ({ id, name: plan.widgets[index] })) }),
    ...(pressed.length && { gamepad_actions: pressed.map((name, index) => ({ name: actions[index], label: plan.buttons[name], button: name })) }),
    ...(has('notifications') && { notifications: [{ id: 'news', label: t('News') }] }), ...(has('dates') && { dates: [{ id: 'dates', label: t('Dates') }] }),
    ...(has('tools') && { tools: [{ name: 'hello', title: t('Say hello'), description: 'Greets somebody by name.', inputs: { name: { type: 'string', text: 'The name of the person' } } }] }),
    ...(has('measures') && { measures: [{ id: 'uses', label: t('Times used') }] }),
    ...(settings.length && { settings_schema: settings }),
  };
}
