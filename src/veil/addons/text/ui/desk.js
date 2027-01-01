/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What every tool gets from the page, and small parts that several of them use.

import { t } from '../../kit/i18n.js';
import { OPS } from './ops.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('./ops.js').Step} Step
 * @typedef {import('./ops.js').Option} Option
 * @typedef {ReturnType<typeof import('./run.js').createRunner>} Runner
 * @typedef {{ id: string, name: string, steps: Step[] }} Recipe
 * @typedef {{ pinned: string[] | null, recipes: Recipe[] }} Prefs
 * @typedef {{
 *   host: Host, tasks: Runner, patterns: Runner, text: () => string, part: () => string,
 *   change: (work: (part: string) => Promise<{ text: string }>, done: string, whole?: boolean) => Promise<void>,
 *   set: (text: string, message: string) => void, insert: (text: string, message: string) => void, jump: (at: number, length: number) => void,
 *   say: (text: string) => void, tell: (error: unknown) => void, prefs: () => Prefs, prefer: (change: Partial<Prefs>) => Promise<boolean>,
 * }} Desk ``part`` is what is marked, or everything
 */

/** Something that is rarely needed, behind a line that opens. @param {Host} host @param {string} title @param {...import('../../../web/static/kit/dom.js').Child} content */
export const fold = ({ h }, title, ...content) => h('details', { class: 'tx-fold' }, h('summary', {}, title), h('div', { class: 'stack fill' }, content));

/** A result in one line with a button that copies it. @param {Host} host @param {string} label @param {string} value */
export const copyLine = (host, label, value) => host.h('div', { class: 'tx-value' }, host.h('div', { class: 'grow stack stack-none' }, host.h('span', { class: 'soft small' }, label), host.h('code', {}, value)),
  host.button({ label: t('Copy'), about: label, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void host.copyText(value); } }));

/**
 * The fields for the choices of a step.
 * @param {Host} host @param {string} id @param {Record<string, Option>} [start] @param {() => void} [changed]
 * @returns {{ elements: HTMLElement[], values: () => Record<string, Option> }}
 */
export function optionFields(host, id, start = {}, changed = () => {}) {
  /** @type {Record<string, () => Option>} */
  const read = {};
  const elements = (OPS[id].fields || []).map(({ name, label, value, help, min, max, options }) => {
    const now = start[name] ?? value;
    if (options) { let chosen = String(now); read[name] = () => chosen; return host.choiceField({ label, options, value: chosen, onChange: next => { chosen = next; changed(); } }); }
    if (typeof value === 'boolean') { const field = host.switchField({ label, help, checked: !!now, onChange: changed }); read[name] = () => field.input.checked; return field.element; }
    const field = host.textField(typeof value === 'number' ? { label, help, type: 'number', min, max, value: now, steps: true, inputMode: 'numeric', on: { input: changed } } : { label, help, value: now, maxLength: 1000, on: { input: changed } });
    read[name] = typeof value === 'number' ? () => (field.input.value === '' ? value : Number(field.input.value)) : () => field.input.value;
    return field.element;
  });
  return { elements, values: () => Object.fromEntries(Object.entries(read).map(([name, get]) => [name, get()])) };
}

/** Buttons side by side. @param {Host} host @param {string} title @param {HTMLElement[]} buttons */
export const group = ({ h }, title, buttons) => h('section', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('div', { class: 'tx-pairs' }, buttons));

/** A table that can be moved sideways. @param {Host} host @param {string} label @param {string[] | null} head @param {(string | number)[][]} rows */
export const table = ({ h }, label, head, rows) => h('div', { class: 'tx-chars', tabIndex: 0, role: 'region', 'aria-label': label }, h('table', {}, head && h('thead', {}, h('tr', {}, head.map(name => h('th', { scope: 'col' }, name)))), h('tbody', {}, rows.map(row => h('tr', {}, row.map(cell => h('td', {}, String(cell))))))));

/** What a tool is good for, before anybody relies on it. @param {Host} host @param {boolean} safe @param {string} name @param {string} text */
export const verdict = ({ h, icon }, safe, name, text) => h('p', { class: `tx-verdict ${safe ? 'safe' : 'open'}` }, icon(safe ? 'shield-check' : 'shield-exclamation-point'), h('span', {}, h('strong', {}, name), ' ', text));
