/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Checksums, IDs and passwords.

import { copyLine } from './desk.js';
import { MOST_IDS, uuid4, uuid7 } from './ids.js';
import { passphrase, password, strengthOf } from './password.js';
import { some } from './sections.js';

/** @typedef {import('./desk.js').Desk} Desk */
/** @typedef {import('./catalog.js').Tool} Tool */

/** @param {Desk} desk @returns {Tool} */
export function checksumTool(desk) {
  const { host } = desk;
  const { h, fill } = host;
  const list = h('div', { class: 'stack stack-tight fill' });
  const status = h('p', { role: 'status' });
  /** @type {[string, string][]} */
  let all = [];
  let request = 0;
  const compare = () => {
    const wanted = known.input.value.toLowerCase().replace(/[^0-9a-f]/g, '');
    const same = all.find(([, value]) => value === wanted);
    status.className = wanted && !same ? 'problem' : '';
    fill(status, !wanted ? '' : same ? `It is the same: ${same[0]}.` : 'It is not the same. Look for a missing line break or space at the end.');
  };
  const known = host.textField({ label: 'Compare with', help: 'Paste a checksum that somebody gave you.', maxLength: 500, on: { input: compare } });
  const run = async () => {
    const mine = request += 1;
    try {
      const found = await desk.tasks.run('checksums', desk.text());
      if (mine !== request) return;
      all = found.all;
      fill(list, all.map(([name, value]) => copyLine(host, name, value)));
      compare();
    } catch (error) { desk.tell(error); }
  };
  void run();
  return {
    element: h('div', { class: 'stack fill' }, list, known.element, status, h('p', { class: 'soft small' }, 'These are of your text as it is here, with simple line breaks. MD5, SHA-1 and CRC32 only show accidents. For everything that matters, use SHA-256.')),
    update: () => { void run(); }, stop: () => { request += 1; },
  };
}

/** @param {Desk} desk @returns {Tool} */
export function idTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let kind = '4';
  /** @type {string[]} */
  let made = [];
  const count = host.textField({ label: 'How many', type: 'number', min: 1, max: MOST_IDS, value: 1, steps: true, inputMode: 'numeric' });
  const list = h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': 'New IDs' });
  const make = () => {
    const many = Math.min(MOST_IDS, Math.max(1, Math.round(Number(count.input.value)) || 1));
    count.input.value = String(many);
    made = (kind === '4' ? uuid4 : uuid7)(many);
    fill(list, made.join('\n'));
  };
  make();
  return {
    element: h('div', { class: 'stack fill' }, host.choiceField({ label: 'Kind', options: [['4', 'Only chance (v4)'], ['7', 'In order of time (v7)']], value: kind, onChange: value => { kind = value; make(); } }), count.element,
      h('div', {}, button({ label: 'Make new ones', icon: 'refresh-cw', kind: 'primary', onClick: make })), list,
      h('div', { class: 'tx-pairs' }, button({ label: 'Copy all', icon: 'copy', onClick: () => { void host.copyText(made.join('\n')); } }), button({ label: 'Put into the text', icon: 'corner-down-left', onClick: () => desk.insert(made.join('\n'), `${some(made.length, 'ID', 'IDs')} put into your text.`) })),
      h('p', { class: 'soft small' }, 'Take v7 for things that are sorted by age, such as rows in a database. It shows when it was made.')),
    update: () => {},
  };
}

const SIZES = /** @type {[number, string][]} */ ([[30, 'a billion'], [40, 'a trillion'], [60, 'a billion billion'], [80, 'a trillion trillion']]);
/** How hard it is to guess, in words that people know. @param {number} bits */
export const chances = bits => { const size = SIZES.filter(([least]) => bits >= least).pop(); return `${size ? `somebody would have to try more than ${size[1]} of them` : 'a computer finds it quickly'} (${Math.floor(bits)} bits).`; };

/** @param {Desk} desk @returns {Tool} */
export function passwordTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let kind = 'signs';
  let length = 20;
  let words = 6;
  let made = '';
  const shown = h('output', { class: 'tx-secret private' });
  const strength = h('p', { class: 'tx-strength', role: 'status' });
  const bar = h('progress', { class: 'progress', max: 4, value: 0, 'aria-label': 'Strength' });
  const make = () => {
    const { text, bits } = kind === 'signs'
      ? password({ length, small: small.input.checked, large: large.input.checked, digits: digits.input.checked, signs: signs.input.checked, clear: clear.input.checked })
      : passphrase({ words, between: between.input.value, capitals: capitals.input.checked, digit: digit.input.checked });
    made = text;
    const { level, name } = strengthOf(bits);
    fill(shown, text || 'Choose at least one kind of sign.');
    fill(strength, text && `${name}: ${chances(bits)}`);
    bar.value = text ? level : 0;
    copy.disabled = !text;
  };
  /** @param {string} label @param {boolean} checked @param {string} [help] */
  const choice = (label, checked, help) => host.switchField({ label, help, checked, onChange: make });
  const [small, large, digits, signs, clear] = [choice('Small letters', true), choice('Capital letters', true), choice('Numbers', true), choice('Signs such as ! and %', true), choice('Easy to tell apart', false, 'Without l and 1, or O and 0.')];
  const [capitals, digit] = [choice('Capital letters', false), choice('Add a number', false)];
  const between = host.textField({ label: 'Between the words', value: '-', maxLength: 5, on: { input: make } });
  const copy = button({ label: 'Copy', icon: 'copy', kind: 'primary', onClick: () => { void host.copyText(made); } });
  const size = host.sliderField({ label: 'Length', min: 8, max: 64, value: length, usual: 20, changed: value => { length = value; make(); } });
  const count = host.sliderField({ label: 'Words', min: 4, max: 12, value: words, usual: 6, changed: value => { words = value; make(); } });
  const options = h('div', { class: 'stack fill' });
  const draw = () => { fill(options, kind === 'signs' ? [size.element, small.element, large.element, digits.element, signs.element, clear.element] : [count.element, between.element, capitals.element, digit.element]); make(); };
  draw();
  return {
    element: h('div', { class: 'stack fill' }, host.choiceField({ label: 'Kind', options: [['signs', 'Password'], ['words', 'Words, easy to type']], value: kind, onChange: value => { kind = value; draw(); } }), shown, bar, strength, h('div', { class: 'tx-pairs' }, copy, button({ label: 'Another one', icon: 'refresh-cw', onClick: make })), options,
      h('p', { class: 'soft small' }, 'It is made on this device, and Veil neither keeps nor sends it. Put it into your password manager.')),
    update: () => { if (!made) make(); },
    stop: () => { made = ''; fill(shown); }, // Whoever comes back gets a new one.
  };
}
