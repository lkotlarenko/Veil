/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the demo remembers. It stays in this browser.

import { VeilError } from '../kit/api.js';
import { t } from '../kit/i18n.js';

/** The answer to everything that only the program can do. */
export const notHere = () => new VeilError(t('This works in the desktop app. The demo has no program behind it.'), 'demo');

/**
 * Keep something under a name.
 * @template T
 * @param {string} name
 * @param {() => T} fresh what is there at first
 */
export function keep(name, fresh) {
  const key = `veil.demo.${name}`;
  /** @type {T | null} */
  let value = null;
  return {
    read: () => {
      if (value === null) {
        try { value = JSON.parse(localStorage.getItem(key) || 'null'); } catch { /* A private window may refuse. */ }
        value ??= fresh();
      }
      return value;
    },
    /** @param {T} next */
    write: next => {
      value = next;
      try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* Then it lasts until the page is closed. */ }
    },
  };
}
