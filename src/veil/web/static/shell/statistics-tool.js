/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One tool, looked at closely: its own numbers, how often it was used, and how it was in the time before.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { barList, columnChart } from '../kit/chart.js';
import { fill, h, icon } from '../kit/dom.js';
import { choiceField } from '../kit/form.js';
import { LOCALE, t } from '../kit/i18n.js';

/** @typedef {{ id: string, label: string, unit: string, most: number | null, mean: boolean, digits: number, path: string, days: number, total: number | null, before: number | null, points: { name: string, value: number | null }[] }} Measured */
/** @typedef {{ label: string, part: number, value: string }} Bar */
/** @typedef {{ id: string, name: string, icon: string, range: string, first: string, last: string, step: 'day' | 'week' | 'month' | 'year', measures: Measured[], numbers: { label: string, value: string }[], rankings: { title: string, parts: Bar[] }[], note: string, counts: boolean }} Tool */

/** @type {[string, string][]} */
export const RANGES = [['7', t('7 days')], ['30', t('30 days')], ['365', t('A year')], ['all', t('All time')]];
const EACH = { day: t('Each day'), week: t('Each week'), month: t('Each month'), year: t('Each year') };
const STEPS = { day: t('Day'), week: t('Week from'), month: t('Month'), year: t('Year') };

/** @param {string} name such as 2026-03-09, 2026-03 or 2026 */
export const dateText = name => (name.length < 7 ? name : name.length > 7 ? new Date(`${name}T12:00`).toLocaleDateString(LOCALE, { day: 'numeric', month: 'short' }) : new Date(`${name}-15T12:00`).toLocaleDateString(LOCALE, { month: 'short', year: 'numeric' }));
/** @param {string} day */
const wholeDate = day => new Date(`${day}T12:00`).toLocaleDateString(LOCALE, { day: 'numeric', month: 'short', year: 'numeric' });
/** @param {[string, string][]} rows */
export const facts = rows => h('dl', { class: 'chart-facts' }, rows.map(([label, value]) => h('div', {}, h('dt', {}, label), h('dd', {}, value))));

/** A number as people say it. @param {number} value @param {{ unit: string, digits: number }} measure */
export function valueText(value, { unit, digits }) {
  if (unit === 'B') return sizeText(value);
  if (unit === 'min') {
    const minutes = Math.max(value > 0 ? 1 : 0, Math.round(value));
    return minutes < 60 ? t`${minutes} min` : t`${Math.floor(minutes / 60).toLocaleString(LOCALE)} h ${minutes % 60} min`;
  }
  if (/^[A-Z]{3}$/.test(unit)) return value.toLocaleString(LOCALE, { style: 'currency', currency: unit });
  const text = value.toLocaleString(LOCALE, { maximumFractionDigits: digits });
  return unit ? `${text}\u00a0${unit}` : text;
}

/** @param {Measured} measure @param {Tool} tool */
function measureCard(measure, { step, range }) {
  const say = (/** @type {number | null} */ value) => (value === null ? t('Nothing') : valueText(value, measure));
  const title = h('h3', {}, measure.label);
  return h('section', { class: 'card tool-measure', 'aria-label': measure.label }, title,
    h('p', { class: 'tool-total' }, h('strong', {}, say(measure.total)), ' ', h('span', { class: 'soft small' }, measure.mean ? t('on average') : t('in total'))),
    range !== 'all' && measure.before !== null && h('p', { class: 'soft small' }, t`Same time before: ${say(measure.before)}`),
    measure.points.length > 1 && columnChart({ label: EACH[step], names: [STEPS[step], measure.label], most: measure.most, scale: say,
      marks: measure.points.map(point => ({ name: dateText(point.name), value: point.value, text: say(point.value) })) }));
}

/**
 * @param {string} id
 * @param {string} range
 * @param {(range: string) => void} chosen
 */
export function toolPage(id, range, chosen) {
  const title = h('h2', { class: 'row', tabIndex: -1 }, t('One moment…'));
  const place = h('div', { class: 'stack fill' }, h('p', { class: 'soft', role: 'status' }, t('One moment…')));
  let turn = 0;
  /** @param {Tool} tool */
  const draw = tool => {
    fill(title, icon(tool.icon), tool.name);
    fill(place, h('p', { class: 'soft small' }, t`${wholeDate(tool.first)} to ${wholeDate(tool.last)}`), tool.numbers.length > 0 && facts(tool.numbers.map(({ label, value }) => [label, value])), tool.note && h('p', { class: 'soft' }, tool.note),
      tool.measures.length > 0 ? h('div', { class: 'tool-measures' }, tool.measures.map(measure => measureCard(measure, tool))) : h('p', { class: 'soft' }, t('There is nothing from this time. Choose a longer one.')),
      tool.rankings.map(({ title: name, parts }) => h('section', { class: 'card', 'aria-label': name }, h('h3', {}, name), barList({ label: name, rows: parts.map(({ label, part, value }) => ({ name: label, text: value, part })) }))));
  };
  const load = async () => {
    const mine = turn += 1;
    try {
      const found = await api(`/api/statistics/tool?id=${encodeURIComponent(id)}&range=${range}`);
      if (mine === turn) draw(found);
    } catch { if (mine === turn) { fill(title, t('Statistics')); fill(place, h('p', { class: 'problem' }, t('These numbers could not be read. Please open this page again.'))); } }
  };
  const choice = choiceField({ label: t('Period'), options: RANGES, value: range, onChange: value => { range = value; chosen(value); void load(); } });
  const element = h('div', { class: 'settings-part' }, h('div', { class: 'row row-apart' }, h('a', { class: 'button quiet', href: '#/settings/statistics' }, icon('arrow-left'), t('All statistics')), h('a', { class: 'button', href: `#/${id}` }, t('Open this tool'))),
    title, choice, place);
  void load();
  return { element, focus: () => title.focus({ preventScroll: true }), stop: () => { turn += 1; } };
}
