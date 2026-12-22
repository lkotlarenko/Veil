/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of everything Veil is working on.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs, onNews } from './events.js';

/** @typedef {import('./events.js').Job} Job */

const STATES = { queued: 'Waiting', running: 'Working', succeeded: 'Done', failed: 'Did not work', cancelled: 'Stopped' };

/** @param {number} bytes */
export function sizeText(bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let index = 0;
  while (bytes >= 1000 && index < units.length - 1) { bytes /= 1000; index += 1; }
  return `${bytes.toLocaleString(undefined, { maximumFractionDigits: index ? 1 : 0 })} ${units[index]}`;
}

/** @param {Job} job */
export function downloadJob(job) {
  const link = h('a', { href: `/api/jobs/${job.id}/file`, download: job.file });
  document.body.append(link);
  link.click();
  link.remove();
}

/** @param {Job} job */
function row(job) {
  const details = [STATES[job.state], job.total ? `${job.done} of ${job.total}` : '', job.file && job.size ? sizeText(job.size) : ''].filter(Boolean).join(' · ');
  const stop = async () => { try { await api('/api/jobs/cancel', { id: job.id }); } catch (error) { toast(explain(error), { problem: true }); } };
  return h('li', {}, h('div', { class: 'job' },
    h('div', { class: 'row row-apart' },
      h('div', { class: 'grow' }, h('p', { class: 'cut' }, job.title), h('p', { class: 'soft small' }, details)),
      job.state === 'succeeded' && job.file && button({ label: 'Download', icon: 'download', onClick: () => downloadJob(job) }),
      button({ label: isFinished(job) ? `Remove ${job.title}` : `Stop ${job.title}`, icon: isFinished(job) ? 'trash' : 'x', iconOnly: true, kind: 'quiet', onClick: () => { void stop(); } })),
    !isFinished(job) && h('progress', { class: 'progress', max: job.total || 1, value: job.total ? job.done : undefined, 'aria-label': job.title }),
    job.error && h('p', { class: 'problem small' }, job.error)));
}

export function openJobs() {
  const list = h('ul', { class: 'list' });
  const draw = () => {
    const all = [...jobs.values()].sort((a, b) => b.created - a.created);
    const focused = list.contains(document.activeElement);
    fill(list, all.length ? all.map(row) : h('li', { class: 'soft' }, 'Nothing is running. Downloads and other long tasks appear here.'));
    if (focused) list.querySelector('button')?.focus();
  };
  draw();
  const stop = onNews('jobs', draw);
  void openDialog({ title: 'Tasks', content: [list] }).closed.then(stop);
}

/** The button in the navigation. It is only there if there is something to see. */
export function jobsButton() {
  const label = h('span', {});
  const element = h('button', { type: 'button', class: 'nav-item', on: { click: openJobs } });
  const draw = () => {
    const active = [...jobs.values()].filter(job => !isFinished(job)).length;
    element.hidden = !jobs.size;
    label.textContent = active ? `${active} running` : 'Tasks';
    fill(element, icon(active ? 'loader-circle' : 'list-checks', active ? 'spinner' : ''), label);
  };
  draw();
  onNews('jobs', draw);
  onNews('finished', (/** @type {Job} */ job) => {
    if (job.state === 'succeeded' && job.file) toast(`${job.file} is ready.`, { action: { label: 'Download', run: () => downloadJob(job) } });
    else if (job.state === 'failed') toast(job.error || `${job.title} did not work.`, { problem: true });
  });
  return element;
}
