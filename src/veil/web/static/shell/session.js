/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who uses this page. If nobody is logged in, the questions for that are loaded.

import { apiWithoutLogin, setCsrf } from '../kit/api.js';
import { rememberFor, WHO } from '../kit/memory.js';
import { reloadPrefs } from '../kit/prefs.js';
import { learn, speak } from '../kit/i18n.js';

/** Take one-time codes out of the address, so that they stay in no history. */
function takeCodes() {
  const values = new URLSearchParams(location.hash.slice(1));
  const codes = { setup: values.get('setup') || '', reset: values.get('reset') || '', pair: values.get('pair') || '', join: values.get('join') || '' };
  if (codes.setup || codes.reset || codes.pair || codes.join) history.replaceState(null, '', location.pathname);
  return codes;
}
let codes = takeCodes();

/** @type {Promise<void> | null} */
let running = null;

// This page only chooses which question to show. Whether somebody may log in is decided by Veil alone, for every request.

/** Who has used this page since it was loaded. */
let here = '';
// Somebody else logged in with another window of this browser.
addEventListener('storage', event => { if (event.key === WHO) location.reload(); });

/** The page belongs to whoever is logged in now. What it still shows of somebody else goes away. @param {import('./settings-addons.js').Person} person @returns {Promise<void>} */
function welcome(person) {
  const other = rememberFor(person);
  if (here && here !== person.id) { location.reload(); return new Promise(() => {}); } // Nothing that somebody else began goes on.
  here = person.id;
  if (other) reloadPrefs();
  return Promise.resolve();
}

/** Go on in the language that this person has chosen. @param {string} language @returns {Promise<void>} */
const inOwnLanguage = language => (speak(language) ? new Promise(() => {}) : Promise.resolve());

/** Return once somebody is logged in. */
export function ensureSession() {
  running ||= start().finally(() => { running = null; });
  return running;
}

async function start() {
  const info = await apiWithoutLogin('/api/session');
  setCsrf(info.csrf);
  if (info.authenticated && !codes.reset && !codes.join) { await inOwnLanguage(info.language); await welcome(info.profile); return; }
  await learn('shell');
  const reply = await (await import('./login.js')).logIn(info, codes, here);
  // Whoever has just chosen a password sees what to do first.
  if (codes.setup || codes.join) history.replaceState(null, '', '#/welcome');
  codes = { setup: '', reset: '', pair: '', join: '' };
  setCsrf(reply.csrf);
  await inOwnLanguage(reply.language);
  await welcome(reply.profile);
  reply.close();
}
