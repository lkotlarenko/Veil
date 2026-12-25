/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a password: two fields, and a calm word about how good it is.

import { fill, h } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';

const LEAST = 8;

/**
 * How long guessing would take, from 0 to 3. Length counts most. The program refuses the passwords that everybody knows.
 * @param {string} password
 */
export function strengthOf(password) {
  const letters = [...password];
  if (letters.length < LEAST) return 0;
  // Letters that repeat or follow each other, such as 1234 or aaaa, add nothing.
  const useful = letters.filter((letter, index) => { const step = index ? (letter.codePointAt(0) || 0) - (letters[index - 1].codePointAt(0) || 0) : 9; return Math.abs(step) > 1; }).length;
  const kinds = [/\p{Ll}/u, /\p{Lu}/u, /\p{N}/u, /[^\p{L}\p{N}]/u].filter(kind => kind.test(password)).length;
  const bits = Math.min(useful, new Set(letters).size * 2) * (2 + kinds);
  return bits < 28 ? 0 : bits < 44 ? 1 : bits < 64 ? 2 : 3;
}

/**
 * @param {{ label?: string, repeat?: string, first?: boolean }} options
 * @returns {{ elements: HTMLElement[], input: HTMLInputElement, read: () => string }} ``read`` throws if the two are different
 */
export function newPassword({ label = t('Password'), repeat = t('Repeat the password'), first } = {}) {
  const one = textField({ label, type: 'password', autocomplete: 'new-password', first, help: t('At least 8 characters. Three or four words after each other are easy to remember and hard to guess.') });
  const two = textField({ label: repeat, type: 'password', autocomplete: 'new-password' });
  const words = [t('Easy to guess. Make it longer.'), t('Not bad. Longer is better.'), t('Good.'), t('Very good.')];
  const said = h('span', { class: 'small', role: 'status' });
  const bar = h('span', { class: 'strength', 'aria-hidden': 'true' }, words.map(() => h('span')));
  const meter = h('div', { class: 'strength-row', hidden: true }, bar, said);
  one.element.append(meter);
  const input = /** @type {HTMLInputElement} */ (one.input);
  input.addEventListener('input', () => {
    const level = strengthOf(input.value);
    meter.hidden = !input.value;
    bar.dataset.level = String(level);
    [...bar.children].forEach((part, index) => part.toggleAttribute('data-on', index <= level));
    fill(said, words[level]);
  });
  return { elements: [one.element, two.element], input, read: () => {
    if (input.value !== two.input.value) throw new Error(t('The two passwords are different.'));
    return input.value;
  } };
}
