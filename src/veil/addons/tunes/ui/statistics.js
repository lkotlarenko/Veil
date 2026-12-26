/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What somebody listened to, and how much.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { lasting, songCount } from './parts.js';

/** @type {[string, string][]} */
const SPANS = [['week', t('7 days')], ['month', t('30 days')], ['year', t('12 months')], ['all', t('All the time')]];

/** @param {string} name a day or a month */
function when(name) {
  const [year, month, day] = name.split('-').map(Number);
  return new Date(year, month - 1, day || 1).toLocaleDateString(LOCALE, day ? { day: 'numeric', month: 'short' } : { month: 'short', year: 'numeric' });
}

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createStatistics(kit) {
  const { host } = kit;
  const { h, fill, button } = host;
  let span = 'month';
  const place = h('div', { class: 'stack fill' });
  const spans = h('div', { class: 'choice', role: 'group', 'aria-label': t('Period') }, SPANS.map(([name, label]) => h('button', { type: 'button', on: { click: () => { span = name; void host.attempt(begin); } } }, label)));
  const begin = async () => {
    [...spans.children].forEach((item, index) => item.setAttribute('aria-pressed', String(SPANS[index][0] === span)));
    const mine = span;
    const [found, { barList, columnChart }] = await Promise.all([host.api(`statistics?${new URLSearchParams({ span })}`), host.charts()]);
    if (mine !== span) return;
    /** @param {string} label @param {{ id: string | number, name: string, seconds: number, plays?: number }[]} rows @param {string} path */
    const top = (label, rows, path) => rows.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, label), barList({ label, rows: rows.map(row => ({ name: row.name, text: row.plays ? many(row.plays, 'once', '{n} times') : lasting(row.seconds), part: row.seconds / Math.max(1, rows[0].seconds), href: `#/tunes/${path}/${encodeURIComponent(row.id)}` })) }));
    const { library } = found;
    /** @type {[string, string][]} */
    const facts = [[t('Listened'), lasting(found.seconds)], [t('Songs played'), found.plays.toLocaleString(LOCALE)], [t('Different songs'), found.different.toLocaleString(LOCALE)], [t('Days in a row'), found.streak.toLocaleString(LOCALE)], [t('Your library'), `${songCount(library.songs)} · ${lasting(library.seconds)} · ${host.sizeText(library.size)}`]];
    fill(place, h('dl', { class: 'chart-facts' }, facts.map(([label, value]) => h('div', {}, h('dt', {}, label), h('dd', {}, value)))),
      found.seconds ? [columnChart({ label: t('Minutes of listening'), names: [found.columns[0]?.name.length > 7 ? t('Day') : t('Month'), t('Listened')], scale: (/** @type {number} */ value) => value.toLocaleString(LOCALE),
        marks: found.columns.map((/** @type {{ name: string, seconds: number }} */ one) => ({ name: when(one.name), value: Math.round(one.seconds / 60), text: lasting(one.seconds) })) }),
      h('div', { class: 'tn-tops' }, top(t('Top songs'), found.songs, 'song'), top(t('Top artists'), found.artists, 'artist'), top(t('Top albums'), found.albums, 'album'), top(t('Top genres'), found.genres, 'genre'), top(t('Top podcasts'), found.shows, 'podcasts'))].flat()
        : host.emptyState({ icon: 'chart-column', title: t('Nothing heard in this time'), text: t('Play something, and come back. A song counts when at least half of it was played.') }),
      h('div', { class: 'row' }, button({ label: t('Delete these numbers'), icon: 'trash', onClick: async () => { if (await host.ask({ title: t('Delete the listening statistics?'), text: t('Your songs, favorites and playlists stay. The mixes start again from the beginning.'), confirm: t('Delete') }) && await host.attempt(() => host.api('forget', {}))) await host.attempt(begin); } }),
        h('p', { class: 'soft small' }, t('Only you see this. It stays on the computer with Veil.'))));
  };
  return { element: h('div', { class: 'stack fill tn-page' }, spans, place), load: async () => { if (!place.childElementCount) host.showLoading(place); await begin(); } };
}
