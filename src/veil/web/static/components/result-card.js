/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Follows a task that makes files, and shows what became of each of them.

import { button, h, icon } from '../kit/dom.js';
import { many, t } from '../kit/i18n.js';
import { downloadJob, jobCard, jobProblem, sizeText } from './job-card.js';

/**
 * @typedef {import('../kit/events.js').Job} Job
 * @typedef {{ name: string, state: 'done' | 'kept' | 'failed', before: number, after: number, note: string }} Result
 */

const RESULTS = { done: 'circle-check', kept: 'info', failed: 'triangle-exclamation-point' };

/** @param {Result} result */
function resultRow({ name, state, before, after, note }) {
  const change = state === 'done' && before ? Math.round((1 - after / before) * 100) : 0;
  const sizes = state !== 'done' ? '' : before ? `${sizeText(before)} → ${sizeText(after)}${change > 0 ? ` (${t`${change} % smaller`})` : ''}` : sizeText(after);
  return h('li', {}, icon(RESULTS[state]), h('div', { class: 'grow' }, h('p', { class: 'cut' }, name || t('A file')), sizes && h('p', { class: 'soft small' }, sizes), note && h('p', { class: `small ${state === 'failed' ? 'problem' : 'soft'}` }, note)));
}

/** @param {Job} job */
function summary(job) {
  /** @type {Result[]} */
  const files = job.result.files;
  const count = (/** @type {string} */ state) => files.filter(file => file.state === state).length;
  return [count('done') && t`${count('done')} done`, count('kept') && many(count('kept'), '{n} left as it was', '{n} left as they were'), count('failed') && t`${count('failed')} did not work`].filter(Boolean).join(', ');
}

/**
 * ``owner`` is the addon in which files in the chosen folder can be seen, if there is one. ``back`` returns to the form, ``keep`` puts the file into another addon, ``more`` are the buttons after a success.
 * ``use`` returns what opens the file in another addon, if one can use it.
 * @param {Job} job
 * @param {{ owner: () => { id: string, name: string } | null, back: () => void, keep?: () => unknown, use?: (job: Job) => (() => unknown) | undefined, more: { label: string, run: () => void }[] }} options
 */
export function resultCard(job, { owner, back, keep, use, more }) {
  return jobCard(job, now => {
    if (now.state !== 'succeeded') return jobProblem(now, { label: t('Back'), run: back });
    const place = owner();
    const next = now.file ? use?.(now) : undefined;
    return [h('h2', { class: 'row' }, icon('circle-check'), t('Finished')), h('p', {}, summary(now)),
      now.result.folder && now.result.files.some((/** @type {Result} */ file) => file.state === 'done') && h('p', { class: 'soft' }, t`Saved in “${now.result.folder} / ${now.result.inside}”.`),
      h('div', { class: 'row' }, now.file && button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => downloadJob(now) }),
        now.file && keep && button({ label: t('Save in Veil'), icon: 'inbox', onClick: () => { void keep(); } }),
        next && button({ label: t('Use in another tool'), icon: 'wrench', onClick: () => { void next(); } }),
        now.result.folder && place && button({ label: t`Open the ${place.name}`, icon: 'images', onClick: () => { location.hash = `#/${place.id}`; } }),
        more.map(({ label, run }) => button({ label, onClick: run }))),
      h('ul', { class: 'list' }, now.result.files.map(resultRow))];
  });
}
