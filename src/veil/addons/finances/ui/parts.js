/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How Finances writes amounts, and the parts that several of its pages use.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ element: HTMLElement, show: (rest: string) => Promise<unknown> | void, changed?: () => void }} View
 * @typedef {{ id: number, name: string, kind: string, currency: string, start: number, colour: string, archived: boolean, version: number, balance: number }} Account
 * @typedef {{ id: number, name: string, kind: 'in' | 'out', icon: string, colour: string }} Category
 * @typedef {{ category: number | null, amount: number, note: string }} Part
 * @typedef {{ id: number, day: string, kind: 'in' | 'out' | 'move', account: number, amount: number, target: number | null, arrived: number, category: number | null, payee: string, note: string,
 *   receipt: string, version: number, currency: string, parts: Part[], tags: string[] }} Entry
 * @typedef {{ accounts: Account[], categories: Category[], today: string, used: string[], currencies: Record<string, number>, icons: string[] }} Basics
 * @typedef {{ bill: number, name: string, kind: 'in' | 'out', amount: number, currency: string, category: number | null, day: string }} Due
 * @typedef {{ id: number, name: string, category: number | null, currency: string, amount: number, period: 'month' | 'year', spent: number, shared: number, first: string, last: string, time: number, days_left: number, version: number }} Budget
 */

/** @type {Record<string, [string, string]>} */
export const ACCOUNTS = {
  checking: [t('Bank account'), 'landmark'], savings: [t('Savings'), 'piggy-bank'], cash: [t('Cash'), 'banknote'], card: [t('Credit card'), 'credit-card'],
  wallet: [t('Digital wallet'), 'smartphone'], invest: [t('Investments'), 'chart-line'], other: [t('Something else'), 'wallet'],
};
/** @type {Record<string, string>} */
export const KINDS = { out: t('Expense'), in: t('Income'), move: t('Transfer') };
/** What most people in this language pay with. */
const USUAL = { en: 'USD', pt: 'BRL', es: 'EUR' };

/** @type {Record<string, number>} */
let digits = {};
/** @param {Basics} basics */
export const learnDigits = basics => { digits = basics.currencies; };

/** @param {string} currency */
const places = currency => digits[currency] ?? 2;

/** An amount as people write it, such as R$ 1.234,50. @param {number} cents @param {string} currency */
export const money = (cents, currency) => (cents / 10 ** places(currency)).toLocaleString(LOCALE, { style: 'currency', currency, currencyDisplay: 'narrowSymbol', minimumFractionDigits: places(currency), maximumFractionDigits: places(currency) });

/** An amount to change in a field. @param {number} cents @param {string} currency */
const plain = (cents, currency) => (cents / 10 ** places(currency)).toLocaleString(LOCALE, { useGrouping: false, minimumFractionDigits: places(currency), maximumFractionDigits: places(currency) });

/** Read "1.234,50" and "1,234.50" alike. @param {string} text @param {string} currency @returns {number | null} */
export function readMoney(text, currency) {
  const most = places(currency);
  const clean = text.replace(/[\s\u00a0\u202f'’]/g, '').replace(/^\u2212/, '-');
  const match = /^(-?)(\d[\d.,]*|[.,]\d+)$/.exec(clean);
  if (!match) return null;
  const at = Math.max(match[2].lastIndexOf('.'), match[2].lastIndexOf(','));
  const rest = at < 0 ? '' : match[2].slice(at + 1);
  const sign = match[2][at];
  // Three digits behind one sign are thousands, unless the currency has three itself.
  const cut = at >= 0 && rest.length <= most && match[2].split(sign).length === 2;
  if (at >= 0 && !cut && !/^\d{1,3}([.,]\d{3})+$/.test(match[2])) return null;
  const whole = (cut ? match[2].slice(0, at) : match[2]).replace(/[.,]/g, '') || '0';
  const cents = Number(whole + (cut ? rest : '').padEnd(most, '0'));
  return Number.isSafeInteger(cents) && cents <= 1e14 ? (match[1] ? -cents : cents) : null;
}

/** @param {Host} host @param {{ label: string, currency: string, value?: number | null, first?: boolean, help?: string, large?: boolean, onChange?: () => void }} options */
export function moneyField(host, { label, currency, value = null, first, help, large, onChange }) {
  let now = currency;
  const field = host.textField({ label: `${label} (${currency})`, help, first, inputMode: 'decimal', maxLength: 24, value: value === null ? '' : plain(value, currency), class: large ? 'input fn-large' : 'input', placeholder: plain(0, currency) });
  field.input.addEventListener('input', () => onChange?.());
  return {
    element: field.element, input: field.input, read: () => readMoney(field.input.value, now),
    /** @param {string} next */
    use: next => { if (next === now) return; now = next; /** @type {HTMLElement} */ (field.element.querySelector('label')).textContent = `${label} (${next})`; field.input.placeholder = plain(0, next); },
    /** @param {number} cents */
    set: cents => { field.input.value = plain(cents, now); },
  };
}

/** A round sign in one of the colours. @param {Host} host @param {string} icon @param {string} colour */
export const sign = (host, icon, colour) => host.h('span', { class: `fn-sign tag-${colour}`, 'aria-hidden': 'true' }, host.icon(icon));
/** @param {Host} host @param {Category | undefined} category */
export const categorySign = (host, category) => sign(host, category?.icon || 'tag', category?.colour || 'gray');
/** @param {Host} host @param {Account} account */
export const accountSign = (host, account) => sign(host, ACCOUNTS[account.kind][1], account.colour);

/**
 * A field that opens a list.
 * @template {string | number | null} T
 * @param {Host} host
 * @param {{ label: string, value: T, none?: string, options: () => { value: T, label: string, icon?: string, note?: string, sign?: HTMLElement }[], onChange?: (value: T) => void }} options
 */
export function pickField(host, { label, value, none = t('Choose'), options, onChange }) {
  const { h } = host;
  const shown = h('span', { class: 'cut' });
  const place = h('span', { class: 'fn-pick-sign' });
  const button = h('button', { type: 'button', class: 'button when-field', on: { click: async () => {
    const chosen = await host.choose(label, options(), value);
    if (chosen === undefined || chosen === value) return;
    set(chosen);
    onChange?.(chosen);
  } } }, place, shown);
  /** @param {T} next */
  const set = next => {
    value = next;
    const option = options().find(item => item.value === next);
    host.fill(shown, option?.label || none);
    host.fill(place, option?.sign || host.icon(option?.icon || 'chevron-down'));
    button.setAttribute('aria-label', `${label}: ${option?.label || none}`);
  };
  set(value);
  return { element: h('div', { class: 'field' }, h('span', { class: 'label' }, label), button), read: () => value, set };
}

/** @param {Host} host @param {Basics} basics @param {{ label?: string, value: number, onChange?: (account: number) => void }} options */
export const accountField = (host, basics, { label = t('Account'), value, onChange }) => pickField(host, {
  label, value, onChange, options: () => basics.accounts.filter(one => !one.archived || one.id === value).map(one => ({ value: one.id, label: one.name, note: money(one.balance, one.currency), sign: accountSign(host, one) })),
});
/** @param {Host} host @param {Basics} basics @param {{ label?: string, value: number | null, kind: () => string, none?: string, onChange?: (category: number | null) => void }} options */
export const categoryField = (host, basics, { label = t('Category'), value, kind, none = t('Without a category'), onChange }) => pickField(host, {
  label, value, none, onChange, options: () => [...basics.categories.filter(one => one.kind === kind()).map(one => ({ value: /** @type {number | null} */ (one.id), label: one.name, sign: categorySign(host, one) })), { value: null, label: none, icon: 'x' }],
});
/** @param {Host} host @param {Basics} basics @param {{ value: string, onChange?: (currency: string) => void }} options */
export const currencyField = (host, basics, { value, onChange }) => pickField(host, {
  label: t('Currency'), value, onChange, options: () => [...new Set([value, ...basics.used, ...Object.keys(basics.currencies)])].map(code => ({ value: code, label: `${code} – ${new Intl.DisplayNames([LOCALE], { type: 'currency' }).of(code)}` })),
});
/** @param {Basics} basics */
export const usualCurrency = basics => basics.used[0] || USUAL[/** @type {'en'} */ (LOCALE.split('-')[0])] || 'EUR';

/**
 * A small form in a dialog. ``save`` returns what to send, or a problem to show.
 * @param {Host} host
 * @param {{ title: string, about?: string, fields: (HTMLElement | false | null)[], path: string, read: () => Record<string, unknown> | string, remove?: { path: string, id: number, title: string, text: string }, word?: string, more?: HTMLElement[], opened?: (close: () => void) => void }} options ``opened`` gets what closes the dialog
 * @returns {Promise<boolean>} whether something changed
 */
export async function formDialog(host, { title, about, fields, path, read, remove, word = t('Save'), more = [], opened }) {
  const { h, button, fill } = host;
  let changed = false;
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = button({ label: word, type: 'submit', kind: 'primary' });
  const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    const data = read();
    if (typeof data === 'string') { fill(problem, data); return; }
    save.disabled = true;
    fill(problem);
    try { await host.api(path, data); changed = true; dialog.close(); } catch (error) { fill(problem, host.explain(error)); } finally { save.disabled = false; }
  } } }, about && h('p', { class: 'soft' }, about), ...fields, problem, h('div', { class: 'dialog-actions' }, ...more, remove && button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: async () => {
    if (!await host.ask({ title: remove.title, text: remove.text, confirm: t('Delete') })) return;
    if (await host.attempt(() => host.api(remove.path, { id: remove.id }))) { changed = true; dialog.close(); }
  } }), save))] });
  dialog.body.classList.add('fill');
  opened?.(() => dialog.close());
  await dialog.closed;
  return changed;
}

/** A row for an entry. @param {Host} host @param {Basics} basics @param {Entry} entry @param {{ day?: boolean, account?: number }} [options] */
export function entryRow(host, basics, entry, { day = false, account = 0 } = {}) {
  const { h, icon } = host;
  const category = basics.categories.find(one => one.id === entry.category);
  const place = (/** @type {number | null} */ id) => basics.accounts.find(one => one.id === id)?.name || '';
  const came = entry.kind === 'in' || (entry.kind === 'move' && entry.target === account);
  const [amount, currency] = entry.kind === 'move' && came ? [entry.arrived, basics.accounts.find(one => one.id === entry.target)?.currency || entry.currency] : [entry.amount, entry.currency];
  const title = entry.payee || (entry.kind === 'move' ? t`To ${place(entry.target)}` : category?.name || entry.note.slice(0, 60) || KINDS[entry.kind]);
  const about = [day && host.days.dayText(entry.day, { day: 'numeric', month: 'short' }), entry.kind === 'move' ? `${place(entry.account)} → ${place(entry.target)}` : entry.parts.length ? many(entry.parts.length, '{n} category', '{n} categories') : entry.payee && category?.name, entry.kind !== 'move' && !account && place(entry.account), ...entry.tags.map(tag => `#${tag}`)].filter(Boolean).join(' · ');
  return h('li', {}, h('a', { class: 'fn-link', href: `#/finances/entry/${entry.id}`, data: { row: `entry-${entry.id}` } }, entry.kind === 'move' ? sign(host, 'arrow-right-left', 'gray') : categorySign(host, category),
    h('span', { class: 'grow fn-two' }, h('strong', { class: 'any-name' }, title), about && h('span', { class: 'soft small any-name' }, about)), entry.receipt && h('span', { class: 'soft', title: t('With a receipt') }, icon('receipt')),
    h('span', { class: `fn-amount ${came ? 'fn-in' : ''}` }, h('span', { class: 'hidden-label' }, `${KINDS[entry.kind]}: `), `${entry.kind === 'move' && !account ? '' : came ? '+' : '−'}${money(amount, currency)}`)));
}

/** Keep the focus where it was after a page was drawn again. @param {HTMLElement} element @param {() => void} draw */
export function keepingFocus(element, draw) {
  const row = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.dataset.row : undefined;
  draw();
  if (row) /** @type {HTMLElement | null} */ (element.querySelector(`[data-row="${CSS.escape(row)}"]`))?.focus({ preventScroll: true });
}
