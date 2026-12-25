/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The way into the search. What it finds is in ``search.js``, which is loaded when somebody searches.

import { isMac } from '../input/actions.js';
import { h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/** What to press, for people. */
export const SHORTCUT = isMac ? '⌘ K' : t('Ctrl K');

/** What looks like a field on the homepage opens the search. @param {() => void} open */
export function searchBar(open) {
  return h('button', { type: 'button', class: 'find-open', 'aria-keyshortcuts': isMac ? 'Meta+K /' : 'Control+K /', on: { click: open } }, icon('search'), h('span', { class: 'grow cut' }, t('Search in Veil')), h('kbd', { 'aria-hidden': 'true' }, SHORTCUT));
}
