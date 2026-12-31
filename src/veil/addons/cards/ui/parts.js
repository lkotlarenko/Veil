/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small parts that several pages of Cards use.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, name: string, short: string, depth: number, inside: number, new: number, learning: number, review: number, pinned: boolean, cards: number, studied: number | null }} Deck
 * @typedef {{ element: HTMLElement, show: (id: number) => Promise<unknown> | void, hide?: () => void, writing?: () => boolean, changed?: () => void, attach?: (files: import('../../../web/static/components/send-to.js').InputFile[]) => Promise<void> }} View
 */

/** The colours of flags. The first one means that there is none. */
export const FLAGS = [t('No flag'), t('Red'), t('Amber'), t('Green'), t('Blue')];
const TONES = ['', 'cd-red', 'cd-amber', 'cd-green', 'cd-blue'];

/** @param {Host} host @param {number} flag */
export function flagSign(host, flag) {
  return flag ? host.h('span', { class: `cd-flag ${TONES[flag]}`, role: 'img', 'aria-label': t`${FLAGS[flag]} flag` }, host.icon('flag', 'icon-filled')) : null;
}

/** @param {number} count @param {string} one @param {string} [many] */
export const some = (count, one, many = `${one}s`) => `${count.toLocaleString(LOCALE)} ${count === 1 ? one : many}`;

/** @param {number} seconds */
export function duration(seconds) {
  if (seconds < 90) return many(Math.round(seconds), '{n} second', '{n} seconds');
  if (seconds < 5400) return many(Math.round(seconds / 60), '{n} minute', '{n} minutes');
  return many(Math.round(seconds / 360) / 10, '{n} hour', '{n} hours');
}

/**
 * @template T
 * @param {Host} host
 * @param {string} title
 * @param {{ value: T, label: string, note?: string, icon?: string, sign?: Element | null, danger?: boolean }[]} options
 * @param {T} [current]
 */
export const choose = (host, title, options, current) => host.choose(title, options, current);

/** @param {Host} host @param {string} title @param {string} label @param {string} value @param {string} confirm @param {(text: string) => Promise<unknown>} save */
export const askText = (host, title, label, value, confirm, save) => host.askText({ title, label, value, confirm }, save);

/** Choose a deck, or make a new one. @param {Host} host @param {string} title @param {{ all?: string, current?: number }} [options] @returns {Promise<{ id: number, name: string } | undefined>} */
export async function chooseDeck(host, title, { all, current } = {}) {
  /** @type {Deck[]} */
  const decks = (await host.api('overview')).decks;
  const options = decks.map(deck => ({ value: deck.id, label: deck.name.replaceAll('::', ' › '), icon: 'layers' }));
  if (all) options.unshift({ value: 0, label: all, icon: 'layers' });
  else options.push({ value: -1, label: t('New deck…'), icon: 'plus' });
  const id = await choose(host, title, options, current);
  if (id === undefined) return undefined;
  if (id >= 0) return { id, name: decks.find(deck => deck.id === id)?.name || '' };
  return newDeck(host);
}

/** @param {Host} host @returns {Promise<{ id: number, name: string } | undefined>} */
export async function newDeck(host) {
  /** @type {{ id: number, name: string } | undefined} */
  let made;
  await askText(host, t('New deck'), t('Name'), '', t('Create'), async name => { made = { id: (await host.api('deck', { name })).id, name }; });
  return made;
}

/** @param {Host} host @param {() => Promise<unknown>} work */
export const attempt = (host, work) => host.attempt(work);

/** Whether what had the focus is gone or hidden. Browsers only notice the latter a moment later. */
export const focusLost = () => document.activeElement === document.body || !document.activeElement?.checkVisibility();
