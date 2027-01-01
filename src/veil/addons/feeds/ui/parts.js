/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the parts of Feeds share: the kinds of data, signs of a feed, and times.

import { LOCALE, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, title: string, address: string, site: string, folder: number | null, whole: boolean, icon: boolean, articles: number, unread: number, checked: number, problem: string }} Feed
 * @typedef {{ id: number, name: string }} Folder
 * @typedef {{ feeds: Feed[], folders: Folder[], starred: number, job: any, keepers: { id: string, name: string }[] }} Sources
 * @typedef {{ id: number, feed: number, source: string, icon: boolean, title: string, excerpt: string, picture: number, published: number, read: boolean, starred: boolean, sound: boolean, film: boolean }} Item
 * @typedef {{ index: number, address: string, kind: string, size: number }} Attached
 * @typedef {Item & { author: string, link: string, content: import('../../../web/static/kit/rich-text.js').Block[], whole: boolean, want_whole: boolean, pictures: boolean, files: Attached[] }} Article
 * @typedef {{ kind: 'unread' | 'starred' | 'all' | 'feed' | 'folder', id: number }} Choice what the list shows
 */

export const LOOSE = -1; // The feeds without a folder.

/** @param {Choice} choice */
export const pathOf = ({ kind, id }) => (id ? `${kind}/${id}` : kind);

/** @param {string} path @returns {Choice | null} */
export function choiceOf(path) {
  const [, kind, id] = /^(unread|starred|all|feed|folder)(?:\/(-1|\d{1,15}))?$/.exec(path) || [];
  if (!kind || (kind === 'feed' || kind === 'folder') !== !!id) return null;
  return { kind: /** @type {Choice['kind']} */ (kind), id: Number(id || 0) };
}

/** The small picture of a website, or a sign if it has none. @param {Host} host @param {{ id: number, icon: boolean }} feed */
export function signOf({ h, icon, url }, { id, icon: has }) {
  const plain = icon('rss');
  if (!has) return h('span', { class: 'fd-sign', 'aria-hidden': 'true' }, plain);
  const picture = h('img', { src: url(`icon/${id}`), alt: '', loading: 'lazy', decoding: 'async', on: { error: () => picture.replaceWith(plain), load: () => { if (picture.naturalWidth < 2) picture.replaceWith(plain); } } });
  return h('span', { class: 'fd-sign', 'aria-hidden': 'true' }, picture);
}

const SHORT = new Intl.RelativeTimeFormat(LOCALE, { numeric: 'auto', style: 'short' });
const DAY = new Intl.DateTimeFormat(LOCALE, { day: 'numeric', month: 'short' });
const LONG_AGO = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'medium' });
const WHOLE = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'long', timeStyle: 'short' });

/** How long ago something appeared, as short as possible. @param {number} moment */
export function ago(moment) {
  const date = new Date(moment * 1000);
  const minutes = Math.round((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return t('now');
  if (minutes < 60) return SHORT.format(-minutes, 'minute');
  if (minutes < 24 * 60) return SHORT.format(-Math.round(minutes / 60), 'hour');
  return date.getFullYear() === new Date().getFullYear() ? DAY.format(date) : LONG_AGO.format(date);
}

/** @param {number} moment */
export const moment = moment => WHOLE.format(new Date(moment * 1000));
