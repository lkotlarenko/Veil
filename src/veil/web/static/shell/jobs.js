/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of everything Veil is working on.

import { downloadJob, hurryJob, jobBar, jobStatus, stopJob } from '../components/job-card.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { isFinished, listedJobs, onNews } from '../kit/events.js';
import { t } from '../kit/i18n.js';

/** @typedef {import('../kit/events.js').Job} Job */

/** @param {Job} job */
function row(job) {
  return h('li', {}, h('div', { class: 'job' },
    h('div', { class: 'row row-apart' },
      h('div', { class: 'grow roomy' }, h('p', { class: 'any-name' }, job.title), h('p', { class: 'soft small' }, jobStatus(job))),
      job.state === 'succeeded' && job.file && button({ label: t('Download'), icon: 'download', onClick: () => downloadJob(job) }),
      job.patient && button({ label: t('Start now'), about: job.title, icon: 'play', onClick: () => { void hurryJob(job); } }),
      button({ label: isFinished(job) ? t`Remove ${job.title}` : t`Stop ${job.title}`, icon: isFinished(job) ? 'trash' : 'x', iconOnly: true, kind: 'quiet', onClick: () => { void stopJob(job); } })),
    !isFinished(job) && jobBar(job),
    job.error && h('p', { class: 'problem small' }, job.error)));
}

export function openJobs() {
  const list = h('ul', { class: 'list' });
  const draw = () => {
    const all = listedJobs().sort((a, b) => b.created - a.created);
    const focused = list.contains(document.activeElement);
    fill(list, all.length ? all.map(row) : h('li', { class: 'soft' }, t('Nothing is running. Downloads and other long tasks appear here.')));
    if (focused) list.querySelector('button')?.focus();
  };
  draw();
  const stop = onNews('jobs', draw);
  void openDialog({ title: t('Tasks'), content: [list] }).closed.then(stop);
}

/** The button in the navigation. It is only there if there is something to see. */
export function jobsButton() {
  const label = h('span', { class: 'cut' });
  const element = h('button', { type: 'button', class: 'nav-item', on: { click: openJobs } });
  const draw = () => {
    const active = listedJobs().filter(job => !isFinished(job)).length;
    element.hidden = !listedJobs().length;
    label.textContent = active ? listedJobs().some(job => !isFinished(job) && !job.patient) ? t`${active} running` : t`${active} waiting` : t('Tasks');
    fill(element, icon(active ? 'loader-circle' : 'list-checks', active ? 'spinner' : ''), label);
  };
  draw();
  onNews('jobs', draw);
  onNews('finished', (/** @type {Job} */ job) => {
    // ``seen`` says that only the page that asked shows the result.
    if (job.aside || (job.state === 'succeeded' && job.result.seen)) return;
    if (job.state === 'succeeded' && job.file) toast(t`${job.file} is ready.`, { action: { label: t('Download'), run: () => downloadJob(job) } });
    else if (job.state === 'failed') toast(job.error || t`${job.title} failed.`, { problem: true });
  });
  return element;
}
