/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Text remembers, like addons/text/memory.py.

import { keep } from './store.js';

const kept = keep('text', () => ({ pinned: /** @type {string[] | null} */ (null), recipes: /** @type {any[]} */ ([]) }));

/** @type {import('./api.js').Tool} */
export function text(path, _, data) {
  if (path === 'prefs') kept.write({ ...kept.read(), ...data.prefs }); else if (path !== 'state') return undefined;
  return kept.read();
}
