/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tools for secrets: real encryption, codes and old ciphers that only look like it, and tokens.

import { LOCALE, t } from '../../kit/i18n.js';
import { newKey } from './cipher.js';
import { copyLine, fold, optionFields } from './desk.js';
import { OPS } from './ops.js';
import { passphrase } from './password.js';

/** @typedef {import('./desk.js').Desk} Desk */
/** @typedef {import('./catalog.js').Tool} Tool */

/** What a tool is good for, before anybody relies on it. @param {import('./desk.js').Host} host @param {boolean} safe @param {string} name @param {string} text */
const verdict = ({ h, icon }, safe, name, text) => h('p', { class: `tx-verdict ${safe ? 'safe' : 'open'}` }, icon(safe ? 'shield-check' : 'shield-exclamation-point'), h('span', {}, h('strong', {}, name), ' ', text));

/** @param {Desk} desk @returns {Tool} */
export function encryptTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  /** @type {'password' | 'key'} */
  let kind = 'password';
  /** @type {import('./cipher.js').Cipher} */
  let cipher = 'aes';
  const problem = h('p', { class: 'problem', role: 'alert' });
  const made = h('div', { class: 'fill' });
  const place = h('div', { class: 'stack fill' });
  const quiet = () => fill(problem);
  const password = host.textField({ label: t('Password'), type: 'password', autocomplete: 'new-password', maxLength: 1000, on: { input: quiet } });
  const again = host.textField({ label: t('Repeat the password'), help: t('Only to encrypt. A typing mistake would lock you out.'), type: 'password', autocomplete: 'new-password', maxLength: 1000, on: { input: quiet } });
  const key = host.textField({ label: t('Key'), help: t('32 bytes as Base64 or Hex. The other side needs the same one.'), type: 'password', maxLength: 200, on: { input: quiet } });
  const seen = host.switchField({ label: t('Show what I type'), checked: false, onChange: on => { for (const { input } of [password, again, key]) /** @type {HTMLInputElement} */ (input).type = on ? 'text' : 'password'; } });
  const make = button({ label: '', icon: 'refresh-cw', onClick: () => {
    const value = kind === 'key' ? newKey() : passphrase({ words: 6, between: '-', capitals: false, digit: false }).text;
    for (const { input } of kind === 'key' ? [key] : [password, again]) input.value = value;
    fill(made, copyLine(host, kind === 'key' ? t('Your new key. Keep it in a safe place.') : t('Your new password. Keep it in a safe place.'), value));
    quiet();
  } });
  const secret = () => ({ kind, value: kind === 'key' ? key.input.value : password.input.value });
  /** @param {string} text @param {HTMLElement} field */
  const wrong = (text, field) => { fill(problem, text); host.focusElement(field); };
  /** Undo would bring the words back that were just hidden, so people hear about that. @param {boolean} open */
  const run = open => {
    quiet();
    const { value } = secret();
    if (!value) { wrong(kind === 'key' ? t('Enter a key, or make a new one.') : t('Enter a password.'), kind === 'key' ? key.input : password.input); return; }
    if (!open && kind === 'password' && value.length < 8) { wrong(t('Use at least 8 characters. Some words in a row are easy to remember and hard to guess.'), password.input); return; }
    if (!open && kind === 'password' && value !== again.input.value) { wrong(t('The two passwords are not the same.'), again.input); return; }
    const given = secret();
    void desk.change(async part => {
      try { return { text: open ? await desk.tasks.run('decrypt', part, given) : await desk.tasks.run('encrypt', part, { cipher, secret: given }) }; } catch (error) { if (error instanceof Error && error.message) fill(problem, error.message); throw error; }
    }, open ? t('Decrypted.') : t('Encrypted. Undo still brings the open text back, until you leave this page.'));
  };
  const draw = () => {
    fill(made);
    quiet();
    fill(place, kind === 'key' ? key.element : [password.element, again.element], seen.element, make, made);
    fill(make, host.icon('refresh-cw'), kind === 'key' ? t('Make a new key') : t('Make a strong password'));
  };
  draw();
  return {
    element: h('div', { class: 'stack fill' },
      verdict(host, true, t('Secure.'), t('Without the password or the key, nobody can read or change the text unnoticed, not even Veil. If you lose it, the text is lost.')),
      host.choiceField({ label: t('Protect it with'), options: [['password', t('Password')], ['key', t('Key')]], value: kind, onChange: value => { kind = value; draw(); } }),
      place, problem,
      h('div', { class: 'tx-pairs' }, button({ label: t('Encrypt'), icon: 'lock', kind: 'primary', onClick: () => run(false) }), button({ label: t('Decrypt'), icon: 'key-round', onClick: () => run(true) })),
      fold(host, t('For experts'), host.choiceField({ label: t('Method'), options: [['aes', 'AES-256-GCM'], ['chacha', 'ChaCha20-Poly1305']], value: cipher, onChange: value => { cipher = value; } }),
        h('p', { class: 'soft small' }, t('Both are strong. When decrypting, Veil sees by itself which one it was. A password becomes a key with PBKDF2, SHA-256 and 600,000 rounds, with a new salt every time.'))),
      h('p', { class: 'soft small' }, t('Everything happens on this device. Veil neither keeps nor sends your text, your password or your key. Send the password separately from the text.'))),
    update: () => {},
    stop: () => { for (const { input } of [password, again, key]) input.value = ''; draw(); }, // Whoever comes back does not find it.
  };
}

/** @type {[string, string, string][]} */
const PAIRS = [['Base64', 'base64', 'from-base64'], ['Base32', 'base32', 'from-base32'], ['Base58', 'base58', 'from-base58'], ['Hex', 'hex', 'from-hex'], [t('Binary'), 'binary', 'from-binary'], [t('Web address'), 'address', 'from-address'], [t('Morse code'), 'morse', 'from-morse']];

/** @param {Desk} desk @returns {Tool} */
export function codesTool(desk) {
  const { host } = desk;
  const { h, button } = host;
  let back = false;
  /** @param {string} id @param {() => Record<string, import('./ops.js').Option>} [values] */
  const run = (id, values) => { void desk.change(part => desk.tasks.run('apply', part, [{ do: id, with: values?.() }]), t`Done: ${OPS[id].name}.`); };
  /** @param {string} id */
  const more = id => {
    const { elements, values } = optionFields(host, id);
    return fold(host, OPS[id].name, ...elements, h('div', {}, button({ label: t('Do it'), about: OPS[id].name, kind: 'primary', onClick: () => run(id, values) })));
  };
  return {
    element: h('div', { class: 'stack fill' },
      verdict(host, false, t('Not for secrets.'), t('These are other ways to write a text, or ciphers from old times. Anyone can turn them back.')),
      host.choiceField({ label: t('Encodings'), options: [['there', t('Encode')], ['back', t('Decode')]], value: 'there', onChange: value => { back = value === 'back'; } }),
      h('div', { class: 'tx-pairs' }, PAIRS.map(([name, there, from]) => button({ label: name, onClick: () => run(back ? from : there) }))),
      h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Old ciphers')), h('div', { class: 'tx-pairs' }, ['rot13', 'atbash'].map(id => button({ label: OPS[id].name, onClick: () => run(id) }))),
        h('p', { class: 'soft small' }, t('These two undo themselves when you press them again.')), h('div', { class: 'fill' }, ['caesar', 'vigenere', 'xor'].map(more)))),
    update: () => {},
  };
}

/** @param {number} time */
const when = time => new Date(time).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });

/** @param {Desk} desk @returns {Tool} */
export function tokenTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const status = h('p', { role: 'status' });
  const place = h('div', { class: 'stack fill' });
  /** @param {string} name @param {string} text */
  const part = (name, text) => h('section', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h3', {}, name), button({ label: t('Copy'), about: name, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void host.copyText(text); } })), h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': name }, text));
  const read = async (quiet = false) => {
    status.className = '';
    fill(status);
    try {
      const { head, body, method, signed, dates } = await desk.tasks.run('token', desk.part());
      const now = Date.now();
      const facts = dates.map(([name, time]) => /** @type {[string, string]} */ ([{ iat: t('Made'), nbf: t('Valid from') }[name] || (time < now ? t('No longer valid since') : t('Valid until')), when(time)]));
      fill(place, h('dl', { class: 'tx-groups' }, [/** @type {[string, string]} */ ([t('Signed with'), signed ? method || t('Unknown') : t('Nothing. Anyone could have written it.')]), ...facts].map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value)))), part(t('Content'), body), part(t('Head'), head));
    } catch (error) { if (quiet) return; fill(place); status.className = 'problem'; fill(status, host.explain(error)); }
  };
  void read(true);
  return {
    element: h('div', { class: 'stack fill' }, verdict(host, false, t('Only a look inside.'), t('Veil does not check whether the token is genuine. Treat a token like a password: whoever has it may be able to use it.')), h('div', {}, button({ label: t('Take it from the text'), icon: 'scan-text', onClick: () => { void read(); } })), status, place),
    update: () => {}, stop: () => { fill(place); fill(status); },
  };
}
