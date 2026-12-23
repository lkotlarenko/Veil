/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small parts that several pages of Cards use.

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, name: string, short: string, depth: number, inside: number, new: number, learning: number, review: number }} Deck
 * @typedef {{ element: HTMLElement, show: (id: number) => Promise<unknown> | void, hide?: () => void, changed?: () => void }} View
 */

/** The colours of flags. The first one means that there is none. */
export const FLAGS = ['No flag', 'Red', 'Amber', 'Green', 'Blue'];
const TONES = ['', 'cd-red', 'cd-amber', 'cd-green', 'cd-blue'];

/** @param {Host} host @param {number} flag */
export function flagSign(host, flag) {
  return flag ? host.h('span', { class: `cd-flag ${TONES[flag]}`, role: 'img', 'aria-label': `${FLAGS[flag]} flag` }, host.icon('flag', 'icon-filled')) : null;
}

/** @param {number} count @param {string} one @param {string} [many] */
export const some = (count, one, many = `${one}s`) => `${count.toLocaleString()} ${count === 1 ? one : many}`;

/** @param {number} seconds */
export function duration(seconds) {
  if (seconds < 90) return some(Math.round(seconds), 'second');
  if (seconds < 5400) return some(Math.round(seconds / 60), 'minute');
  return some(Math.round(seconds / 360) / 10, 'hour');
}

/**
 * Choose one of several things. Unlike a menu of the browser, a gamepad can use it.
 * @template T
 * @param {Host} host
 * @param {string} title
 * @param {{ value: T, label: string, note?: string, icon?: string, sign?: Element | null, danger?: boolean }[]} options
 * @param {T} [current]
 * @returns {Promise<T | undefined>}
 */
export async function choose(host, title, options, current) {
  const { h, icon } = host;
  /** @type {T | undefined} */
  let chosen;
  const start = Math.max(0, options.findIndex(option => option.value === current));
  const dialog = host.openDialog({ title, content: [h('div', { class: 'folder-list short' }, options.map((option, index) => h('button', {
    type: 'button', class: `folder ${option.danger ? 'problem' : ''}`, data: index === start ? { first: '' } : {}, 'aria-current': current !== undefined && option.value === current ? 'true' : null,
    on: { click: () => { chosen = option.value; dialog.close(); } },
  }, option.sign || (option.icon && icon(option.icon)), h('span', { class: 'grow stack stack-none' }, h('span', { class: 'cd-name' }, option.label), option.note && h('span', { class: 'soft small' }, option.note)),
  current !== undefined && option.value === current && icon('check'))))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return chosen;
}

/** @param {Host} host @param {string} title @param {string} label @param {string} value @param {string} confirm @param {(text: string) => Promise<unknown>} save */
export async function askText(host, title, label, value, confirm, save) {
  const field = host.textField({ label, value, first: true, maxLength: 1000, autocapitalize: 'sentences' });
  const problem = host.h('p', { class: 'problem', role: 'alert' });
  let done = false;
  const dialog = host.openDialog({ title, content: [host.h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    try { await save(field.input.value); done = true; dialog.close(); } catch (error) { host.fill(problem, host.explain(error)); }
  } } }, field.element, problem, host.h('div', { class: 'dialog-actions' }, host.button({ label: confirm, type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return done;
}

/** Choose a deck, or make a new one. @param {Host} host @param {string} title @param {{ all?: string, current?: number }} [options] @returns {Promise<{ id: number, name: string } | undefined>} */
export async function chooseDeck(host, title, { all, current } = {}) {
  /** @type {Deck[]} */
  const decks = (await host.api('overview')).decks;
  const options = decks.map(deck => ({ value: deck.id, label: deck.name.replaceAll('::', ' › '), icon: 'layers' }));
  if (all) options.unshift({ value: 0, label: all, icon: 'layers' });
  else options.push({ value: -1, label: 'New deck…', icon: 'plus' });
  const id = await choose(host, title, options, current);
  if (id === undefined) return undefined;
  if (id >= 0) return { id, name: decks.find(deck => deck.id === id)?.name || '' };
  return newDeck(host);
}

/** @param {Host} host @returns {Promise<{ id: number, name: string } | undefined>} */
export async function newDeck(host) {
  /** @type {{ id: number, name: string } | undefined} */
  let made;
  await askText(host, 'New deck', 'Name', '', 'Create', async name => { made = { id: (await host.api('deck', { name })).id, name }; });
  return made;
}

/** Run something and say calmly if it did not work. @param {Host} host @param {() => Promise<unknown>} work @returns {Promise<boolean>} */
export async function attempt(host, work) {
  try { await work(); return true; } catch (error) { host.toast(host.explain(error), { problem: true }); return false; }
}

/** Whether what had the focus is gone or hidden. Browsers only notice the latter a moment later. */
export const focusLost = () => document.activeElement === document.body || !document.activeElement?.checkVisibility();
