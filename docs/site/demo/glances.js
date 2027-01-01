/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The summaries on the homepage of the demo. In the program, each addon has a function ``glance`` for this.

import { addDays, daysBetween, dayText, nextYearly } from '../kit/days.js';
import { many, number, t } from '../kit/i18n.js';
import { books } from './books.js';
import { calendar } from './calendar.js';
import { cards } from './cards.js';
import { docs } from './docs.js';
import { finances } from './finances.js';
import { health, milestoneText, volume } from './health.js';
import { meds } from './meds.js';
import { notes } from './notes.js';

/** @typedef {{ value: string, text?: string, path?: string, part?: number | null }} Glance */

/** @param {import('./api.js').Tool} tool @param {string} path @param {Record<string, string>} [query] */
const ask = async (tool, path, query = {}) => tool(path, new URLSearchParams(query), undefined);

/** How far away something is. @param {string} start @param {string} now @param {boolean} allDay */
function howSoon(start, now, allDay) {
  const days = daysBetween(now.slice(0, 10), start.slice(0, 10));
  if (days < 0) return t('Continues');
  if (allDay || days > 1) return days ? many(days, 'Tomorrow', 'In {n} days') : t('Today');
  const minutes = Math.round((Date.parse(start) - Date.parse(now)) / 60_000);
  if (minutes <= 0) return t('Now');
  if (minutes < 60) return many(minutes, 'In 1 minute', 'In {n} minutes');
  return minutes < 12 * 60 || !days ? many(Math.round(minutes / 60), 'In 1 hour', 'In {n} hours') : t('Tomorrow');
}

/** @type {[string, string, string, () => Promise<Glance | null | undefined | false>][]} */
const WIDGETS = [
  ['books/reading', t('Continue reading'), 'book-open-text', async () => { const [book] = (await ask(books, 'library')).going; return book && { value: book.title, text: book.author, path: `read/${book.id}`, part: book.percent / 100 }; }],
  ['books/goal', t('Reading goal'), 'book-open-text', async () => { const { goal: { goal, done, year } } = await ask(books, 'statistics'); return goal > 0 && { value: `${number(done)} / ${number(goal)}`, text: t('Books in {year}', { year }), path: 'statistics', part: done / goal }; }],
  ['calendar/next', t('What comes next'), 'calendar-days', async () => {
    const { today, now } = await ask(calendar, 'state');
    const { events } = await ask(calendar, 'range', { first: today, last: addDays(today, 60) });
    const found = events.filter((/** @type {any} */ item) => item.id && item.finish >= (item.all_day ? today : now));
    const key = (/** @type {any} */ item) => `${Number(item.start < today)} ${item.start}`;
    const [first] = found.sort((/** @type {any} */ a, /** @type {any} */ b) => (key(a) < key(b) ? -1 : 1));
    if (!first) return null;
    const more = found.filter((/** @type {any} */ item) => item.start.slice(0, 10) === first.start.slice(0, 10)).length - 1;
    const title = first.title || t('Untitled');
    return { value: howSoon(first.start, now, first.all_day), text: more ? t('{title}, and {more} more', { title, more }) : title, path: `day/${first.start.slice(0, 10)}` };
  }],
  ['calendar/countdown', t('Your next countdown'), 'calendar-days', async () => {
    const { today, countdowns } = await ask(calendar, 'countdowns');
    const [first] = countdowns.map((/** @type {any} */ one) => ({ name: one.name, days: daysBetween(today, one.yearly ? nextYearly(one.day, today) : one.day) })).filter((/** @type {any} */ one) => one.days >= 0).sort((/** @type {any} */ a, /** @type {any} */ b) => a.days - b.days);
    return first && { value: first.days ? many(first.days, 'One day', '{n} days') : t('Today'), text: first.name, path: 'dates/until' };
  }],
  ['cards/due', t('Cards that are due'), 'layers', async () => {
    const count = (await ask(cards, 'overview')).decks.reduce((/** @type {number} */ sum, /** @type {any} */ deck) => sum + (deck.depth ? 0 : deck.new + deck.learning + deck.review), 0);
    return { value: count ? many(count, '{n} card', '{n} cards') : t('All done'), text: count ? t('Ready to learn') : t('Nothing to learn right now') };
  }],
  ['docs/last', t('Last document'), 'file-pen-line', async () => { const [row] = (await ask(docs, 'list')).items; return row && { value: row.title || row.excerpt || t('Document'), text: row.title && row.excerpt, path: `${row.type}/${row.id}` }; }],
  ['finances/budget', t('Budget of this month'), 'wallet', async () => {
    const { budgets, categories } = await ask(finances, 'plans');
    const used = (/** @type {any} */ one) => one.spent / one.amount;
    const [one] = budgets.filter((/** @type {any} */ budget) => budget.period === 'month').sort((/** @type {any} */ a, /** @type {any} */ b) => Number(b.category === null) - Number(a.category === null) || used(b) - used(a));
    const name = one && (one.name || categories.find((/** @type {any} */ item) => item.id === one.category)?.name || t('All expenses'));
    return one && { value: `${number(Math.round(used(one) * 100))} %`, text: t('used: {name}', { name }), path: 'plans', part: Math.min(1, used(one)) };
  }],
  ['finances/bills', t('Bills of this week'), 'wallet', async () => {
    const { bills, coming, today } = await ask(finances, 'plans');
    const soon = coming.filter((/** @type {any} */ one) => one.day <= addDays(today, 7));
    if (!soon.length) return bills.length > 0 && { value: t('Nothing due'), text: t('in the next seven days'), path: 'plans' };
    return { value: many(soon.length, '{n} bill', '{n} bills'), text: t('Next: {day}', { day: dayText(soon[0].day, { day: 'numeric', month: 'long' }) }), path: 'plans' };
  }],
  ['health/water', t('Water of today'), 'heart-pulse', async () => {
    const { goal, values } = await ask(health, 'day');
    const drunk = values.filter((/** @type {any} */ value) => value.what === 'water').reduce((/** @type {number} */ sum, /** @type {any} */ value) => sum + value.value, 0);
    return { value: volume(drunk), text: t('of {goal} today', { goal: volume(goal) }), path: 'today', part: Math.min(1, drunk / goal) };
  }],
  ['health/habit', t('Your longest current streak'), 'heart-pulse', async () => {
    const [best] = (await ask(health, 'day')).habits.sort((/** @type {any} */ a, /** @type {any} */ b) => b.days - a.days);
    return best && { value: many(best.days, 'One day', '{n} days'), text: t('Next milestone: {time}', { time: milestoneText(best.next) }), path: 'habits', part: best.days / best.next };
  }],
  ['health/days', t('Check-in of today'), 'heart-pulse', async () => {
    const done = Object.keys((await ask(health, 'day')).marks).length > 0;
    return { value: done ? t('Written down') : t('How are you?'), text: done ? t('Thank you for looking after yourself') : t('Takes ten seconds'), path: 'today' };
  }],
  ['health/today', t('Your day at a glance'), 'heart-pulse', async () => {
    const { goal, values, marks, habits } = await ask(health, 'day');
    const drunk = values.filter((/** @type {any} */ value) => value.what === 'water').reduce((/** @type {number} */ sum, /** @type {any} */ value) => sum + value.value, 0);
    const steps = [Object.keys(marks).length > 0, drunk >= goal, ...habits.filter((/** @type {any} */ habit) => habit.kind === 'build').map((/** @type {any} */ habit) => habit.today)];
    const ready = steps.filter(Boolean).length;
    return { value: t('{done} of {all} done', { done: number(ready), all: number(steps.length) }), text: t('Check-in, water and habits'), path: 'today', part: ready / steps.length };
  }],
  ['meds/today', t('Medicines of today'), 'pill', async () => {
    const { any, doses } = await ask(meds, 'day');
    const planned = doses.filter((/** @type {any} */ dose) => dose.slot);
    const left = planned.filter((/** @type {any} */ dose) => !['taken', 'skipped'].includes(dose.state));
    const due = planned.filter((/** @type {any} */ dose) => dose.state === 'due').length;
    const part = planned.length ? 1 - left.length / planned.length : null;
    if (due) return { value: t('{due} to take', { due }), text: t('Planned for now or earlier today'), path: 'today', part };
    if (left.length) return { value: t('Next at {slot}', { slot: left[0].slot.slice(11) }), text: t('{count} more today', { count: left.length }), path: 'today', part };
    return any && { value: t('All done'), text: t('Nothing more to take today'), path: 'today', part };
  }],
  ['notes/pinned', t('Pinned text or note'), 'notebook-pen', async () => {
    const clip = (await ask(notes, 'clips')).clips.find((/** @type {any} */ item) => item.pinned && item.text);
    const [note] = (await ask(notes, 'list')).notes;
    if (note?.pinned && (!clip || note.changed > clip.created)) return { value: note.title || note.excerpt || t('A note'), text: note.title && note.excerpt, path: `note/${note.id}` };
    return clip && { value: clip.text.slice(0, 80), text: t('Pinned for all your devices') };
  }],
];

/** What the chosen summaries say now. @param {string[]} chosen @param {{ id: string, name: string }[]} tools */
export async function glances(chosen, tools) {
  const known = WIDGETS.map(([id, name, icon, look]) => ({ id, name, icon, from: tools.find(tool => tool.id === id.split('/')[0])?.name || '', look }));
  const found = [];
  for (const id of chosen) {
    const widget = known.find(item => item.id === id);
    const glance = widget && await widget.look();
    if (widget && glance) found.push({ id, name: widget.name, icon: widget.icon, from: widget.from, addon: id.split('/')[0], text: '', path: '', part: null, ...glance });
  }
  return { glances: found, all: known.map(({ look: _, ...widget }) => widget) };
}
