/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// New versions of Veil: what is new, one click to get it, and what happened at the last start.

import { jobCard, jobProblem, sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { ask, openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { jobs } from '../kit/events.js';
import { switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';

/**
 * @typedef {{ version: string, state: 'unknown' | 'current' | 'available' | 'installer' | 'ready', newest: string, size: number,
 *   looked_at: number, job: string, installed: boolean, failed_before: boolean, regularly: boolean, can_remove: boolean, busy: boolean, news: string[], own_news: string[],
 *   notice: { kind?: 'updated' | 'failed' | 'no_copy', version?: string } }} Update
 */

const RELEASES = 'https://github.com/lkotlarenko/Veil/releases/latest';
const PATIENCE = 120; // Tries, one each second. A new version that does not answer is replaced before that.

/** Replace everything by one message. @param {string} name @param {string} title @param {string} text @param {HTMLElement} [action] */
export function farewell(name, title, text, action) {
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
  farewell('loader-circle', t('Veil is restarting'), t('This page reloads automatically. It usually takes a few seconds.'));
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

/** A button for the owner. Nothing is lost except for work that is not finished, so it only asks in words that fit. */
export const restartButton = () => button({ label: t('Restart Veil'), icon: 'rotate-cw', onClick: () => { void attempt(async () => {
  const { busy } = await api('/api/update');
  if (await ask({ title: t('Restart Veil?'), text: busy ? t('Veil is still working on something, and a restart would stop it. You may want to wait.') : t('All devices lose the connection for a few seconds and then continue by themselves.'), confirm: t('Restart') })) await restart();
}); } });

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
  const news = update.notice.kind === 'updated' && update.own_news.length > 0;
  const card = h('section', { class: 'card stack fill', 'aria-label': t('Update of Veil') },
    h('p', { class: 'row' }, icon(update.notice.kind === 'updated' ? 'circle-check' : 'info'), h('span', { class: 'grow' }, text)),
    h('div', { class: 'row' }, button({ label: 'OK', onClick: () => { void attempt(async () => { await api('/api/update/dismiss', {}); card.remove(); }); } }),
      news ? button({ label: t('What is new'), icon: 'sparkles', kind: 'quiet', onClick: () => showNews(update) }) : h('a', { class: 'button quiet', href: '#/settings/updates' }, t('Updates'))));
  return card;
}

/** @param {string[]} news */
const newsList = news => news.length > 0 && h('ul', { class: 'news' }, news.map(text => h('li', {}, text)));

/** What the version can do that is running. @param {Update} update */
function showNews({ version, own_news: news }) {
  const dialog = openDialog({ title: t`New in Veil ${version}`, content: [newsList(news),
    h('div', { class: 'dialog-actions' }, h('a', { class: 'button quiet', href: RELEASES, target: '_blank', rel: 'noopener noreferrer' }, t('All changes')), button({ label: t('Close'), kind: 'primary', first: true, onClick: () => dialog.close() }))] });
}

export async function openNews() { showNews(await api('/api/update')); }

/**
 * Everything about a newer version, up to the restart: in the settings, and in a window of its own.
 * @param {(update: Update) => void} drawn called when no newer version is there, or after each other change
 */
function updateFlow(drawn) {
  const area = h('div', { class: 'stack fill' });
  let clicked = false;
  const load = async () => { show(await api('/api/update')); };

  /** @param {string} id of the running download */
  const follow = async id => {
    const card = jobCard(jobs.get(id) || (await api(`/api/jobs/${id}`)).job, now => {
      if (now.state !== 'succeeded') return jobProblem(now, { label: t('Try again'), run: () => { void attempt(install); } });
      queueMicrotask(() => { void attempt(async () => {
        const next = /** @type {Update} */ (await api('/api/update'));
        // One click is enough, as long as nobody loses what is still running.
        if (clicked && !next.busy) { await restart(); return; }
        show(next);
        if (document.activeElement === document.body) area.querySelector('button')?.focus();
      }); });
      return [h('p', { class: 'row' }, icon('circle-check'), t('Ready.'))];
    });
    fill(area, card.element);
    card.element.querySelector('button')?.focus();
  };
  const install = async () => { clicked = true; await follow((await api('/api/update/install', {})).job.id); };
  const changes = () => h('a', { class: 'button quiet', href: RELEASES, target: '_blank', rel: 'noopener noreferrer' }, t('All changes'));

  /** @param {Update} update @returns {import('../kit/dom.js').Child[]} */
  const state = update => {
    if (update.state === 'ready') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is ready.`), ' ', t('It starts with the next restart. If it fails, Veil returns to the previous version automatically.')),
        update.busy && h('p', { class: 'row' }, icon('info'), h('span', { class: 'grow' }, t('Veil is still working on something, and a restart would stop it. You may want to wait.'))),
        h('div', {}, button({ label: t('Restart now'), icon: 'refresh-cw', kind: 'primary', first: true, onClick: () => { void attempt(() => restart()); } }))];
    }
    if (update.state === 'available') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is available`), ` (${sizeText(update.size)}).`), newsList(update.news),
        update.failed_before ? h('p', { class: 'soft' }, t('This version did not start here before. You can try it again. Veil returns to the previous version automatically if it still fails.'))
          : h('p', { class: 'soft small' }, t('Veil checks that it is genuine, installs it and restarts. Your settings and saved items stay.')),
        h('div', { class: 'row' }, button({ label: t('Update now'), icon: 'cloud-download', kind: 'primary', first: true, onClick: () => { void attempt(install); } }), changes())];
    }
    if (update.state === 'installer') {
      return [h('p', {}, h('strong', {}, t`Veil ${update.newest} is available.`), ' ', t('Download it from the page of Veil and install it like the first time. Your settings stay.')), newsList(update.news),
        h('div', {}, h('a', { class: 'button primary', href: RELEASES, target: '_blank', rel: 'noopener noreferrer', data: { first: '' } }, t('Open the download page')))];
    }
    return [];
  };
  /** @param {Update} update */
  const show = update => {
    if (update.job) { void attempt(() => follow(update.job)); return; }
    fill(area, ...state(update));
    drawn(update);
  };
  return { element: area, load, show };
}

/** The window behind the sign on the homepage. */
export async function openUpdate() {
  const flow = updateFlow(update => { if (['current', 'unknown'].includes(update.state)) fill(flow.element, h('p', {}, t`Veil ${update.version} is the newest version.`)); });
  await flow.load();
  openDialog({ title: t('Update available'), content: [flow.element] });
}

/** The part of the settings about new versions. */
export function updatesSection() {
  const top = h('div', { class: 'stack fill' });
  const below = h('div', { class: 'stack fill' });
  const flow = updateFlow(update => draw(update));

  /** @param {HTMLButtonElement} pressed */
  const look = async pressed => {
    pressed.disabled = true;
    try { flow.show(await api('/api/update/look', {})); (flow.element.querySelector('button') || below.querySelector('button'))?.focus(); } finally { pressed.disabled = false; }
  };

  /** @param {Update} update */
  const draw = update => {
    const { element, input } = switchField({
      label: t('Check for updates daily'), checked: update.regularly,
      help: t('Veil then asks GitHub which version is the newest. It sends nothing about you, and installs nothing without your click.'),
      onChange: enabled => { void attempt(async () => {
        try { await api('/api/update/regularly', { enabled }); } catch (error) { input.checked = !enabled; throw error; }
      }); },
    });
    const calm = update.state === 'current' || update.state === 'unknown';
    const again = button({ label: t('Check for updates'), icon: 'refresh-cw', onClick: () => { void attempt(() => look(again)); } });
    fill(top, updateNotice(update));
    fill(below, calm && [h('p', {}, update.state === 'current' ? t`Veil ${update.version} is the newest version.` : t`This is Veil ${update.version}.`), h('div', {}, again)], element);
  };
  return { element: h('div', { class: 'stack fill' }, top, flow.element, below), load: flow.load };
}
