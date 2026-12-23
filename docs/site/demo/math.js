/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Math remembers, like addons/math/memory.py.

import { keep } from './store.js';

const MAX_HISTORY = 100;
const kept = keep('math', () => ({
  prefs: { decimal: 'auto', degrees: true, pinned: [], hidden: [], order: [] },
  history: /** @type {{ id: number, text: string, value: string, name: string }[]} */ ([]),
  names: /** @type {Record<string, string>} */ ({}),
}));

/** @type {import('./api.js').Tool} */
export function math(path, _, data) {
  const state = kept.read();
  if (path === 'prefs') Object.assign(state.prefs, data.prefs);
  else if (path === 'calculated') {
    const { text, value, name = '' } = data;
    if (name) state.names = Object.fromEntries(Object.entries({ ...state.names, [name]: value }).sort(([a], [b]) => (a < b ? -1 : 1)));
    state.history = [{ id: (state.history[0]?.id || 0) + 1, text: text.trim(), value, name }, ...state.history].slice(0, MAX_HISTORY);
  } else if (path === 'forget') {
    if (data.what === 'history') state.history = []; else delete state.names[data.name];
  } else if (path !== 'state') return undefined;
  kept.write(state);
  return state;
}
