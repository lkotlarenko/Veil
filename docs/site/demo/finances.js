/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Finances of the demo: what is planned, and the answers for the pages, like addons/finances/planning.py.
// It stays in this browser. tests/test_ui_site_finances.py compares both.

import { addDays, addMonths, daysBetween } from '../kit/days.js';
import { LANGUAGE, LOCALE, t } from '../kit/i18n.js';
import { accountOf, accounts, amount, balances, byText, cashflow, categories, COLOURS, currencies, endOf, entryOf, find, insights, knownCategory, lines, names, removeAccount, removeCategory, removeEntries, same, saveAccount, saveCategory, saveEntry, shown } from './ledger.js';
import { rounded } from './numbers.js';
import { keep } from './store.js';
import { gone, line, next, one, oneOf, problem, someDay, today, unreadable, words } from './typed.js';

/** @typedef {import('./ledger.js').State} State */
/** @typedef {import('./ledger.js').Fixed} Fixed */
/** @typedef {import('./ledger.js').Bill} Bill */

const [MAX_BILLS, MAX_BUDGETS, MAX_GOALS, MAX_DEBTS, MAX_PAYMENTS, MAX_OPEN, AHEAD] = [300, 100, 100, 100, 1000, 60, 366];
/** @type {Promise<Fixed> | null} */
let fixed = null;
const always = () => (fixed ??= fetch(`demo/finances.${LANGUAGE}.json`).then(reply => reply.json()));

// --- Examples ---

/** Two accounts with four months, in the money of this place. @param {Fixed} base @returns {State} */
function fresh(base) {
  const currency = { pt: 'BRL', en: 'USD' }[LOCALE.split('-')[0]] || 'EUR';
  /** @type {State} */
  const state = { last: {}, accounts: [], categories: [], entries: [], bills: [], dues: [], budgets: [], goals: [], debts: [], payments: [] };
  saveAccount(state, { name: t('Bank account'), kind: 'checking', currency, start: 180_000, colour: 'blue' }, base);
  saveAccount(state, { name: t('Savings'), kind: 'savings', currency, start: 250_000, colour: 'green' }, base);
  const category = (/** @type {number} */ index) => state.categories[index].id;
  const day = today();
  for (let ago = 3; ago >= 0; ago -= 1) {
    const month = addMonths(`${day.slice(0, 7)}-01`, -ago);
    const write = (/** @type {number} */ after, /** @type {any} */ data) => { if (addDays(month, after) <= day) saveEntry(state, { kind: 'out', account: 1, day: addDays(month, after), ...data }); };
    write(0, { kind: 'in', amount: 260_000, category: category(11), payee: t('Salary') });
    write(1, { kind: 'move', target: 2, amount: 30_000 });
    write(2, { amount: 82_000, category: category(2), payee: t('Rent') });
    for (const week of [0, 1, 2, 3]) write(3 + week * 7, { amount: 6240 + ((ago * 7 + week * 5) % 9) * 310, category: category(0), payee: t('Supermarket'), tags: week === 2 ? [t('party')] : [] });
    write(9, { amount: 2450 + ago * 180, category: category(1), payee: t('Pizza with friends') });
    write(14, { amount: 4900, category: category(4), payee: t('Bus ticket') });
    write(19, { amount: 7000, parts: [{ category: category(7), amount: 4500, note: '' }, { category: category(9), amount: 2500, note: '' }], payee: t('Department store') });
  }
  const start = addMonths(`${day.slice(0, 7)}-01`, -3);
  state.bills.push({ id: next(state, 'bills'), name: t('Internet'), kind: 'out', amount: 3999, account: 1, category: category(3), every: 1, unit: 'month', first: addDays(day, 4), last: '', asked: day, before: 1, note: '', archived: false, version: 1 },
    { id: next(state, 'bills'), name: t('Library card'), kind: 'out', amount: 2400, account: 1, category: category(8), every: 1, unit: 'year', first: addDays(day, 20), last: '', asked: day, before: 3, note: '', archived: false, version: 1 });
  state.budgets.push({ id: next(state, 'budgets'), name: '', category: category(0), currency, amount: 32_000, period: 'month', version: 1 }, { id: next(state, 'budgets'), name: '', category: category(1), currency, amount: 8000, period: 'month', version: 1 });
  state.goals.push({ id: next(state, 'goals'), name: t('A trip to the sea'), currency, target: 600_000, saved: 0, account: 2, day: addMonths(start, 12), colour: 'teal', version: 1 });
  return state;
}
/** @type {ReturnType<typeof keep<State>> | null} */
let kept = null;
const all = async () => { const base = await always(); kept ??= keep('finances', () => fresh(base)); return { base, kept }; };

// --- Bills ---

/** @param {{ first: string, last: string, every: number, unit: string }} bill @param {string} start @param {string} end */
function dueDays(bill, start, end) {
  if (bill.last && bill.last < end) end = bill.last;
  const { first, every, unit } = bill;
  const months = unit === 'month' ? every : unit === 'year' ? every * 12 : 0;
  const longest = every * ({ day: 1, week: 7, month: 31, year: 366 }[unit] || 1);
  const found = [];
  for (let count = Math.max(0, Math.floor(daysBetween(first, start) / longest) - 1); ; count += 1) {
    const day = months ? addMonths(first, count * months) : addDays(first, count * longest);
    if (day > end) return found;
    if (day >= start) found.push(day);
  }
}

/** The dates that nobody has answered yet, the oldest first. @param {State} state @param {Bill} bill @param {string} until */
function openDays(state, bill, until) {
  const done = new Set(state.dues.filter(due => due.bill === bill.id).map(due => due.day));
  const oldest = addDays(today(), -AHEAD);
  return dueDays(bill, bill.asked > oldest ? bill.asked : oldest, until).filter(day => !done.has(day)).slice(0, MAX_OPEN);
}

/** @param {State} state */
const bills = state => [...state.bills].sort((a, b) => Number(a.archived) - Number(b.archived) || byText(a.name.toLowerCase(), b.name.toLowerCase()) || a.id - b.id).map(bill => {
  const times = ({ day: 365.25, week: 365.25 / 7, month: 12, year: 1 }[bill.unit] || 0) / bill.every;
  return { ...bill, currency: accountOf(state, bill.account).currency, next: bill.archived ? '' : openDays(state, bill, addDays(today(), AHEAD * 3))[0] || '', yearly: rounded(bill.amount * times) };
});

/** @param {State} state */
const coming = state => bills(state).filter(bill => !bill.archived)
  .flatMap(({ id, name, kind, amount: cents, currency, category, ...bill }) => openDays(state, { id, name, kind, amount: cents, category, ...bill }, addDays(today(), 31)).map(day => ({ bill: id, name, kind, amount: cents, currency, category, day })))
  .sort((a, b) => byText(a.day, b.day) || byText(a.name.toLowerCase(), b.name.toLowerCase()));

/** @param {any} value @param {number} least @param {number} most */
const whole = (value, least, most) => { if (!Number.isInteger(value) || value < least || value > most) throw unreadable(); return value; };

/**
 * Add something, or change what nobody else has changed meanwhile.
 * @param {State} state @param {'bills' | 'budgets' | 'goals' | 'debts'} kind @param {any} data @param {object} values @param {string} missing @param {number} most @param {object} [more] what only a new one gets
 */
function store(state, kind, data, values, missing, most, more = {}) {
  const list = /** @type {any[]} */ (state[kind]);
  if ((data.id ?? null) !== null) {
    const old = one(list, data.id, () => problem(missing, 'gone'));
    same(old, data);
    Object.assign(old, values, { version: old.version + 1 });
    return { id: old.id };
  }
  if (list.length >= most) throw problem(t('There is room for {most} of these. Delete old ones first.', { most }));
  list.push({ id: next(state, kind), ...values, ...more, version: 1 });
  return { id: state.last[kind] };
}
const NO_BILL = t('This bill is no longer available.');
const NO_BUDGET = t('This budget is no longer available.');
const NO_GOAL = t('This goal is no longer available.');
const NO_DEBT = t('This debt is no longer available.');

/** @param {State} state @param {any} data */
function slot(state, data) {
  const bill = one(state.bills, data.bill, () => problem(NO_BILL, 'gone'));
  const day = someDay(data.day);
  if (!dueDays(bill, day, day).length) throw problem(t('This bill does not come on this day.'));
  if (state.dues.some(due => due.bill === bill.id && due.day === day)) throw problem(t('This is done already.'), 'changed');
  return { bill, day };
}

// --- Budgets, goals and debts ---

/** @param {State} state */
const budgets = state => [...state.budgets].sort((a, b) => Number(a.category !== null) - Number(b.category !== null) || a.id - b.id).map(budget => {
  const [first, last] = budget.period === 'year' ? [`${today().slice(0, 4)}-01-01`, `${today().slice(0, 4)}-12-31`] : [`${today().slice(0, 7)}-01`, endOf(today())];
  const spent = lines(state, budget.currency).filter(item => item.kind === 'out' && item.day >= first && item.day <= last && (budget.category === null || item.category === budget.category)).reduce((sum, item) => sum + item.amount, 0);
  const [days, over] = [daysBetween(first, last) + 1, daysBetween(first, today()) + 1];
  return { ...budget, spent, shared: 0, first, last, time: over / days, days_left: days - over };
});

/** @param {State} state */
function goals(state) {
  const held = balances(state, today());
  return [...state.goals].sort((a, b) => Number(!a.day) - Number(!b.day) || byText(a.day, b.day) || a.id - b.id).map(goal => ({ ...goal, saved: goal.account ? Math.max(0, held.get(goal.account) || 0) : goal.saved }));
}

/** @param {State} state */
const debts = state => state.debts.map(debt => {
  const payments = state.payments.filter(payment => payment.debt === debt.id).sort((a, b) => byText(a.day, b.day) || a.id - b.id).map(({ id, day, amount: cents, entry }) => ({ id, day, amount: cents, written: entry !== null }));
  const paid = payments.reduce((sum, payment) => sum + payment.amount, 0);
  const left = Math.max(0, debt.total - paid);
  // The parts are equal, apart from cents that are left over. They are in the first ones.
  const [part, over] = [Math.floor(debt.total / debt.parts), debt.total % debt.parts];
  let [count, sum] = [0, 0];
  while (count < debt.parts) { sum += part + Number(count < over); if (sum > paid) break; count += 1; }
  return { ...debt, paid, left, next: left ? addMonths(debt.first, count) : '', part: left ? Math.min(left, Math.max(0, sum - paid)) : 0, done: count, payments };
});

// --- Answers ---

/** @param {State} state @param {Fixed} base */
const basics = (state, base) => ({ accounts: accounts(state), categories: categories(state), today: today(), used: currencies(state), currencies: base.currencies, icons: base.icons });

/** @type {Record<string, (state: State, query: URLSearchParams, base: Fixed) => any>} */
const SHOWN = {
  basics: (state, _, base) => basics(state, base),
  overview: (state, _, base) => ({ ...basics(state, base), months: Object.fromEntries(currencies(state).map(currency => [currency, cashflow(state, currency, 2)])), coming: coming(state).slice(0, 12), budgets: budgets(state),
    newest: find(state, new URLSearchParams({ last: today(), limit: '8' })).entries }),
  entries: (state, query) => find(state, query),
  names: state => names(state),
  plans: (state, _, base) => ({ ...basics(state, base), bills: bills(state), coming: coming(state), budgets: budgets(state), goals: goals(state), debts: debts(state) }),
  insights: (state, query, base) => {
    const used = currencies(state);
    const [currency, length] = [query.get('currency') || used[0] || '', query.get('length') || 'month'];
    if (!['month', 'quarter', 'year'].includes(length) || (currency && !used.includes(currency))) throw problem(t('There is nothing to show for this currency.'));
    return { ...basics(state, base), shown: currency ? insights(state, currency, length) : null, budgets: budgets(state) };
  },
};

/** @type {Record<string, (state: State, data: any, base: Fixed) => any>} */
const DONE = {
  save: (state, data) => ({ entry: shown(state, saveEntry(state, data)) }),
  remove: (state, { id }) => { const old = entryOf(state, id); removeEntries(state, entry => entry === old); return {}; },
  'account/save': (state, data, base) => ({ id: saveAccount(state, data, base) }),
  'account/remove': (state, { id }) => { removeAccount(state, id); return {}; },
  'category/save': (state, data, base) => ({ id: saveCategory(state, data, base) }),
  'category/remove': (state, { id }) => { removeCategory(state, id); return {}; },
  'bill/save': (state, data) => {
    const [kind, unit, first, last] = [oneOf(data.kind, ['in', 'out']), oneOf(data.unit, ['day', 'week', 'month', 'year']), someDay(data.first), data.last || ''];
    if (last && someDay(last) < first) throw problem(t('The last day is before the first one.'));
    const values = { name: line(data.name, 100, t('Give it a name.')), kind, amount: amount(data.amount), account: accountOf(state, data.account).id, category: knownCategory(state, data.category, kind), every: whole(data.every, 1, 365), unit, first, last,
      before: whole(data.before, -1, 60), note: words(data.note, 1000), archived: data.archived === true };
    return store(state, 'bills', data, values, NO_BILL, MAX_BILLS, { asked: today() });
  },
  'bill/remove': (state, { id }) => { const old = one(state.bills, id, () => problem(NO_BILL, 'gone')); state.bills = state.bills.filter(bill => bill !== old); state.dues = state.dues.filter(due => due.bill !== old.id); return {}; },
  'bill/pay': (state, data) => {
    const { bill, day } = slot(state, data);
    const entry = saveEntry(state, { kind: bill.kind, day: data.on || day, account: data.account || bill.account, amount: data.amount ?? bill.amount, category: bill.category, payee: bill.name });
    state.dues.push({ bill: bill.id, day, entry: entry.id });
    return { entry: shown(state, entry) };
  },
  'bill/skip': (state, data) => { const { bill, day } = slot(state, data); state.dues.push({ bill: bill.id, day, entry: null }); return {}; },
  'budget/save': (state, data, base) => store(state, 'budgets', data, { category: knownCategory(state, data.category, 'out'), name: line(data.name, 100), currency: oneOf(data.currency, Object.keys(base.currencies)), amount: amount(data.amount), period: oneOf(data.period, ['month', 'year']) }, NO_BUDGET, MAX_BUDGETS),
  'budget/remove': (state, { id }) => { const old = one(state.budgets, id, () => problem(NO_BUDGET, 'gone')); state.budgets = state.budgets.filter(budget => budget !== old); return {}; },
  'goal/save': (state, data, base) => {
    const account = (data.account ?? null) === null ? null : accountOf(state, data.account);
    return store(state, 'goals', data, { name: line(data.name, 100, t('Give the goal a name.')), target: amount(data.target), currency: account ? account.currency : oneOf(data.currency, Object.keys(base.currencies)), saved: amount(data.saved ?? 0, 0), account: account && account.id,
      day: data.day ? someDay(data.day) : '', colour: oneOf(data.colour, COLOURS) }, NO_GOAL, MAX_GOALS);
  },
  'goal/add': (state, data) => {
    const goal = one(state.goals, data.id, () => problem(NO_GOAL, 'gone'));
    if (goal.account) throw problem(t('This goal follows an account. Write the money down there.'));
    goal.saved += amount(data.amount, -goal.saved);
    goal.version += 1;
    return {};
  },
  'goal/remove': (state, { id }) => { const old = one(state.goals, id, () => problem(NO_GOAL, 'gone')); state.goals = state.goals.filter(goal => goal !== old); return {}; },
  'debt/save': (state, data, base) => store(state, 'debts', data, { name: line(data.name, 100, t('Give it a name.')), side: oneOf(data.side, ['owe', 'lent']), currency: oneOf(data.currency, Object.keys(base.currencies)), total: amount(data.total), parts: whole(data.parts, 1, 600), first: someDay(data.first), note: words(data.note, 1000) }, NO_DEBT, MAX_DEBTS),
  'debt/pay': (state, data) => {
    const [cents, day] = [amount(data.amount), someDay(data.day)];
    const debt = one(state.debts, data.debt, () => problem(NO_DEBT, 'gone'));
    if (state.payments.filter(payment => payment.debt === debt.id).length >= MAX_PAYMENTS) throw problem(t('A debt can have up to {most} payments.', { most: MAX_PAYMENTS }));
    let entry = null;
    if ((data.account ?? null) !== null) {
      if (accountOf(state, data.account).currency !== debt.currency) throw problem(t('Choose an account with the same currency.'));
      entry = saveEntry(state, { kind: debt.side === 'owe' ? 'out' : 'in', day, account: data.account, amount: cents, category: data.category, payee: debt.name }).id;
    }
    state.payments.push({ id: next(state, 'payments'), debt: debt.id, day, amount: cents, entry });
    return {};
  },
  'debt/undo': (state, { id }) => { const old = one(state.payments, id, () => problem(t('This payment is no longer available.'), 'gone')); state.payments = state.payments.filter(payment => payment !== old); removeEntries(state, entry => entry.id === old.entry); return {}; },
  'debt/remove': (state, { id }) => { const old = one(state.debts, id, () => problem(NO_DEBT, 'gone')); state.debts = state.debts.filter(debt => debt !== old); state.payments = state.payments.filter(payment => payment.debt !== old.id); return {}; },
  'budget/guest/remove': () => { throw gone(); },
};

/** @type {import('./api.js').Tool} */
export function finances(path, query, data) {
  const [, id] = /^entry\/(\d+)$/.exec(path) || [];
  const known = data ? Object.hasOwn(DONE, path) : id || path.startsWith('guests/') || Object.hasOwn(SHOWN, path);
  if (!known) return undefined; // Files and photos need the program.
  return all().then(({ base, kept: store }) => {
    const state = structuredClone(store.read()); // What fails half-way changes nothing.
    if (id) return { entry: shown(state, entryOf(state, id)) };
    if (path.startsWith('guests/')) return { guests: [] };
    if (!data) return SHOWN[path](state, query, base);
    const answer = DONE[path](state, data, base);
    store.write(state);
    return answer;
  });
}

/** What Calendar shows of it, like ``dated_items`` of the addon. @param {string} _ @param {string} first @param {string} last */
export async function billDates(_, first, last) {
  const { kept: store } = await all();
  const state = store.read();
  return bills(state).filter(bill => !bill.archived).flatMap(bill => dueDays(bill, bill.asked > first ? bill.asked : first, last).map(day => {
    const due = state.dues.find(item => item.bill === bill.id && item.day === day);
    return { title: bill.name, day, time: '', until: '', text: !due ? '' : !due.entry ? t('Skipped') : bill.kind === 'out' ? t('Paid') : t('It came'), path: 'plans', icon: 'repeat', done: !!due };
  }));
}

/** @param {(...texts: string[]) => boolean} fits */
export async function findMoney(fits) {
  const { base, kept: store } = await all();
  const state = store.read();
  const money = (/** @type {number} */ cents, /** @type {string} */ currency) => (cents / 10 ** base.currencies[currency]).toLocaleString(LOCALE, { style: 'currency', currency });
  return [...find(state, new URLSearchParams({ limit: '200' })).entries.filter(entry => fits(entry.payee, entry.note, ...entry.tags)).map(entry => ({ title: entry.payee || entry.note.slice(0, 80), text: `${money(entry.amount, entry.currency)} · ${entry.day}`, icon: 'banknote', path: `entry/${entry.id}` })),
    ...state.bills.filter(bill => fits(bill.name, bill.note)).map(bill => ({ title: bill.name, text: t('Bill'), icon: 'repeat', path: 'plans' })),
    ...state.accounts.filter(account => fits(account.name)).map(account => ({ title: account.name, text: t('Account'), icon: 'wallet', path: `account/${account.id}` }))];
}
