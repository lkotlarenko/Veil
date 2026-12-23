/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// First setup, login, and joining with a code. Nothing else is visible until then.

import { apiWithoutLogin, setCsrf } from '../kit/api.js';
import { showModal } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { textField } from '../kit/form.js';

/** @typedef {{ text: string, submit: string, fields: ReturnType<typeof textField>[], run: () => Promise<any>, extra?: { label: string, run: () => void }[] }} Step */

/** Take one-time codes out of the address, so that they stay in no history. */
function takeCodes() {
  const values = new URLSearchParams(location.hash.slice(1));
  const codes = { setup: values.get('setup') || '', reset: values.get('reset') || '', pair: values.get('pair') || '' };
  if (codes.setup || codes.reset || codes.pair) history.replaceState(null, '', location.pathname);
  return codes;
}
let codes = takeCodes();

/** @type {Promise<void> | null} */
let running = null;

// This page only chooses which question to show. Whether somebody may log in is decided by Veil alone, for every request.

/** Return once somebody is logged in. */
export function ensureSession() {
  running ||= start().finally(() => { running = null; });
  return running;
}

async function start() {
  const info = await apiWithoutLogin('/api/session');
  setCsrf(info.csrf);
  if (info.authenticated && !codes.reset) return;
  const card = h('form', { class: 'login-card', noValidate: true });
  const dialog = h('dialog', { class: 'login', 'aria-label': 'Log in', data: { locked: '' } }, card);
  const reply = await new Promise(resolve => {
    /** @param {string} title @param {Step} step */
    const show = (title, step) => draw(card, title, step, resolve);
    if (codes.reset) show('Choose a new password', askNewPassword('/api/password/reset', codes.reset));
    else if (info.setup_required) {
      if (info.setup_in_browser && !codes.setup) show('Welcome to Veil', askToOpen('/api/setup/link', 'To set up Veil, open the setup page on the computer where Veil is running.', 'Open setup page'));
      else show('Welcome to Veil', askNewPassword('/api/setup', codes.setup));
    } else if (codes.pair) show('Connect to Veil', askForName(show, info.can_reset));
    else show('Log in to Veil', askPassword(show, info.can_reset));
    void showModal(dialog, { dismissible: false });
  });
  codes = { setup: '', reset: '', pair: '' };
  setCsrf(reply.csrf);
  dialog.close();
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
  const submit = button({ label: step.submit, type: 'submit', kind: 'primary', first: !step.fields.length });
  fill(card, h('img', { class: 'logo', src: '/favicon.svg', alt: '' }), h('h1', { tabIndex: -1 }, title), text,
    step.fields.map(field => field.element), problem, submit,
    (step.extra || []).map(item => button({ label: item.label, kind: 'quiet', onClick: async () => {
      try { await item.run(); } catch (error) { fill(problem, explain(error)); }
    } })));
  card.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    fill(problem);
    try {
      const reply = await step.run();
      if (reply.csrf) done(reply);
      else if (reply.note) fill(text, reply.note);
    } catch (error) {
      fill(problem, explain(error));
      step.fields[0]?.input.select();
    } finally { submit.disabled = false; }
  };
  /** @type {HTMLElement | null} */ (card.querySelector('[data-first]'))?.focus();
}

/**
 * @param {string} path
 * @param {string} code from the address, or empty if it has to be typed
 * @returns {Step}
 */
function askNewPassword(path, code) {
  const typed = textField({ label: 'Code', help: 'It is shown in the window where Veil is running.', first: !code });
  const password = textField({ label: 'Password', type: 'password', autocomplete: 'new-password', help: 'At least 8 characters.', first: !!code });
  const repeat = textField({ label: 'Repeat the password', type: 'password', autocomplete: 'new-password' });
  return {
    text: 'Choose a password. You need it to open Veil in a browser.', submit: 'Save password',
    fields: code ? [password, repeat] : [typed, password, repeat],
    run: async () => {
      if (password.input.value !== repeat.input.value) throw new Error('The two passwords are different.');
      return apiWithoutLogin(path, { code: code || typed.input.value, password: password.input.value });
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

/**
 * @param {(title: string, step: Step) => void} show
 * @param {boolean} canReset
 * @returns {Step}
 */
function askPassword(show, canReset) {
  const password = textField({ label: 'Password', type: 'password', autocomplete: 'current-password', first: true });
  const extra = [{ label: 'Use a code instead', run: () => show('Connect with a code', joinWithCode(show, canReset)) }];
  if (canReset) {
    extra.push({ label: 'Forgot your password?', run: () => show('Forgot your password?', {
      ...askToOpen('/api/password/reset/link', 'Veil can open a page on this computer where you choose a new one. All other devices are logged out then.', 'Choose a new password'),
      extra: [{ label: 'Back', run: () => show('Log in to Veil', askPassword(show, canReset)) }],
    }) });
  }
  return {
    text: 'Enter the password you chose for Veil.', submit: 'Log in', fields: [password], extra,
    run: () => apiWithoutLogin('/api/login', { password: password.input.value }),
  };
}

/**
 * @param {(title: string, step: Step) => void} show
 * @param {boolean} canReset
 * @returns {Step}
 */
function joinWithCode(show, canReset) {
  const code = textField({ label: 'Six-digit code', inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 7, first: true });
  return {
    text: 'On a device that is already logged in, choose “Connect a phone”. Then enter the code shown there.', submit: 'Connect', fields: [code],
    extra: [{ label: 'Use the password', run: () => show('Log in to Veil', askPassword(show, canReset)) }],
    run: () => apiWithoutLogin('/api/pair', { code: code.input.value }),
  };
}

/**
 * @param {(title: string, step: Step) => void} show
 * @param {boolean} canReset
 * @returns {Step}
 */
function askForName(show, canReset) {
  return {
    text: 'This device will be able to use Veil until you log it out.', submit: 'Connect this device', fields: [],
    extra: [{ label: 'Use the password', run: () => show('Log in to Veil', askPassword(show, canReset)) }],
    run: () => apiWithoutLogin('/api/pair', { code: codes.pair }),
  };
}
