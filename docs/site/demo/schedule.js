/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// When a card comes back: the usual options of addons/cards/fsrs.py and schedule.py.

import { many, t } from '../kit/i18n.js';

/** @typedef {{ state: number, due: number, step: number, days: number, memory: { s: number, d: number } | null, last: number | null, reps: number, lapses: number }} Plan */

const W = [0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542];
const DECAY = -W[20];
const FACTOR = 0.9 ** (1 / DECAY) - 1;
const MINUTE = 60;
const DAY = 86400;
const STEPS = [MINUTE, 10 * MINUTE];
const AGAIN_STEP = 10 * MINUTE;

const between = (/** @type {number} */ value, /** @type {number} */ low, /** @type {number} */ high) => Math.min(Math.max(value, low), high);
const startDifficulty = (/** @type {number} */ rating) => W[4] - Math.exp(W[5] * (rating - 1)) + 1;

/** A study day begins at 4 in the morning. @param {number} moment in seconds */
export function dayOf(moment) {
  const date = new Date((moment - 4 * 3600) * 1000);
  return Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / (DAY * 1000);
}
/** @param {number} day */
export function startOf(day) {
  const date = new Date(day * DAY * 1000);
  return new Date(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate(), 4).getTime() / 1000;
}

/** @param {{ s: number, d: number } | null} memory @param {number} rating @param {number} days since the last answer */
function remember(memory, rating, days) {
  if (!memory) return { s: W[rating - 1], d: between(startDifficulty(rating), 1, 10) };
  const { s, d } = memory;
  let next;
  if (days < 1) {
    const growth = Math.exp(W[17] * (rating - 3 + W[18])) * s ** -W[19];
    next = s * (rating === 1 ? growth : Math.max(growth, 1));
  } else {
    const chance = (1 + FACTOR * days / s) ** DECAY;
    next = rating === 1
      ? Math.min(W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * Math.exp(W[14] * (1 - chance)), s / Math.exp(W[17] * W[18]))
      : s * (1 + Math.exp(W[8]) * (11 - d) * s ** -W[9] * (Math.exp(W[10] * (1 - chance)) - 1) * (rating === 2 ? W[15] : 1) * (rating === 4 ? W[16] : 1));
  }
  const damped = d + (10 - d) * -W[6] * (rating - 3) / 9;
  return { s: between(next, 0.001, 36500), d: between(W[7] * startDifficulty(4) + (1 - W[7]) * damped, 1, 10) };
}

/** What an answer from 1 to 4 does to a card. @template {Plan} T @param {T} card @param {number} rating @param {number} now @returns {T} */
export function plan(card, rating, now) {
  const today = dayOf(now);
  const gap = card.last === null ? 0 : Math.max(0, today - dayOf(card.last));
  const next = { ...card, memory: remember(card.memory, rating, gap), last: now, reps: card.reps + 1 };
  const review = () => {
    const days = between(Math.round(next.memory.s), 1, 36500);
    return { ...next, state: 2, step: 0, days, due: startOf(today + days) };
  };
  if (card.state === 2) return rating > 1 ? review() : { ...next, lapses: card.lapses + 1, state: 3, step: 0, days: 0, due: now + AGAIN_STEP };
  const steps = card.state === 3 ? [AGAIN_STEP] : STEPS;
  let step = Math.min(card.step, steps.length - 1);
  if (rating === 4 || (rating === 3 && step + 1 >= steps.length)) return review();
  let wait = steps[step];
  if (rating === 1) [step, wait] = [0, steps[0]];
  else if (rating === 3) { step += 1; wait = steps[step]; } else if (step === 0) wait = steps.length > 1 ? (steps[0] + steps[1]) / 2 : steps[0] * 1.5;
  return { ...next, state: card.state || 1, step, days: 0, due: now + wait };
}

/** @param {number} days */
export function daysText(days) {
  if (days < 30) return many(days, '{n} day', '{n} days');
  const value = Math.round((days < 365 ? days / 30.4 : days / 365) * 10) / 10;
  return days < 365 ? many(value, '{n} month', '{n} months') : many(value, '{n} year', '{n} years');
}

/** When a card would come back after each of the four answers. @param {Plan} card @param {number} now */
export const waits = (card, now) => [1, 2, 3, 4].map(rating => {
  const next = plan(card, rating, now);
  return next.state === 2 ? daysText(next.days) : t`${Math.max(1, Math.round((next.due - now) / MINUTE))} min`;
});
