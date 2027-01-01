/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Weight and other measures: the newest of each, a range to stay in, and everything from before.

import { t } from '../../kit/i18n.js';
import { METRICS, formDialog, keepingFocus, nameOf, numberField, sign, valueText, whenField } from './parts.js';

/** @typedef {import('./parts.js').Basics & { newest: Record<string, import('./parts.js').Value>, goals: Record<string, [number | null, number | null]> }} State */

/**
 * Write a value down, or change one.
 * @param {import('./parts.js').Host} host @param {import('./parts.js').Basics} basics @param {string} what @param {{ day?: string, known?: import('./parts.js').Value, last?: number }} [options]
 */
export function measureDialog(host, basics, what, { day, known, last } = {}) {
  const value = numberField(host, basics, { what, label: what === 'pressure' ? t('Systolic') : undefined, value: known?.value ?? last ?? null, first: true });
  const second = what === 'pressure' ? numberField(host, basics, { what, label: t('Diastolic'), value: known?.second ?? null }) : null;
  const when = whenField(host, basics, known || (day && day !== basics.today ? { day, time: '12:00' } : {}));
  const note = host.textField({ label: t('Note (optional)'), multiline: true, maxLength: 1000, value: known?.note || '' });
  return formDialog(host, {
    title: nameOf(basics, what).label, path: 'add', fields: [value.element, second?.element, when.element, note.element],
    read: () => {
      if (value.read() === null || (second && second.read() === null)) return t('Enter a number.');
      return { id: known?.id, what, value: value.read(), ...(second ? { second: second.read() } : {}), day: when.day(), time: when.time(), note: note.input.value };
    },
    remove: known && { path: 'remove', id: known.id, title: t('Delete this entry?'), text: t('This cannot be undone.') },
  });
}

/**
 * The range that somebody wants to stay in. ``wanted`` is a suggestion that can still be changed.
 * @param {import('./parts.js').Host} host @param {import('./parts.js').Basics & { goals: State['goals'] }} state @param {string} what @param {[number | null, number | null]} [wanted]
 */
export function rangeDialog(host, state, what, wanted) {
  const [low, high] = wanted || state.goals[what] || [null, null];
  const from = numberField(host, state, { what, label: t('From'), value: low, first: true });
  const to = numberField(host, state, { what, label: t('Up to'), value: high });
  return formDialog(host, { title: t`Range for: ${nameOf(state, what).label}`, about: t('Only if it helps you. The range is drawn into the chart, and no one reminds you of it. Empty fields leave a side open.'), fields: [host.h('div', { class: 'hl-pair' }, from.element, to.element)], path: 'goal',
    read: () => ([from, to].some(field => field.input.value.trim() && field.read() === null) ? t('Enter a number.') : { what, low: from.read(), high: to.read() }) });
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createBody(host) {
  const { h, fill, icon, button } = host;
  let what = 'weight';
  const top = h('div', { class: 'stack fill' });
  const below = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, top, below);

  /** @param {State} state */
  const draw = state => {
    const goal = state.goals[what];
    const add = async () => { if (await measureDialog(host, state, what, { last: state.newest[what]?.value })) await live.reload(); };
    fill(top, h('div', { class: 'hl-tiles', role: 'group', 'aria-label': t('Measures') }, Object.entries(METRICS).map(([name, { label, icon: picture }]) => {
      const newest = state.newest[name];
      return h('button', { type: 'button', class: 'hl-tile', 'aria-pressed': String(name === what), data: { row: name, ...(name === what ? { first: '' } : {}) }, on: { click: () => { what = name; keepingFocus(top, () => draw(state)); void list.start(); } } }, sign(host, picture), h('span', { class: 'hl-two' }, h('span', { class: 'any-name' }, label), h('span', { class: 'soft small' }, newest ? valueText(state, name, newest.value, newest.second) : t('Not yet'))));
    })), h('div', { class: 'row row-apart' }, h('h2', {}, METRICS[what].label), h('div', { class: 'row' }, h('a', { class: 'button', href: `#/health/trends/${what}` }, icon('chart-line'), t('Trend')), what !== 'pressure' && button({ label: t('Range'), icon: 'target', onClick: async () => { if (await rangeDialog(host, state, what)) await live.reload(); } }), button({ label: t('Add entry'), icon: 'plus', kind: 'primary', onClick: add }))),
      goal && (goal[0] !== null || goal[1] !== null) && h('p', { class: 'soft' }, goal[0] === null ? t`Range: up to ${valueText(state, what, /** @type {number} */ (goal[1]))}` : goal[1] === null ? t`Range: from ${valueText(state, what, goal[0])}` : t`Range: ${valueText(state, what, goal[0])} to ${valueText(state, what, goal[1])}`));
  };
  const empty = h('p', { class: 'card soft' }, t('Nothing here yet. Add the first value, or import them from your phone.'));
  let ends = '';
  /** @type {{ element: HTMLElement, start: () => Promise<unknown> | void }} */
  const list = { element: h('ul', { class: 'card list hl-list' }), start: async () => {
    const mine = what;
    ends = '';
    const page = await host.api(`values?what=${what}`);
    if (mine !== what) return;
    fill(list.element);
    show(page);
  } };
  const more = button({ label: t('Show more'), onClick: async () => { show(await host.api(`values?what=${what}&before=${ends}`)); } });
  /** @param {{ values: import('./parts.js').Value[], before: string }} page */
  const show = page => {
    const state = /** @type {State} */ (live.value());
    list.element.append(...page.values.map(one => h('li', {}, h('button', { type: 'button', class: 'hl-link', on: { click: async () => { if (await measureDialog(host, state, one.what || what, { known: { ...one, what } })) await live.reload(); } } }, h('span', { class: 'grow hl-two' }, h('strong', {}, valueText(state, what, one.value, one.second)), one.note && h('span', { class: 'soft small any-name' }, one.note)), h('span', { class: 'soft small' }, `${host.days.dayText(one.day, { day: 'numeric', month: 'short', year: 'numeric' })}, ${host.days.timeText(one.time)}`)))));
    ends = page.before;
    more.hidden = !ends;
    const any = list.element.childElementCount > 0;
    fill(below, any ? list.element : empty, h('div', { class: 'row' }, more, h('a', { class: 'button', href: '#/health/import' }, icon('download'), t('Import or export data')), h('a', { class: 'button', href: '#/health/tips' }, icon('lightbulb'), t('Tips for you'))));
  };
  const live = host.live(() => host.api('body'), async state => { keepingFocus(top, () => draw(/** @type {State} */ (state))); await host.attempt(async () => { await list.start(); }); });
  return { element, show: async rest => { if (METRICS[rest]) what = rest; if (!live.value()) host.showLoading(top); await live.reload(); } };
}
