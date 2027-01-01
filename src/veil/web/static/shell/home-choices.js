/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people choose about the homepage. It is the same on every device. The settings and the homepage itself use this.

import { attempt } from '../kit/attempt.js';
import { api } from '../kit/api.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';

/**
 * @typedef {import('./settings-addons.js').AddonList} AddonList
 * @typedef {import('./host.js').AddonInfo} AddonInfo
 * @typedef {'grid' | 'compact' | 'list' | 'minimal'} Layout
 * @typedef {{ layout: Layout, greeting: 'question' | 'name' | 'time' | 'own' | 'none', title: string, subtitle: string, grouped: boolean, order: string[], pinned: string[], start: string, widgets: string[],
 *   density: 'theme' | 'cozy' | 'balanced' | 'compact', corners: 'theme' | 'sharp' | 'rounded' | 'pill', pattern: 'none' | 'tint' | 'dots' | 'lines' | 'squares', sidebar: 'device' | 'names' | 'wide' | 'icons' | 'auto', descriptions: boolean,
 *   bar_side: 'left' | 'right' | 'bottom', bar_hide: 'never' | 'auto', bar_names: boolean, bar_lines: boolean, bar_signs: boolean,
 *   surfaces: 'theme' | 'raised' | 'bordered' | 'flat', motion: 'system' | 'full' | 'subtle' | 'less', clock: 'language' | 'h12' | 'h23', week: 'language' | 'monday' | 'sunday' }} HomeChoices
 * @typedef {{ list: () => AddonList, use: (list: AddonList) => void }} Shell
 */

/** @type {[Layout, string][]} */
export const LAYOUTS = [['grid', t('Cards')], ['compact', t('Small cards')], ['list', t('List')], ['minimal', t('Icons only')]];

/** Shape and navigation hold for every page, also before anybody logs in. @param {HomeChoices} home */
export function useShape({ density, corners, surfaces, motion, clock, week, sidebar, bar_side, bar_hide, bar_names, bar_lines, bar_signs }) {
  const shape = { density, corners, surfaces, motion, clock, week };
  const bar = { side: bar_side, hide: bar_hide === 'auto', names: bar_names, lines: bar_lines, signs: bar_signs };
  if (JSON.stringify([shape, bar]) === JSON.stringify([prefs.shape, prefs.bar]) && prefs.sidebar === sidebar) return;
  setPrefs({ shape, sidebar, bar });
}

/** @param {Shell} shell @param {() => void} drawn called when everything is saved */
export function createChanger({ list, use }, drawn) {
  let waiting = 0;
  /** @param {Partial<HomeChoices>} data @param {string} [path] */
  return (data, path = '') => attempt(async () => {
    waiting += 1;
    let home;
    try { ({ home } = await api(`/api/home${path}`, data)); } finally { waiting -= 1; }
    // Somebody who presses quickly is ahead of the first answers.
    if (!waiting) { use({ ...list(), home }); drawn(); }
  });
}

/** The addons with a page, in the order of the homepage. @param {AddonList} list */
export function inOrder({ addons, home }) {
  const rank = new Map(home.order.map((id, at) => [id, at]));
  return addons.filter(addon => addon.has_page).sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
}
