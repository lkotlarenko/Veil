/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Text remembers, like addons/text/memory.py.

import { keep } from './store.js';

const kept = keep('text', () => ({ pinned: /** @type {string[] | null} */ (null), recipes: /** @type {any[]} */ ([]) }));
const patterns = keep('text-patterns', () => ({ next: 1, list: /** @type {any[]} */ ([]) }));

/** @type {import('./api.js').Tool} */
export function text(path, _, data) {
  if (path.startsWith('pattern')) {
    const all = patterns.read();
    if (path === 'pattern-delete') patterns.write({ ...all, list: all.list.filter(item => item.id !== data.id) });
    else if (path === 'pattern' && data.id) patterns.write({ ...all, list: all.list.map(item => (item.id === data.id ? { ...item, ...data } : item)) });
    else if (path === 'pattern') patterns.write({ next: all.next + 1, list: [...all.list, { ...data, id: all.next }] });
    return { patterns: patterns.read().list };
  }
  if (path === 'prefs') kept.write({ ...kept.read(), ...data.prefs }); else if (path !== 'state') return undefined;
  return kept.read();
}
