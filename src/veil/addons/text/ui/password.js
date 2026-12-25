/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes passwords. They are only shown on this page: nothing keeps or sends them.

import { t } from '../../kit/i18n.js';
import { below, oneOf } from './random.js';
import { WORDS } from './words.js';

/** @typedef {{ length: number, small: boolean, large: boolean, digits: boolean, signs: boolean, clear: boolean }} Signs */

const SETS = { small: 'abcdefghijklmnopqrstuvwxyz', large: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', digits: '0123456789', signs: '!#$%&()*+,-./:;<=>?@[]^_{}~' };
const ALIKE = /[Il1|O0oB8S5Z2]/g;

/** @param {Signs} options */
const setsOf = options => /** @type {(keyof typeof SETS)[]} */ (['small', 'large', 'digits', 'signs']).filter(name => options[name]).map(name => (options.clear ? SETS[name].replace(ALIKE, '') : SETS[name]));

/** log2 of a large whole number. @param {bigint} value */
const bits = value => { const text = value.toString(2); return text.length - 1 + Math.log2(parseInt(text.slice(0, 50), 2) / 2 ** (Math.min(50, text.length) - 1)); };

/** Every chosen kind of sign is there at least once. @param {Signs} options @returns {{ text: string, bits: number }} */
export function password(options) {
  const sets = setsOf(options);
  if (!sets.length) return { text: '', bits: 0 };
  const all = sets.join('');
  const length = Math.max(sets.length, options.length);
  let text = '';
  // Making a new one until it fits keeps all possible passwords equally likely.
  do { text = Array.from({ length }, () => oneOf(all)).join(''); } while (!sets.every(set => [...text].some(char => set.includes(char))));
  // How many there are: all, without those that miss one kind, with those again that miss two, and so on.
  let count = 0n;
  for (let missing = 0; missing < 2 ** sets.length; missing += 1) {
    const gone = sets.filter((_, index) => missing & (1 << index));
    const left = BigInt(all.length - gone.join('').length) ** BigInt(length);
    count += gone.length % 2 ? -left : left;
  }
  return { text, bits: bits(count) };
}

/** Some words in a row, which are easier to remember and to type. @param {{ words: number, between: string, capitals: boolean, digit: boolean }} options */
export function passphrase({ words, between, capitals, digit }) {
  const all = Array.from({ length: words }, () => { const word = oneOf(WORDS); return capitals ? word[0].toUpperCase() + word.slice(1) : word; });
  let sum = words * Math.log2(WORDS.length);
  if (digit) { const at = below(words); all[at] += String(below(10)); sum += Math.log2(10 * words); }
  return { text: all.join(between), bits: sum };
}

/** What somebody with a lot of computers needs, if they steal the list of a careless website. @param {number} strength in bits */
export const strengthOf = strength => (strength < 45 ? { level: 1, name: t('Weak') } : strength < 60 ? { level: 2, name: t('Fair') } : strength < 80 ? { level: 3, name: t('Strong') } : { level: 4, name: t('Very strong') });
