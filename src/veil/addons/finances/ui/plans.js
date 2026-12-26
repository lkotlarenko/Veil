/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Bills and subscriptions, budgets, savings goals and debts.

import { many, number, t } from '../../kit/i18n.js';
import { accountField, categoryField, categorySign, currencyField, formDialog, keepingFocus, learnDigits, money, moneyField, pickField, sign, usualCurrency } from './parts.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {import('./parts.js').Basics} Basics
 * @typedef {{ id: number, name: string, kind: 'in' | 'out', amount: number, account: number, category: number | null, every: number, unit: string, first: string, last: string, before: number, note: string, archived: boolean, version: number, currency: string, next: string, yearly: number }} Bill
 * @typedef {{ id: number, name: string, currency: string, target: number, saved: number, account: number | null, day: string, colour: string, version: number }} Goal
 * @typedef {{ id: number, name: string, side: 'owe' | 'lent', currency: string, total: number, parts: number, first: string, note: string, version: number, paid: number, left: number, next: string, part: number, done: number, payments: { id: number, day: string, amount: number, written: boolean }[] }} Debt
 * @typedef {Basics & { bills: Bill[], coming: import('./parts.js').Due[], budgets: import('./parts.js').Budget[], goals: Goal[], debts: Debt[] }} State
 */

/** @param {Host} host @param {string} day */
const short = (host, day) => host.days.dayText(day, { day: 'numeric', month: 'short', year: 'numeric' });

/** @param {Bill} bill */
const often = ({ every, unit }) => (unit === 'day' ? many(every, 'Every day', 'Every {n} days') : unit === 'week' ? many(every, 'Every week', 'Every {n} weeks') : unit === 'month' ? many(every, 'Every month', 'Every {n} months') : many(every, 'Every year', 'Every {n} years'));

/** A date of a bill, with a button to write it down. @param {Host} host @param {Basics} basics @param {import('./parts.js').Due} due @param {() => unknown} done */
export function dueRow(host, basics, due, done) {
  const { h, button } = host;
  const away = host.days.daysBetween(basics.today, due.day);
  const when = away < 0 ? t`Was due on ${short(host, due.day)}` : away === 0 ? t('Due today') : away === 1 ? t('Due tomorrow') : t`Due on ${short(host, due.day)}`;
  const word = due.kind === 'out' ? t('Paid') : t('It came');
  const pay = async () => {
    let close = () => {};
    const amount = moneyField(host, { label: t('Amount'), currency: due.currency, value: due.amount, first: true });
    const day = host.dayField({ label: t('Day'), value: away < 0 ? due.day : basics.today, today: basics.today });
    const skip = button({ label: t('Leave out this time'), onClick: async () => { if (await host.attempt(() => host.api('bill/skip', { bill: due.bill, day: due.day }))) { close(); await done(); } } });
    if (await formDialog(host, { title: due.name, about: t('This writes an entry on the account of the bill.'), fields: [amount.element, day.element], path: 'bill/pay', word, more: [skip], opened: next => { close = next; }, read: () => (amount.read() ? { bill: due.bill, day: due.day, on: day.read(), amount: amount.read() } : t('Enter an amount.')) })) await done();
  };
  return h('li', { class: 'fn-due' }, categorySign(host, basics.categories.find(one => one.id === due.category)), h('span', { class: 'grow fn-two' }, h('strong', { class: 'any-name' }, due.name), h('span', { class: `small ${away < 0 ? 'fn-less' : 'soft'}` }, when)), h('span', { class: 'fn-amount' }, money(due.amount, due.currency)), h('button', { type: 'button', class: 'button', 'aria-label': `${word}: ${due.name}`, data: { row: `due-${due.bill}-${due.day}` }, on: { click: pay } }, word));
}

/** @param {Basics} basics @param {import('./parts.js').Budget} budget */
const budgetName = (basics, budget) => budget.name || basics.categories.find(one => one.id === budget.category)?.name || t('All expenses');

/** How much of a budget is used. The colour is never the only sign. @param {Host} host @param {Basics} basics @param {import('./parts.js').Budget} budget @param {() => void} [open] */
export function budgetRow(host, basics, budget, open) {
  const { h, icon } = host;
  const left = budget.amount - budget.spent;
  const part = budget.spent / budget.amount;
  const bar = h('span', {});
  bar.style.setProperty('--part', String(Math.min(1, part)));
  const time = many(budget.days_left, '{n} day left', '{n} days left');
  const inside = [h('span', { class: 'bars-head' }, categorySign(host, basics.categories.find(one => one.id === budget.category)), h('strong', { class: 'grow any-name' }, budgetName(basics, budget)), h('span', {}, t`${money(budget.spent, budget.currency)} of ${money(budget.amount, budget.currency)}`)),
    h('span', { class: `bars-track ${left < 0 ? 'over' : ''}`, 'aria-hidden': 'true' }, bar),
    left < 0 ? h('span', { class: 'fn-less small row' }, icon('triangle-exclamation-point'), t`${money(-left, budget.currency)} more than planned`) : h('span', { class: 'soft small' }, `${t`${money(left, budget.currency)} left`} · ${time}${part > budget.time && part > 0.5 ? ` · ${t('faster than the time goes by')}` : ''}`)];
  return h('li', {}, open ? h('button', { type: 'button', class: 'fn-row', data: { row: `budget-${budget.id}` }, on: { click: open } }, inside) : inside);
}

/** @param {Host} host @returns {import('./parts.js').View} */
export function createPlans(host) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  const reload = () => live.reload();

  /** @param {State} state @param {Bill} [bill] */
  const changeBill = async (state, bill) => {
    const accounts = state.accounts.filter(one => !one.archived);
    /** @type {string} */
    let kind = bill?.kind || 'out';
    const currencyOf = () => state.accounts.find(one => one.id === account.read())?.currency || '';
    const name = host.textField({ label: t('Name'), value: bill?.name || '', maxLength: 100, first: true, autocapitalize: 'sentences', placeholder: t('Such as Rent') });
    const kinds = host.choiceField({ label: t('What it is'), value: kind, options: [['out', t('I pay it')], ['in', t('I get it')]], onChange: next => { kind = next; category.set(null); } });
    const account = accountField(host, state, { value: bill?.account || accounts[0].id, onChange: () => amount.use(currencyOf()) });
    const amount = moneyField(host, { label: t('Amount'), currency: currencyOf(), value: bill?.amount ?? null });
    const category = categoryField(host, state, { value: bill?.category ?? null, kind: () => kind });
    let unit = bill?.unit || 'month';
    const units = host.choiceField({ label: t('How often'), value: unit, options: [['day', t('Days')], ['week', t('Weeks')], ['month', t('Months')], ['year', t('Years')]], onChange: next => { unit = next; } });
    const every = host.textField({ label: t('Every how many'), type: 'number', inputMode: 'numeric', steps: true, min: 1, max: 365, value: bill?.every || 1, help: t('1 for every month, 3 for every third one.') });
    const first = host.dayField({ label: t('First day'), value: bill?.first || state.today, today: state.today });
    const last = host.dayField({ label: t('Last day'), value: bill?.last || '', today: state.today, clear: t('No last day'), none: t('No last day') });
    const remind = pickField(host, { label: t('Remind me'), value: bill?.before ?? 1, options: () => [{ value: -1, label: t('Never') }, { value: 0, label: t('On the same day') }, ...[1, 2, 3, 5, 7, 14, 30].map(days => ({ value: days, label: many(days, '{n} day before', '{n} days before') }))] });
    const note = host.textField({ label: t('Note'), value: bill?.note || '', multiline: true, maxLength: 1000 });
    const away = host.switchField({ label: t('Put away'), help: t('It does not come any more. What was paid stays.'), checked: bill?.archived || false });
    if (await formDialog(host, {
      title: bill ? t('Change the bill') : t('New bill or subscription'), path: 'bill/save',
      fields: [name.element, kinds, h('div', { class: 'fn-pair' }, amount.element, account.element, category.element), h('div', { class: 'fn-pair' }, units, every.element), h('div', { class: 'fn-pair' }, first.element, last.element, remind.element), h('p', { class: 'soft small' }, t('Reminders have to be on in the settings of Veil, under Notifications.')), note.element, bill ? away.element : null],
      read: () => (amount.read() ? { ...(bill ? { id: bill.id, version: bill.version } : {}), name: name.input.value, kind, amount: amount.read(), account: account.read(), category: category.read(), every: Number(every.input.value), unit, first: first.read(), last: last.read(), before: remind.read(), note: note.input.value, archived: away.input.checked } : t('Enter an amount.')),
      remove: bill && { path: 'bill/remove', id: bill.id, title: t`Delete ${bill.name}?`, text: t('It does not come any more. The entries of what was paid stay.') },
    })) await reload();
  };

  /** @param {State} state @param {import('./parts.js').Budget} [budget] */
  const changeBudget = async (state, budget) => {
    let currency = budget?.currency || usualCurrency(state);
    /** @type {string} */
    let period = budget?.period || 'month';
    const category = categoryField(host, state, { label: t('For what'), value: budget?.category ?? null, kind: () => 'out', none: t('All expenses') });
    const amount = moneyField(host, { label: t('How much'), currency, value: budget?.amount ?? null, first: true });
    const money_ = currencyField(host, state, { value: currency, onChange: next => { currency = next; amount.use(next); } });
    const name = host.textField({ label: t('Own name'), value: budget?.name || '', maxLength: 100, help: t('You can leave it empty.') });
    const periods = host.choiceField({ label: t('For how long'), value: period, options: [['month', t('Each month')], ['year', t('Each year')]], onChange: next => { period = next; } });
    /** @type {HTMLElement[]} */
    const more = [];
    /** @type {HTMLElement | null} */
    let others = null;
    if (budget) {
      const share = host.canShare && button({ label: t('Share'), icon: 'users', onClick: () => host.share('budget', String(budget.id), budgetName(state, budget)) });
      if (share) more.push(share);
      const { guests } = await host.api(`guests/${budget.id}`).catch(() => ({ guests: [] }));
      if (guests.length) {
        others = h('details', {}, h('summary', {}, t`Written by others (${money(budget.shared, budget.currency)} now)`), h('ul', { class: 'list' }, guests.map((/** @type {{ id: number, day: string, amount: number, what: string }} */ line) => {
          const row = h('li', {}, h('span', { class: 'grow fn-two' }, h('span', { class: 'any-name' }, line.what || t('Without a name')), h('span', { class: 'soft small' }, short(host, line.day))), h('span', { class: 'fn-amount' }, money(line.amount, budget.currency)), button({ label: t('Remove'), about: line.what, icon: 'x', iconOnly: true, kind: 'quiet', onClick: async () => { if (await host.attempt(() => host.api('budget/guest/remove', { id: line.id }))) row.remove(); } }));
          return row;
        })));
      }
    }
    if (await formDialog(host, {
      title: budget ? budgetName(state, budget) : t('New budget'), path: 'budget/save', more, fields: [amount.element, category.element, periods, money_.element, name.element, others],
      read: () => (amount.read() ? { ...(budget ? { id: budget.id, version: budget.version } : {}), name: name.input.value, category: category.read(), currency, amount: amount.read(), period } : t('Enter an amount.')),
      remove: budget && { path: 'budget/remove', id: budget.id, title: t('Delete this budget?'), text: t('Your entries stay.') },
    })) await reload();
  };

  /** @param {State} state @param {Goal} [goal] */
  const changeGoal = async (state, goal) => {
    let currency = goal?.currency || usualCurrency(state);
    const name = host.textField({ label: t('What you are saving for'), value: goal?.name || '', maxLength: 100, first: true, autocapitalize: 'sentences' });
    const target = moneyField(host, { label: t('How much it costs'), currency, value: goal?.target ?? null });
    const saved = moneyField(host, { label: t('What you have already'), currency, value: goal && !goal.account ? goal.saved : null });
    const money_ = currencyField(host, state, { value: currency, onChange: next => { currency = next; target.use(next); saved.use(next); } });
    const account = pickField(host, { label: t('Where it is'), value: goal?.account ?? null, options: () => [{ value: /** @type {number | null} */ (null), label: t('I add it here myself'), icon: 'pencil' }, ...state.accounts.filter(one => !one.archived).map(one => ({ value: one.id, label: t`Everything on ${one.name}`, icon: 'wallet' }))], onChange: next => { const chosen = state.accounts.find(one => one.id === next); if (chosen) { currency = chosen.currency; target.use(currency); } show(); } });
    const day = host.dayField({ label: t('Until when'), value: goal?.day || '', today: state.today, clear: t('No day'), none: t('No day') });
    const colour = host.colourField({ label: t('Colour'), value: goal?.colour || 'teal' });
    const show = () => { saved.element.hidden = money_.element.hidden = account.read() !== null; };
    show();
    if (await formDialog(host, {
      title: goal ? t('Change the goal') : t('New goal'), path: 'goal/save', fields: [name.element, target.element, account.element, saved.element, money_.element, day.element, colour.element],
      read: () => (target.read() ? { ...(goal ? { id: goal.id, version: goal.version } : {}), name: name.input.value, target: target.read(), saved: account.read() === null ? saved.read() || 0 : 0, currency, account: account.read(), day: day.read(), colour: colour.read() } : t('Enter an amount.')),
      remove: goal && { path: 'goal/remove', id: goal.id, title: t`Delete ${goal.name}?`, text: t('Your accounts and entries stay as they are.') },
    })) await reload();
  };
  /** @param {Goal} goal */
  const addToGoal = async goal => {
    const amount = moneyField(host, { label: t('How much'), currency: goal.currency, first: true, help: t('With a minus to take something out.') });
    if (await formDialog(host, { title: goal.name, fields: [amount.element], path: 'goal/add', word: t('Add'), read: () => (amount.read() ? { id: goal.id, amount: amount.read() } : t('Enter an amount.')) })) await reload();
  };

  /** @param {State} state @param {Debt} [debt] */
  const changeDebt = async (state, debt) => {
    /** @type {string} */
    let side = debt?.side || 'owe';
    let currency = debt?.currency || usualCurrency(state);
    const sides = host.choiceField({ label: t('What it is'), value: side, options: [['owe', t('I owe it')], ['lent', t('Somebody owes me')]], onChange: next => { side = next; } });
    const name = host.textField({ label: t('Name'), value: debt?.name || '', maxLength: 100, first: true, autocapitalize: 'sentences', placeholder: t('Such as Laptop, or a person') });
    const total = moneyField(host, { label: t('The whole amount'), currency, value: debt?.total ?? null });
    const money_ = currencyField(host, state, { value: currency, onChange: next => { currency = next; total.use(next); } });
    const parts = host.textField({ label: t('In how many monthly parts'), type: 'number', inputMode: 'numeric', steps: true, min: 1, max: 600, value: debt?.parts || 1 });
    const first = host.dayField({ label: t('First payment'), value: debt?.first || state.today, today: state.today });
    const note = host.textField({ label: t('Note'), value: debt?.note || '', multiline: true, maxLength: 1000 });
    if (await formDialog(host, {
      title: debt ? t('Change the debt') : t('New debt or instalments'), path: 'debt/save', fields: [sides, name.element, h('div', { class: 'fn-pair' }, total.element, money_.element, parts.element, first.element), note.element],
      read: () => (total.read() ? { ...(debt ? { id: debt.id, version: debt.version } : {}), side, name: name.input.value, currency, total: total.read(), parts: Number(parts.input.value), first: first.read(), note: note.input.value } : t('Enter an amount.')),
      remove: debt && { path: 'debt/remove', id: debt.id, title: t`Delete ${debt.name}?`, text: t('The entries of its payments stay on your accounts.') },
    })) await reload();
  };
  /** @param {State} state @param {Debt} debt */
  const payDebt = async (state, debt) => {
    let close = () => {};
    const fitting = state.accounts.filter(one => !one.archived && one.currency === debt.currency);
    const amount = moneyField(host, { label: t('Amount'), currency: debt.currency, value: debt.part || null, first: true });
    const day = host.dayField({ label: t('Day'), value: state.today, today: state.today });
    const account = pickField(host, { label: t('Write it on an account'), value: fitting[0]?.id ?? null, options: () => [...fitting.map(one => ({ value: /** @type {number | null} */ (one.id), label: one.name, icon: 'wallet' })), { value: null, label: t('Only here'), icon: 'x' }] });
    const done = debt.payments.length > 0 && h('details', {}, h('summary', {}, t`Payments so far (${number(debt.payments.length)})`), h('ul', { class: 'list' }, [...debt.payments].reverse().map(payment => h('li', {}, h('span', { class: 'grow' }, short(host, payment.day)), h('span', { class: 'fn-amount' }, money(payment.amount, debt.currency)), button({ label: t('Take back'), about: short(host, payment.day), icon: 'undo-2', iconOnly: true, kind: 'quiet', onClick: async () => {
      if (!await host.ask({ title: t('Take this payment back?'), text: payment.written ? t('Its entry on the account is deleted as well.') : t('It does not count any more.'), confirm: t('Take back') })) return;
      if (await host.attempt(() => host.api('debt/undo', { id: payment.id }))) { close(); await reload(); }
    } })))));
    if (await formDialog(host, { title: debt.name, opened: next => { close = next; }, fields: [...(debt.left ? [amount.element, day.element, account.element] : []), done || null], path: 'debt/pay', word: debt.side === 'owe' ? t('Paid') : t('It came'), read: () => (amount.read() ? { debt: debt.id, amount: amount.read(), day: day.read(), account: account.read() } : t('Enter an amount.')) })) await reload();
  };

  /** @param {string} title @param {string} add @param {() => unknown} open @param {string} empty @param {(HTMLElement | false)[]} content */
  const part = (title, add, open, empty, content) => h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, title), button({ label: t('Add'), about: add, icon: 'plus', onClick: open })), content.length ? content : h('p', { class: 'soft' }, empty));
  /** @param {string} name @param {string} id @param {number} done @param {string} said @param {string} about @param {HTMLElement} mark @param {() => unknown} change @param {HTMLElement | false} act */
  const progress = (name, id, done, said, about, mark, change, act) => {
    const bar = h('span', {});
    bar.style.setProperty('--part', String(Math.min(1, done)));
    return h('li', { class: 'fn-progress' }, h('button', { type: 'button', class: 'fn-row', data: { row: id }, on: { click: change } }, h('span', { class: 'bars-head' }, mark, h('strong', { class: 'grow any-name' }, name), h('span', {}, said)), h('span', { class: 'bars-track', 'aria-hidden': 'true' }, bar), h('span', { class: 'soft small' }, about)), act);
  };

  /** @param {State} state */
  const draw = state => {
    learnDigits(state);
    if (!state.accounts.some(one => !one.archived)) { fill(element, host.emptyState({ icon: 'target', title: t('Begin with an account'), text: t('Bills and budgets need an account to be written on.'), action: { label: t('Go to the overview'), run: () => host.go('overview') } })); return; }
    const bills = state.bills.filter(one => !one.archived);
    const old = state.bills.filter(one => one.archived);
    /** @param {Bill} bill */
    const billRow = bill => h('li', {}, h('button', { type: 'button', class: 'fn-link', data: { row: `bill-${bill.id}` }, on: { click: () => changeBill(state, bill) } }, categorySign(host, state.categories.find(one => one.id === bill.category)), h('span', { class: 'grow fn-two' }, h('strong', { class: 'any-name' }, bill.name), h('span', { class: 'soft small' }, [often(bill), bill.next && t`next on ${short(host, bill.next)}`].filter(Boolean).join(', '))), h('span', { class: `fn-amount ${bill.kind === 'in' ? 'fn-in' : ''}` }, `${bill.kind === 'in' ? '+' : '−'}${money(bill.amount, bill.currency)}`)));
    const yearly = state.used.map(currency => [currency, bills.filter(one => one.currency === currency && one.kind === 'out').reduce((all, one) => all + one.yearly, 0)]).filter(([, sum]) => sum);
    fill(element,
      state.coming.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('What comes next')), h('ul', { class: 'list fn-list' }, state.coming.slice(0, 30).map(due => dueRow(host, state, due, reload)))),
      part(t('Bills and subscriptions'), t('New bill or subscription'), () => changeBill(state), t('Write down what comes back, such as rent or a subscription, and Veil tells you when it is due.'), [
        bills.length > 0 && h('ul', { class: 'list fn-list' }, bills.map(billRow)), yearly.length > 0 && h('p', { class: 'soft small' }, t`Together about ${yearly.map(([currency, sum]) => money(Math.round(Number(sum) / 12), String(currency))).join(' + ')} in a month.`),
        old.length > 0 && h('details', {}, h('summary', {}, t`Put away (${old.length})`), h('ul', { class: 'list fn-list' }, old.map(billRow)))].filter(Boolean)),
      part(t('Budgets'), t('New budget'), () => changeBudget(state), t('Choose how much you want to spend in a month, for everything or for one category.'), state.budgets.length ? [h('ul', { class: 'bars' }, state.budgets.map(budget => budgetRow(host, state, budget, () => { void changeBudget(state, budget); })))] : []),
      part(t('Savings goals'), t('New goal'), () => changeGoal(state), t('Such as a trip or something for a rainy day.'), state.goals.length ? [h('ul', { class: 'fn-goals' }, state.goals.map(goal => {
        const months = goal.day ? Math.max(1, Math.ceil(host.days.daysBetween(state.today, goal.day) / 30.4)) : 0;
        const left = Math.max(0, goal.target - goal.saved);
        const about = !left ? t('You have it all.') : goal.day ? (goal.day < state.today ? t`${money(left, goal.currency)} missing` : t`${money(left, goal.currency)} missing until ${short(host, goal.day)}, about ${money(Math.ceil(left / months), goal.currency)} a month`) : t`${money(left, goal.currency)} missing`;
        return progress(goal.name, `goal-${goal.id}`, goal.saved / goal.target, t`${money(goal.saved, goal.currency)} of ${money(goal.target, goal.currency)}`, about, sign(host, 'target', goal.colour), () => changeGoal(state, goal), !goal.account && button({ label: t('Add'), about: goal.name, icon: 'plus', onClick: () => addToGoal(goal) }));
      }))] : []),
      part(t('Debts and instalments'), t('New debt or instalments'), () => changeDebt(state), t('What you owe, or what somebody owes you.'), state.debts.length ? [h('ul', { class: 'fn-goals' }, state.debts.map(debt => {
        const about = !debt.left ? t('All paid.') : [debt.side === 'owe' ? t`You still owe ${money(debt.left, debt.currency)}` : t`${money(debt.left, debt.currency)} still to come`, debt.parts > 1 && t`${debt.done} of ${debt.parts} parts`, t`next ${money(debt.part, debt.currency)} on ${short(host, debt.next)}`].filter(Boolean).join(', ');
        return progress(debt.name, `debt-${debt.id}`, debt.paid / debt.total, t`${money(debt.paid, debt.currency)} of ${money(debt.total, debt.currency)}`, about, sign(host, debt.side === 'owe' ? 'credit-card' : 'users', debt.side === 'owe' ? 'orange' : 'green'), () => changeDebt(state, debt), button({ label: debt.left ? t('Payment') : t('Payments'), about: debt.name, onClick: () => payDebt(state, debt) }));
      }))] : []));
  };
  const live = host.live(async () => (await Promise.all([host.api('plans'), host.charts()]))[0], state => keepingFocus(element, () => draw(/** @type {State} */ (state))));
  return { element, show: () => { if (!live.value()) host.showLoading(element); return live.reload(); } };
}
