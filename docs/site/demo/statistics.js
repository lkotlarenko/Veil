/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How somebody uses the demo, like core/statistics.py. The first weeks are examples, so that there is something to see.

import { LOCALE, many, t } from '../kit/i18n.js';
import { cards } from './cards.js';
import { kana } from './kana.js';
import { meds } from './meds.js';
import { keep } from './store.js';

/** @typedef {{ id: string, name: string, icon: string }} Tool */

const DAY = 864e5;
const RANGES = [7, 30, 365];
const PAUSE = 60_000;
const EXAMPLES = ['cards', 'notes', 'kana', 'math', 'calendar'];
/** Whole days since 1970 where this browser is. */
const today = () => { const now = new Date(); return Math.floor((now.getTime() - now.getTimezoneOffset() * 60_000) / DAY); };
const iso = (/** @type {number} */ day) => new Date(day * DAY).toISOString().slice(0, 10);

const usage = keep('usage', () => {
  /** @type {Record<string, Record<string, number>>} */
  const days = {};
  for (let ago = 1; ago < 28; ago += 1) days[today() - ago] = Object.fromEntries(EXAMPLES.flatMap((id, index) => { const times = Math.max(0, ((ago * (index + 2)) % 7) - index); return times ? [[id, times]] : []; }));
  return { counts: true, days };
});
/** @type {Map<string, number>} */
const last = new Map();

export const counts = () => usage.read().counts;

/** @param {string} id */
export function opened(id) {
  const now = usage.read();
  if (!now.counts || Date.now() - (last.get(id) || 0) < PAUSE) return;
  last.set(id, Date.now());
  const day = now.days[today()] ??= {};
  day[id] = (day[id] || 0) + 1;
  usage.write(now);
}

export function forget() { last.clear(); usage.write({ ...usage.read(), days: {} }); return {}; }

/** @param {boolean} on */
export function count(on) { usage.write({ counts: on, days: on ? usage.read().days : {} }); return { counts: on }; }

/** @param {Tool[]} tools @param {number} days */
export function use(tools, days) {
  const range = RANGES.includes(days) ? days : 30;
  const width = range > 60 ? 7 : 1;
  const steps = Math.ceil(range / width);
  const first = today() - steps * width + 1;
  /** @type {Record<string, number>} */
  const sums = {};
  const points = Array.from({ length: steps }, (_, index) => ({ name: iso(first + index * width), value: 0 }));
  for (const [day, used] of Object.entries(usage.read().days)) {
    const point = points[Math.floor((Number(day) - first) / width)];
    if (point) for (const [id, times] of Object.entries(used)) { point.value += times; sums[id] = (sums[id] || 0) + times; }
  }
  return { counts: counts(), note: t('The first weeks of this demo are examples.'), days: range, ranges: RANGES, step: width === 7 ? 'week' : 'day', points, done: [],
    opened: tools.filter(tool => sums[tool.id]).map(({ id, name, icon }) => ({ id, name, icon, times: sums[id] })).sort((a, b) => b.times - a.times) };
}

/** What the demo keeps in this browser. @param {Tool[]} tools */
export function room(tools) {
  const sizeOf = (/** @type {string} */ id) => { try { return new Blob([localStorage.getItem(`veil.demo.${id}`) || '']).size; } catch { return 0; } };
  return { media: [], complete: true, items: tools.map(({ id, name, icon }) => ({ id, name, icon, text: t('Kept in this browser'), size: sizeOf(id) })).filter(item => item.size).sort((a, b) => b.size - a.size) };
}

/** @param {Tool[]} tools */
export async function habits(tools) {
  const none = new URLSearchParams();
  const [learned, signs, script, taken] = await Promise.all([cards('stats', new URLSearchParams({ deck: '0' }), undefined), kana('state', none, undefined), kana('content', none, undefined), meds('numbers', none, undefined)]);
  const of = (/** @type {string} */ id) => { const { name, icon } = /** @type {Tool} */ (tools.find(tool => tool.id === id)); return { id, name, icon }; };
  const known = Object.values(signs.progress);
  const [seen, correct] = ['seen', 'correct'].map(name => known.reduce((/** @type {number} */ sum, /** @type {any} */ item) => sum + item[name], 0));
  const end = Date.parse(learned.today) / DAY;
  return { habits: [
    learned.answers > 0 && { ...of('cards'), parts: [], numbers: [{ label: t('Days in a row'), value: String(learned.streak) }, { label: t('Longest time in a row'), value: many(learned.longest, '{n} day', '{n} days') },
      { label: t('Remembered in the last 30 days'), value: learned.retention.all === null ? t('Nothing to say yet') : `${Math.round(learned.retention.all)} %` }, { label: t('Answers in all'), value: learned.answers.toLocaleString(LOCALE) }],
    columns: { title: t('Answers on each day'), unit: t('answers'), most: null, points: learned.days.slice(-30).map((/** @type {number} */ value, /** @type {number} */ index, /** @type {number[]} */ all) => ({ name: iso(end - all.length + 1 + index), value })) } },
    known.length > 0 && { ...of('kana'), columns: null, numbers: [{ label: t('Answers in all'), value: seen.toLocaleString(LOCALE) }, { label: t('Right answers'), value: `${Math.floor(100 * correct / Math.max(1, seen))} %` }],
      parts: [['h', t('Hiragana')], ['k', t('Katakana')]].map(([key, label]) => { const all = script.kana.filter((/** @type {any} */ item) => item.script === key); const strong = all.filter((/** @type {any} */ item) => signs.progress[item.id]?.score >= 0.8).length; return { label, part: strong / all.length, value: t`${strong} of ${all.length} mastered` }; }) },
    taken.months.some((/** @type {any} */ month) => month.rate !== null) && { ...of('meds'), parts: [], numbers: [{ label: t('Taken in the last 30 days'), value: taken.recent.rate === null ? t('Nothing was planned') : `${taken.recent.rate} %` }, { label: t('Days in a row without a missed dose'), value: String(taken.streak) }],
      columns: { title: t('Taken doses of each month'), unit: '%', most: 100, points: taken.months.map((/** @type {any} */ month) => ({ name: month.month, value: month.rate })) } },
  ].filter(Boolean) };
}
