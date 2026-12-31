/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Checks what the pages send, like the addons do it. Finances, Health, Books and Docs share this.

import { VeilError } from '../kit/api.js';
import { isDay } from '../kit/days.js';
import { t } from '../kit/i18n.js';

/** @param {string} text @param {string} [code] */
export const problem = (text, code = '') => new VeilError(text, code);
export const unreadable = () => problem(t('Veil could not read this request.'));
export const gone = () => problem(t('This is no longer available.'), 'missing');

/** One line of text. ``wanted`` is the problem if there is none. @param {unknown} value @param {number} most @param {string} [wanted] */
export function line(value, most, wanted = '') {
  const text = (typeof value === 'string' ? value : '').replace(/[^\P{C}\s]/gu, '').split(/\s+/).join(' ').trim().slice(0, most).trim();
  if (wanted && !text) throw problem(wanted);
  return text;
}
/** @param {unknown} value @param {number} most */
export const words = (value, most) => (typeof value === 'string' ? value : '').replace(/[^\P{C}\n]/gu, '').trim().slice(0, most);
/** @param {unknown} value @param {string[]} known */
export const oneOf = (value, known) => { if (typeof value !== 'string' || !known.includes(value)) throw unreadable(); return value; };
/** Any day that somebody can mean. @param {any} day @returns {string} */
export function someDay(day) {
  if (!isDay(day) || day < '1900' || day >= '2201') throw problem(t('Choose a day.'));
  return day;
}

/** For finding: without capitals and accents, like core/finding.py. @param {string} text */
export const plain = text => text.toLowerCase().normalize('NFKD').replace(/[^\P{M}\u3099\u309a]/gu, '').normalize('NFC');

/** The clock on the wall, such as 2026-03-09T08:30. */
export const now = () => { const at = new Date(); return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16); };
export const today = () => now().slice(0, 10);

/** The number of the next new thing of a kind. Numbers are never used twice. @param {{ last: Record<string, number> }} state @param {string} kind */
export const next = ({ last }, kind) => (last[kind] = (last[kind] || 0) + 1);
/** @template {{ id: number }} T @param {T[]} list @param {unknown} id @param {() => Error} [missing] @returns {T} */
export const one = (list, id, missing = gone) => { const found = list.find(item => item.id === Number(id)); if (!found) throw missing(); return found; };
/** @template {{ id: number }} T @param {T[]} list @param {unknown} id @param {() => Error} [missing] */
export const without = (list, id, missing = gone) => { const found = one(list, id, missing); return list.filter(item => item !== found); };
