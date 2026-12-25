/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Explains a line for “cron”, the timer of many servers.

import { LOCALE, t } from '../../kit/i18n.js';
import { explainCron, nextTimes, readCron } from './cron.js';

const EXAMPLES = [['*/15 * * * *', t('Every 15 minutes')], ['0 * * * *', t('Every hour')], ['30 8 * * 1-5', t('On working days at 8:30')], ['0 3 * * 0', t('On Sunday night')], ['0 0 1 * *', t('On the first of the month')]];
const TIMES = 5;

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function scheduleTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const field = host.textField({ label: t('Schedule'), help: t('Minute, hour, day of the month, month, and day of the week.'), maxLength: 300, on: { input: () => draw() } });
  field.input.classList.add('tx-other');
  const says = h('p', { class: 'tx-says', role: 'status' });
  const next = h('div', { class: 'stack stack-tight fill' });
  const draw = () => {
    fill(next);
    says.classList.remove('problem');
    if (!field.input.value.trim()) { fill(says); return; }
    try {
      const cron = readCron(field.input.value);
      fill(says, explainCron(cron));
      const times = nextTimes(cron, TIMES);
      fill(next, h('h3', {}, t('The next times')), times.length ? h('ol', { class: 'tx-times' }, times.map(time => h('li', {}, h('time', { dateTime: time.toISOString() }, time.toLocaleString(LOCALE, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }))))) : h('p', {}, t('This day does not come in the next 30 years.')),
        h('p', { class: 'soft small' }, t('In the time of this device. A server may have another one.')));
    } catch (error) { says.classList.add('problem'); fill(says, host.explain(error)); }
  };
  const line = desk.part().trim();
  if (line.length < 100 && !line.includes('\n')) { try { readCron(line); field.input.value = line; } catch { /* Then the text is something else. */ } }
  draw();
  return {
    element: h('div', { class: 'stack fill' }, field.element, says, next, h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Examples')), h('div', { class: 'row' }, EXAMPLES.map(([text, label]) => button({ label, kind: 'tx-chip', onClick: () => { field.input.value = text; draw(); } }))))),
    update: () => {},
  };
}
