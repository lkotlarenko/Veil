/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// First setup, login, and joining with a code. Nothing else is visible until then.

import { apiWithoutLogin } from '../kit/api.js';
import { showModal, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { chosenLanguage, LANGUAGE, many, speak, t } from '../kit/i18n.js';
import { WHO } from '../kit/memory.js';
import { setPrefs } from '../kit/prefs.js';
import { PRESETS } from '../kit/theme.js';
import { colourField } from '../components/when-fields.js';
import { newPassword } from './new-password.js';
import { avatar } from './person.js';
import { tile } from './theme-tile.js';

/** @typedef {import('./settings-addons.js').Person & { waiting: boolean }} Person ``waiting`` people have no password yet. */
/**
 * @typedef {{ text: string, submit?: string, fields: { element: HTMLElement, input?: HTMLInputElement | HTMLTextAreaElement }[], run?: () => Promise<any>, extra?: { label: string, run: () => void }[], person?: Person, next?: () => void, part?: [number, number] }} Step
 * ``next`` leads to another step without asking Veil. ``part`` is the number of this step and of all. Without ``submit``, the fields are what people press. ``person`` is who logs in, if there are several.
 */
/** @typedef {{ show: (title: string, step: Step) => void, canReset: boolean, people: Person[] }} Door ``people`` is empty as long as there is only the owner. */

/** @typedef {{ setup: string, reset: string, pair: string, join: string }} Codes one-time codes from the address */

/** Who used this page before somebody had to log in again. */
let here = '';

/**
 * Ask until somebody is logged in. The dialog stays until ``close``.
 * @param {any} info what Veil said about this session @param {Codes} codes @param {string} before
 * @returns {Promise<{ csrf: string, profile: import('./settings-addons.js').Person, language: string, close: () => void }>}
 */
export async function logIn(info, codes, before) {
  here = before;
  const card = h('form', { class: 'login-card', noValidate: true });
  const dialog = h('dialog', { class: 'login', 'aria-label': t('Log in'), data: { locked: '' } }, h('div', { class: 'login-inside' }, card, languageMenu(info.languages, codes)));
  const reply = await new Promise(resolve => {
    /** @param {string} title @param {Step} step */
    const show = (title, step) => draw(card, title, step, resolve);
    /** @type {Door} */
    const door = { show, canReset: info.can_reset, people: info.profiles };
    if (codes.reset) show(t('Choose a new password'), askNewPassword('/api/password/reset', codes.reset));
    else if (info.setup_required) {
      if (info.setup_in_browser && !codes.setup) show(t('Welcome to Veil'), askToOpen('/api/setup/link', t('To set up Veil, open the setup page on the computer where Veil is running.'), t('Open setup page')));
      else show(t('Welcome to Veil'), chooseLook(door, codes.setup));
    } else if (codes.join) {
      const [id, code = ''] = codes.join.split('.');
      const person = door.people.find(item => item.id === id);
      show(person ? t`Hello, ${person.name}` : t('Welcome to Veil'), join(door, id, code, person));
    } else if (codes.pair) show(t('Connect to Veil'), askForName(door, codes.pair));
    else begin(door);
    void showModal(dialog, { dismissible: false });
  });
  return { csrf: reply.csrf, profile: reply.profile, language: reply.language, close: () => {
    dialog.close();
    // Somebody else may have tried. Whoever just mistyped it a few times knows about it.
    if (reply.wrong_before > 3) toast(many(reply.wrong_before, 'Somebody typed a wrong password {n} time since your last visit. The settings under “Privacy & Security” show when and where.', 'Somebody typed a wrong password {n} times since your last visit. The settings under “Privacy & Security” show when and where.'));
  } };
}

/**
 * Everybody can read the page for logging in. The names of the languages are never translated.
 * @param {Record<string, string>} languages @param {Codes} codes which are no longer in the address
 */
function languageMenu(languages, codes) {
  const select = h('select', { class: 'input', 'aria-label': t('Language'), on: { change: () => {
    const code = Object.entries(codes).find(([, value]) => value);
    if (code) history.replaceState(null, '', `${location.pathname}#${code[0]}=${code[1]}`);
    speak(select.value);
  } } }, Object.entries(languages).map(([id, name]) => h('option', { value: id, lang: id }, name)));
  select.value = LANGUAGE;
  return h('div', { class: 'login-language' }, icon('languages'), select);
}

/** Ask for the password, or first for the person. @param {Door} door */
function begin(door) {
  if (door.people.length) door.show(t('Who is using Veil?'), choosePerson(door));
  else door.show(t('Log in to Veil'), askPassword(door));
}

/** @param {Door} door @returns {Step} */
function choosePerson(door) {
  let last = here;
  try { last ||= localStorage.getItem(WHO) || ''; } catch { /* Then the first one is selected. */ }
  const first = door.people.find(person => person.id === last) || door.people[0];
  const list = h('ul', { class: 'people', 'aria-label': t('People who use this Veil') }, door.people.map(person => h('li', {},
    h('button', { type: 'button', class: 'person-card', data: person === first ? { first: '' } : {}, on: { click: () => enter(door, person) } }, avatar(person), h('span', { class: 'cut' }, person.name)))));
  return { text: t('Everybody has their own password and their own things in Veil.'), fields: [{ element: list }],
    extra: [{ label: t('Use a code from another device'), run: () => door.show(t('Connect with a code'), joinWithCode(door)) }] };
}

/** @param {Door} door @param {Person} person */
function enter(door, person) {
  if (person.waiting) door.show(t`Hello, ${person.name}`, join(door, person.id, '', person));
  else door.show(t`Hello, ${person.name}`, askPassword(door, person));
}

/** Choose the first password, or a new one, with a code from the owner. @param {Door} door @param {string} profile @param {string} code @param {Person} [person] @returns {Step} */
function join(door, profile, code, person) {
  const step = askNewPassword('/api/join', code, { profile });
  return { ...step, person, text: code ? t('Choose a password that only you know. You need it to open Veil.') : t('Choose a password that only you know. The owner of this Veil gives you the code for it.'),
    extra: door.people.length ? [{ label: t('Somebody else'), run: () => begin(door) }] : [] };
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
  const [part, parts] = step.part || [0, 0];
  fill(card, step.person ? avatar(step.person) : h('img', { class: 'logo', src: '/favicon.svg', alt: '' }), h('h1', { tabIndex: -1 }, title), text,
    // Password managers need the name to tell people apart.
    step.person && h('input', { type: 'text', name: 'username', autocomplete: 'username', value: step.person.name, readOnly: true, hidden: true }),
    step.fields.map(field => field.element), problem, submit, parts > 0 && h('p', { class: 'soft small login-part' }, t`Step ${part} of ${parts}`),
    (step.extra || []).map(item => button({ label: item.label, kind: 'quiet', onClick: async () => {
      try { await item.run(); } catch (error) { fill(problem, explain(error)); }
    } })));
  card.onsubmit = async event => {
    event.preventDefault();
    if (step.next) { step.next(); return; }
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

/** The first step of all: the look. The language is chosen below. @param {Door} door @param {string} code @returns {Step} */
function chooseLook(door, code) {
  const looks = /** @type {const} */ (['light', 'dark', 'midnight', 'paper', 'lavender']);
  const tiles = h('div', { class: 'theme-bases', role: 'group', 'aria-label': t('Theme') }, tile('system', t('Like this device'), [PRESETS.light, PRESETS.dark]), looks.map(key => tile(key, PRESETS[key].name, [PRESETS[key]])));
  tiles.addEventListener('click', event => {
    const chosen = /** @type {HTMLElement} */ (event.target).closest('button');
    if (!chosen) return;
    setPrefs({ theme: chosen.dataset.theme || 'system', look: null });
    for (const other of tiles.children) other.setAttribute('aria-pressed', String(other === chosen));
  });
  tiles.querySelector('button')?.setAttribute('data-first', '');
  return { text: t('Your own toolbox, on your own computer. First choose how it should look. You can change everything later.'), submit: t('Next'), fields: [{ element: tiles }], part: [1, 2],
    next: () => door.show(t('Who are you?'), aboutOwner(door, code)) };
}

/** @param {Door} door @param {string} code @returns {Step} */
function aboutOwner(door, code) {
  const face = h('span', { class: 'login-face' });
  const name = textField({ label: t('Your name'), maxLength: 40, first: true, autocomplete: 'name' });
  const draw = () => fill(face, avatar({ name: name.input.value.trim() || '?', colour: colour.read() }));
  const colour = colourField({ label: t('Your colour'), value: 'teal', onChange: () => draw() });
  name.input.addEventListener('input', draw);
  draw();
  const step = askNewPassword('/api/setup', code, {}, () => ({ name: name.input.value.trim(), colour: colour.read() }));
  return { ...step, text: t('Your name is only for this Veil. The password opens it in every browser, so choose one that only you know.'), submit: t('Finish'), part: [2, 2],
    fields: [{ element: h('div', { class: 'login-about' }, face, name.element), input: name.input }, colour, ...step.fields], extra: [{ label: t('Back'), run: () => door.show(t('Welcome to Veil'), chooseLook(door, code)) }] };
}

/**
 * @param {string} path
 * @param {string} code from the address, or empty if it has to be typed
 * @param {{ profile?: string }} [about] for somebody who is not the owner
 * @param {() => Record<string, string>} [more] what else to send
 * @returns {Step}
 */
function askNewPassword(path, code, about = {}, more = () => ({})) {
  const typed = textField({ label: t('Code'), help: about.profile ? t('It looks like ABCDE-FGHJK and works once.') : t('It is shown in the window where Veil is running.'), first: !code && path !== '/api/setup', autocomplete: 'off', autocapitalize: about.profile ? 'characters' : 'off', spellcheck: false });
  const password = newPassword({ first: !!code && path !== '/api/setup' });
  return {
    text: t('Choose a password. You need it to open Veil in a browser.'), submit: t('Save password'),
    fields: [...(code ? [] : [typed]), { element: password.elements[0], input: password.input }, { element: password.elements[1] }],
    run: async () => apiWithoutLogin(path, { ...about, ...more(), password: password.read(), code: code || typed.input.value, language: chosenLanguage() }),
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
      return { note: t('The page has opened in a new tab. You can close this one.') };
    },
  };
}

/** @param {Door} door @param {Person} [person] @returns {Step} */
function askPassword(door, person) {
  const { show, canReset } = door;
  const password = textField({ label: t('Password'), type: 'password', autocomplete: 'current-password', first: true });
  const again = { label: t('Back'), run: () => (person ? enter(door, person) : begin(door)) };
  const extra = person ? [{ label: t('Somebody else'), run: () => begin(door) }] : [{ label: t('Use a code instead'), run: () => show(t('Connect with a code'), joinWithCode(door)) }];
  if (person && !person.owner) {
    extra.push({ label: t('Forgot your password?'), run: () => show(t('Forgot your password?'), {
      ...join(door, person.id, '', person), text: t('Ask the owner of this Veil for a new code. It is in the settings, under “Users”. Then choose a new password here.'), extra: [again],
    }) });
  } else if (canReset) {
    extra.push({ label: t('Forgot your password?'), run: () => show(t('Forgot your password?'), {
      ...askToOpen('/api/password/reset/link', t('Veil can open a page on this computer where you choose a new one. All your other devices are logged out then.'), t('Choose a new password')),
      extra: [again],
    }) });
  }
  return {
    text: person ? t('Enter your password.') : t('Enter the password you chose for Veil.'), submit: t('Log in'), fields: [password], extra, person,
    run: () => apiWithoutLogin('/api/login', { password: password.input.value, ...(person ? { profile: person.id } : {}) }),
  };
}

/** @param {Door} door @returns {Step} */
function joinWithCode(door) {
  const code = textField({ label: t('Six-digit code'), inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 7, first: true });
  return {
    text: t('On a device that is already logged in, choose “Connect a phone”. Then enter the code shown there.'), submit: t('Connect'), fields: [code],
    extra: [{ label: t('Use the password'), run: () => begin(door) }],
    run: () => apiWithoutLogin('/api/pair', { code: code.input.value }),
  };
}

/** @param {Door} door @param {string} code from the address @returns {Step} */
function askForName(door, code) {
  return {
    text: t('This device will be able to use Veil until you log it out.'), submit: t('Connect this device'), fields: [],
    extra: [{ label: t('Use the password'), run: () => begin(door) }],
    run: () => apiWithoutLogin('/api/pair', { code }),
  };
}
