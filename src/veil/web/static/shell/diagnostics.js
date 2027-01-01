/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What to know when Veil stopped by itself, and a report about it for whoever repairs Veil.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { copyText, saveFile } from '../kit/clipboard.js';
import { ask, openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { LOCALE, t } from '../kit/i18n.js';
import { section } from './settings-parts.js';
import { restart } from './upkeep.js';

/**
 * @typedef {{ id: string, at: number, kind: 'error' | 'fault' | 'killed' | 'unknown' | 'power', version: string, safe: boolean, addon: string, seen: boolean }} Crash
 * @typedef {{ safe: boolean, crashes: Crash[], news: Crash | null }} Diagnostics
 */

const SHOWN = 5;

/** What happened, in plain words. @param {Crash} crash */
function story({ kind, addon }) {
  if (kind === 'power') return t('The computer was turned off or restarted while Veil was running.');
  if (kind === 'killed') return t('The system ended Veil, most likely because the memory was full.');
  if (kind === 'unknown') return t('Veil was ended from outside, for example by another program.');
  return addon ? t`Something went wrong in ${addon}, and Veil stopped.` : t('Something went wrong inside Veil, and it stopped.');
}

/** What helps. @param {Crash} crash */
function advice({ kind, addon }) {
  if (kind === 'killed') return t('Close programs that need a lot of memory. Under “Performance” you can also let unused tools rest sooner.');
  if (addon) return t`If it happens again, leave ${addon} switched off until there is a new version. A bug report helps to find the mistake.`;
  return t('If it happens again, look for a new version, or create a bug report.');
}

/** Start Veil again, and come back to this page. @param {boolean} safe */
const startAgain = safe => restart('/api/diagnostics/start', { safe });

/** Read the report first, then copy or save it. Nothing is sent by Veil. @param {number} [fault] what it is about */
export function openReport(fault) {
  const note = textField({ label: t('What were you doing when it happened?'), help: t('It is best to write in English. Leave out names and private things.'), multiline: true, rows: 3, maxLength: 2000, spellcheck: true, first: true });
  const area = h('div', { class: 'stack fill' });
  const make = async () => {
    const { report, link } = await api('/api/diagnostics/report', { note: note.input.value, ...(fault ? { fault } : {}) });
    fill(area,
      h('div', { class: 'field' }, h('span', { class: 'label', id: 'report-label' }, t('This is the whole report')),
        h('pre', { class: 'report', tabIndex: 0, role: 'region', 'aria-labelledby': 'report-label' }, report)),
      h('div', { class: 'row' }, button({ label: t('Copy the report'), icon: 'copy', kind: 'primary', onClick: () => { void copyText(report); } }),
        button({ label: t('Download'), icon: 'download', onClick: () => saveFile('veil-bug-report.md', report) }),
        h('a', { class: 'button', href: link, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), t('Open GitHub'))),
      h('p', { class: 'soft small' }, t('On GitHub, paste the report into the form. Everyone can read what you write there, and you need an account.')));
    /** @type {HTMLElement | null} */ (area.querySelector('button'))?.focus();
  };
  openDialog({ title: t('Create a bug report'), className: 'large', content: [
    h('p', { class: 'soft' }, t('Veil collects what helps to find the mistake: versions, the system, memory, the addons in use, and where in the program it happened. It never contains passwords, names, addresses, folders or file names. Nothing is sent. You decide what to do with it.')),
    h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void attempt(make); } } }, note.element,
      h('div', {}, button({ label: t('Create'), type: 'submit', icon: 'clipboard' }))), area] });
}

/** A calm word on the homepage after Veil came back by itself. Null if there is nothing to say. @param {Diagnostics} state */
export function recoveryNotice({ safe, news }) {
  if (!safe && !news) return null;
  const card = h('section', { class: 'card stack fill', 'aria-label': t('Veil is back') },
    h('div', { class: 'row' }, icon(safe ? 'life-buoy' : 'info'), h('div', { class: 'grow' },
      h('p', {}, h('strong', {}, safe ? t('Veil is running in safe mode') : t('Veil stopped and restarted automatically'))),
      h('p', { class: 'soft' }, news && `${story(news)} `, safe ? t('Your data is safe. Addons by others, backups by plan and unfinished tasks wait until Veil starts normally. Reminders still come.') : t('Your data is safe, and you can go on.')))),
    h('div', { class: 'row' },
      safe && button({ label: t('Start normally'), kind: 'primary', icon: 'refresh-cw', onClick: () => { void attempt(() => startAgain(false)); } }),
      !safe && button({ label: 'OK', onClick: () => { void attempt(async () => { await api('/api/diagnostics/seen', {}); card.remove(); }); } }),
      button({ label: t('Create a bug report'), icon: 'bug', onClick: () => openReport() }),
      h('a', { class: 'button quiet', href: '#/settings/diagnostics' }, t('More about it'))));
  return card;
}

/** The card in the settings. */
export function diagnosticsSection() {
  const area = h('div', { class: 'stack fill' });
  /** @param {Diagnostics} state */
  const draw = ({ safe, crashes }) => {
    const [last] = crashes.filter(crash => crash.kind !== 'power');
    fill(area,
      h('p', { class: 'row' }, icon(safe ? 'life-buoy' : 'circle-check'), h('span', { class: 'grow' }, safe ? t('Veil is running in safe mode. Only what you open yourself is used.') : last ? t('Veil is running normally again.') : t('Veil has never stopped by itself.'))),
      crashes.length > 0 && h('ul', { class: 'list' }, crashes.slice(0, SHOWN).map(crash => h('li', {}, icon(crash.kind === 'power' ? 'power' : 'triangle-exclamation-point'),
        h('div', { class: 'grow' }, h('p', {}, story(crash)), h('p', { class: 'soft small' }, `${new Date(crash.at * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' })} · Veil ${crash.version}`))))),
      last && h('p', { class: 'soft' }, advice(last)),
      h('div', { class: 'row' }, button({ label: t('Create a bug report'), icon: 'bug', onClick: () => openReport() }),
        h('a', { class: 'button', href: '#/settings/health/problems-and-faults' }, icon('heart-pulse'), t('All problems')),
        safe ? button({ label: t('Start normally'), icon: 'refresh-cw', onClick: () => { void attempt(() => startAgain(false)); } })
          : button({ label: t('Start in safe mode'), icon: 'life-buoy', onClick: () => { void attempt(async () => {
            if (await ask({ title: t('Start in safe mode?'), text: t('This helps to find out what causes trouble. Addons by others, backups by plan and unfinished tasks wait until Veil starts normally again. All devices lose the connection for a moment.'), confirm: t('Start in safe mode') })) await startAgain(true);
          }); } }),
        crashes.length > 0 && button({ label: t('Clear this list'), kind: 'quiet', onClick: () => { void attempt(async () => draw(await api('/api/diagnostics/clear', {}))); } })));
  };
  void attempt(async () => draw(await api('/api/diagnostics')));
  return section(t('Diagnostics and bug reports'), 'bug', area);
}
