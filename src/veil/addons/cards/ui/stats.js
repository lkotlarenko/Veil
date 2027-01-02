/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Numbers about learning. The charts use one colour in steps, and every number can also be read as text.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { chooseDeck, duration } from './parts.js';

/**
 * @typedef {{ today: string, first: string, days: number[], streak: number, longest: number, answers: number, seconds: number, today_answers: number, today_seconds: number,
 *   retention: { all: number | null, young: number | null, mature: number | null, reviews: number }, forecast: number[],
 *   cards: { total: number, new: number, learning: number, young: number, mature: number, suspended: number } }} Numbers
 */

const DAY = 86400000;
const LONG = { weekday: 'long', day: 'numeric', month: 'long' };

/** @param {string} first @param {number} index */
const dayAt = (first, index) => new Date(Date.parse(`${first}T12:00:00Z`) + index * DAY);
/** @param {Date} date @param {Record<string, string>} style */
const write = (date, style) => date.toLocaleDateString(LOCALE, { .../** @type {any} */ (style), timeZone: 'UTC' });
/** @param {number | null} value */
const percent = value => (value === null ? '–' : `${value.toLocaleString(LOCALE)} %`);

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createStats(host) {
  const { h, fill, icon } = host;
  let deck = { id: 0, name: '' };
  const deckName = h('span', { class: 'cd-name' }, t('Deck'));
  const pill = h('button', { type: 'button', class: 'pill', data: { first: '' }, on: { click: async () => {
    const found = await chooseDeck(host, t('Deck'), { all: t('All decks'), current: deck.id }).catch(() => undefined);
    if (found) { deck = found; await load(); }
  } } }, icon('layers'), deckName);
  const body = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, h('div', {}, pill), body);

  /** @param {string} title @param {string} value @param {string} note */
  const tile = (title, value, note) => h('div', { class: 'card cd-tile' }, h('p', { class: 'small soft' }, title), h('p', { class: 'cd-number' }, value), h('p', { class: 'small soft' }, note));
  /** @param {string} title @param {import('../../../web/static/kit/dom.js').Child[]} content */
  const part = (title, ...content) => h('section', { class: 'card stack fill' }, h('h2', {}, title), content);
  /** The same numbers as text. @param {string[]} heads @param {[string, string][]} rows */
  const table = (heads, rows) => h('details', {}, h('summary', {}, t('Show as a table')), h('table', { class: 'cd-table' }, h('thead', {}, h('tr', {}, heads.map(head => h('th', { scope: 'col' }, head)))), h('tbody', {}, rows.map(([name, value]) => h('tr', {}, h('th', { scope: 'row' }, name), h('td', {}, value))))));

  /**
   * Marks that can be looked at one by one, by pointing or with the arrows.
   * @param {HTMLElement} chart @param {HTMLElement[]} marks @param {(index: number) => string} describe @param {number} start
   * @param {{ up: number, down: number, left: number, right: number }} steps
   */
  const explore = (chart, marks, describe, start, steps) => {
    const status = h('p', { class: 'small', role: 'status' }, describe(start));
    let at = start;
    /** @param {number} index */
    const go = index => { marks[at].classList.remove('on'); at = index; marks[at].classList.add('on'); fill(status, describe(at)); marks[at].scrollIntoView({ block: 'nearest', inline: 'nearest' }); };
    chart.tabIndex = 0;
    chart.setAttribute('role', 'group');
    host.onAction(chart, ({ action }) => {
      const step = /** @type {Record<string, number>} */ (steps)[action];
      if (!step || !marks[at + step]) return false; // Then the focus moves on.
      go(at + step);
      return true;
    });
    for (const kind of ['pointerover', 'click']) chart.addEventListener(kind, event => { const index = marks.indexOf(/** @type {HTMLElement} */ (event.target)); if (index >= 0 && index !== at) { marks[at].classList.remove('on'); at = index; marks[at].classList.add('on'); fill(status, describe(at)); } });
    return status;
  };

  /** @param {Numbers} numbers */
  const heatmap = numbers => {
    const most = Math.max(1, ...numbers.days);
    const cells = numbers.days.map(count => h('span', { class: `cd-day cd-level-${count ? Math.max(1, Math.ceil(count / most * 4)) : 0}` }));
    const months = cells.map((_, index) => ({ index, date: dayAt(numbers.first, index) })).filter(({ index, date }) => index % 7 === 0 && date.getUTCDate() <= 7 && index < cells.length - 14)
      .map(({ index, date }) => { const label = h('span', { class: 'small soft' }, write(date, { month: 'short' })); label.style.gridColumn = `${index / 7 + 1} / span 4`; return label; });
    const chart = h('div', { class: 'cd-year', 'aria-label': t`Answers on each day of the last year. ${many(numbers.answers, '{n} answer', '{n} answers')} in all.` }, h('div', { class: 'cd-months' }, months), h('div', { class: 'cd-days' }, cells));
    const status = explore(chart, cells, index => `${write(dayAt(numbers.first, index), LONG)}: ${many(numbers.days[index], '{n} answer', '{n} answers')}`, cells.length - 1, { up: -1, down: 1, left: -7, right: 7 });
    requestAnimationFrame(() => { chart.scrollLeft = chart.scrollWidth; });
    const recent = numbers.days.slice(-14).map((count, index, list) => /** @type {[string, string]} */ ([write(dayAt(numbers.first, numbers.days.length - list.length + index), LONG), count.toLocaleString(LOCALE)])).reverse();
    return part(t('The last year'), chart, h('div', { class: 'row row-apart' }, status, h('p', { class: 'cd-scale small soft', 'aria-hidden': 'true' }, t('Less'), [0, 1, 2, 3, 4].map(level => h('span', { class: `cd-day cd-level-${level}` })), t('More'))), table([t('The last two weeks'), t('Answers')], recent));
  };
  /** @param {Numbers} numbers */
  const forecast = numbers => {
    const most = Math.max(1, ...numbers.forecast);
    const day = (/** @type {number} */ index) => (index === 0 ? t('Today') : index === 1 ? t('Tomorrow') : write(dayAt(numbers.today, index), LONG));
    const columns = numbers.forecast.map(count => { const bar = h('span', { class: 'cd-column' }); bar.style.setProperty('--part', String(count / most)); return bar; });
    const sum = numbers.forecast.reduce((all, count) => all + count, 0);
    const chart = h('div', { class: 'cd-forecast', 'aria-label': t`Cards that come back in the next 30 days. ${many(sum, '{n} card', '{n} cards')} in all, at most ${most} on one day.` }, columns);
    const status = explore(chart, columns, index => `${day(index)}: ${many(numbers.forecast[index], '{n} card', '{n} cards')}`, 0, { up: 0, down: 0, left: -1, right: 1 });
    return part(t('The next 30 days'), chart, h('div', { class: 'row row-apart small soft', 'aria-hidden': 'true' }, h('span', {}, t('Today')), h('span', {}, write(dayAt(numbers.today, numbers.forecast.length - 1), { day: 'numeric', month: 'long' }))), status, table([t('Day'), t('Cards')], numbers.forecast.map((count, index) => [day(index), count.toLocaleString(LOCALE)])));
  };
  /** @param {Numbers} numbers */
  const stages = ({ cards }) => {
    const rows = /** @type {[string, number, string][]} */ ([[t('New'), cards.new, t('Not seen yet')], [t('In learning'), cards.learning, t('Come back within minutes or days')], [t('Young'), cards.young, t('Come back within three weeks')], [t('Mature'), cards.mature, t('You remember them for three weeks and longer')]]);
    return part(t('Your cards'), h('ul', { class: 'cd-stages' }, rows.map(([name, count, note], index) => {
      const bar = h('span', { class: `cd-share cd-level-${index + 1}` });
      bar.style.setProperty('--part', String(cards.total ? count / cards.total : 0));
      return h('li', {}, h('span', {}, h('strong', {}, name), h('span', { class: 'soft small' }, ` ${note}`)), h('strong', {}, count.toLocaleString(LOCALE)), h('span', { class: 'cd-track', 'aria-hidden': 'true' }, bar));
    })), cards.suspended > 0 && h('p', { class: 'small soft' }, t`${many(cards.suspended, '{n} card is', '{n} cards are')} paused.`));
  };

  let run = 0;
  const load = async () => {
    const mine = run += 1;
    fill(deckName, deck.id ? deck.name.replaceAll('::', ' › ') : t('All decks'));
    pill.classList.toggle('on', !!deck.id);
    /** @type {Numbers} */
    const numbers = await host.api(`stats?deck=${deck.id}`);
    if (mine !== run) return; // Another deck was chosen meanwhile.
    const { retention } = numbers;
    fill(body, h('div', { class: 'cd-tiles' },
      tile(t('Streak in days'), numbers.streak.toLocaleString(LOCALE), t`Longest: ${many(numbers.longest, '{n} day', '{n} days')}`),
      tile(t('Today'), many(numbers.today_answers, '{n} answer', '{n} answers'), numbers.today_answers ? t`in ${duration(numbers.today_seconds)}` : t('Nothing yet')),
      tile(t('Remembered'), percent(retention.all), retention.all === null ? t('No reviews in the last 30 days') : t`of ${many(retention.reviews, '{n} review', '{n} reviews')} in 30 days. Young ${percent(retention.young)}, mature ${percent(retention.mature)}`),
      tile(t('Learned'), (numbers.cards.young + numbers.cards.mature).toLocaleString(LOCALE), t`of ${many(numbers.cards.total, '{n} card', '{n} cards')}`)),
    heatmap(numbers), forecast(numbers), stages(numbers));
  };
  return {
    element,
    show: async id => {
      if (id) { const found = (await host.api('overview')).decks.find((/** @type {any} */ item) => item.id === id); deck = found ? { id, name: found.name } : { id: 0, name: '' }; }
      await load();
    },
    changed: () => { if (!element.contains(document.activeElement) || document.activeElement === pill) load().catch(() => {}); },
  };
}
