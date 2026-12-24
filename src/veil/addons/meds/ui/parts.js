/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Meds writes amounts, schedules and what happened. Several of its pages use this.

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

/** Each form with its name, its icon, and what one and several of it are called. @type {Record<string, [string, string, string, string]>} */
export const FORMS = {
  tablet: ['Tablet', 'tablets', 'tablet', 'tablets'], capsule: ['Capsule', 'pill', 'capsule', 'capsules'], liquid: ['Liquid', 'droplet', 'mL', 'mL'],
  drops: ['Drops', 'droplet', 'drop', 'drops'], injection: ['Injection', 'syringe', 'injection', 'injections'], inhaler: ['Inhaler', 'spray-can', 'puff', 'puffs'],
  cream: ['Cream', 'heart-pulse', 'time', 'times'], patch: ['Patch', 'bandage', 'patch', 'patches'], other: ['Something else', 'pill', 'piece', 'pieces'],
};

/** What happened, with an icon and a quiet or a strong colour. @type {Record<string, [string, string, string]>} */
export const STATES = {
  taken: ['Taken', 'circle-check', 'md-good'], late: ['Taken late', 'circle-check', 'md-good'], skipped: ['Left out', 'skip-forward', 'soft'],
  missed: ['Missed', 'triangle-exclamation-point', 'md-missed'], due: ['Not ticked yet', 'clock', 'md-due'], open: ['Planned', 'circle', 'soft'],
};

/** @param {number} value */
export const number = value => value.toLocaleString(undefined, { maximumFractionDigits: 4 });

/** @param {number} count @param {string} one @param {string} [many] */
export const some = (count, one, many = `${one}s`) => `${number(count)} ${count === 1 ? one : many}`;

/** Such as "2 tablets". @param {number} amount @param {string} form */
export const pieces = (amount, form) => some(amount, FORMS[form][2], FORMS[form][3]);

/** The coloured sign of a medicine. @param {Host} host @param {{ form: string, colour: string }} medicine */
export const sign = (host, { form, colour }) => host.h('span', { class: `md-sign tag-${colour}` }, host.icon(FORMS[form][1]));

/** The names of the days of the week, Monday first. @param {'short' | 'long'} style @param {Host} host */
export const weekdays = (host, style) => Array.from({ length: 7 }, (_, index) => host.days.dayText(host.days.addDays('2024-01-01', index), { weekday: style }));

/** @param {Host} host @param {Plan} plan @param {string} form */
export function describe(host, plan, form) {
  const { timeText, dayText } = host.days;
  if (plan.kind === 'needed') {
    return [`${pieces(plan.amount, form)} when needed`, plan.gap && `at least ${some(plan.gap, 'hour')} apart`, plan.most && `at most ${some(plan.most, 'time')} a day`].filter(Boolean).join(', ');
  }
  const day = (/** @type {string} */ value) => dayText(value, { day: 'numeric', month: 'short', year: 'numeric' });
  const until = plan.until ? `, until ${day(plan.until)}` : '';
  if (plan.kind === 'hours') return `${pieces(plan.amount, form)} every ${plan.every === 1 ? 'hour' : some(plan.every, 'hour')}, counted from ${timeText(plan.at)}${until}`;
  const same = plan.times.every(item => item.amount === plan.times[0].amount);
  const list = plan.times.map(item => (same ? timeText(item.at) : `${pieces(item.amount, form)} at ${timeText(item.at)}`));
  const times = list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : list[0];
  const { days } = plan;
  const names = weekdays(host, 'short');
  const when = days.kind === 'all' ? 'every day' : days.kind === 'week' ? `on ${days.on.map(item => names[item - 1]).join(', ')}`
    : days.on === 1 ? `every ${some(days.off + 1, 'day')}` : `for ${some(days.on, 'day')}, then ${some(days.off, 'day')} without`;
  return `${same ? `${pieces(plan.times[0].amount, form)} at ${times}` : times}, ${when}${until}`;
}

/** When something happened, such as 8:30, or with its day if that is another one. @param {Host} host @param {string} at @param {string} day */
export const moment = (host, at, day) => `${at.slice(0, 10) === day ? '' : `${host.days.dayText(at.slice(0, 10), { day: 'numeric', month: 'short' })}, `}${host.days.timeText(at.slice(11))}`;

/** @param {Counts} counts */
export const counted = counts => [counts.taken + counts.late && `${number(counts.taken + counts.late)} taken`, counts.late && `${number(counts.late)} of them late`, counts.skipped && `${number(counts.skipped)} left out`, counts.missed && `${number(counts.missed)} missed`].filter(Boolean).join(', ') || 'Nothing planned';

/** Ask when something was taken. @param {Host} host @param {string} title @param {string} now such as 2026-03-09T08:30 @param {string} [usual] @returns {Promise<string | undefined>} */
export const askWhen = (host, title, now, usual) => host.askTime({ title, value: (usual || now).slice(11) });
