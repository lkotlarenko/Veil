/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tips of Health in the demo, like addons/health/advice.py. tests/test_ui_site_health.py compares both.

import { addDays, daysBetween } from '../kit/days.js';
import { many, number, t } from '../kit/i18n.js';
import { rounded } from './numbers.js';

/** @typedef {Map<string, number>} Days */
/**
 * @typedef {{ today: string, height: number | null, weights: Days, sleep: Days, checked: string[], drunk: Days, waterGoal: number, waterStreak: number, weightGoal: [number | null, number | null], habits: { name: string, days: number }[] }} Known
 * @typedef {{ id: string, icon: string, title: string, lines: string[], goal: [string, number | null, number | null] | null, add: string, care: boolean }} Tip
 */

const [WEEK, OLD, GENTLE, STEADY] = [7, 90, 1, 0.2];
/** @param {number} value @param {number} [digits] */
const kilos = (value, digits = 1) => `${number(rounded(value, digits))} kg`;
/** @param {number} value */
const drink = value => `${number(rounded(value / 1000, 2))} l`;
/** @param {number[]} all */
const mean = all => all.reduce((sum, one) => sum + one, 0) / all.length;
/** @param {string} id @param {string} icon @param {string} title @param {string[]} lines @param {Partial<Tip>} [more] @returns {Tip} */
const tip = (id, icon, title, lines, more) => ({ id, icon, title, lines, goal: null, add: '', care: false, ...more });

/** @param {Known} known @returns {Tip[]} */
export function advice(known) {
  /** The values of seven days that end some days before today. @param {Days} days @param {number} [back] */
  const week = (days, back = 0) => { const end = addDays(known.today, -back); return [...days].filter(([day]) => day > addDays(end, -WEEK) && day <= end).map(([, value]) => value); };
  const now = week(known.weights), earlier = week(known.weights, WEEK), last = [...known.weights].pop();
  const weight = now.length ? mean(now) : last && daysBetween(last[0], known.today) <= OLD ? last[1] : null;
  const change = now.length > 1 && earlier.length > 1 ? mean(now) - mean(earlier) : null;
  const { height } = known;
  const reference = height !== null && height >= 120 && height <= 230 ? [18.5, 24.9].map(index => index * (height / 100) ** 2) : null;

  const range = () => {
    const title = t('Your weight range');
    if (height === null) return tip('range', 'ruler', title, [t('Write down your height once, and Health shows the usual weight range for it.')], { add: 'height' });
    if (!reference) return null;
    const [low, high] = reference;
    const lines = [t('For adults who are {height} tall, the usual reference range is {low} to {high}.', { height: `${number(rounded(height, 1))} cm`, low: kilos(low), high: kilos(high) })];
    if (weight === null) return tip('range', 'scale', title, [...lines, t('Write down your weight to see where you are.')], { add: 'weight' });
    const step = weight > high ? Math.max(high, weight * 0.95) : high;
    lines.push(weight < low ? t('Your average of {weight} is below it. That can have many reasons. Please talk to a doctor about it.', { weight: kilos(weight) })
      : weight <= high ? t('Your average of {weight} is inside of it. There is nothing to change.', { weight: kilos(weight) })
        : t('Your average of {weight} is above it. If you want to change that, a small first step is enough: around {step} already does your body good.', { weight: kilos(weight), step: kilos(step) }));
    return tip('range', 'scale', title, [...lines, t('The range knows nothing about your muscles, your age or your build.')], { goal: ['weight', rounded(low, 1), rounded(step, 1)], care: weight < low });
  };

  const trend = () => {
    if (weight === null) return null;
    const title = t('How your weight changes');
    if (change === null) return tip('trend', 'chart-line', title, [t('With at least two weights in each of two weeks, Health shows here how it changes. The average of a week says more than a single day.')]);
    if (Math.abs(change) < STEADY) return tip('trend', 'chart-line', title, [t('Your weight is steady. Ups and downs from day to day are mostly water.')]);
    const amount = kilos(Math.abs(change));
    const lines = [change > 0 ? t('You gained about {amount} in a week.', { amount }) : t('You lost about {amount} in a week.', { amount })];
    const low = change < 0 && !!reference && weight < reference[0], fast = Math.abs(change) > GENTLE;
    if (low) lines.push(t('You are already below the usual range. Please talk to a doctor soon.'));
    else if (fast) lines.push(t('That is fast. Up to {gentle} a week is gentle on the body, and lasts better. If you did not mean to, please talk to a doctor.', { gentle: kilos(GENTLE, 0) }));
    else if (change < 0) {
      lines.push(t('That is a gentle pace, one that people can keep.'));
      const goal = known.weightGoal[1];
      const weeks = goal === null || goal >= weight || (reference && goal < reference[0]) ? 0 : rounded((weight - goal) / -change, 0);
      if (goal !== null && weeks > 0 && weeks <= 104) lines.push(many(weeks, 'Like this, you reach {goal} in about one week.', 'Like this, you reach {goal} in about {n} weeks.', { goal: kilos(goal) }));
    }
    return tip('trend', 'chart-line', title, lines, { care: low || fast });
  };

  const water = () => {
    const title = t('Enough to drink');
    if (weight === null) return tip('water', 'glass-water', title, [t('With your weight, Health can suggest how much to drink in a day.')], { add: 'weight' });
    const aim = Math.min(3500, Math.max(1500, rounded(weight * 0.3, 0) * 100));
    const lines = [t('For your weight, about {aim} a day is a good aim. You need more when it is hot or when you do sports.', { aim: drink(aim) })];
    const days = week(known.drunk), reached = days.filter(value => value >= known.waterGoal).length;
    if (days.length >= 4 && reached < 2) lines.push(t('Your goal of {goal} was hard to reach lately. A smaller one that you do reach helps more, for example {next}.', { goal: drink(known.waterGoal), next: drink(rounded((mean(days) + 200) / 100, 0) * 100) }));
    else if (reached) lines.push(many(reached, 'You reached your goal on one of the last seven days.', 'You reached your goal on {n} of the last seven days.'));
    return tip('water', 'glass-water', title, [...lines, t('With an illness of the heart or the kidneys, ask your doctor how much is right.')], { goal: ['water', aim, null] });
  };

  const sleep = () => {
    const title = t('Your sleep'), days = week(known.sleep);
    if (days.length < 3) return tip('sleep', 'moon', title, [t('Write down your sleep on a few days, and Health looks at the average here. Most adults need 7 to 9 hours.')]);
    const hours = mean(days);
    const lines = [t('You slept {hours} hours a night on average this week. Most adults need 7 to 9.', { hours: number(rounded(hours, 1)) }),
      hours < 7 ? t('Going to bed a quarter of an hour earlier for some days is an easy start. A fixed time helps, too.') : hours > 9 ? t('If you still feel tired, tell your doctor about it.') : t('That is just right.')];
    if (Math.max(...days) - Math.min(...days) >= 3) lines.push(t('Your nights differ a lot. The body likes to go to bed and get up at about the same time.'));
    return tip('sleep', 'moon', title, lines);
  };

  const going = () => {
    const days = new Set(known.checked), lines = [];
    let day = days.has(known.today) ? known.today : addDays(known.today, -1), run = 0; // Today is not over yet.
    while (days.has(day)) { run += 1; day = addDays(day, -1); }
    if (run > 1) lines.push(t('You wrote down {n} days in a row.', { n: number(run) }));
    if (known.waterStreak > 1) lines.push(t('You drank enough on {n} days in a row.', { n: number(known.waterStreak) }));
    const [best] = [...known.habits].sort((a, b) => b.days - a.days);
    if (best?.days > 1) lines.push(t('“{habit}”: {n} days. Every one of them counts.', { habit: best.name, n: number(best.days) }));
    if (!lines.length) lines.push(t('Start small: ten seconds in the evening are enough. A missed day is no failure, just go on.'));
    return tip('going', 'flame', t('Keeping at it'), lines);
  };

  return [range(), trend(), water(), sleep(), going()].filter(item => item !== null);
}
