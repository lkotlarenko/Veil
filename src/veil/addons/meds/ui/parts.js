/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Meds writes amounts, schedules and what happened. Several of its pages use this.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ kind: 'all' } | { kind: 'week', on: number[] } | { kind: 'cycle', on: number, off: number }} Days
 * @typedef {{ kind: 'times', times: { at: string, amount: number }[], days: Days, from: string, until: string }
 *   | { kind: 'hours', every: number, at: string, amount: number, from: string, until: string } | { kind: 'needed', amount: number, gap: number, most: number }} Plan
 * @typedef {{ id: number, name: string, strength: number | null, unit: string, form: string, colour: string, note: string, photo: string, stock: number | null, low: number,
 *   remind: boolean, archived: boolean, version: number, plan: Plan, dose: string, empty?: string }} Medicine
 * @typedef {{ id: number, medicine: number, name: string, dose: string, form: string, colour: string, slot: string, state: 'taken' | 'late' | 'skipped' | 'due' | 'open' | 'missed', amount: number, at: string, note: string }} Dose
 * @typedef {{ taken: number, late: number, skipped: number, missed: number, rate: number | null }} Counts
 * @typedef {{ element: HTMLElement, show: (rest: string) => Promise<unknown> | void, changed?: () => void }} View
 */

/** @param {number} value */
export const number = value => value.toLocaleString(LOCALE, { maximumFractionDigits: 4 });

/** Half a tablet is an amount, too. @param {number} count @param {string} one @param {string} other */
const amounts = (count, one, other) => many(count, one, other).replace(count.toLocaleString(LOCALE), number(count));

/** Each form with its name, its icon, and how much of it. @type {Record<string, [string, string, (count: number) => string]>} */
export const FORMS = {
  tablet: [t('Tablet'), 'tablets', count => amounts(count, '{n} tablet', '{n} tablets')], capsule: [t('Capsule'), 'pill', count => amounts(count, '{n} capsule', '{n} capsules')], liquid: [t('Liquid'), 'droplet', count => amounts(count, '{n} mL', '{n} mL')],
  drops: [t('Drops'), 'droplet', count => amounts(count, '{n} drop', '{n} drops')], injection: [t('Injection'), 'syringe', count => amounts(count, '{n} injection', '{n} injections')], inhaler: [t('Inhaler'), 'spray-can', count => amounts(count, '{n} puff', '{n} puffs')],
  cream: [t('Cream'), 'heart-pulse', count => amounts(count, '{n} time', '{n} times')], patch: [t('Patch'), 'bandage', count => amounts(count, '{n} patch', '{n} patches')], other: [t('Something else'), 'pill', count => amounts(count, '{n} piece', '{n} pieces')],
};

/** What happened, with an icon and a quiet or a strong colour. @type {Record<string, [string, string, string]>} */
export const STATES = {
  taken: [t('Taken'), 'circle-check', 'md-good'], late: [t('Taken late'), 'circle-check', 'md-good'], skipped: [t('Left out'), 'skip-forward', 'soft'],
  missed: [t('Missed'), 'triangle-exclamation-point', 'md-missed'], due: [t('Not ticked yet'), 'clock', 'md-due'], open: [t('Planned'), 'circle', 'soft'],
};

/** Such as "2 tablets". @param {number} amount @param {string} form */
export const pieces = (amount, form) => FORMS[form][2](amount);

/** The coloured sign of a medicine. @param {Host} host @param {{ form: string, colour: string }} medicine */
export const sign = (host, { form, colour }) => host.h('span', { class: `md-sign tag-${colour}` }, host.icon(FORMS[form][1]));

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
  const times = list.length > 1 ? t`${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : list[0];
  const { days } = plan;
  const names = weekdays(host, 'short');
  const when = days.kind === 'all' ? t('every day') : days.kind === 'week' ? t`on ${days.on.map(item => names[item - 1]).join(', ')}`
    : days.on === 1 ? many(days.off + 1, 'every {n} day', 'every {n} days') : t`for ${many(days.on, '{n} day', '{n} days')}, then ${many(days.off, '{n} day', '{n} days')} without`;
  return `${same ? t`${pieces(plan.times[0].amount, form)} at ${times}` : times}, ${when}${until}`;
}

/** When something happened, such as 8:30, or with its day if that is another one. @param {Host} host @param {string} at @param {string} day */
export const moment = (host, at, day) => `${at.slice(0, 10) === day ? '' : `${host.days.dayText(at.slice(0, 10), { day: 'numeric', month: 'short' })}, `}${host.days.timeText(at.slice(11))}`;

/** @param {Counts} counts */
export const counted = counts => [counts.taken + counts.late && t`${number(counts.taken + counts.late)} taken`, counts.late && t`${number(counts.late)} of them late`, counts.skipped && t`${number(counts.skipped)} left out`, counts.missed && t`${number(counts.missed)} missed`].filter(Boolean).join(', ') || t('Nothing planned');

/** Ask when something was taken. @param {Host} host @param {string} title @param {string} now such as 2026-03-09T08:30 @param {string} [usual] @returns {Promise<string | undefined>} */
export const askWhen = (host, title, now, usual) => host.askTime({ title, value: (usual || now).slice(11) });
