/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How somebody uses Veil: only for that person, and only worked out while this page is open.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { barList, columnChart } from '../kit/chart.js';
import { ask, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {{ id: string, name: string, icon: string, times: number }} Tool */
/** @typedef {{ counts: boolean, days: number, step: 'day' | 'week', points: { name: string, value: number }[], opened: Tool[], done: Tool[], note?: string }} Use ``note`` is only there in the demo. */
/** @typedef {{ id: string, name: string, icon: string, numbers: { label: string, value: string }[], columns: { title: string, unit: string, most: number | null, points: { name: string, value: number | null }[] } | null, parts: { label: string, part: number, value: string }[] }} Habit */
/** @typedef {{ items: { id: string, name: string, icon: string, text: string, size: number }[], media: { id: string, name: string, icon: string, files: number, size: number }[], complete: boolean }} Room */

const MOST_TOOLS = 8;
/** @type {[string, string][]} */
const RANGES = [['7', '7 days'], ['30', '30 days'], ['365', 'A year']];
/** @param {number} count @param {string} one @param {string} many */
const some = (count, one, many) => `${count.toLocaleString()} ${count === 1 ? one : many}`;
/** @param {string} name such as 2026-03-09 or 2026-03 */
const dateText = name => (name.length > 7 ? new Date(`${name}T12:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) : new Date(`${name}-15T12:00`).toLocaleDateString(undefined, { month: 'short', year: 'numeric' }));
/** @param {[string, string][]} rows */
export const facts = rows => h('dl', { class: 'facts' }, rows.map(([label, value]) => h('div', {}, h('dt', {}, label), h('dd', {}, value))));

/** @param {string} label @param {Tool[]} tools @param {string} one @param {string} many */
function toolBars(label, tools, one, many) {
  const first = tools.slice(0, MOST_TOOLS);
  const most = Math.max(1, ...first.map(tool => tool.times));
  const rest = tools.slice(MOST_TOOLS).reduce((sum, tool) => sum + tool.times, 0);
  return [h('h3', {}, label), barList({ label, rows: first.map(tool => ({ name: tool.name, text: some(tool.times, one, many), part: tool.times / most, sign: icon(tool.icon), href: `#/${tool.id}` })) }),
    rest > 0 && h('p', { class: 'soft small' }, `All others together: ${some(rest, one, many)}.`)];
}

/** @returns {import('./settings.js').Part} */
export function statisticsPart() {
  const waiting = () => h('p', { class: 'soft', role: 'status' }, 'One moment…');
  const use = h('div', { class: 'stack fill' }, waiting());
  const room = h('div', { class: 'stack fill' }, waiting());
  const habits = h('div', { class: 'stack fill' }, waiting());
  const choice = h('div', { class: 'stack fill' });
  let days = '30';
  let turn = 0;

  /** @param {Use} found */
  const drawUse = found => {
    const times = found.opened.reduce((sum, tool) => sum + tool.times, 0);
    const done = found.done.reduce((sum, tool) => sum + tool.times, 0);
    fill(use, times + done === 0 ? h('p', { class: 'soft' }, found.counts ? 'There is nothing to show yet. Open a few tools and come back.' : 'Counting is switched off, so there is nothing to show.') : [
      facts([['Tools opened', some(times, 'time', 'times')], ['Different tools', found.opened.length.toLocaleString()], ['Finished tasks', done.toLocaleString()]]),
      columnChart({ label: found.step === 'week' ? 'Tools opened in each week' : 'Tools opened on each day', names: [found.step === 'week' ? 'Week from' : 'Day', 'Tools opened'], scale: value => value.toLocaleString(),
        marks: found.points.map(point => ({ name: dateText(point.name), value: point.value, text: some(point.value, 'time', 'times') })) }),
      ...(found.opened.length ? toolBars('Most used', found.opened, 'time', 'times') : []), ...(found.done.length ? toolBars('Finished tasks', found.done, 'task', 'tasks') : []), found.note && h('p', { class: 'soft small' }, found.note)]);
    fill(choice, switchField({ label: 'Count how often I open my tools', help: 'Veil only keeps a number for each tool and day, on this computer. Nobody else in the household sees it. Switching this off also deletes the numbers.', checked: found.counts,
      onChange: counts => { void attempt(async () => { await api('/api/statistics/choice', { counts }); await loadUse(); }); } }).element,
    h('div', {}, button({ label: 'Reset my usage statistics', icon: 'rotate-ccw', onClick: () => { void attempt(reset); } })));
  };
  const loadUse = async () => {
    const mine = turn += 1;
    const found = await api(`/api/statistics?days=${days}`);
    if (mine === turn) drawUse(found);
  };
  const reset = async () => {
    if (!await ask({ title: 'Reset your usage statistics?', text: 'Veil forgets how often you opened your tools and how many tasks were finished. What you learned and wrote in your tools stays.', confirm: 'Reset' })) return;
    await api('/api/statistics/forget', {});
    await loadUse();
    toast('Your usage statistics start again from zero.');
  };
  /** @param {Room} found */
  const drawRoom = found => {
    const all = found.items.reduce((sum, item) => sum + item.size, 0);
    const most = Math.max(1, ...found.items.map(item => item.size));
    if (!all && !found.media.length) { fill(room, h('p', { class: 'soft' }, 'There is nothing yet.')); return; }
    fill(room, h('p', {}, 'Your things in Veil need ', h('strong', {}, `${found.complete ? '' : 'more than '}${sizeText(all)}`), '.'),
      barList({ label: 'Room of your things', rows: found.items.map(item => ({ name: item.name, text: sizeText(item.size), part: item.size / most, note: item.text, sign: icon(item.icon) })) }),
      found.media.length > 0 && [h('h3', {}, 'In your own folders'), h('p', { class: 'soft small' }, 'These files are yours. Veil only shows them, so they do not count above.'),
        h('ul', { class: 'list' }, found.media.map(item => h('li', {}, icon(item.icon), h('span', { class: 'grow' }, item.name), h('span', {}, `${some(item.files, 'file', 'files')} · ${sizeText(item.size)}`))))].flat());
  };
  /** @param {Habit[]} found */
  const drawHabits = found => fill(habits, found.length ? found.map(({ id, name, icon: sign, numbers, columns, parts }) => h('section', { class: 'stack fill', 'aria-label': name },
    h('div', { class: 'row row-apart' }, h('h3', { class: 'row' }, icon(sign), name), h('a', { class: 'button', href: `#/${id}`, 'aria-label': `Open: ${name}` }, 'Open')), numbers.length > 0 && facts(numbers.map(number => [number.label, number.value])),
    columns && columnChart({ label: columns.title, names: ['When', columns.title], most: columns.most, scale: value => (columns.unit === '%' ? `${value} %` : value.toLocaleString()),
      marks: columns.points.map(point => ({ name: dateText(point.name), value: point.value, text: `${(point.value ?? 0).toLocaleString()} ${columns.unit}` })) }),
    parts.length > 0 && barList({ label: `Progress in ${name}`, rows: parts.map(part => ({ name: part.label, text: part.value, part: part.part })) })))
    : h('p', { class: 'soft' }, 'As soon as you learn with Cards or Kana, or keep track of your medicines, you see here how it goes.'));

  const range = choiceField({ label: 'Time', options: RANGES, value: days, onChange: value => { days = value; void attempt(loadUse); } });
  /** @param {HTMLElement} place @param {() => Promise<void>} load */
  const start = (place, load) => { load().catch(() => fill(place, h('p', { class: 'problem' }, 'These numbers could not be read. Please open this page again.'))); };
  start(use, loadUse);
  start(room, async () => drawRoom(await api('/api/statistics/room')));
  start(habits, async () => drawHabits((await api('/api/statistics/habits')).habits));
  return { element: h('div', { class: 'settings-part' }, section('How you use Veil', 'chart-column', range, use), section('Room of your things', 'hard-drive', room), section('Learning and habits', 'graduation-cap', habits), section('Your numbers', 'shield', choice)) };
}
