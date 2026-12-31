/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All entries, with a search and filters.

import { many, t } from '../../kit/i18n.js';
import { exportDialog } from './exchange.js';
import { accountSign, categorySign, entryRow, KINDS, learnDigits, money } from './parts.js';

const PAGE = 100;
const NONE = -1;

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createEntries(host) {
  const { h, fill, icon, button } = host;
  /** @type {import('./parts.js').Basics | null} */
  let basics = null;
  /** @type {{ account: number, category: number, kind: string, first: string, last: string, tag: string, search: string }} */
  const none = { account: 0, category: 0, kind: '', first: '', last: '', tag: '', search: '' };
  let chosen = { ...none };
  let timer = 0;
  let turn = 0;

  const search = h('input', { class: 'input', type: 'search', placeholder: t('Search entries'), 'aria-label': t('Search entries'), autocomplete: 'off', data: { search: '' }, on: { input: () => { clearTimeout(timer); timer = setTimeout(() => { chosen.search = search.value; void begin(); }, 250); } } });
  const chips = h('div', { class: 'chips' });
  const sums = h('p', { class: 'soft fn-sums', role: 'status' });
  const list = h('ul', { class: 'list fn-list card' });

  const query = () => new URLSearchParams(Object.entries(chosen).filter(([, value]) => value).map(([name, value]) => [name, String(value)]));
  const rows = host.growingList({
    list,
    load: async start => {
      const asked = query();
      asked.set('start', String(start));
      asked.set('limit', String(PAGE));
      const found = await host.api(`entries?${asked}`);
      if (!start) fill(sums, many(found.count, '{n} entry', '{n} entries'), ...found.sums.flatMap((/** @type {{ currency: string, in: number, out: number }} */ sum) => [sum.in > 0 && h('span', {}, t`${money(sum.in, sum.currency)} came in`), sum.out > 0 && h('span', {}, t`${money(sum.out, sum.currency)} spent`)]));
      return { items: found.entries, total: found.count };
    },
    draw: (/** @type {import('./parts.js').Entry} */ entry, index, all) => {
      const row = entryRow(host, /** @type {import('./parts.js').Basics} */ (basics), entry);
      if (index && all[index - 1].day === entry.day) return row;
      row.classList.add('fn-first');
      row.prepend(h('h2', { class: 'fn-day soft small' }, host.days.dayText(entry.day, { weekday: 'short', day: 'numeric', month: 'long', ...(entry.day.slice(0, 4) === basics?.today.slice(0, 4) ? {} : { year: 'numeric' }) })));
      return row;
    },
    empty: () => h('p', { class: 'soft' }, query().size ? t('Nothing fits.') : t('Nothing here yet.')),
  });

  /** @param {Partial<typeof none>} change */
  const use = change => { chosen = { ...chosen, ...change }; drawChips(); void begin(); };
  const drawChips = () => {
    if (!basics) return;
    const { accounts, categories } = basics;
    const { dayText } = host.days;
    const day = (/** @type {string} */ value) => dayText(value, { day: 'numeric', month: 'short', year: 'numeric' });
    /** @type {[boolean, string, Partial<typeof none>][]} */
    const on = [
      [!!chosen.kind, KINDS[chosen.kind], { kind: '' }], [!!chosen.account, accounts.find(one => one.id === chosen.account)?.name || '', { account: 0 }],
      [!!chosen.category, chosen.category === NONE ? t('Without a category') : categories.find(one => one.id === chosen.category)?.name || '', { category: 0 }], [!!chosen.tag, `#${chosen.tag}`, { tag: '' }],
      [!!(chosen.first || chosen.last), chosen.first && chosen.last ? t`${day(chosen.first)} to ${day(chosen.last)}` : chosen.first ? t`From ${day(chosen.first)}` : chosen.last ? t`Until ${day(chosen.last)}` : '', { first: '', last: '' }],
    ];
    fill(chips, on.filter(([shown]) => shown).map(([, label, change]) => h('button', { type: 'button', class: 'chip', 'aria-label': t`Remove ${label}`, on: { click: () => { use(change); filter.focus(); } } }, label, icon('x'))));
    chips.hidden = !chips.children.length;
  };
  const askFilter = async () => {
    if (!basics) return;
    const { accounts, categories, today } = basics;
    const what = await host.choose(t('Show only'), [{ value: 'kind', label: t('Income, expenses or transfers'), icon: 'arrow-right-left' }, { value: 'account', label: t('An account'), icon: 'wallet' }, { value: 'category', label: t('A category'), icon: 'tag' }, { value: 'tag', label: t('A tag'), icon: 'tag' }, { value: 'days', label: t('Certain days'), icon: 'calendar-days' }]);
    if (what === 'kind') { const kind = await host.choose(t('Show only'), Object.entries(KINDS).map(([value, label]) => ({ value, label }))); if (kind) use({ kind }); }
    if (what === 'account') { const account = await host.choose(t('An account'), accounts.map(one => ({ value: one.id, label: one.name, sign: accountSign(host, one) }))); if (account) use({ account }); }
    if (what === 'category') { const category = await host.choose(t('A category'), [{ value: NONE, label: t('Without a category'), icon: 'x' }, ...categories.map(one => ({ value: one.id, label: one.name, sign: categorySign(host, one) }))]); if (category) use({ category }); }
    if (what === 'tag') await host.attempt(async () => {
      const { tags } = await host.api('names');
      if (!tags.length) { host.toast(t('There are no tags yet. You can add them to an entry.')); return; }
      const tag = await host.choose(t('A tag'), tags.map((/** @type {string} */ value) => ({ value, label: value })));
      if (tag) use({ tag });
    });
    if (what === 'days') {
      const month = today.slice(0, 7);
      const before = host.days.addMonths(`${month}-01`, -1);
      const span = await host.choose(t('Certain days'), [{ value: 'month', label: t('This month') }, { value: 'before', label: t('Last month') }, { value: 'year', label: t('This year') }, { value: 'own', label: t('Choose the days'), icon: 'calendar' }]);
      if (span === 'month') use({ first: `${month}-01`, last: '' });
      if (span === 'before') use({ first: before, last: host.days.addDays(`${month}-01`, -1) });
      if (span === 'year') use({ first: `${today.slice(0, 4)}-01-01`, last: '' });
      if (span === 'own') {
        const first = await host.askDay({ title: t('First day'), value: chosen.first || today, today });
        if (!first) return;
        const last = await host.askDay({ title: t('Last day'), value: chosen.last > first ? chosen.last : today, today });
        if (last) use(last < first ? { first: last, last: first } : { first, last });
      }
    }
  };
  const filter = button({ label: t('Filter'), icon: 'sliders-horizontal', onClick: askFilter });
  const more = button({ label: t('More'), icon: 'ellipsis', iconOnly: true, about: t('Entries'), onClick: async () => {
    const what = await host.choose(t('Entries'), [{ value: 'export', label: t('Export what is shown'), icon: 'upload', note: t('As CSV or for Excel') }, { value: 'import', label: t('Import entries from another program'), icon: 'download' }, { value: 'categories', label: t('Categories'), icon: 'tag' }]);
    if (what === 'export') await exportDialog(host, Object.fromEntries(Object.entries(chosen).filter(([, value]) => value)));
    else if (what) host.go(what);
  } });

  const begin = async () => {
    const mine = turn += 1;
    await host.attempt(async () => {
      const now = /** @type {import('./parts.js').Basics} */ (await host.api('basics'));
      if (mine !== turn) return;
      learnDigits(now);
      basics = now;
      drawChips();
      await rows.start();
    });
  };
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'row fn-tools' }, h('label', { class: 'search grow' }, icon('search'), search), h('a', { class: 'button primary', href: '#/finances/new/out' }, icon('plus'), t('New entry')), filter, more), chips, sums, rows.element);
  chips.hidden = true;
  return { element, changed: () => { void begin(); }, show: rest => {
    const [what, value] = rest.split('/');
    if (what === 'category') { chosen = { ...none, category: Number(value) || NONE }; const [, , first, last] = rest.split('/'); if (first && last) chosen = { ...chosen, first, last }; }
    if (what) history.replaceState(null, '', '#/finances/entries');
    return begin();
  } };
}
