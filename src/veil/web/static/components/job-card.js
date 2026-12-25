/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows how far a task is, and lets the user stop it.

import { api } from '../kit/api.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { LOCALE, t } from '../kit/i18n.js';

/** @typedef {import('../kit/events.js').Job} Job */

const STATES = { queued: t('Waiting'), running: t('Working'), succeeded: t('Done'), failed: t('Did not work'), cancelled: t('Stopped') };

/** @param {number} bytes */
export function sizeText(bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let index = 0;
  while (bytes >= 1000 && index < units.length - 1) { bytes /= 1000; index += 1; }
  return `${bytes.toLocaleString(LOCALE, { maximumFractionDigits: index ? 1 : 0 })} ${units[index]}`;
}

/** @param {Job} job */
export function jobStatus(job) {
  return [job.patient ? t('Waits until this computer has time') : STATES[job.state], job.slower ? t('slower, because this computer is busy') : '', job.total > 1 ? t`${job.done} of ${job.total}` : '', job.part ? `${Math.floor(job.part * 100)} %` : '', job.file && job.size ? sizeText(job.size) : ''].filter(Boolean).join(' · ');
}

/** Show the progress in a bar of ``jobBar``. @param {HTMLProgressElement} bar @param {Job} job */
function moveBar(bar, job) {
  bar.max = job.total || 1;
  // Without a value, the bar shows that the length is unknown.
  if (job.done || job.part) bar.value = job.done + job.part; else bar.removeAttribute('value');
}

/** @param {Job} job */
export function jobBar(job) {
  const bar = h('progress', { class: 'progress', 'aria-label': job.title });
  moveBar(bar, job);
  return bar;
}

/** @param {Job} job */
export async function stopJob(job) {
  try { await api('/api/jobs/cancel', { id: job.id }); } catch (error) { toast(explain(error), { problem: true }); }
}

/** Start waiting work, also while the computer is busy. @param {Job} job */
export async function hurryJob(job) {
  try { await api('/api/jobs/hurry', { id: job.id }); } catch (error) { toast(explain(error), { problem: true }); }
}

/** @param {Job} job */
export function downloadJob(job) { download(`/api/jobs/${job.id}/file`, job.file); }

/** Let the browser save a file of Veil. @param {string} address @param {string} name */
export function download(address, name) {
  const link = h('a', { href: address, download: name });
  document.body.append(link);
  link.click();
  link.remove();
}

/**
 * A card that follows one task until its end. Then ``finished`` decides what it shows.
 * @param {Job} job
 * @param {(job: Job) => import('../kit/dom.js').Child[]} finished
 */
export function jobCard(job, finished) {
  noteJob(job);
  const status = h('p', { class: 'soft small' });
  const current = h('p', { class: 'soft small cut' });
  const bar = jobBar(job);
  const stopButton = button({ label: t('Stop'), icon: 'x', onClick: () => { stopButton.disabled = true; void stopJob(job).then(() => { stopButton.disabled = false; }); } });
  const startButton = button({ label: t('Start now'), icon: 'play', onClick: () => { stopButton.focus(); void hurryJob(job); } });
  const element = h('section', { class: 'card stack fill', 'aria-label': job.title },
    h('div', { class: 'row row-apart' }, h('div', { class: 'grow' }, h('h2', {}, job.title), status), stopButton), bar, current);
  let stop = () => {};
  /** @param {Job} now */
  const draw = now => {
    if (!isFinished(now)) {
      fill(status, jobStatus(now));
      // The first button gets the focus, so there must be no hidden one.
      if (!now.patient) startButton.remove(); else if (!startButton.isConnected) stopButton.before(startButton);
      fill(current, now.current);
      moveBar(bar, now);
      return;
    }
    stop();
    const focused = element.contains(document.activeElement);
    fill(element, ...finished(now));
    if (focused) /** @type {HTMLElement | null} */ (element.querySelector('button, a'))?.focus();
  };
  stop = onNews(`job:${job.id}`, draw);
  draw(jobs.get(job.id) || job); // It may be further already.
  return { element, stop: () => stop() };
}

/** What a card says if a task did not end well. @param {Job} job @param {{ label: string, run: () => void }} again */
export function jobProblem(job, again) {
  return [h('h2', { class: 'row' }, icon(job.state === 'failed' ? 'triangle-exclamation-point' : 'x'), job.state === 'failed' ? t('That did not work') : t('Stopped')),
    h('p', {}, job.state === 'failed' ? job.error : t('Nothing was changed.')), h('div', {}, button({ label: again.label, kind: 'primary', onClick: again.run }))];
}
