/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the parts of Seek share: the kinds of data, the names of kinds and times, and addresses of searches.

import { LOCALE, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: string, name: string, form: string, kinds: string[], address: string, short: string, weight: number, on: boolean, service: boolean, where: string, rest: number, problem: string }} Engine
 * @typedef {{ id: number, name: string, engines: string[], raised: string[], hidden: string[], language: string }} Lens
 * @typedef {{ engines: Engine[], forms: Record<string, string>, ready: boolean, kinds: string[], lenses: Lens[], saved: (Asked & { id: number, name: string })[], collections: { name: string, count: number }[],
 *   shortcuts: { short: string, name: string, address: string }[], rules: { site: string, rule: string }[], history: { id: number, words: string, kind: string }[], keepers: { id: string, name: string }[] }} State
 * @typedef {{ words: string, kind: string, since: string, lens: number }} Asked
 * @typedef {{ ref: string, url: string, title: string, text: string, site: string, engines: string[], preview: boolean, whole: boolean, width: number, height: number, moment: number, length: string, rule: string | null }} Result
 */

/** @type {[string, string, string][]} */
export const KINDS = [['web', t('Web'), 'globe'], ['pictures', t('Pictures'), 'image'], ['videos', t('Videos'), 'film'], ['news', t('News'), 'newspaper'], ['tech', t('Technology'), 'cpu'], ['science', t('Science'), 'flask-conical']];
/** @type {[string, string][]} */
export const TIMES = [['', t('Any time')], ['day', t('The last day')], ['week', t('The last week')], ['month', t('The last month')], ['year', t('The last year')]];

export const kindName = (/** @type {string} */ kind) => KINDS.find(one => one[0] === kind)?.[1] || '';

/** The address of a search inside of Veil. The words come last, because they can hold anything. @param {Asked} asked */
export const pathOf = ({ words, kind, since, lens }) => (kind === 'web' && !since && !lens ? `find/${encodeURIComponent(words)}` : `look/${kind}/${since || 'any'}/${lens}/${encodeURIComponent(words)}`);

/** @param {string} path @returns {Asked | null} */
export function askedOf(path) {
  const plain = /^find\/(.+)$/s.exec(path);
  const full = /^look\/([a-z]+)\/([a-z]+)\/(\d{1,9})\/(.+)$/s.exec(path);
  const words = spoken(plain?.[1] || full?.[4] || '');
  if (!words) return null;
  const kind = KINDS.some(one => one[0] === full?.[1]) ? String(full?.[1]) : 'web';
  return { words, kind, since: TIMES.some(one => one[0] === full?.[2]) ? String(full?.[2]) : '', lens: Number(full?.[3] || 0) };
}

/** What a browser wrote into an address. Some write + instead of a space. @param {string} text */
function spoken(text) {
  let words = text;
  try { words = decodeURIComponent(text); } catch { /* It was plain already. */ }
  return (/[\s%]/.test(text) ? words : words.replace(/(?<=\p{L})\+(?=\p{L})/gu, ' ')).trim();
}

const DAY = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'medium' });
/** @param {number} moment */
export const dayText = moment => DAY.format(new Date(moment * 1000));
