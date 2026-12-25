/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Takes a web address apart, so that its parts can be read and changed.

import { many, t } from '../../kit/i18n.js';
import { describe, isTracker, readAddress, writeAddress } from './address.js';
import { copyLine } from './desk.js';

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function addressTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  /** @type {import('./address.js').Address} */
  let address = { start: '', parts: [], end: '' };
  const status = h('p', { role: 'status' });
  const start = host.textField({ label: t('Address'), type: 'url', inputMode: 'url', maxLength: 20_000, on: { input: () => { address.start = start.input.value; result(); } } });
  const end = host.textField({ label: t('After the #'), maxLength: 5000, on: { input: () => { address.end = end.input.value; result(); } } });
  const about = h('dl', { class: 'tx-groups' });
  const list = h('ul', { class: 'tx-parts' });
  const made = h('div', { class: 'fill' });
  const clean = button({ label: '', icon: 'eraser', onClick: () => {
    const count = address.parts.filter(isTracker).length;
    address.parts = address.parts.filter(part => !isTracker(part));
    draw();
    host.focusElement(put);
    fill(status, t`${many(count, '{n} part', '{n} parts')} removed.`);
  } });
  const add = button({ label: t('Add a part'), icon: 'plus', onClick: () => { address.parts.push({ name: '', value: '' }); draw(); host.focusElement(/** @type {HTMLElement} */ (list.lastElementChild?.querySelector('input'))); } });
  const put = button({ label: t('Put it into the text'), icon: 'corner-down-left', kind: 'primary', onClick: () => desk.set(writeAddress(address), t('The address is your text now. Undo brings the other one back.')) });
  const result = () => {
    const text = writeAddress(address);
    const count = address.parts.filter(isTracker).length;
    clean.hidden = !count;
    fill(clean, host.icon('eraser'), t`Remove ${many(count, '{n} part that tracks you', '{n} parts that track you')}`);
    fill(about, describe(address.start).map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value))));
    fill(made, text && copyLine(host, t('The whole address'), text));
    put.disabled = !text;
  };
  const draw = () => {
    start.input.value = address.start;
    end.input.value = address.end;
    fill(list, address.parts.map((part, index) => {
      const field = (/** @type {'name' | 'value'} */ key) => h('input', { class: 'input', type: 'text', value: part[key], maxLength: 5000, 'aria-label': `${key === 'name' ? t('Name') : t('Value')} ${index + 1}`, autocomplete: 'off', spellcheck: false, autocapitalize: 'none', on: { input: (/** @type {Event} */ event) => { part[key] = /** @type {HTMLInputElement} */ (event.target).value; result(); } } });
      return h('li', { class: isTracker(part) ? 'tracks' : '' }, field('name'), field('value'), button({ label: t('Remove'), about: part.name || t`part ${index + 1}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { address.parts.splice(index, 1); draw(); host.focusElement(/** @type {HTMLElement} */ (list.children[Math.min(index, address.parts.length - 1)]?.querySelector('input')) || add); } }));
    }));
    result();
  };
  const read = (quiet = false) => {
    status.className = '';
    fill(status);
    try { address = readAddress(desk.part().slice(0, 200_000)); draw(); } catch (error) { if (!quiet) { status.className = 'problem'; fill(status, host.explain(error)); } }
  };
  draw();
  read(true);
  return {
    element: h('div', { class: 'stack fill' }, h('div', {}, button({ label: t('Take it from the text'), icon: 'scan-text', onClick: () => read() })), status, start.element, about, h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Parts after the ?')), list, h('div', { class: 'row' }, add, clean)), end.element, made, h('div', {}, put)),
    update: () => {},
  };
}
