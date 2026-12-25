/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The unit converter. It shows a value in all units of a group at once.

import { t } from '../../kit/i18n.js';
import { convert, GROUPS } from './units.js';

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').Tool} */
export function createUnits(desk) {
  const { host } = desk;
  const { h, button, fill } = host;
  let group = GROUPS[0];
  let from = group.units[2];
  const field = desk.numberField({ label: t('Value'), value: '1', changed: () => { work(); }, first: matchMedia('(pointer: fine)').matches });
  const unit = button({ label: '', onClick: async () => {
    const next = await host.choose(t('Unit'), group.units.map(item => ({ value: item, label: item.name })), from);
    if (next) { from = next; work(); }
    unit.focus();
  } });
  const list = h('ul', { class: 'mt-units' });
  const said = h('p', { class: 'soft', role: 'status' });
  const work = () => {
    fill(unit, from.name, host.icon('chevron-down'));
    unit.setAttribute('aria-label', t`Unit: ${from.name}`);
    try {
      const value = field.read();
      fill(said, value === null ? t('Type a value to see it in all other units.') : t('Select a line to go on from there.'));
      said.classList.remove('problem');
      list.hidden = value === null;
      if (value === null) return;
      fill(list, group.units.filter(item => item !== from).map(item => {
        const result = convert(value, from, item);
        const text = desk.tell.n(result);
        return h('li', {}, h('button', { type: 'button', class: 'mt-unit', 'aria-label': t`${text} ${item.name}. Go on from here`, on: { click: () => { field.input.value = text; from = item; work(); unit.focus(); } } }, h('span', {}, item.name), h('strong', {}, text)),
          button({ label: t`Copy ${text}`, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void desk.copy(text); } }));
      }));
    } catch (error) {
      list.hidden = true;
      said.classList.add('problem');
      fill(said, host.explain(error));
    }
  };
  const element = h('div', { class: 'stack fill mt-tool' },
    host.choiceField({ label: t('What do you want to convert?'), options: GROUPS.map(item => /** @type {[string, string]} */ ([item.id, item.name])), value: group.id, onChange: next => {
      group = GROUPS.find(item => item.id === next) || group;
      from = group.units.find(item => item.id === group.start) || group.units[0];
      work();
    } }),
    h('div', { class: 'mt-value-unit' }, field.element, unit), said, list);
  work();
  return { element, changed: work };
}
