/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// First setup, login, and joining with a code. Nothing else is visible until then.

import { apiWithoutLogin, setCsrf } from '../kit/api.js';
import { showModal } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { rememberFor, WHO } from '../kit/memory.js';
import { reloadPrefs } from '../kit/prefs.js';
import { avatar } from './person.js';

/** @typedef {import('./settings-addons.js').Person & { waiting: boolean }} Person ``waiting`` people have no password yet. */
/**
 * @typedef {{ text: string, submit?: string, fields: { element: HTMLElement, input?: HTMLInputElement | HTMLTextAreaElement }[], run?: () => Promise<any>, extra?: { label: string, run: () => void }[], person?: Person }} Step
 * Without ``submit``, the fields are what people press. ``person`` is who logs in, if there are several.
 */
/** @typedef {{ show: (title: string, step: Step) => void, canReset: boolean, people: Person[] }} Door ``people`` is empty as long as there is only the owner. */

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

/** Return once somebody is logged in. */
export function ensureSession() {
  running ||= start().finally(() => { running = null; });
  return running;
}

async function start() {
  const info = await apiWithoutLogin('/api/session');
  setCsrf(info.csrf);
  if (info.authenticated && !codes.reset && !codes.join) { await welcome(info.profile); return; }
  const card = h('form', { class: 'login-card', noValidate: true });
  const dialog = h('dialog', { class: 'login', 'aria-label': 'Log in', data: { locked: '' } }, card);
  const reply = await new Promise(resolve => {
    /** @param {string} title @param {Step} step */
    const show = (title, step) => draw(card, title, step, resolve);
    /** @type {Door} */
    const door = { show, canReset: info.can_reset, people: info.profiles };
    if (codes.reset) show('Choose a new password', askNewPassword('/api/password/reset', codes.reset));
    else if (info.setup_required) {
      if (info.setup_in_browser && !codes.setup) show('Welcome to Veil', askToOpen('/api/setup/link', 'To set up Veil, open the setup page on the computer where Veil is running.', 'Open setup page'));
      else show('Welcome to Veil', askNewPassword('/api/setup', codes.setup));
    } else if (codes.join) {
      const [id, code = ''] = codes.join.split('.');
      const person = door.people.find(item => item.id === id);
      show(person ? `Hello, ${person.name}` : 'Welcome to Veil', join(door, id, code, person));
    } else if (codes.pair) show('Connect to Veil', askForName(door));
    else begin(door);
    void showModal(dialog, { dismissible: false });
  });
  codes = { setup: '', reset: '', pair: '', join: '' };
  setCsrf(reply.csrf);
  await welcome(reply.profile);
  dialog.close();
}

/** Ask for the password, or first for the person. @param {Door} door */
function begin(door) {
  if (door.people.length) door.show('Who is using Veil?', choosePerson(door));
  else door.show('Log in to Veil', askPassword(door));
}

/** @param {Door} door @returns {Step} */
function choosePerson(door) {
  let last = here;
  try { last ||= localStorage.getItem(WHO) || ''; } catch { /* Then the first one is selected. */ }
  const first = door.people.find(person => person.id === last) || door.people[0];
  const list = h('ul', { class: 'people', 'aria-label': 'People who use this Veil' }, door.people.map(person => h('li', {},
    h('button', { type: 'button', class: 'person-card', data: person === first ? { first: '' } : {}, on: { click: () => enter(door, person) } }, avatar(person), h('span', { class: 'cut' }, person.name)))));
  return { text: 'Everybody has an own password and own things in Veil.', fields: [{ element: list }],
    extra: [{ label: 'Use a code from another device', run: () => door.show('Connect with a code', joinWithCode(door)) }] };
}

/** @param {Door} door @param {Person} person */
function enter(door, person) {
  if (person.waiting) door.show(`Hello, ${person.name}`, join(door, person.id, '', person));
  else door.show(`Hello, ${person.name}`, askPassword(door, person));
}

/** Choose the first password, or a new one, with a code from the owner. @param {Door} door @param {string} profile @param {string} code @param {Person} [person] @returns {Step} */
function join(door, profile, code, person) {
  const step = askNewPassword('/api/join', code, { profile });
  return { ...step, person, text: code ? 'Choose a password that only you know. You need it to open Veil.' : 'Choose a password that only you know. The owner of this Veil gives you the code for it.',
    extra: door.people.length ? [{ label: 'Somebody else', run: () => begin(door) }] : [] };
}

/**
 * @param {HTMLFormElement} card
 * @param {string} title
 * @param {Step} step
 * @param {(reply: any) => void} done
 */
function draw(card, title, step, done) {
  const text = h('p', { class: 'soft', role: 'status' }, step.text);
  const problem = h('p', { class: 'problem', role: 'alert' });
  const submit = button({ label: step.submit || '', type: 'submit', kind: 'primary', first: !step.fields.length });
  submit.hidden = !step.submit;
  fill(card, step.person ? avatar(step.person) : h('img', { class: 'logo', src: '/favicon.svg', alt: '' }), h('h1', { tabIndex: -1 }, title), text,
    // Password managers need the name to tell people apart.
    step.person && h('input', { type: 'text', name: 'username', autocomplete: 'username', value: step.person.name, readOnly: true, hidden: true }),
    step.fields.map(field => field.element), problem, submit,
    (step.extra || []).map(item => button({ label: item.label, kind: 'quiet', onClick: async () => {
      try { await item.run(); } catch (error) { fill(problem, explain(error)); }
    } })));
  card.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled || !step.run) return;
    submit.disabled = true;
    fill(problem);
    try {
      const reply = await step.run();
      if (reply.csrf) done(reply);
      else if (reply.note) fill(text, reply.note);
    } catch (error) {
      fill(problem, explain(error));
      step.fields[0]?.input?.select();
    } finally { submit.disabled = false; }
  };
  /** @type {HTMLElement | null} */ (card.querySelector('[data-first]'))?.focus();
}

/**
 * @param {string} path
 * @param {string} code from the address, or empty if it has to be typed
 * @param {{ profile?: string }} [about] for a member of the household
 * @returns {Step}
 */
function askNewPassword(path, code, about = {}) {
  const typed = textField({ label: 'Code', help: about.profile ? 'It looks like ABCDE-FGHJK and works once.' : 'It is shown in the window where Veil is running.', first: !code, autocomplete: 'off', autocapitalize: about.profile ? 'characters' : 'off', spellcheck: false });
  const password = textField({ label: 'Password', type: 'password', autocomplete: 'new-password', help: 'At least 8 characters.', first: !!code });
  const repeat = textField({ label: 'Repeat the password', type: 'password', autocomplete: 'new-password' });
  return {
    text: 'Choose a password. You need it to open Veil in a browser.', submit: 'Save password',
    fields: code ? [password, repeat] : [typed, password, repeat],
    run: async () => {
      if (password.input.value !== repeat.input.value) throw new Error('The two passwords are different.');
      return apiWithoutLogin(path, { ...about, code: code || typed.input.value, password: password.input.value });
    },
  };
}

/**
 * Only somebody at the computer may continue, so Veil opens a page there.
 * @param {string} path
 * @param {string} text
 * @param {string} submit
 * @returns {Step}
 */
function askToOpen(path, text, submit) {
  return {
    text, submit, fields: [],
    run: async () => {
      await apiWithoutLogin(path, {});
      return { note: 'The page has opened in a new tab. You can close this one.' };
    },
  };
}

/** @param {Door} door @param {Person} [person] @returns {Step} */
function askPassword(door, person) {
  const { show, canReset } = door;
  const password = textField({ label: 'Password', type: 'password', autocomplete: 'current-password', first: true });
  const again = { label: 'Back', run: () => (person ? enter(door, person) : begin(door)) };
  const extra = person ? [{ label: 'Somebody else', run: () => begin(door) }] : [{ label: 'Use a code instead', run: () => show('Connect with a code', joinWithCode(door)) }];
  if (person && !person.owner) {
    extra.push({ label: 'Forgot your password?', run: () => show('Forgot your password?', {
      ...join(door, person.id, '', person), text: 'Ask the owner of this Veil for a new code. It is in the settings, under “Household”. Then choose a new password here.', extra: [again],
    }) });
  } else if (canReset) {
    extra.push({ label: 'Forgot your password?', run: () => show('Forgot your password?', {
      ...askToOpen('/api/password/reset/link', 'Veil can open a page on this computer where you choose a new one. All your other devices are logged out then.', 'Choose a new password'),
      extra: [again],
    }) });
  }
  return {
    text: person ? 'Enter your password.' : 'Enter the password you chose for Veil.', submit: 'Log in', fields: [password], extra, person,
    run: () => apiWithoutLogin('/api/login', { password: password.input.value, ...(person ? { profile: person.id } : {}) }),
  };
}

/** @param {Door} door @returns {Step} */
function joinWithCode(door) {
  const code = textField({ label: 'Six-digit code', inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 7, first: true });
  return {
    text: 'On a device that is already logged in, choose “Connect a phone”. Then enter the code shown there.', submit: 'Connect', fields: [code],
    extra: [{ label: 'Use the password', run: () => begin(door) }],
    run: () => apiWithoutLogin('/api/pair', { code: code.input.value }),
  };
}

/** @param {Door} door @returns {Step} */
function askForName(door) {
  return {
    text: 'This device will be able to use Veil until you log it out.', submit: 'Connect this device', fields: [],
    extra: [{ label: 'Use the password', run: () => begin(door) }],
    run: () => apiWithoutLogin('/api/pair', { code: codes.pair }),
  };
}
