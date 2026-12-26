/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How much somebody reads.

import { LOCALE, number, t } from '../../kit/i18n.js';
import { goalCard } from './home.js';
import { bookCount, lasting } from './parts.js';

/** @type {[string, string][]} */
const SPANS = [['week', t('7 days')], ['month', t('30 days')], ['year', t('12 months')], ['all', t('All the time')]];

/** @param {string} name a day or a month */
function when(name) {
  const [year, month, day] = name.split('-').map(Number);
  return new Date(year, month - 1, day || 1).toLocaleDateString(LOCALE, day ? { day: 'numeric', month: 'short' } : { month: 'short', year: 'numeric' });
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createStatistics(host) {
  const { h, fill, button } = host;
  let span = 'month';
  const place = h('div', { class: 'stack fill' });
  const spans = h('div', { class: 'choice', role: 'group', 'aria-label': t('Period') }, SPANS.map(([name, label]) => h('button', { type: 'button', on: { click: () => { span = name; void host.attempt(begin); } } }, label)));
  const begin = async () => {
    [...spans.children].forEach((item, index) => item.setAttribute('aria-pressed', String(SPANS[index][0] === span)));
    const mine = span;
    const [found, { barList, columnChart }] = await Promise.all([host.api(`statistics?${new URLSearchParams({ span })}`), host.charts()]);
    if (mine !== span) return;
    /** @param {string} label @param {{ name: string, seconds: number, href?: string }[]} rows */
    const top = (label, rows) => rows.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, label), barList({ label, rows: rows.map(row => ({ name: row.name, text: lasting(row.seconds), part: row.seconds / Math.max(1, rows[0].seconds), href: row.href })) }));
    /** @type {[string, string][]} */
    const facts = [[t('Read'), lasting(found.seconds)], [t('Books finished'), number(found.finished)], [t('Days with a book'), number(found.days)], [t('Days in a row'), number(found.streak)], [t('Your library'), `${bookCount(found.library.books)} · ${host.sizeText(found.library.size)}`]];
    const monthly = found.columns[0]?.name.length === 7;
    fill(place, h('dl', { class: 'chart-facts' }, facts.map(([label, value]) => h('div', {}, h('dt', {}, label), h('dd', {}, value)))), h('div', { class: 'bk-cards' }, goalCard(host, found.goal, () => { void host.attempt(begin); })),
      found.seconds ? [columnChart({ label: t('Minutes of reading'), names: [monthly ? t('Month') : t('Day'), t('Read')], scale: (/** @type {number} */ value) => value.toLocaleString(LOCALE), marks: found.columns.map((/** @type {{ name: string, seconds: number }} */ one) => ({ name: when(one.name), value: Math.round(one.seconds / 60), text: lasting(one.seconds) })) })] : host.emptyState({ icon: 'chart-column', title: t('Nothing read in this time'), text: t('Open a book. The time counts while you read.') }),
      found.months.some((/** @type {{ books: number }} */ one) => one.books) && columnChart({ label: t('Finished books'), names: [t('Month'), t('Books')], scale: (/** @type {number} */ value) => value.toLocaleString(LOCALE), marks: found.months.map((/** @type {{ name: string, books: number }} */ one) => ({ name: when(one.name), value: one.books, text: bookCount(one.books) })) }),
      h('div', { class: 'bk-tops' }, top(t('Read most'), found.books.map((/** @type {import('./parts.js').Book} */ book) => ({ name: book.title, seconds: book.seconds, href: `#/${host.addon.id}/book/${book.id}` }))), top(t('Authors'), found.authors.map((/** @type {{ name: string, seconds: number }} */ one) => ({ ...one, href: `#/${host.addon.id}/authors/${encodeURIComponent(one.name)}` })))),
      h('div', { class: 'row' }, button({ label: t('Delete these numbers'), icon: 'trash', onClick: async () => { if (await host.ask({ title: t('Delete the reading statistics?'), text: t('Your books, your place in them, marks and finished books stay.'), confirm: t('Delete') }) && await host.attempt(() => host.api('forget', {}))) await host.attempt(begin); } }), h('p', { class: 'soft small' }, t('Only you see this. It stays on the computer with Veil.'))));
  };
  return { element: h('div', { class: 'stack fill bk-page' }, spans, place), load: async () => { if (!place.childElementCount) host.showLoading(place); await begin(); }, changed: () => { void host.attempt(begin); } };
}
