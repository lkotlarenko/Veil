/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Turns JSON, YAML, TOML, CSV and TSV into each other.

import { many, t } from '../../kit/i18n.js';
import { FORMATS } from './data.js';
import { table } from './desk.js';

const NAMES = Object.fromEntries(FORMATS);

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function dataTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let from = 'auto';
  let to = 'yaml';
  let shown = '';
  const names = host.switchField({ label: t('The first line has the names'), help: t('Only for CSV and TSV.'), checked: true });
  const numbers = host.switchField({ label: t('Read numbers as numbers'), help: t('Otherwise everything in a table is a text.'), checked: true });
  const wish = () => ({ from, to, names: names.input.checked, numbers: numbers.input.checked });
  const preview = h('div', { class: 'stack fill' });
  const status = h('p', { role: 'status' });
  const convert = button({ label: t('Convert'), icon: 'arrow-left-right', kind: 'primary', onClick: () => {
    /** @type {string} */
    let was = '';
    void desk.change(async part => { const result = await desk.tasks.run('data', part, wish()); was = result.from; return result; }, '').then(() => { if (was) desk.say(t`Done: ${NAMES[was]} to ${NAMES[to]}.`); });
  } });
  const look = button({ label: t('Show as a table'), icon: 'table', onClick: async () => {
    const text = desk.part();
    status.className = '';
    try {
      const { from: was, head, rows, count, columns, more } = await desk.tasks.run('table', text, wish());
      shown = desk.text();
      fill(status, `${NAMES[was]}: ${many(count, '{n} row', '{n} rows')}, ${many(columns, '{n} column', '{n} columns')}.${more ? ` ${t('This is the beginning.')}` : ''}`);
      fill(preview, table(host, t('Table'), head, rows));
    } catch (error) { if (!(error instanceof Error && !error.message)) { status.className = 'problem'; fill(status, host.explain(error)); fill(preview); } }
  } });
  return {
    element: h('div', { class: 'stack fill' },
      host.choiceField({ label: t('Your text is'), options: [['auto', t('Find out')], ...FORMATS], value: from, onChange: value => { from = value; } }),
      host.choiceField({ label: t('Turn it into'), options: FORMATS, value: to, onChange: value => { to = value; } }),
      h('div', { class: 'tx-pairs' }, convert, look), status, preview, names.element, numbers.element,
      h('p', { class: 'soft small' }, t('Long numbers stay exactly as they are. Remarks are not kept, because JSON and tables have none.'))),
    update: () => { if (shown && shown !== desk.text()) { shown = ''; fill(preview); fill(status); } },
  };
}
