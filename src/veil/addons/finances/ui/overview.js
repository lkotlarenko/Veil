/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The first page: what is on the accounts, how this month goes, and what comes next.

import { many, t } from '../../kit/i18n.js';
import { accountDialog } from './accounts.js';
import { ACCOUNTS, accountSign, entryRow, keepingFocus, learnDigits, money } from './parts.js';
import { budgetRow, dueRow } from './plans.js';

/** @typedef {import('./parts.js').Basics & { months: Record<string, { month: string, in: number, out: number }[]>, coming: import('./parts.js').Due[], budgets: import('./parts.js').Budget[], newest: import('./parts.js').Entry[] }} State */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createOverview(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  /** @param {State} state */
  const addAccount = async state => { if (await accountDialog(host, state)) await live.reload(); };

  /** @param {State} state */
  const draw = state => {
    learnDigits(state);
    if (!state.accounts.length) {
      fill(element, host.emptyState({ icon: 'wallet', title: t('Begin with an account'), text: t('Such as your bank account or the cash in your purse, with what is on it today. Everything stays on this computer.'), action: { label: t('Add an account'), icon: 'plus', run: () => { void addAccount(state); } }, also: { label: t('Import entries from another program'), icon: 'download', run: () => host.go('import') } }));
      return;
    }
    const open = state.accounts.filter(one => !one.archived);
    const old = state.accounts.filter(one => one.archived);
    /** @param {import('./parts.js').Account} account */
    const row = account => h('li', {}, h('a', { class: 'fn-link', href: `#/finances/account/${account.id}`, data: { row: `account-${account.id}` } }, accountSign(host, account), h('span', { class: 'grow fn-two' }, h('strong', { class: 'any-name' }, account.name), h('span', { class: 'soft small' }, ACCOUNTS[account.kind][0])), h('span', { class: `fn-amount ${account.balance < 0 ? 'fn-less' : ''}` }, money(account.balance, account.currency))));
    const month = host.days.dayText(state.today, { month: 'long' });
    fill(element, h('div', { class: 'row' }, h('a', { class: 'button primary', href: '#/finances/new/out', data: { first: '', row: 'out' } }, icon('plus'), t('Expense')), h('a', { class: 'button', href: '#/finances/new/in', data: { row: 'in' } }, icon('plus'), t('Income')), h('a', { class: 'button', href: '#/finances/new/move', data: { row: 'move' } }, icon('arrow-right-left'), t('Transfer')), h('a', { class: 'button', href: '#/finances/import', data: { row: 'import' } }, icon('download'), t('Import'))),
      h('div', { class: 'fn-tiles' }, state.used.map(currency => {
        const sum = open.filter(one => one.currency === currency).reduce((all, one) => all + one.balance, 0);
        const now = state.months[currency].at(-1);
        return h('section', { class: 'card fn-tile', 'aria-label': t`All accounts in ${currency}` }, h('span', { class: 'soft small' }, state.used.length > 1 ? t`All accounts in ${currency}` : t('All accounts')), h('strong', { class: `fn-sum ${sum < 0 ? 'fn-less' : ''}` }, money(sum, currency)),
          now && h('span', { class: 'fn-month small' }, h('span', {}, t`Income in ${month}: ${money(now.in, currency)}`), h('span', {}, t`Spent in ${month}: ${money(now.out, currency)}`)));
      })),
      state.coming.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('What comes next')), h('ul', { class: 'list fn-list' }, state.coming.slice(0, 5).map(due => dueRow(host, state, due, () => live.reload()))), state.coming.length > 5 && h('p', {}, h('a', { href: '#/finances/plans' }, many(state.coming.length - 5, '{n} more', '{n} more')))),
      state.budgets.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('Budgets')), h('ul', { class: 'bars' }, state.budgets.map(budget => budgetRow(host, state, budget)))),
      h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Accounts')), button({ label: t('Add an account'), icon: 'plus', onClick: () => addAccount(state) })), h('ul', { class: 'list fn-list' }, open.map(row)),
        old.length > 0 && h('details', {}, h('summary', {}, t`Archived (${old.length})`), h('ul', { class: 'list fn-list' }, old.map(row)))),
      h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('Newest entries')), state.newest.length ? h('ul', { class: 'list fn-list' }, state.newest.map(entry => entryRow(host, state, entry, { day: true }))) : h('p', { class: 'soft' }, t('Nothing here yet.')), h('p', {}, h('a', { href: '#/finances/entries' }, t('All entries')))));
  };
  const live = host.live(async () => (await Promise.all([host.api('overview'), host.charts()]))[0], state => keepingFocus(element, () => draw(/** @type {State} */ (state))));
  return { element, show: () => { if (!live.value()) host.showLoading(element); return live.reload(); } };
}
