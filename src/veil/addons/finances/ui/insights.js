/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Charts: what came and went, what for, and how much there is.

import { many, t } from '../../kit/i18n.js';
import { categorySign, keepingFocus, learnDigits, money } from './parts.js';
import { budgetRow } from './plans.js';

/** @typedef {{ category: number | null, amount: number, entries: number }} Share */
/** @typedef {import('./parts.js').Basics & { budgets: import('./parts.js').Budget[], shown: { currency: string, first: string, last: string, months: { month: string, in: number, out: number }[], worth: { month: string, amount: number }[], out: Share[], in: Share[] } | null }} State */

/** @type {[string, string][]} */
const LENGTHS = [['month', t('This month')], ['quarter', t('3 months')], ['year', t('12 months')]];

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createInsights(host) {
  const { h, fill } = host;
  let length = 'month';
  let currency = '';
  const chosen = h('div', { class: 'stack stack-tight fill' });
  const place = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, chosen, place);

  const load = async () => {
    const [state, charts] = await Promise.all([host.api(`insights?length=${length}${currency ? `&currency=${currency}` : ''}`), host.charts()]);
    return { state: /** @type {State} */ (state), charts };
  };
  const live = host.live(load, ({ state, charts }) => keepingFocus(place, () => {
    learnDigits(state);
    const { shown } = state;
    if (!shown || !shown.months.some(one => one.in || one.out) && !shown.worth.some(one => one.amount)) { fill(place, host.emptyState({ icon: 'chart-column', title: t('Nothing to show yet'), text: t('As soon as there are entries, you see here where the money goes.') })); return; }
    const month = (/** @type {string} */ value) => host.days.dayText(`${value}-01`, { month: 'short', year: 'numeric' });
    const scale = (/** @type {number} */ value) => money(Math.round(value), shown.currency);
    const now = /** @type {{ in: number, out: number }} */ (shown.months.slice(-({ month: 1, quarter: 3, year: 12 }[length] || 1)).reduce((all, one) => ({ in: all.in + one.in, out: all.out + one.out }), { in: 0, out: 0 }));
    /** @param {Share[]} shares @param {string} label */
    const list = (shares, label) => {
      const sum = shares.reduce((all, one) => all + one.amount, 0);
      return h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, label), shares.length ? charts.barList({ label, rows: shares.map(share => {
        const category = state.categories.find(one => one.id === share.category);
        return { name: category?.name || t('Without a category'), text: money(share.amount, shown.currency), part: share.amount / shares[0].amount, note: `${Math.round((share.amount / sum) * 100)} % · ${many(share.entries, '{n} entry', '{n} entries')}`, sign: categorySign(host, category), href: `#/finances/entries/category/${share.category || 0}/${shown.first}/${shown.last}` };
      }) }) : h('p', { class: 'soft' }, t('Nothing in this time.')));
    };
    const fact = (/** @type {string} */ name, /** @type {string} */ value, less = false) => h('div', {}, h('dt', {}, name), h('dd', { class: less ? 'fn-less' : '' }, value));
    const budgets = state.budgets.filter(one => one.currency === shown.currency);
    fill(place, h('dl', { class: 'card chart-facts' }, fact(t('Came in'), money(now.in, shown.currency)), fact(t('Spent'), money(now.out, shown.currency)), fact(t('Left over'), money(now.in - now.out, shown.currency), now.in < now.out)), list(shown.out, t('What it was spent on')),
      h('section', { class: 'card stack fill' }, charts.pairChart({ label: t('Each month'), series: [t('Came in'), t('Spent')], head: t('Month'), scale, marks: shown.months.map(one => ({ name: month(one.month), values: [one.in, one.out], texts: [money(one.in, shown.currency), money(one.out, shown.currency)] })) })),
      h('section', { class: 'card stack fill' }, charts.lineChart({ label: t('Everything on your accounts'), names: [t('End of the month'), t('Together')], scale, marks: shown.worth.map(one => ({ name: month(one.month), value: one.amount, text: money(one.amount, shown.currency) })) })),
      budgets.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('Planned and spent')), h('ul', { class: 'bars' }, budgets.map(budget => budgetRow(host, state, budget)))),
      shown.in.length > 0 && list(shown.in, t('Where it came from')));
  }));
  const drawChoice = () => {
    const used = live.value()?.state.used || [];
    fill(chosen, host.choiceField({ label: t('Period'), options: LENGTHS, value: length, onChange: next => { length = next; void live.reload(); } }), used.length > 1 && host.choiceField({ label: t('Currency'), options: used.map(code => /** @type {[string, string]} */ ([code, code])), value: currency || used[0], onChange: next => { currency = next; void live.reload(); } }));
  };
  return { element, show: async () => { if (!live.value()) host.showLoading(place); await live.reload(); drawChoice(); } };
}
