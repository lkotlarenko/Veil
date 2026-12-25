/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What this browser remembers. Several people may use the same browser one after another, so everybody has an own
// part. The owner of Veil keeps the plain names, which is what a Veil for one person always had.

const OWN = 'veil.';
const OTHERS = 'veil.of.';
/** Who used this browser last. Without it, it was the owner. */
export const WHO = 'veil.who';

let prefix = '';
try { const id = localStorage.getItem(WHO); if (id) prefix = `${OTHERS}${id}.`; } catch { /* A private window may refuse. */ }

/** Like ``localStorage``, but only for the person who is logged in. */
export const memory = {
  /** @param {string} key */
  getItem: key => localStorage.getItem(prefix + key),
  /** @param {string} key @param {string} value */
  setItem: (key, value) => { localStorage.setItem(prefix + key, value); },
  /** @param {string} key */
  removeItem: key => { localStorage.removeItem(prefix + key); },
  /** The real name of an entry. @param {string} key */
  place: key => prefix + key,
  /** Everything of this person. @returns {Record<string, string>} */
  all: () => Object.fromEntries(Object.entries(localStorage).filter(([key]) => (prefix ? key.startsWith(prefix) : key.startsWith(OWN) && !key.startsWith(OTHERS) && key !== WHO)).map(([key, value]) => [key.slice(prefix.length), value])),
};

/** From now on, remember for this person. Return whether it was somebody else before. @param {{ id: string, owner: boolean }} person */
export function rememberFor({ id, owner }) {
  const next = owner ? '' : `${OTHERS}${id}.`;
  if (next === prefix) return false;
  prefix = next;
  try {
    sessionStorage.clear(); // Unfinished work in this window belongs to the person before.
    if (owner) localStorage.removeItem(WHO); else localStorage.setItem(WHO, id);
  } catch { /* A private window may refuse. */ }
  return true;
}

/** Forget what this browser knows about people who are not there any more. @param {string[]} ids of everybody who is */
export function forgetOthers(ids) {
  try {
    for (const key of Object.keys(localStorage)) if (key.startsWith(OTHERS) && !ids.includes(key.slice(OTHERS.length).split('.')[0])) localStorage.removeItem(key);
  } catch { /* A private window may refuse. */ }
}
