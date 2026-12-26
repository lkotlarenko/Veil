/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What single tools tell the statistics of the demo. In the program, addons have ``measured``, ``insight`` and ``figures`` for this.

import { addDays } from '../kit/days.js';
import { many, number, t } from '../kit/i18n.js';
import { books } from './books.js';
import { docs } from './docs.js';
import { finances } from './finances.js';
import { health } from './health.js';
import { rounded } from './numbers.js';
import { today } from './typed.js';

/** @typedef {{ label: string, value: string }} Fact @typedef {{ label: string, part: number, value: string }} Part */
/** @typedef {{ id: string, label: string, unit?: string, most?: number, mean?: boolean, digits?: number, path?: string, values: Record<string, number> }} Measure */
/** @typedef {{ numbers: Fact[], rankings: { title: string, parts: Part[] }[], measures: Measure[], habit?: any }} Insight */

/** @param {import('./api.js').Tool} tool @param {string} path @param {Record<string, string>} [query] */
const ask = async (tool, path, query = {}) => tool(path, new URLSearchParams(query), undefined);
/** A length of time in words. @param {number} seconds */
const long = seconds => { const minutes = Math.round(seconds / 60); return minutes < 60 ? t('{minutes} min', { minutes }) : t('{hours} h {minutes} min', { hours: Math.floor(minutes / 60), minutes: minutes % 60 }); };
/** Bars that are measured by the longest of them. @param {{ name: string, seconds: number }[]} rows @returns {Part[]} */
const shares = rows => { const most = Math.max(1, ...rows.map(row => row.seconds)); return rows.map(({ name, seconds }) => ({ label: name, part: seconds / most, value: long(seconds) })); };

/** @type {Record<string, () => Promise<Insight>>} */
const INSIGHTS = {
  books: async () => {
    const [month, year] = [await ask(books, 'statistics'), await ask(books, 'statistics', { span: 'year' })];
    const { goal, done, year: now } = month.goal;
    const reached = goal > 0 ? [{ title: t('Goal for {year}', { year: now }), parts: [{ label: t('Books finished'), part: done / goal, value: `${number(done)} / ${number(goal)}` }] }] : [];
    const columns = month.columns.map((/** @type {any} */ { name, seconds }) => ({ name, value: Math.round(seconds / 60) }));
    return {
      numbers: [{ label: t('Days in a row'), value: number(month.streak) }],
      rankings: [...reached, { title: t('Books read most'), parts: shares(year.books.map((/** @type {any} */ { title, seconds }) => ({ name: title, seconds }))) }, { title: t('Authors read most'), parts: shares(year.authors) }].filter(({ parts }) => parts.length),
      measures: [{ id: 'read', label: t('Reading time'), unit: 'min', path: 'statistics', values: Object.fromEntries(columns.filter((/** @type {any} */ one) => one.value).map((/** @type {any} */ { name, value }) => [name, value])) }],
      habit: month.seconds > 0 && { numbers: [{ label: t('Read in 30 days'), value: long(month.seconds) }, { label: t('Finished in {year}', { year: now }), value: number(done) }, { label: t('Days in a row'), value: number(month.streak) }],
        columns: { title: t('Minutes of reading each day'), unit: '', most: null, points: columns }, parts: reached.map(({ title, parts }) => ({ ...parts[0], label: title })) },
    };
  },
  docs: async () => {
    const { items } = await ask(docs, 'list');
    const count = (/** @type {string} */ type) => number(items.filter((/** @type {any} */ item) => item.type === type).length);
    return { numbers: [{ label: t('Documents in all'), value: count('document') }, { label: t('PDFs in all'), value: count('paper') }], rankings: [], measures: [] };
  },
  finances: async () => {
    const { budgets, goals, categories } = await ask(finances, 'plans');
    const percent = (/** @type {number} */ part) => `${number(Math.round(100 * part))} %`;
    const nameOf = (/** @type {any} */ one) => one.name || categories.find((/** @type {any} */ item) => item.id === one.category)?.name || t('All expenses');
    return { numbers: [], measures: [], rankings: [{ title: t('Budgets now'), parts: budgets.map((/** @type {any} */ one) => ({ label: nameOf(one), part: one.spent / one.amount, value: percent(one.spent / one.amount) })) },
      { title: t('Savings goals now'), parts: goals.map((/** @type {any} */ one) => ({ label: one.name, part: one.saved / one.target, value: percent(one.saved / one.target) })) }].filter(({ parts }) => parts.length) };
  },
  health: async () => {
    const { streak, goal, habits } = await ask(health, 'day');
    const daily = async (/** @type {string} */ what) => Object.fromEntries((await ask(health, 'trends', { what, days: '365' })).points.map((/** @type {any} */ { day, value }) => [day, what === 'water' ? value / 1000 : value]));
    const [water, sleep, mood, energy] = await Promise.all(['water', 'sleep', 'mood', 'energy'].map(daily));
    const longest = habits.length ? [{ label: t('Longest present streak'), value: many(Math.max(...habits.map((/** @type {any} */ habit) => habit.days)), 'One day', '{n} days') }] : [];
    const checked = Object.keys({ ...mood, ...sleep }).filter(day => day > addDays(today(), -30)).length;
    const inARow = { label: t('Days in a row with enough water'), value: number(streak.now) };
    return {
      numbers: [{ label: t('Days with enough water'), value: number(Object.values(water).filter(value => value >= goal / 1000).length) }, inARow, { label: t('Longest time in a row'), value: many(streak.longest, 'One day', '{n} days') }, ...longest], rankings: [],
      measures: [{ id: 'water', label: t('Water'), unit: 'l', digits: 1, path: 'trends/water', values: water }, { id: 'sleep', label: t('Sleep'), unit: 'h', most: 24, mean: true, digits: 1, path: 'trends/sleep', values: sleep },
        { id: 'mood', label: t('Mood'), most: 5, mean: true, digits: 1, path: 'trends/mood', values: mood }, { id: 'energy', label: t('Energy'), most: 5, mean: true, digits: 1, path: 'trends/energy', values: energy }],
      habit: { numbers: [inARow, { label: t('Check-ins in the last 30 days'), value: number(checked) }, ...longest], parts: [],
        columns: { title: t('Water of each day'), unit: 'l', most: null, points: Array.from({ length: 14 }, (_, index) => { const day = addDays(today(), index - 13); return { name: day, value: rounded(water[day] || 0, 2) }; }) } },
    };
  },
};

/** @param {string} id @returns {Promise<Insight | undefined>} */
export const insightOf = async id => (Object.hasOwn(INSIGHTS, id) ? INSIGHTS[id]() : undefined);
