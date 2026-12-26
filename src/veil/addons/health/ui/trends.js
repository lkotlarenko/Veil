/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One thing over time, and below it the numbers of another tool for the same days.

import { LOCALE, t } from '../../kit/i18n.js';
import { METRICS, keepingFocus, nameOf, unitOf, valueText } from './parts.js';

/** @typedef {{ source: string, measure: string, name: string, icon: string, label: string, unit: string, most: number | null, digits: number, mean: boolean, href: string }} Other */
/** @typedef {import('./parts.js').Basics & { what: string, days: number, used: string[], points: { day: string, value: number, mean: number, low?: number }[], goal: [number | null, number | null], others: Other[], beside: [string, number][] | null }} State */

const SPANS = /** @type {[string, string][]} */ ([['7', t('7 days')], ['30', t('30 days')], ['90', t('3 months')], ['365', t('Year')], ['0', t('All time')]]);
const DAILY = ['mood', 'sleep', 'energy', 'water'];
const MOST = 370;

/** Every day between two, also those without a value. @param {import('./parts.js').Host} host @param {string} first @param {string} last */
const between = (host, first, last) => { const days = []; for (let day = first; day <= last; day = host.days.addDays(day, 1)) days.push(day); return days; };

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createTrends(host) {
  const { h, fill } = host;
  let what = 'mood';
  let days = 30;
  let beside = host.memory.getItem('beside') || '';
  const choice = h('div', { class: 'stack stack-tight fill' });
  const place = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, choice, place);
  const live = host.live(async () => {
    const [state, charts] = await Promise.all([host.api(`trends?what=${what}&days=${days}${beside ? `&beside=${encodeURIComponent(beside)}` : ''}`), host.charts()]);
    return { state: /** @type {State} */ (state), charts };
  }, ({ state, charts }) => { keepingFocus(choice, () => drawChoice(state)); keepingFocus(place, () => draw(state, charts)); });

  /** @param {State} state */
  const drawChoice = state => {
    const names = [...DAILY, ...state.trackers.filter(one => !one.archived || state.used.includes(one.what)).map(one => one.what), ...Object.keys(METRICS).filter(name => name === 'weight' || state.used.includes(name))];
    fill(choice, h('div', { class: 'chips', role: 'group', 'aria-label': t('What to look at') }, names.map(name => h('button', { type: 'button', class: name === state.what ? 'chip chosen any-name' : 'chip any-name', 'aria-pressed': String(name === state.what), data: { row: name, ...(name === state.what ? { first: '' } : {}) }, on: { click: () => host.go(`trends/${name}`) } }, nameOf(state, name).label))),
      host.choiceField({ label: t('Period'), options: SPANS, value: String(days), onChange: next => { days = Number(next); void live.reload(); } }));
  };

  /** @param {State} state @param {Awaited<ReturnType<import('./parts.js').Host['charts']>>} charts */
  const draw = (state, charts) => {
    const { points } = state;
    const { label } = nameOf(state, state.what);
    if (!points.length) {
      fill(place, host.emptyState({ icon: 'chart-line', title: t('Nothing to show yet'), text: t('Write something down for a few days, and you see here how it changes.'), action: { label: t('Write something down'), icon: 'plus', run: () => host.go(METRICS[state.what] ? `body/${state.what}` : 'today') } }));
      return;
    }
    const first = state.days ? host.days.addDays(state.today, 1 - state.days) : [points[0].day, host.days.addDays(state.today, -6)].sort()[0];
    // Many years have too many days for a screen. Then only those with a value count.
    const all = host.days.daysBetween(first, state.today) < MOST;
    const list = all ? between(host, first, state.today) : points.map(one => one.day);
    const known = new Map(points.map(one => [one.day, one]));
    const short = (/** @type {string} */ day) => host.days.dayText(day, { day: 'numeric', month: 'short', ...(all ? {} : { year: 'numeric' }) });
    const { by } = unitOf(state, state.what);
    const scale = (/** @type {number} */ value) => (state.what === 'mood' ? value.toLocaleString(LOCALE, { maximumFractionDigits: 1 }) : valueText(state, state.what, value * by));
    const values = points.map(one => one.value);
    const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
    const fact = (/** @type {string} */ name, /** @type {string} */ value) => h('div', {}, h('dt', {}, name), h('dd', {}, value));
    const [low, high] = state.goal;
    const tracker = state.trackers.find(one => one.what === state.what);
    const text = (/** @type {number} */ value, /** @type {number} */ second = 0) => valueText(state, state.what, value, second || null);
    const marks = list.map(day => { const one = known.get(day); return { name: short(day), value: one ? one.value / by : null, text: one ? text(one.value, one.low) : '–' }; });
    const names = /** @type {[string, string]} */ ([t('Day'), label]);
    const counted = state.what === 'water' || tracker?.kind === 'yes';
    const chart = counted ? charts.columnChart({ label, marks, names, scale, most: tracker ? 1 : null }) : charts.lineChart({ label, marks, names, scale, smooth: { name: t('Average of 7 days'), values: list.map(day => { const one = known.get(day); return one ? one.mean / by : null; }), text: scale }, limits: ['mood', 'energy'].includes(state.what) || tracker?.kind === 'scale' ? [1, 5] : undefined,
      ...(low !== null || high !== null ? { band: { name: t('Your range'), from: (low ?? Math.min(...values, /** @type {number} */ (high))) / by, to: (high ?? Math.max(...values, /** @type {number} */ (low))) / by } } : {}) });
    fill(place, h('dl', { class: 'card chart-facts' }, tracker?.kind === 'yes' ? fact(t('Days with a yes'), `${values.filter(Boolean).length}`) : fact(t('Average'), state.what === 'mood' ? t`${scale(mean)} of 5` : text(mean)), tracker?.kind !== 'yes' && fact(t('Lowest'), text(Math.min(...values))), tracker?.kind !== 'yes' && fact(t('Highest'), text(Math.max(...values))), fact(t('Days with a value'), String(values.length))),
      h('section', { class: 'card stack fill' }, chart), another(state, charts, list, short));
  };

  /** @param {State} state @param {Awaited<ReturnType<import('./parts.js').Host['charts']>>} charts @param {string[]} list @param {(day: string) => string} short */
  const another = (state, charts, list, short) => {
    if (!state.others.length) return null;
    const chosen = state.others.find(one => `${one.source}.${one.measure}` === beside);
    const pick = h('button', { type: 'button', class: 'button', data: { row: 'beside' }, on: { click: async () => {
      const next = await host.choose(t('Show beside it'), [{ value: '', label: t('Nothing'), icon: 'x' }, ...state.others.map(one => ({ value: `${one.source}.${one.measure}`, label: one.label, note: one.name, icon: one.icon }))], beside);
      if (next === undefined || next === beside) return;
      beside = next;
      host.memory.setItem('beside', next);
      await live.reload();
    } } }, host.icon('chart-column'), chosen ? t('Show something else') : t('Compare with another tool'));
    if (!chosen) return h('div', { class: 'row' }, pick);
    const found = new Map(state.beside || []);
    const scale = (/** @type {number} */ value) => `${value.toLocaleString(LOCALE, { maximumFractionDigits: chosen.digits })} ${chosen.unit}`.trim();
    const label = `${chosen.label} (${chosen.name})`;
    return h('section', { class: 'card stack fill' }, found.size ? charts.columnChart({ label, names: [t('Day'), chosen.label], most: chosen.most, scale, marks: list.map(day => { const value = found.get(day); return { name: short(day), value: value ?? null, text: value === undefined ? '–' : scale(value) }; }) }) : h('p', { class: 'soft' }, t`${label}: nothing in this time.`),
      h('p', { class: 'soft small' }, t('Two things that change together need not have to do with each other.')), h('div', { class: 'row' }, pick, h('a', { class: 'button', href: `#/${chosen.href}` }, host.icon(chosen.icon), t`Open ${chosen.name}`)));
  };
  return { element, show: async rest => { if (rest) what = rest; if (!live.value()) host.showLoading(place); try { await live.reload(); } catch (error) { if (what === 'mood') throw error; host.go('trends/mood'); } } };
}
