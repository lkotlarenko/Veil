/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tool for lines and lists.

import { t } from '../../kit/i18n.js';
import { fold, group, optionFields } from './desk.js';
import { OPS } from './ops.js';

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function linesTool(desk) {
  const { host } = desk;
  /** @param {string} id @param {() => Record<string, import('./ops.js').Option>} [values] */
  const run = (id, values) => { void desk.change(part => desk.patterns.run('apply', part, [{ do: id, with: values?.() }]), t`Done: ${OPS[id].name}.`); };
  /** @param {string} id */
  const simple = id => host.button({ label: OPS[id].name, onClick: () => run(id) });
  /** @param {string} id */
  const more = id => {
    const { elements, values } = optionFields(host, id);
    return fold(host, OPS[id].name, ...elements, host.h('div', {}, host.button({ label: OPS[id].name, kind: 'primary', onClick: () => run(id, values) })));
  };
  const once = host.switchField({ label: t('Everything only once'), checked: true });
  return {
    element: host.h('div', { class: 'stack fill' },
      host.h('div', { class: 'fill' }, ['surround', 'number', 'wrap', 'filter', 'split', 'join'].map(more)),
      group(host, t('With one press'), ['unnumber', 'unwrap', 'shuffle', 'repeated'].map(simple)),
      group(host, t('Find and list'), Object.keys(OPS).filter(id => id.startsWith('list-')).map(id => host.button({ label: OPS[id].name, onClick: () => run(id, () => ({ once: once.input.checked })) }))),
      once.element, host.h('p', { class: 'soft small' }, t('The list takes the place of your text. Undo brings it back.'))),
    update: () => {},
  };
}
