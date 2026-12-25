/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// New versions of Veil, and its removal from the computer.

import { jobCard, jobProblem, sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { jobs } from '../kit/events.js';
import { switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';

/**
 * @typedef {{ version: string, state: 'unknown' | 'current' | 'available' | 'installer' | 'ready', newest: string, size: number,
 *   looked_at: number, job: string, installed: boolean, failed_before: boolean, regularly: boolean, can_remove: boolean,
 *   notice: { kind?: 'updated' | 'failed' | 'no_copy', version?: string } }} Update
 */

const RELEASES = 'https://github.com/lkotlarenko/Veil/releases/latest';
const PATIENCE = 120; // Tries, one each second. A new version that does not answer is replaced before that.

/** Replace everything by one message. @param {string} name @param {string} title @param {string} text @param {HTMLElement} [action] */
function farewell(name, title, text, action) {
  document.title = 'Veil';
  fill(document.body, h('div', { class: 'empty', role: 'status' }, icon(name, name === 'loader-circle' ? 'spinner' : ''), h('h1', {}, title), h('p', { class: 'soft' }, text), action));
}

/** @returns {Promise<boolean>} */
async function answers() {
  try { return (await fetch('/api/health', { cache: 'no-store', signal: AbortSignal.timeout(2000) })).ok; } catch { return false; }
}

/** Restart Veil and come back to this page. @param {string} [path] of the request that lets Veil restart @param {Record<string, unknown>} [data] */
export async function restart(path = '/api/restart', data = {}) {
  // A member only gets the own things opened again, while Veil runs on for everybody.
  if ((await api(path, data)).restarts === false) { location.reload(); return; }
  farewell('loader-circle', t('Veil is restarting'), t('This page comes back by itself. It usually takes a few seconds.'));
  let gone = false;
  for (let count = 0; count < PATIENCE; count += 1) {
    await new Promise(resolve => { setTimeout(resolve, 1000); });
    const here = await answers();
    // A very quick restart may happen between two questions.
    if (here && (gone || count >= 8)) { location.reload(); return; }
    gone ||= !here;
  }
  farewell('power', t('Veil does not answer'), t('Open Veil again on the computer where it is installed.'), button({ label: t('Try again'), kind: 'primary', first: true, onClick: () => location.reload() }));
}

/** What happened at the last start, in one sentence. @param {Update['notice']} notice */
function noticeText({ kind, version }) {
  if (kind === 'updated') return t`Veil was updated to ${version}.`;
  if (kind === 'failed') return t`Veil ${version} did not start on this computer, so the version before is running again. Your settings and saved items are as they were.`;
  if (kind === 'no_copy') return t`Veil ${version} was not installed, because a safety copy of your data could not be made. Free some disk space and try again.`;
  return '';
}

/**
 * A card about the last update, or about one that is ready. Null if there is nothing to say.
 * @param {Update} update
 */
export function updateNotice(update) {
  const text = noticeText(update.notice);
  if (!text) return null;
  const card = h('section', { class: 'card stack fill', 'aria-label': t('Update of Veil') },
    h('p', { class: 'row' }, icon(update.notice.kind === 'updated' ? 'circle-check' : 'info'), h('span', { class: 'grow' }, text)),
    h('div', { class: 'row' }, button({ label: 'OK', onClick: () => { void attempt(async () => { await api('/api/update/dismiss', {}); card.remove(); }); } }),
      h('a', { class: 'button quiet', href: '#/settings/updates' }, t('Updates'))));
  return card;
}

/** The part of the settings about new versions. */
export function updatesSection() {
  const area = h('div', { class: 'stack fill' });
  const load = async () => { show(await api('/api/update')); };

  /** @param {string} id of the running download */
  const follow = async id => {
    const card = jobCard(jobs.get(id) || (await api(`/api/jobs/${id}`)).job, now => {
      if (now.state !== 'succeeded') return jobProblem(now, { label: t('Try again'), run: () => { void attempt(install); } });
      // The button that had the focus is gone. The next step gets it.
      queueMicrotask(() => { void attempt(async () => { await load(); if (document.activeElement === document.body) area.querySelector('button')?.focus(); }); });
      return [h('p', { class: 'row' }, icon('circle-check'), t('Ready.'))];
    });
    fill(area, card.element);
    card.element.querySelector('button')?.focus();
  };
  const install = async () => { await follow((await api('/api/update/install', {})).job.id); };

  /** @param {HTMLButtonElement} pressed */
  const look = async pressed => {
    pressed.disabled = true;
    try { show(await api('/api/update/look', {})); area.querySelector('button')?.focus(); } finally { pressed.disabled = false; }
  };

  /** @param {Update} update @returns {import('../kit/dom.js').Child[]} */
  const state = update => {
    const lookAgain = button({ label: t('Check for updates'), icon: 'refresh-cw', onClick: () => { void attempt(() => look(lookAgain)); } });
    if (update.state === 'ready') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is ready.`), ' ', t('It starts with the next restart. If it does not work, Veil goes back to the version before by itself.')),
        h('div', {}, button({ label: t('Restart now'), icon: 'refresh-cw', kind: 'primary', onClick: () => { void attempt(() => restart()); } }))];
    }
    if (update.state === 'available') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is available`), ` (${sizeText(update.size)}).`),
        update.failed_before && h('p', { class: 'soft' }, t('This version did not start here before. You can try it again. Veil goes back by itself if it still does not work.')),
        h('div', { class: 'row' }, button({ label: t('Get it'), icon: 'cloud-download', kind: 'primary', onClick: () => { void attempt(install); } }),
          h('a', { class: 'button quiet', href: RELEASES, target: '_blank', rel: 'noopener noreferrer' }, t('What is new')))];
    }
    if (update.state === 'installer') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is available.`), ' ', t('Download it from the page of Veil and install it like the first time. Your settings stay.')),
        h('div', {}, h('a', { class: 'button primary', href: RELEASES, target: '_blank', rel: 'noopener noreferrer' }, t('Open the download page')))];
    }
    return [h('p', {}, update.state === 'current' ? t`Veil ${update.version} is the newest version.` : t`This is Veil ${update.version}.`), h('div', {}, lookAgain)];
  };

  /** @param {Update} update */
  const show = update => {
    if (update.job) { void attempt(() => follow(update.job)); return; }
    const { element, input } = switchField({
      label: t('Look for updates once a day'), checked: update.regularly,
      help: t('Veil then asks GitHub which version is the newest. It sends nothing about you, and installs nothing without your click.'),
      onChange: enabled => { void attempt(async () => {
        try { await api('/api/update/regularly', { enabled }); } catch (error) { input.checked = !enabled; throw error; }
      }); },
    });
    fill(area, updateNotice(update), ...state(update), element);
  };
  return { element: area, load };
}

/** @param {Update} update */
export const whyNotRemoved = update => (update.installed ? t('Veil can only be removed at the computer where it is installed. Open this page there.')
  : t('This copy of Veil was not installed with an installer. Quit it and delete its folder.'));

/** Ask what happens to the data, and remove Veil. */
export async function openUninstall() {
  /** @type {Update} */
  const update = await api('/api/update');
  if (!update.can_remove) {
    openDialog({ title: t('Uninstall Veil'), content: [h('p', {}, whyNotRemoved(update))] });
    return;
  }
  const others = (await api('/api/household')).profiles.length > 1;
  /** @param {boolean} deleteData */
  const remove = deleteData => attempt(async () => {
    await api('/api/uninstall', { delete_data: deleteData });
    farewell('circle-check', t('Veil is being removed'), deleteData ? t`${others ? t('The settings and saved items of everybody') : t('Your settings and saved items')} are deleted too. Your pictures and videos stay. You can close this page.`
      : t('Your settings and saved items stay on this computer, in case you install Veil again. You can close this page.'));
  });
  const dialog = openDialog({ title: t('Uninstall Veil'), content: [
    h('p', {}, t('What should happen to your settings, saved items and password?')),
    others && h('p', {}, t('This is about everybody in your household. “Remove everything” also deletes what the others keep in Veil.')),
    h('p', { class: 'soft' }, t('Your folders with pictures and videos are never touched.')),
    h('div', { class: 'dialog-actions' },
      button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }),
      button({ label: t('Remove Veil, keep my data'), onClick: () => { void remove(false); } }),
      button({ label: t('Remove everything'), kind: 'danger', onClick: () => { void remove(true); } }))] });
}
