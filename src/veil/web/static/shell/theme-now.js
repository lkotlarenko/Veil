/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Keeps the look of this page up to date if it is an own theme.

import { api } from '../kit/api.js';
import { OWN, prefs, setPrefs } from '../kit/prefs.js';

/** @typedef {import('./themes.js').OwnTheme} OwnTheme */

/** An own theme may have been changed or deleted on another device. */
export async function refreshTheme() {
  if (!prefs.theme.startsWith(OWN)) return;
  const { themes } = await api('/api/themes');
  useOwn(themes);
}

/** @param {OwnTheme[]} themes */
export function useOwn(themes) {
  if (!prefs.theme.startsWith(OWN)) return;
  const found = themes.find(item => OWN + item.id === prefs.theme);
  setPrefs(found ? { look: found.theme } : { theme: 'system', look: null });
}
