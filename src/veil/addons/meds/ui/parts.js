/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Meds writes amounts, schedules and what happened. Several of its pages use this.

import { LOCALE, many, t, together } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ kind: 'all' } | { kind: 'week', on: number[] } | { kind: 'cycle', on: number, off: number } | { kind: 'every', days: number }} Days
 * @typedef {{ kind: 'times', times: { at: string, amount: number }[], days: Days, from: string, until: string }
 *   | { kind: 'hours', every: number, at: string, amount: number, from: string, until: string } | { kind: 'needed', amount: number, gap: number, most: number }} Plan
 * @typedef {{ id: number, name: string, strength: number | null, unit: string, form: string, colour: string, note: string, photo: string, stock: number | null, low: number,
 *   remind: boolean, archived: boolean, version: number, plan: Plan, dose: string, empty?: string, next?: string, last_refill?: number }} Medicine
 * @typedef {{ id: number, medicine: number, name: string, dose: string, form: string, colour: string, photo: string, slot: string, state: 'taken' | 'late' | 'skipped' | 'due' | 'open' | 'missed', amount: number, at: string, note: string }} Dose
 * @typedef {{ taken: number, late: number, skipped: number, missed: number, rate: number | null }} Counts
 * @typedef {{ element: HTMLElement, show: (rest: string) => Promise<unknown> | void, changed?: () => void }} View
 */

/** @param {number} value */
export const number = value => value.toLocaleString(LOCALE, { maximumFractionDigits: 4 });

/** Half a tablet is an amount, too. @param {number} count @param {string} text */
const exact = (count, text) => text.replace(count.toLocaleString(LOCALE), number(count));

/** Each form with its name, its icon, and how much of it. @type {Record<string, [string, string, (count: number) => string]>} */
export const FORMS = {
  tablet: [t('Tablet'), 'tablets', count => exact(count, many(count, '{n} tablet', '{n} tablets'))], capsule: [t('Capsule'), 'pill', count => exact(count, many(count, '{n} capsule', '{n} capsules'))], liquid: [t('Liquid'), 'droplet', count => exact(count, many(count, '{n} mL', '{n} mL'))],
  drops: [t('Drops'), 'droplet', count => exact(count, many(count, '{n} drop', '{n} drops'))], injection: [t('Injection'), 'syringe', count => exact(count, many(count, '{n} injection', '{n} injections'))], inhaler: [t('Inhaler'), 'spray-can', count => exact(count, many(count, '{n} puff', '{n} puffs'))],
  cream: [t('Cream'), 'heart-pulse', count => exact(count, many(count, '{n} time', '{n} times'))], patch: [t('Patch'), 'bandage', count => exact(count, many(count, '{n} patch', '{n} patches'))], other: [t('Something else'), 'pill', count => exact(count, many(count, '{n} piece', '{n} pieces'))],
};

/** What happened, with an icon and a quiet or a strong colour. @type {Record<string, [string, string, string]>} */
export const STATES = {
  taken: [t('Taken'), 'circle-check', 'md-good'], late: [t('Taken late'), 'circle-check', 'md-good'], skipped: [t('Skipped'), 'skip-forward', 'soft'],
  missed: [t('Missed'), 'triangle-exclamation-point', 'md-missed'], due: [t('Not confirmed yet'), 'clock', 'md-due'], open: [t('Planned'), 'circle', 'soft'],
};

/** Such as "2 tablets". @param {number} amount @param {string} form */
export const pieces = (amount, form) => FORMS[form][2](amount);

/** The coloured sign of a medicine. @param {Host} host @param {{ form: string, colour: string }} medicine */
export const sign = (host, { form, colour }) => host.h('span', { class: `md-sign tag-${colour}` }, host.icon(FORMS[form][1]));

/** Look at the photo of a medicine in full size. @param {Host} host @param {{ name: string, photo: string }} medicine */
export const look = (host, { name, photo }) => host.openViewer({ count: () => 1, item: () => ({ name: t`Photo of ${name}`, sources: [{ url: host.url(`photo/${photo}`), kind: 'image' }] }) }, 0);

/** Its photo, which opens in full size, or its sign. @param {Host} host @param {{ name: string, form: string, colour: string, photo: string }} medicine */
export const face = (host, medicine) => (!medicine.photo ? sign(host, medicine) : host.h('button', { type: 'button', class: 'md-face', 'aria-label': t`Show the photo of ${medicine.name}`, on: { click: () => { void look(host, medicine); } } },
  host.h('img', { class: 'private', src: host.url(`photo/${medicine.photo}`), alt: '', loading: 'lazy' })));

/** The names of the days of the week, Monday first. @param {'short' | 'long'} style @param {Host} host */
export const weekdays = (host, style) => Array.from({ length: 7 }, (_, index) => host.days.dayText(host.days.addDays('2024-01-01', index), { weekday: style }));

/** @param {Host} host @param {Plan} plan @param {string} form */
export function describe(host, plan, form) {
  const { timeText, dayText } = host.days;
  if (plan.kind === 'needed') {
    return [t`${pieces(plan.amount, form)} when needed`, plan.gap && many(plan.gap, 'at least {n} hour apart', 'at least {n} hours apart'), plan.most && many(plan.most, 'at most {n} time a day', 'at most {n} times a day')].filter(Boolean).join(', ');
  }
  const day = (/** @type {string} */ value) => dayText(value, { day: 'numeric', month: 'short', year: 'numeric' });
  const until = plan.until ? t`, until ${day(plan.until)}` : '';
  if (plan.kind === 'hours') return many(plan.every, '{0} every hour, counted from {1}{2}', '{0} every {n} hours, counted from {1}{2}', pieces(plan.amount, form), timeText(plan.at), until);
  const same = plan.times.every(item => item.amount === plan.times[0].amount);
  const list = plan.times.map(item => (same ? timeText(item.at) : t`${pieces(item.amount, form)} at ${timeText(item.at)}`));
  const times = together(list);
  const { days } = plan;
  const names = weekdays(host, 'short');
  const when = days.kind === 'all' ? t('every day') : days.kind === 'week' ? t`on ${days.on.map(item => names[item - 1]).join(', ')}`
    : days.kind === 'every' ? many(days.days, 'every {n} day', 'every {n} days') : days.on === 1 ? many(days.off + 1, 'every {n} day', 'every {n} days') : t`for ${many(days.on, '{n} day', '{n} days')}, then ${many(days.off, '{n} day', '{n} days')} without`;
  return `${same ? t`${pieces(plan.times[0].amount, form)} at ${times}` : times}, ${when}${until}`;
}

/** When something happened, such as 8:30, or with its day if that is another one. @param {Host} host @param {string} at @param {string} day */
export const moment = (host, at, day) => `${at.slice(0, 10) === day ? '' : `${host.days.dayText(at.slice(0, 10), { day: 'numeric', month: 'short' })}, `}${host.days.timeText(at.slice(11))}`;

/** @param {Counts} counts */
export const counted = ({ taken, late, skipped, missed }) => [
  taken + late && many(taken + late, '{n} taken', '{n} taken'), late && many(late, '{n} of them late', '{n} of them late'), skipped && many(skipped, '{n} skipped', '{n} skipped'), missed && many(missed, '{n} missed', '{n} missed'),
].filter(Boolean).join(', ') || t('Nothing planned');

/** The next moment of a schedule, such as "Tuesday, March 10, 9:00 AM". @param {Host} host @param {string} at @param {string} today */
export const coming = (host, at, today) => `${at.slice(0, 10) === today ? t('today') : at.slice(0, 10) === host.days.addDays(today, 1) ? t('tomorrow') : host.days.dayText(at.slice(0, 10), { weekday: 'long', day: 'numeric', month: 'long' })}, ${host.days.timeText(at.slice(11))}`;

/** Write down that there is more now. @param {Host} host @param {Medicine} medicine @returns {Promise<boolean>} whether something changed */
export async function refill(host, medicine) {
  const { h, fill, button } = host;
  let changed = false;
  const field = host.textField({ label: t('How many did you get?'), type: 'number', inputMode: 'decimal', min: 0, step: 'any', first: true, value: medicine.last_refill || '' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const dialog = host.openDialog({ title: t('Refill'), content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    if (!field.input.value) { fill(problem, t('Enter a number.')); return; }
    try { await host.api('refill', { id: medicine.id, count: Number(field.input.value) }); changed = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
  } } }, h('p', { class: 'soft' }, medicine.stock === null ? t('From now on, every confirmed dose is subtracted.') : t`There are ${pieces(medicine.stock, medicine.form)} left. The new ones are added.`), field.element, medicine.last_refill ? h('p', { class: 'soft small' }, t('This is as many as the last time.')) : null, problem,
  h('div', { class: 'dialog-actions' }, button({ label: t('Add'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return changed;
}

/** Ask when something was taken. @param {Host} host @param {string} title @param {string} now such as 2026-03-09T08:30 @param {string} [usual] @returns {Promise<string | undefined>} */
export const askWhen = (host, title, now, usual) => host.askTime({ title, value: (usual || now).slice(11) });
