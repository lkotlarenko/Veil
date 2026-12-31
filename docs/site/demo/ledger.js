/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Accounts, categories and entries of the demo, like addons/finances/ledger.py and insights.py.
// Every amount is a whole number in the smallest unit, such as cents.

import { addMonths } from '../kit/days.js';
import { number, t } from '../kit/i18n.js';
import { line, next, one, oneOf, plain, problem, someDay, today, words } from './typed.js';

/** @typedef {{ id: number, name: string, kind: string, currency: string, start: number, colour: string, archived: boolean, version: number }} Account */
/** ``own`` says that somebody wrote the name. @typedef {{ id: number, name: string, kind: string, icon: string, colour: string }} Category */
/** @typedef {{ category: number | null, amount: number, note: string }} Part */
/** @typedef {{ id: number, day: string, kind: string, account: number, amount: number, target: number | null, arrived: number, category: number | null, payee: string, note: string, receipt: string, version: number, parts: Part[], tags: string[] }} Entry */
/** @typedef {{ id: number, name: string, kind: string, amount: number, account: number, category: number | null, every: number, unit: string, first: string, last: string, asked: string, before: number, note: string, archived: boolean, version: number }} Bill */
/** @typedef {{ bill: number, day: string, entry: number | null }} Due */
/** @typedef {{ id: number, name: string, category: number | null, currency: string, amount: number, period: string, version: number }} Budget */
/** @typedef {{ id: number, name: string, currency: string, target: number, saved: number, account: number | null, day: string, colour: string, version: number }} Goal */
/** @typedef {{ id: number, name: string, side: string, currency: string, total: number, parts: number, first: string, note: string, version: number }} Debt */
/** @typedef {{ id: number, debt: number, day: string, amount: number, entry: number | null }} Payment */
/** What never changes: how many digits each currency has, the icons, and the first categories. @typedef {{ currencies: Record<string, number>, icons: string[], first: Omit<Category, 'id'>[] }} Fixed */
/** @typedef {{ last: Record<string, number>, accounts: Account[], categories: Category[], entries: Entry[], bills: Bill[], dues: Due[], budgets: Budget[], goals: Goal[], debts: Debt[], payments: Payment[] }} State */

export const COLOURS = ['blue', 'teal', 'green', 'yellow', 'orange', 'red', 'pink', 'purple', 'gray'];
const ACCOUNTS = ['checking', 'savings', 'cash', 'card', 'wallet', 'invest', 'other'];
const [MAX_ACCOUNTS, MAX_CATEGORIES, MAX_ENTRIES, MAX_PARTS, MAX_TAGS] = [100, 200, 2000, 50, 10]; // The browser gives a website little room.
const [PAGE, MAX_PAGE, MAX_AMOUNT] = [100, 200, 1e14];

/** @param {string} a @param {string} b */
export const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
/** @param {string} text */
const missing = text => () => problem(text, 'gone');
/** @param {any} value @param {number} [least] */
export function amount(value, least = 1) {
  if (!Number.isInteger(value) || Math.abs(value) > MAX_AMOUNT) throw problem(t('Enter an amount.'));
  if (value < least) throw problem(t('Enter an amount above zero.'));
  return value;
}
/** @param {{ version: number }} old @param {any} data */
export function same(old, data) { if (data.version !== old.version) throw problem(t('This was changed on another device. Look at it again first.'), 'changed'); }

/** @param {string[]} texts */
const searchable = (...texts) => plain(texts.join(' ')).split(/\s+/).filter(Boolean).join(' ');

// --- Accounts ---

/** @param {State} state @param {unknown} id */
export const accountOf = (state, id) => one(state.accounts, id, missing(t('This account is no longer available.')));

/** What is on every account at the end of a day. @param {State} state @param {string} until */
export function balances(state, until) {
  const found = new Map(state.accounts.map(account => [account.id, account.start]));
  const add = (/** @type {number} */ account, /** @type {number} */ more) => found.set(account, (found.get(account) || 0) + more);
  for (const entry of state.entries) {
    if (entry.day > until) continue;
    add(entry.account, entry.kind === 'in' ? entry.amount : -entry.amount);
    if (entry.target) add(entry.target, entry.arrived);
  }
  return found;
}

/** @param {State} state */
export function accounts(state) {
  const held = balances(state, today());
  return [...state.accounts].sort((a, b) => Number(a.archived) - Number(b.archived) || a.id - b.id).map(account => ({ ...account, balance: held.get(account.id) }));
}

/** @param {State} state @param {any} data @param {Fixed} fixed */
export function saveAccount(state, data, fixed) {
  const fields = { name: line(data.name, 100, t('Give the account a name.')), kind: oneOf(data.kind, ACCOUNTS), colour: oneOf(data.colour, COLOURS), start: amount(data.start, -MAX_AMOUNT), currency: oneOf(data.currency, Object.keys(fixed.currencies)) };
  if ((data.id ?? null) === null) {
    if (state.accounts.length >= MAX_ACCOUNTS) throw problem(t('Finances holds up to {most} accounts.', { most: MAX_ACCOUNTS }));
    if (!state.accounts.length && !state.categories.length) state.categories = fixed.first.map(category => ({ id: next(state, 'categories'), ...category }));
    const account = { id: next(state, 'accounts'), ...fields, archived: false, version: 1 };
    state.accounts.push(account);
    return account.id;
  }
  const old = accountOf(state, data.id);
  same(old, data);
  const used = state.entries.some(entry => [entry.account, entry.target].includes(old.id)) || state.bills.some(bill => bill.account === old.id);
  if (fields.currency !== old.currency && used) throw problem(t('This account has entries already, so its currency stays. Make a new account for another one.'));
  Object.assign(old, fields, { archived: data.archived === true, version: old.version + 1 });
  return old.id;
}

/** Everything on it goes, too. @param {State} state @param {unknown} id */
export function removeAccount(state, id) {
  const account = accountOf(state, id);
  state.accounts = state.accounts.filter(item => item !== account);
  removeEntries(state, entry => entry.account === account.id || entry.target === account.id);
  state.bills = state.bills.filter(bill => bill.account !== account.id);
  state.dues = state.dues.filter(due => state.bills.some(bill => bill.id === due.bill));
  for (const goal of state.goals) if (goal.account === account.id) goal.account = null;
}

/** An entry takes with it what depended on it: the answer to a bill, and the payment of a debt. @param {State} state @param {(entry: Entry) => boolean} which */
export function removeEntries(state, which) {
  const away = new Set(state.entries.filter(which).map(entry => entry.id));
  state.entries = state.entries.filter(entry => !away.has(entry.id));
  state.dues = state.dues.filter(due => !due.entry || !away.has(due.entry));
  state.payments = state.payments.filter(payment => !payment.entry || !away.has(payment.entry));
}

// --- Categories ---

/** @param {State} state */
export const categories = state => [...state.categories].sort((a, b) => byText(b.kind, a.kind) || a.id - b.id);
const lost = missing(t('This category is no longer available.'));

/** @param {State} state @param {any} id @param {string} kind */
export function knownCategory(state, id, kind) {
  if ((id ?? null) === null) return null;
  return one(state.categories.filter(category => category.kind === kind), id, lost).id;
}

/** @param {State} state @param {any} data @param {Fixed} fixed */
export function saveCategory(state, data, fixed) {
  const fields = { name: line(data.name, 100, t('Give the category a name.')), kind: oneOf(data.kind, ['in', 'out']), icon: oneOf(data.icon, fixed.icons), colour: oneOf(data.colour, COLOURS) };
  const old = (data.id ?? null) === null ? null : one(state.categories, data.id, lost);
  if (state.categories.some(category => category !== old && category.kind === fields.kind && category.name.toLowerCase() === fields.name.toLowerCase())) throw problem(t('There is a category with this name already.'));
  if (old) { Object.assign(old, { ...fields, kind: old.kind }); return old.id; }
  if (state.categories.length >= MAX_CATEGORIES) throw problem(t('Finances holds up to {most} categories.', { most: MAX_CATEGORIES }));
  const category = { id: next(state, 'categories'), ...fields };
  state.categories.push(category);
  return category.id;
}

/** Its entries stay, without a category. @param {State} state @param {unknown} id */
export function removeCategory(state, id) {
  const category = one(state.categories, id, lost);
  state.categories = state.categories.filter(item => item !== category);
  for (const item of [...state.entries, ...state.entries.flatMap(entry => entry.parts), ...state.bills]) if (item.category === category.id) item.category = null;
  state.budgets = state.budgets.filter(budget => budget.category !== category.id);
}

// --- Entries ---

/** @param {State} state @param {Entry} entry */
export const shown = (state, entry) => ({ ...entry, currency: accountOf(state, entry.account).currency });
/** @param {State} state @param {unknown} id */
export const entryOf = (state, id) => one(state.entries, id, missing(t('This entry is no longer available.')));

/** @param {State} state @param {any} given @param {string} kind @param {number} money @returns {Part[]} */
function partsOf(state, given, kind, money) {
  if (!given?.length) return [];
  if (!Array.isArray(given) || given.length > MAX_PARTS) throw problem(t('An entry can have up to {most} parts.', { most: MAX_PARTS }));
  const parts = given.map(part => ({ category: knownCategory(state, part.category, kind), amount: amount(part.amount), note: line(part.note, 100) }));
  if (parts.reduce((all, part) => all + part.amount, 0) !== money) throw problem(t('The parts do not add up to the whole amount.'));
  return parts.length > 1 ? parts : [];
}

/** @param {any} given */
function tagsOf(given) {
  if (!Array.isArray(given ?? []) || given?.length > MAX_TAGS) throw problem(t('An entry can have up to {most} tags.', { most: MAX_TAGS }));
  return [...new Set(/** @type {unknown[]} */ (given || []).map(tag => line(tag, 30).toLowerCase()).filter(Boolean))].sort(byText);
}

/** Write an entry, or change one completely. @param {State} state @param {any} data @returns {Entry} */
export function saveEntry(state, data) {
  const kind = oneOf(data.kind, ['in', 'out', 'move']);
  const fields = { day: someDay(data.day), payee: line(data.payee, 100), note: words(data.note, 1000), amount: amount(data.amount), tags: tagsOf(data.tags) };
  const account = accountOf(state, data.account);
  let [target, arrived] = [/** @type {number | null} */ (null), 0];
  if (kind === 'move') {
    const other = accountOf(state, data.target);
    if (other === account) throw problem(t('Choose two different accounts.'));
    target = other.id;
    arrived = other.currency === account.currency ? fields.amount : amount(data.arrived);
  }
  const parts = kind === 'move' ? [] : partsOf(state, data.parts, kind, fields.amount);
  const whole = { ...fields, kind, account: account.id, target, arrived, parts, category: parts.length || kind === 'move' ? null : knownCategory(state, data.category, kind) };
  if ((data.id ?? null) !== null) {
    const old = entryOf(state, data.id);
    same(old, data);
    return Object.assign(old, whole, { version: old.version + 1 });
  }
  if (state.entries.length >= MAX_ENTRIES) throw problem(t('Finances holds up to {most} entries. Export and delete old ones first.', { most: number(MAX_ENTRIES) }));
  const entry = { id: next(state, 'entries'), ...whole, receipt: '', version: 1 };
  state.entries.push(entry);
  return entry;
}

/** The entries, the newest first, and what they come to in each currency. @param {State} state @param {URLSearchParams} query */
export function find(state, query) {
  const text = (/** @type {string} */ name) => query.get(name) || '';
  const [account, category, kind] = [Number(text('account')), Number(text('category')), ['in', 'out', 'move'].includes(text('kind')) ? text('kind') : ''];
  const wanted = searchable(text('search')).split(' ').filter(Boolean).slice(0, 8);
  const found = state.entries.filter(entry => {
    const kinds = entry.parts.length ? entry.parts.map(part => part.category) : [entry.category];
    const said = searchable(entry.payee, entry.note, ...entry.tags, ...entry.parts.map(part => part.note));
    return (!text('first') || entry.day >= text('first')) && (!text('last') || entry.day <= text('last')) && (!kind || entry.kind === kind) && (!account || [entry.account, entry.target].includes(account))
      && (!category || (category === -1 ? entry.kind !== 'move' && kinds.includes(null) : kinds.includes(category))) && (!text('tag') || entry.tags.includes(text('tag'))) && wanted.every(word => said.includes(word));
  }).sort((a, b) => byText(b.day, a.day) || b.id - a.id).map(entry => shown(state, entry));
  /** @type {Map<string, { currency: string, in: number, out: number, n: number }>} */
  const sums = new Map();
  for (const entry of found) {
    const sum = sums.get(entry.currency) || { currency: entry.currency, in: 0, out: 0, n: 0 };
    sum.n += 1;
    if (entry.kind !== 'move') sum[/** @type {'in' | 'out'} */ (entry.kind)] += entry.amount;
    sums.set(entry.currency, sum);
  }
  const start = Math.max(0, Number(query.get('start')) || 0);
  return { entries: found.slice(start, start + Math.min(Math.max(Number(query.get('limit') ?? PAGE), 1), MAX_PAGE)), count: found.length, sums: [...sums.values()].sort((a, b) => b.n - a.n).map(({ n: _, ...sum }) => sum) };
}

/** Names and tags that somebody used before. @param {State} state */
export function names(state) {
  /** @type {Map<string, number>} */
  const tags = new Map();
  for (const tag of state.entries.flatMap(entry => entry.tags)) tags.set(tag, (tags.get(tag) || 0) + 1);
  const payees = new Map([...state.entries].sort((a, b) => a.id - b.id).filter(entry => entry.payee && entry.kind !== 'move').map(entry => [`${entry.payee}\n${entry.kind}`, entry]));
  return { payees: [...payees.values()].sort((a, b) => b.id - a.id).slice(0, 300).map(({ payee, kind, category }) => ({ payee, kind, category })), tags: [...tags].sort((a, b) => b[1] - a[1] || byText(a[0], b[0])).slice(0, 200).map(([tag]) => tag) };
}

// --- What the entries say together ---

/** Every income and expense, one for each part. Money that only moves is neither. @param {State} state @param {string} currency */
export const lines = (state, currency) => state.entries.filter(entry => entry.kind !== 'move' && accountOf(state, entry.account).currency === currency)
  .flatMap(({ id, day, kind, category, amount: whole, parts }) => (parts.length ? parts : [{ category, amount: whole }]).map(part => ({ id, day, kind, category: part.category, amount: part.amount })));

/** Those of the accounts, the most used first. @param {State} state */
export function currencies(state) {
  const all = [...new Set(state.accounts.map(account => account.currency))].map(currency => {
    const own = state.accounts.filter(account => account.currency === currency);
    return { currency, away: own.every(account => account.archived), first: Math.min(...own.map(account => account.id)), count: state.entries.filter(entry => own.some(account => account.id === entry.account)).length };
  });
  return all.sort((a, b) => Number(a.away) - Number(b.away) || b.count - a.count || a.first - b.first).map(item => item.currency);
}

/** @param {number} count */
const monthsUntil = count => Array.from({ length: count }, (_, index) => addMonths(`${today().slice(0, 7)}-01`, index + 1 - count).slice(0, 7));
/** The last day of a month. @param {string} month */
export const endOf = month => new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).toISOString().slice(0, 10);

/** @param {State} state @param {string} currency @param {number} [count] */
export function cashflow(state, currency, count = 12) {
  const all = lines(state, currency);
  const sum = (/** @type {string} */ month, /** @type {string} */ kind) => all.filter(item => item.kind === kind && item.day.startsWith(month)).reduce((whole, item) => whole + item.amount, 0);
  return monthsUntil(count).map(month => ({ month, in: sum(month, 'in'), out: sum(month, 'out') }));
}

/** @param {State} state @param {string} currency @param {string} kind @param {string} first @param {string} last */
function byCategory(state, currency, kind, first, last) {
  /** @type {Map<number | null, { category: number | null, amount: number, ids: Set<number> }>} */
  const found = new Map();
  for (const item of lines(state, currency)) {
    if (item.kind !== kind || item.day < first || item.day > last) continue;
    const sum = found.get(item.category) || { category: item.category, amount: 0, ids: new Set() };
    sum.amount += item.amount;
    sum.ids.add(item.id);
    found.set(item.category, sum);
  }
  return [...found.values()].sort((a, b) => b.amount - a.amount || Number(a.category) - Number(b.category)).map(({ category, amount: whole, ids }) => ({ category, amount: whole, entries: ids.size }));
}

/** Everything for the page of charts. @param {State} state @param {string} currency @param {string} length */
export function insights(state, currency, length) {
  const months = monthsUntil({ month: 1, quarter: 3, year: 12 }[length] || 1);
  const [first, last] = [`${months[0]}-01`, endOf(today())];
  const own = state.accounts.filter(account => account.currency === currency);
  const worth = monthsUntil(12).map(month => { const held = balances(state, endOf(month) < today() ? endOf(month) : today()); return { month, amount: own.reduce((sum, account) => sum + (held.get(account.id) || 0), 0) }; });
  return { currency, first, last, months: cashflow(state, currency), worth, out: byCategory(state, currency, 'out', first, last), in: byCategory(state, currency, 'in', first, last) };
}
