/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How somebody uses Veil: only for that person, and only worked out while this page is open.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { barList, columnChart } from '../kit/chart.js';
import { ask, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { LOCALE, many, t, woven } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';
import { RANGES, dateText, facts, toolPage } from './statistics-tool.js';

/** @typedef {{ id: string, name: string, icon: string, times: number }} Tool */
/** @typedef {{ counts: boolean, range: string, step: 'day' | 'week' | 'month' | 'year', points: { name: string, value: number }[], opened: Tool[], done: Tool[], tools: Omit<Tool, 'times'>[], note?: string }} Use ``note`` is only there in the demo. */
/** @typedef {{ id: string, name: string, icon: string, numbers: { label: string, value: string }[], columns: { title: string, unit: string, most: number | null, points: { name: string, value: number | null }[] } | null, parts: { label: string, part: number, value: string }[] }} Habit */
/** @typedef {{ items: { id: string, name: string, icon: string, text: string, size: number }[], media: { id: string, name: string, icon: string, files: number, size: number }[], complete: boolean }} Room */

const MOST_TOOLS = 8;
/** @param {string} id */
const closer = id => `#/settings/statistics/tool/${id}`;
/** @param {string} label @param {Tool[]} tools @param {(count: number) => string} say */
function toolBars(label, tools, say) {
  const first = tools.slice(0, MOST_TOOLS);
  const most = Math.max(1, ...first.map(tool => tool.times));
  const rest = tools.slice(MOST_TOOLS).reduce((sum, tool) => sum + tool.times, 0);
  return [h('h3', {}, label), barList({ label, rows: first.map(tool => ({ name: tool.name, text: say(tool.times), part: tool.times / most, sign: icon(tool.icon), href: closer(tool.id) })) }),
    rest > 0 && h('p', { class: 'soft small' }, t`All others together: ${say(rest)}.`)];
}

/** @returns {import('./settings.js').Part} */
export function statisticsPart() {
  const waiting = () => h('p', { class: 'soft', role: 'status' }, t('One moment…'));
  const use = h('div', { class: 'stack fill' }, waiting());
  const room = h('div', { class: 'stack fill' }, waiting());
  const habits = h('div', { class: 'stack fill' }, waiting());
  const choice = h('div', { class: 'stack fill' });
  const tools = h('div', { class: 'stack fill' }, waiting());
  let days = '30';
  let turn = 0;

  /** @param {Use} found */
  const drawUse = found => {
    const times = found.opened.reduce((sum, tool) => sum + tool.times, 0);
    const done = found.done.reduce((sum, tool) => sum + tool.times, 0);
    fill(use, times + done === 0 ? h('p', { class: 'soft' }, found.counts ? t('There is nothing to show yet. Open a few tools and come back.') : t('Counting is switched off, so there is nothing to show.')) : [
      facts([[t('Tools opened'), many(times, '{n} time', '{n} times')], [t('Different tools'), found.opened.length.toLocaleString(LOCALE)], [t('Finished tasks'), done.toLocaleString(LOCALE)]]),
      columnChart({ label: { day: t('Tools opened on each day'), week: t('Tools opened in each week'), month: t('Tools opened in each month'), year: t('Tools opened in each year') }[found.step], names: [{ day: t('Day'), week: t('Week from'), month: t('Month'), year: t('Year') }[found.step], t('Tools opened')], scale: value => value.toLocaleString(LOCALE),
        marks: found.points.map(point => ({ name: dateText(point.name), value: point.value, text: many(point.value, '{n} time', '{n} times') })) }),
      ...(found.opened.length ? toolBars(t('Most used'), found.opened, count => many(count, '{n} time', '{n} times')) : []), ...(found.done.length ? toolBars(t('Finished tasks'), found.done, count => many(count, '{n} task', '{n} tasks')) : []), found.note && h('p', { class: 'soft small' }, found.note)]);
    fill(tools, h('ul', { class: 'bars' }, found.tools.map(tool => h('li', {}, h('a', { href: closer(tool.id) }, h('span', { class: 'bars-head' }, icon(tool.icon), h('span', { class: 'grow' }, tool.name), icon('chevron-right')))))));
    fill(choice, switchField({ label: t('Count how often I open my tools'), help: t('Veil only keeps a number for each tool and day, on this computer. Nobody else who uses this Veil sees it. Switching this off also deletes the numbers.'), checked: found.counts,
      onChange: counts => { void attempt(async () => { await api('/api/statistics/choice', { counts }); await loadUse(); }); } }).element,
    h('div', {}, button({ label: t('Reset my usage statistics'), icon: 'rotate-ccw', onClick: () => { void attempt(reset); } })));
  };
  const loadUse = async () => {
    const mine = turn += 1;
    const found = await api(`/api/statistics?range=${days}`);
    if (mine === turn) drawUse(found);
  };
  const reset = async () => {
    if (!await ask({ title: t('Reset your usage statistics?'), text: t('Veil forgets how often you opened your tools and how many tasks were finished. What you learned and wrote in your tools stays.'), confirm: t('Reset') })) return;
    await api('/api/statistics/forget', {});
    await loadUse();
    toast(t('Your usage statistics start again from zero.'));
  };
  /** @param {Room} found */
  const drawRoom = found => {
    const all = found.items.reduce((sum, item) => sum + item.size, 0);
    const most = Math.max(1, ...found.items.map(item => item.size));
    if (!all && !found.media.length) { fill(room, h('p', { class: 'soft' }, t('There is nothing yet.'))); return; }
    fill(room, h('p', {}, woven(found.complete ? t('Your things in Veil need {0}.') : t('Your things in Veil need more than {0}.'), h('strong', {}, sizeText(all)))),
      barList({ label: t('Space used by your things'), rows: found.items.map(item => ({ name: item.name, text: sizeText(item.size), part: item.size / most, note: item.text, sign: icon(item.icon) })) }),
      found.media.length > 0 && [h('h3', {}, t('In your own folders')), h('p', { class: 'soft small' }, t('These files are yours. Veil only shows them, so they do not count above.')),
        h('ul', { class: 'list' }, found.media.map(item => h('li', {}, icon(item.icon), h('span', { class: 'grow' }, item.name), h('span', {}, `${many(item.files, '{n} file', '{n} files')} · ${sizeText(item.size)}`))))].flat());
  };
  /** @param {Habit[]} found */
  const drawHabits = found => fill(habits, found.length ? found.map(({ id, name, icon: sign, numbers, columns, parts }) => h('section', { class: 'stack fill', 'aria-label': name },
    h('div', { class: 'row row-apart' }, h('h3', { class: 'row' }, icon(sign), name), h('a', { class: 'button', href: closer(id), 'aria-label': t`Look closer: ${name}` }, t('Look closer'))), numbers.length > 0 && facts(numbers.map(number => [number.label, number.value])),
    columns && columnChart({ label: columns.title, names: [t('When'), columns.title], most: columns.most, scale: value => (columns.unit === '%' ? `${value} %` : value.toLocaleString(LOCALE)),
      marks: columns.points.map(point => ({ name: dateText(point.name), value: point.value, text: `${(point.value ?? 0).toLocaleString(LOCALE)} ${columns.unit}` })) }),
    parts.length > 0 && barList({ label: t`Progress in ${name}`, rows: parts.map(part => ({ name: part.label, text: part.value, part: part.part })) })))
    : h('p', { class: 'soft' }, t('As soon as you learn with Cards or Kana, or keep track of your medicines, you see here how it goes.')));

  const range = choiceField({ label: t('Period'), options: RANGES, value: days, onChange: value => { days = value; void attempt(loadUse); } });
  /** @param {HTMLElement} place @param {() => Promise<void>} load */
  const start = (place, load) => { load().catch(() => fill(place, h('p', { class: 'problem' }, t('These numbers could not be read. Please open this page again.')))); };
  start(use, loadUse);
  start(room, async () => drawRoom(await api('/api/statistics/room')));
  start(habits, async () => drawHabits((await api('/api/statistics/habits')).habits));
  const overview = h('div', { class: 'settings-part' }, section(t('How you use Veil'), 'chart-column', range, use), section(t('Each tool'), 'layout-grid', h('p', { class: 'soft' }, t('Choose a tool to see its numbers of a week, a month, a year or all time.')), tools), section(t('Space used by your things'), 'hard-drive', room), section(t('Learning and habits'), 'graduation-cap', habits), section(t('Your numbers'), 'shield', choice));
  const element = h('div', {}, overview);
  /** @type {ReturnType<typeof toolPage> | null} */
  let page = null;
  let shown = '';
  let period = '30';
  return {
    element, stop: () => page?.stop(),
    /** Look at one tool, or at everything. @param {string} path */
    open: path => {
      const [, kind, id = ''] = path.split('/');
      const wanted = kind === 'tool' ? id : '';
      if (wanted === shown) return;
      shown = wanted;
      page?.stop();
      page = wanted ? toolPage(wanted, period, value => { period = value; }) : null;
      fill(element, page?.element || overview);
      page?.focus();
    },
  };
}
