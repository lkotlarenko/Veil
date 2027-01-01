/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What went wrong in the last months, in plain words, with how it ended and a report for whoever repairs Veil.

import { api } from '../kit/api.js';
import { ask } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { LOCALE, many, sentences, t } from '../kit/i18n.js';
import { openReport } from './diagnostics.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {'stopped' | 'killed' | 'undone' | 'ended' | 'error' | 'timeout' | 'helper' | 'update' | 'power' | 'waiting'} Code */
/** @typedef {{ id: number, code: Code, severity: 'critical' | 'warning' | 'info', about: string, detail: string, version: string, first: number, last: number, times: number }} Fault */

const FIRST = 8;
/** @type {Record<Fault['severity'], [string, string]>} */
const WEIGHTS = { critical: [t('Serious'), 'triangle-exclamation-point'], warning: [t('Problem'), 'info'], info: [t('Note'), 'circle'] };
/** What happened, in which part of Veil, and how it ended. @type {Record<Code, { title: string, part: string, text: string, end: string }>} */
const STORIES = {
  stopped: { title: t('Veil stopped by itself'), part: t('Veil'), text: t('Something went wrong inside the program.'), end: t('Veil started again. Your data is safe.') },
  killed: { title: t('The system ended Veil'), part: t('Memory'), text: t('Most likely the memory of the computer was full.'), end: t('Veil started again. Your data is safe.') },
  undone: { title: t('A new version did not start'), part: t('Updates'), text: t('Veil noticed that the new version did not work.'), end: t('The version before came back, with your data from before.') },
  ended: { title: t('Veil was ended from outside'), part: t('Veil'), text: t('For example by another program, or when the computer shut down quickly.'), end: t('Veil started again. Your data is safe.') },
  error: { title: t('Something unexpected happened'), part: t('Veil'), text: t('One step did not work because of a mistake in the program.'), end: t('Veil went on without it.') },
  timeout: { title: t('A task got stuck'), part: t('Tasks'), text: t('It took far longer than it ever should.'), end: t('Veil stopped it and cleaned up. You can start it again.') },
  helper: { title: t('A helper ended unexpectedly'), part: t('Helper programs'), text: t('Helpers open files separately, so that a broken file cannot harm Veil. Most often, a file was damaged.'), end: t('The next file got a new helper.') },
  update: { title: t('An update could not be installed'), part: t('Updates'), text: t('The download was interrupted, or something in it was not as it should be.'), end: t('Veil kept the version that it had.') },
  power: { title: t('The computer was switched off'), part: t('Computer'), text: t('Veil was still running at that moment.'), end: t('Veil started again. Your data is safe.') },
  waiting: { title: t('Background work had to wait'), part: t('Performance'), text: t('Other programs needed the computer.'), end: t('It went on as soon as there was time.') },
};
/** @type {Record<string, string>} */
const REASONS = { processor: t('The processor was busy.'), graphics: t('The graphics card was busy.'), memory: t('Little memory was free.'), screen: t('Something filled the whole screen.'), program: t('A program that you chose was running.') };

/** @param {number} at */
const moment = at => new Date(at * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });

/** @param {Fault} fault */
function faultRow(fault) {
  const { title, part, text, end } = STORIES[fault.code];
  const [weight, sign] = WEIGHTS[fault.severity];
  const where = fault.about || part;
  return h('li', { class: 'fault', data: { severity: fault.severity } }, icon(sign),
    h('div', { class: 'grow stack stack-tight' }, h('div', { class: 'row' }, h('strong', {}, title), h('span', { class: 'fault-weight' }, weight)),
      h('p', { class: 'soft small' }, [moment(fault.last), where, `Veil ${fault.version}`, fault.times > 1 && many(fault.times, '{n} time', '{n} times')].filter(Boolean).join(' · ')),
      h('p', {}, sentences(text, REASONS[fault.detail], fault.detail === 'safe' && t('This was in safe mode.'))), h('p', { class: 'row small' }, icon('circle-check'), h('span', { class: 'grow' }, end))),
    fault.severity !== 'info' && button({ label: t('Build redacted bug report'), about: `${title}, ${moment(fault.last)}`, icon: 'bug', onClick: () => openReport(fault.id) }));
}

export function faultsSection() {
  const area = h('div', { class: 'stack fill' }, h('p', { class: 'soft', role: 'status' }, t('One moment…')));
  let shown = FIRST;
  /** @param {Fault[]} faults */
  const draw = faults => {
    const real = faults.filter(fault => fault.severity !== 'info').length;
    fill(area, h('p', { class: 'row', role: 'status' }, icon(real ? 'info' : 'circle-check'), h('strong', { class: 'grow' }, real ? many(real, '{n} problem in the last six months', '{n} problems in the last six months') : t('No problems in the last six months'))),
      faults.length > 0 && h('ul', { class: 'list faults' }, faults.slice(0, shown).map(faultRow)),
      faults.length > 0 && h('div', { class: 'row' }, faults.length > shown && button({ label: t('Show more'), onClick: () => { shown += 4 * FIRST; draw(faults); } }),
        button({ label: t('Clear this history'), kind: 'quiet', icon: 'trash', onClick: () => { void attempt(async () => {
          if (await ask({ title: t('Clear the history?'), text: t('What is in it helps to find mistakes. It contains nothing private.'), confirm: t('Clear') })) draw((await api('/api/diagnostics/faults/clear', {})).faults);
        }); } })),
      h('p', { class: 'soft small' }, t('Veil only writes something down when it happens. It never contains names, addresses or files, and nothing is sent.')));
  };
  void attempt(async () => draw((await api('/api/diagnostics/faults')).faults));
  return section(t('Problems and faults'), 'bug', area);
}
