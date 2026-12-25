/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The short sign next to the name of an addon, such as a number of new things. It changes without anything being loaded.

import { h } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { t } from '../kit/i18n.js';

/** @typedef {{ id: string, badge?: string }} Signed */

/** @param {Signed} addon */
export const signOf = addon => h('b', { class: 'sign', data: { sign: addon.id }, hidden: !addon.badge }, addon.badge || '');

/** A newer version waits in the settings. @param {{ update?: string }} list @returns {Signed} */
export const settingsSign = ({ update }) => ({ id: 'settings', badge: update ? t('New') : '' });

/** Show what the list says, for example after a page was asleep. @param {Signed[]} addons */
export function showSigns(addons) {
  for (const { id, badge = '' } of addons) {
    for (const sign of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll(`[data-sign="${CSS.escape(id)}"]`))) { sign.textContent = badge; sign.hidden = !badge; }
  }
}

/** Keep all signs right. @param {() => Signed[]} addons @param {() => void} changed called after each change */
export function watchSigns(addons, changed) {
  onNews('badge', ({ addon: id, badge }) => {
    const known = addons().find(addon => addon.id === id);
    if (known) known.badge = badge;
    showSigns([{ id, badge }]);
    changed();
  });
}
