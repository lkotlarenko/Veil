/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Units, names and the parts that several pages of Health use. Everything is kept in kilograms, centimetres and millilitres.

import { LOCALE, many, number, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ element: HTMLElement, show: (rest: string) => Promise<unknown> | void, changed?: () => void }} View
 * @typedef {{ id: number, what: string, name: string, kind: 'scale' | 'number' | 'yes', unit: string, icon: string, colour: string, archived: boolean }} Tracker
 * @typedef {{ today: string, now: string, icons: string[], colours: string[], pounds: boolean, ounces: boolean, trackers: Tracker[], milestones: number[] }} Basics
 * @typedef {{ id: number, what: string, day: string, time: string, value: number, second: number | null, note: string }} Value
 * @typedef {{ id: number, name: string, kind: 'quit' | 'build', began: string, reason: string, helps: string, icon: string, colour: string, archived: boolean, days: number, hours?: number, longest: number, total: number, next: number, runs: number, today: boolean }} Habit
 */

/** @type {Record<string, { label: string, icon: string, unit: string, digits: number }>} */
export const METRICS = {
  weight: { label: t('Weight'), icon: 'scale', unit: 'kg', digits: 1 }, fat: { label: t('Body fat'), icon: 'percent', unit: '%', digits: 1 }, waist: { label: t('Waist'), icon: 'ruler', unit: 'cm', digits: 1 },
  hip: { label: t('Hips'), icon: 'ruler', unit: 'cm', digits: 1 }, chest: { label: t('Chest'), icon: 'ruler', unit: 'cm', digits: 1 }, height: { label: t('Height'), icon: 'move-vertical', unit: 'cm', digits: 1 },
  pulse: { label: t('Resting pulse'), icon: 'heart-pulse', unit: '/min', digits: 0 }, pressure: { label: t('Blood pressure'), icon: 'activity', unit: 'mmHg', digits: 0 },
};
/** @type {Record<string, { label: string, icon: string }>} */
const DAILY = { water: { label: t('Water'), icon: 'glass-water' }, sleep: { label: t('Sleep'), icon: 'moon' }, mood: { label: t('Mood'), icon: 'smile' }, energy: { label: t('Energy'), icon: 'zap' } };
export const MOODS = [t('Very bad'), t('Bad'), t('Fine'), t('Good'), t('Very good')];
export const FACES = ['frown', 'annoyed', 'meh', 'smile', 'laugh'];

/** What can have a trend, with its name and its icon. @param {Basics} basics @param {string} what */
export function nameOf(basics, what) {
  const tracker = basics.trackers.find(one => one.what === what);
  return METRICS[what] || DAILY[what] || (tracker ? { label: tracker.name, icon: tracker.icon } : { label: what, icon: 'star' });
}

/** How a value is shown: by what it is divided, and its unit. @param {Basics} basics @param {string} what @returns {{ by: number, unit: string, digits: number }} */
export function unitOf(basics, what) {
  if (what === 'water') return basics.ounces ? { by: 29.5735295625, unit: 'fl oz', digits: 0 } : { by: 1, unit: 'ml', digits: 0 };
  const tracker = basics.trackers.find(one => one.what === what);
  if (tracker) return { by: 1, unit: tracker.unit, digits: tracker.kind === 'number' ? 2 : 0 };
  const metric = METRICS[what];
  if (!metric) return { by: 1, unit: what === 'sleep' ? 'h' : '', digits: 2 };
  if (basics.pounds && metric.unit === 'kg') return { by: 0.45359237, unit: 'lb', digits: 1 };
  if (basics.pounds && metric.unit === 'cm') return { by: 2.54, unit: 'in', digits: 1 };
  return { by: 1, unit: metric.unit, digits: metric.digits };
}

/** @param {number} hours */
export const sleepText = hours => { const minutes = Math.round(hours * 60); return minutes % 60 ? t`${Math.floor(minutes / 60)} h ${minutes % 60} min` : t`${minutes / 60} h`; };

/** A value with its unit, such as "70.5 kg". @param {Basics} basics @param {string} what @param {number} value @param {number | null} [second] */
export function valueText(basics, what, value, second = null) {
  if (what === 'sleep') return sleepText(value);
  if (what === 'water' && !basics.ounces && value >= 1000) return `${(value / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 2 })} l`;
  if (what === 'mood') return MOODS[Math.round(value) - 1];
  const tracker = basics.trackers.find(one => one.what === what);
  if (tracker?.kind === 'yes') return value ? t('Yes') : t('No');
  if (what === 'energy' || tracker?.kind === 'scale') return t`${value.toLocaleString(LOCALE, { maximumFractionDigits: 1 })} of 5`;
  const { by, unit, digits } = unitOf(basics, what);
  const said = (value / by).toLocaleString(LOCALE, { maximumFractionDigits: digits });
  return `${second === null ? said : `${said}/${number(Math.round(second))}`}${unit === '%' || unit.startsWith('/') ? '' : ' '}${unit}`.trim();
}

/** Read "70,5" and "70.5" alike. @param {string} text */
export const readNumber = text => { const clean = text.trim().replace(/\s/g, '').replace(',', '.'); return /^-?\d*\.?\d+$|^-?\d+\.$/.test(clean) ? Number(clean) : null; };

/**
 * A field for a number in the unit that somebody chose.
 * @param {Host} host @param {Basics} basics @param {{ what: string, label?: string, value?: number | null, help?: string, first?: boolean }} options
 */
export function numberField(host, basics, { what, label, value = null, help, first }) {
  const { by, unit, digits } = unitOf(basics, what);
  const field = host.textField({ label: `${label || nameOf(basics, what).label}${unit ? ` (${unit})` : ''}`, help, first, inputMode: 'decimal', maxLength: 12, value: value === null ? '' : (value / by).toLocaleString(LOCALE, { useGrouping: false, maximumFractionDigits: digits }) });
  return { element: field.element, input: field.input, read: () => { const found = readNumber(field.input.value); return found === null ? null : found * by; } };
}

/** A round sign in one of the colours. @param {Host} host @param {string} icon @param {string} [colour] */
export const sign = (host, icon, colour = 'blue') => host.h('span', { class: `hl-sign tag-${colour}`, 'aria-hidden': 'true' }, host.icon(icon));

/** @param {number} days */
export const daysText = days => many(days, 'One day', '{n} days');
/** @param {number} days */
export const milestoneText = days => (days >= 365 && days % 365 === 0 ? many(days / 365, 'One year', '{n} years') : daysText(days));

/**
 * A small form in a dialog. ``read`` returns what to send, or a problem to show.
 * @param {Host} host
 * @param {{ title: string, about?: string, fields: (HTMLElement | false | null | undefined)[], path: string, read: () => Record<string, unknown> | string, remove?: { path: string, id: number, title: string, text: string }, word?: string }} options
 * @returns {Promise<boolean>} whether something changed
 */
export async function formDialog(host, { title, about, fields, path, read, remove, word = t('Save') }) {
  const { h, button, fill } = host;
  let changed = false;
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = button({ label: word, type: 'submit', kind: 'primary' });
  const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    const data = read();
    if (typeof data === 'string') { fill(problem, data); return; }
    save.disabled = true;
    fill(problem);
    try { await host.api(path, data); changed = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); } finally { save.disabled = false; }
  } } }, about && h('p', { class: 'soft' }, about), ...fields, problem, h('div', { class: 'dialog-actions' }, remove && button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: async () => {
    if (!await host.ask({ title: remove.title, text: remove.text, confirm: t('Delete') })) return;
    if (await host.attempt(() => host.api(remove.path, { id: remove.id }))) { changed = true; dialog.close(); }
  } }), save))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return changed;
}

/** @type {Record<string, string>} */
const SIGNS = {
  heart: t('Heart'), star: t('Star'), sun: t('Sun'), moon: t('Moon'), flame: t('Flame'), leaf: t('Leaf'), coffee: t('Coffee'), 'glass-water': t('Glass of water'), 'cup-soda': t('Paper cup'), milk: t('Bottle'), beer: t('Beer'), wine: t('Wine'),
  'cigarette-off': t('No smoking'), smartphone: t('Phone'), 'gamepad-2': t('Gamepad'), candy: t('Sweets'), footprints: t('Steps'), dumbbell: t('Dumbbell'), bike: t('Bicycle'), 'book-open': t('Book'), brain: t('Brain'), smile: t('Smile'), pill: t('Pill'),
  'shower-head': t('Shower'), bed: t('Bed'), apple: t('Apple'), salad: t('Salad'), target: t('Target'),
};

/** One of a few signs. @param {Host} host @param {string[]} names @param {string} value */
export function iconField(host, names, value) {
  const { h } = host;
  const id = `hl-icons-${Math.random().toString(36).slice(2)}`;
  const buttons = names.map(name => h('button', { type: 'button', class: 'hl-icon', 'aria-label': SIGNS[name] || name, 'aria-pressed': String(name === value), on: { click: () => { value = name; buttons.forEach((other, index) => other.setAttribute('aria-pressed', String(names[index] === name))); } } }, host.icon(name)));
  return { element: h('div', { class: 'field' }, h('span', { class: 'label', id }, t('Sign')), h('div', { class: 'hl-icons', role: 'group', 'aria-labelledby': id }, buttons)), read: () => value };
}

/** A day of the past with a time. @param {Host} host @param {Basics} basics @param {{ day?: string, time?: string }} [value] */
export function whenField(host, basics, { day = basics.today, time = basics.now } = {}) {
  const chosen = host.dayField({ label: t('Day'), value: day, today: basics.today, onChange: () => {} });
  const clock = host.timeField({ label: t('Time'), value: time, onChange: () => {} });
  return { element: host.h('div', { class: 'hl-pair' }, chosen.element, clock.element), day: () => chosen.read(), time: () => clock.read() };
}

/** Keep the focus where it was after a page was drawn again. @param {HTMLElement} element @param {() => void} draw */
export function keepingFocus(element, draw) {
  const row = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.dataset.row : undefined;
  draw();
  if (row) /** @type {HTMLElement | null} */ (element.querySelector(`[data-row="${CSS.escape(row)}"]`))?.focus({ preventScroll: true });
}
