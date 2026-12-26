/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How somebody uses the demo, like core/statistics.py. The first weeks are examples, so that there is something to see.

import { LOCALE, many, t } from '../kit/i18n.js';
import { cards } from './cards.js';
import { insightOf } from './insights.js';
import { kana } from './kana.js';
import { meds } from './meds.js';
import { keep } from './store.js';

/** @typedef {{ id: string, name: string, icon: string }} Tool */

const DAY = 864e5;
/** @type {Record<string, number>} */
const RANGES = { 7: 7, 30: 30, 365: 365, all: 0 };
const PAUSE = 60_000;
const EXAMPLES = ['cards', 'notes', 'books', 'health', 'docs'];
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

/** The first day of anything. @param {number[]} days */
const firstOf = days => Math.min(today(), ...days);

/** @param {number[]} values @param {boolean} mean */
const together = (values, mean) => (mean && !values.length ? null : values.reduce((sum, value) => sum + value, 0) / (mean ? values.length : 1));

/** Columns of a day, a week or a month, like core/measures.py. With ``mean``, they show averages. @param {Record<string, number>} values @param {number} first @param {boolean} [mean] */
function columns(values, first, mean = false) {
  const length = today() - first + 1;
  const step = length <= 31 ? 'day' : length <= 100 ? 'week' : 'month';
  const nameOf = (/** @type {number} */ day) => (step === 'day' ? iso(day) : step === 'month' ? iso(day).slice(0, 7) : iso(day - ((day + 3) % 7)));
  /** @type {Record<string, number[]>} */
  const found = {};
  for (let day = first; day <= today(); day += 1) (found[nameOf(day)] ??= []).push(...(day in values ? [values[day]] : []));
  return { step, points: Object.entries(found).map(([name, all]) => ({ name, value: together(all, mean) })) };
}

/** @param {Tool[]} tools @param {string} wanted */
export function use(tools, wanted) {
  const range = wanted in RANGES ? wanted : '30';
  const days = usage.read().days;
  const first = RANGES[range] ? today() - RANGES[range] + 1 : firstOf(Object.keys(days).map(Number));
  /** @type {Record<string, number>} */
  const sums = {};
  /** @type {Record<string, number>} */
  const totals = {};
  for (const [day, used] of Object.entries(days)) if (Number(day) >= first) for (const [id, times] of Object.entries(used)) { totals[day] = (totals[day] || 0) + times; sums[id] = (sums[id] || 0) + times; }
  const opened = tools.filter(tool => sums[tool.id]).map(({ id, name, icon }) => ({ id, name, icon, times: sums[id] })).sort((a, b) => b.times - a.times);
  return { counts: counts(), note: t('The first weeks of this demo are examples.'), range, ...columns(totals, first), done: [], opened, tools: tools.filter(tool => sums[tool.id]).map(({ id, name, icon }) => ({ id, name, icon })) };
}

/** One tool. @param {Tool[]} tools @param {string} id @param {string} wanted */
export async function tool(tools, id, wanted) {
  const { name, icon } = /** @type {Tool} */ (tools.find(one => one.id === id));
  const range = wanted in RANGES ? wanted : '30';
  const days = usage.read().days;
  const opened = Object.fromEntries(Object.entries(days).flatMap(([day, used]) => (used[id] ? [[day, used[id]]] : [])));
  const habit = (await habits(tools)).habits.find(one => one && one.id === id);
  const own = await insightOf(id);
  /** @type {import('./insights.js').Measure[]} */
  const measures = [...(own?.measures || []).map(measure => ({ ...measure, values: Object.fromEntries(Object.entries(measure.values).map(([name, value]) => [Date.parse(name) / DAY, value])) })), { id: 'opened', label: t('Opened'), values: opened }];
  if (id === 'cards' && habit && habit.columns) measures.unshift({ id: 'answers', label: t('Answers'), values: Object.fromEntries(habit.columns.points.filter((/** @type {any} */ one) => one.value).map((/** @type {any} */ one) => [Date.parse(one.name) / DAY, one.value])) });
  const length = RANGES[range];
  const first = length ? today() - length + 1 : firstOf(measures.flatMap(({ values }) => Object.keys(values).map(Number)));
  const between = (/** @type {Record<string, number>} */ values, /** @type {number} */ from, /** @type {number} */ to) => Object.entries(values).filter(([day]) => Number(day) >= from && Number(day) <= to).map(([, value]) => value);
  return { id, name, icon, range, first: iso(first), last: iso(today()), step: columns({}, first).step, counts: counts(), note: '', numbers: own?.numbers || (habit ? habit.numbers : []),
    rankings: own ? own.rankings : habit && habit.parts.length ? [{ title: t('Characters you know well'), parts: habit.parts }] : [],
    measures: measures.map(({ values, ...measure }) => ({ unit: '', most: null, mean: false, digits: 0, path: '', ...measure, days: between(values, first, today()).length, total: together(between(values, first, today()), !!measure.mean),
      before: length ? together(between(values, first - length, first - 1), !!measure.mean) : null, points: columns(values, first, measure.mean).points })).filter(one => one.total) };
}

/** What the demo keeps in this browser. @param {Tool[]} tools */
export function room(tools) {
  const sizeOf = (/** @type {string} */ id) => { try { return new Blob([localStorage.getItem(`veil.demo.${id}`) || '']).size; } catch { return 0; } };
  return { media: [], complete: true, items: tools.map(({ id, name, icon }) => ({ id, name, icon, text: t('Kept in this browser'), size: sizeOf(id) })).filter(item => item.size).sort((a, b) => b.size - a.size) };
}

/** @param {Tool[]} tools */
export async function habits(tools) {
  const none = new URLSearchParams();
  const [read, felt, learned, signs, script, taken] = await Promise.all([insightOf('books'), insightOf('health'), cards('stats', new URLSearchParams({ deck: '0' }), undefined), kana('state', none, undefined), kana('content', none, undefined), meds('numbers', none, undefined)]);
  const of = (/** @type {string} */ id) => { const { name, icon } = /** @type {Tool} */ (tools.find(tool => tool.id === id)); return { id, name, icon }; };
  const known = Object.values(signs.progress);
  const [seen, correct] = ['seen', 'correct'].map(name => known.reduce((/** @type {number} */ sum, /** @type {any} */ item) => sum + item[name], 0));
  const end = Date.parse(learned.today) / DAY;
  return { habits: [
    read?.habit && { ...of('books'), ...read.habit },
    felt?.habit && { ...of('health'), ...felt.habit },
    learned.answers > 0 && { ...of('cards'), parts: [], numbers: [{ label: t('Days in a row'), value: String(learned.streak) }, { label: t('Longest time in a row'), value: many(learned.longest, '{n} day', '{n} days') },
      { label: t('Remembered in the last 30 days'), value: learned.retention.all === null ? t('Nothing to say yet') : `${Math.round(learned.retention.all)} %` }, { label: t('Answers in all'), value: learned.answers.toLocaleString(LOCALE) }],
    columns: { title: t('Answers on each day'), unit: t('answers'), most: null, points: learned.days.slice(-30).map((/** @type {number} */ value, /** @type {number} */ index, /** @type {number[]} */ all) => ({ name: iso(end - all.length + 1 + index), value })) } },
    known.length > 0 && { ...of('kana'), columns: null, numbers: [{ label: t('Answers in all'), value: seen.toLocaleString(LOCALE) }, { label: t('Right answers'), value: `${Math.floor(100 * correct / Math.max(1, seen))} %` }],
      parts: [['h', t('Hiragana')], ['k', t('Katakana')]].map(([key, label]) => { const all = script.kana.filter((/** @type {any} */ item) => item.script === key); const strong = all.filter((/** @type {any} */ item) => signs.progress[item.id]?.score >= 0.8).length; return { label, part: strong / all.length, value: t`${strong} of ${all.length} mastered` }; }) },
    taken.months.some((/** @type {any} */ month) => month.rate !== null) && { ...of('meds'), parts: [], numbers: [{ label: t('Taken in the last 30 days'), value: taken.recent.rate === null ? t('Nothing was planned') : `${taken.recent.rate} %` }, { label: t('Days in a row without a missed dose'), value: String(taken.streak) }],
      columns: { title: t('Taken doses of each month'), unit: '%', most: 100, points: taken.months.map((/** @type {any} */ month) => ({ name: month.month, value: month.rate })) } },
  ].filter(Boolean) };
}
