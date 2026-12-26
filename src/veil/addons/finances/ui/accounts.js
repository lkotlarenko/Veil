/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Accounts and categories.

import { t } from '../../kit/i18n.js';
import { exportDialog } from './exchange.js';
import { ACCOUNTS, accountSign, categorySign, currencyField, entryRow, formDialog, keepingFocus, learnDigits, money, moneyField, usualCurrency } from './parts.js';

const PAGE = 100;

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Basics} basics @param {import('./parts.js').Account} [account] */
export function accountDialog(host, basics, account) {
  learnDigits(basics);
  let kind = account?.kind || 'checking';
  const name = host.textField({ label: t('Name'), value: account?.name || '', maxLength: 100, first: true, autocapitalize: 'words' });
  const kinds = host.choiceField({ label: t('What it is'), value: kind, options: Object.entries(ACCOUNTS).map(([key, [label]]) => /** @type {[string, string]} */ ([key, label])), onChange: next => { kind = next; } });
  const start = moneyField(host, { label: t('What was on it at the beginning'), currency: account?.currency || usualCurrency(basics), value: account?.start ?? null, help: t('Before the first entry in Veil. With a minus if you owed something, as on a credit card.') });
  const currency = currencyField(host, basics, { value: account?.currency || usualCurrency(basics), onChange: next => start.use(next) });
  const colour = host.colourField({ label: t('Colour'), value: account?.colour || 'blue' });
  const away = host.switchField({ label: t('Put away'), help: t('For an account that you do not use any more. Its entries stay.'), checked: account?.archived || false });
  return formDialog(host, {
    title: account ? t('Change the account') : t('New account'), fields: [name.element, kinds, currency.element, start.element, colour.element, account ? away.element : null], path: 'account/save',
    read: () => {
      const cents = start.input.value.trim() ? start.read() : 0;
      return cents === null ? t('Enter an amount.') : { ...(account ? { id: account.id, version: account.version } : {}), name: name.input.value, kind, currency: currency.read(), start: cents, colour: colour.read(), archived: away.input.checked };
    },
    remove: account && { path: 'account/remove', id: account.id, title: t`Delete ${account.name}?`, text: t('All its entries, transfers and bills are deleted as well, and this cannot be undone. If you only stopped using it, put it away instead.') },
  });
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createAccount(host) {
  const { h, fill, icon, button } = host;
  const head = h('div', { class: 'stack fill' });
  const list = h('ul', { class: 'list fn-list card' });
  const element = h('div', { class: 'stack fill' }, head);
  let id = 0;
  /** @type {import('./parts.js').Basics | null} */
  let basics = null;
  const rows = host.growingList({ list, load: async start => { const found = await host.api(`entries?account=${id}&start=${start}&limit=${PAGE}`); return { items: found.entries, total: found.count }; },
    draw: (/** @type {import('./parts.js').Entry} */ entry) => entryRow(host, /** @type {import('./parts.js').Basics} */ (basics), entry, { day: true, account: id }), empty: () => h('p', { class: 'soft' }, t('Nothing here yet.')) });
  element.append(rows.element);
  const reload = async () => {
    const mine = id;
    const now = /** @type {import('./parts.js').Basics} */ (await host.api('basics'));
    if (mine !== id) return;
    learnDigits(now);
    basics = now;
    const account = now.accounts.find(one => one.id === id);
    if (!account) { host.go('overview'); return; }
    keepingFocus(element, () => fill(head, h('section', { class: 'card fn-head' }, accountSign(host, account), h('div', { class: 'grow' }, h('h2', { class: 'any-name' }, account.name), h('p', { class: 'soft small' }, ACCOUNTS[account.kind][0])), h('strong', { class: `fn-sum ${account.balance < 0 ? 'fn-less' : ''}` }, money(account.balance, account.currency))),
      h('div', { class: 'row' }, !account.archived && h('a', { class: 'button primary', href: `#/finances/new/out/${id}`, data: { row: 'new' } }, icon('plus'), t('New entry')), button({ label: t('Change'), icon: 'pencil', onClick: async () => { if (await accountDialog(host, now, account)) await reload(); } }), button({ label: t('Export'), icon: 'upload', onClick: () => exportDialog(host, { account: id }) }))));
    await rows.start();
  };
  return { element, changed: () => { void reload(); }, show: rest => { id = Number(rest) || 0; return host.attempt(reload); } };
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createCategories(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });

  /** @param {import('./parts.js').Basics} basics @param {'in' | 'out'} kind @param {import('./parts.js').Category} [category] */
  const change = async (basics, kind, category) => {
    let chosen = category?.icon || 'tag';
    const name = host.textField({ label: t('Name'), value: category?.name || '', maxLength: 100, first: true, autocapitalize: 'sentences' });
    const signs = h('div', { class: 'choice fn-icons', role: 'group', 'aria-label': t('Picture') }, basics.icons.map((one, index) => h('button', { type: 'button', 'aria-label': t`Picture ${index + 1}`, 'aria-pressed': one === chosen, on: { click: (/** @type {MouseEvent} */ event) => {
      chosen = one;
      for (const item of signs.children) item.setAttribute('aria-pressed', String(item === event.currentTarget));
    } } }, icon(one))));
    const colour = host.colourField({ label: t('Colour'), value: category?.colour || 'teal' });
    const done = await formDialog(host, {
      title: category ? t('Change the category') : t('New category'), fields: [name.element, h('div', { class: 'field' }, h('span', { class: 'label' }, t('Picture')), signs), colour.element], path: 'category/save',
      read: () => ({ ...(category ? { id: category.id } : {}), name: name.input.value, kind, icon: chosen, colour: colour.read() }),
      remove: category && { path: 'category/remove', id: category.id, title: t`Delete ${category.name}?`, text: t('Its entries stay, without a category. Its budget is deleted.') },
    });
    if (done) await live.reload();
  };
  const live = host.live(() => host.api('basics'), value => keepingFocus(element, () => {
    const basics = /** @type {import('./parts.js').Basics} */ (value);
    fill(element, /** @type {['out' | 'in', string][]} */ ([['out', t('For expenses')], ['in', t('For income')]]).map(([kind, label]) => h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, label), button({ label: t('Add'), about: label, icon: 'plus', onClick: () => change(basics, kind) })),
      h('ul', { class: 'list fn-list' }, basics.categories.filter(one => one.kind === kind).map(one => h('li', {}, h('button', { type: 'button', class: 'fn-link', data: { row: `category-${one.id}` }, on: { click: () => change(basics, kind, one) } }, categorySign(host, one), h('span', { class: 'grow any-name' }, one.name), icon('pencil'))))))));
  }));
  return { element, show: () => live.reload() };
}
