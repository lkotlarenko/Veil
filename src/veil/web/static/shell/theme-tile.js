/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A theme as a small picture of itself, to choose it.

import { h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { prefs } from '../kit/prefs.js';
import { propertiesOf } from '../kit/theme.js';

/** @typedef {import('../kit/theme.js').Theme} Theme */

/** A background with a card, a word and a button. @param {Theme} theme */
export function sampleOf(theme) {
  const sample = h('span', { class: 'theme-sample' }, h('span', { class: 'theme-card' }, h('span', { class: 'theme-word' }, t('Aa')), h('span', { class: 'theme-dot' })));
  for (const [name, value] of Object.entries(propertiesOf(theme).values)) sample.style.setProperty(name, value);
  return sample;
}

/** @param {string} key @param {string} name @param {Theme[]} looks one, or two for light and dark */
export const tile = (key, name, looks) => h('button', { type: 'button', class: 'theme-tile', 'aria-pressed': prefs.theme === key, data: { theme: key } },
  h('span', { class: 'theme-samples', 'aria-hidden': 'true' }, looks.map(sampleOf)), h('span', { class: 'theme-name' }, icon('circle-check'), name));
