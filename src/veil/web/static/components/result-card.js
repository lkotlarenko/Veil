/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Follows a task that makes files, and shows what became of each of them.

import { button, h, icon } from '../kit/dom.js';
import { many, t } from '../kit/i18n.js';
import { download, downloadJob, jobCard, jobProblem, sizeText } from './job-card.js';

/**
 * @typedef {import('../kit/events.js').Job} Job
 * @typedef {{ name: string, state: 'done' | 'kept' | 'failed' | 'waiting', before: number, after: number, note: string, ref?: string, fix?: string }} Result
 * @typedef {{ labels: Record<string, string>, run: (files: Record<string, string>) => unknown }} Fixes ``labels`` are the buttons for each fix, and ``run`` tries files again, with the fix for each of them.
 */

const PAUSE = 400; // Between two downloads. Browsers drop some of them otherwise.

/** Download the files of a ZIP one by one. @param {Job} job */
async function downloadEach(job) {
  for (const [number, name] of job.result.entries.entries()) {
    if (number) await new Promise(done => { setTimeout(done, PAUSE); });
    download(entryOf(job, number), name);
  }
}
/** @param {Job} job @param {number} number */
const entryOf = (job, number) => `/api/jobs/${job.id}/file/${number}`;

const RESULTS = { done: 'circle-check', kept: 'info', failed: 'triangle-exclamation-point', waiting: 'clock' };

/** @param {Job} job @param {Result} result */
function resultRow(job, { name, state, before, after, note }) {
  const number = (job.result.entries || []).indexOf(name);
  const change = state === 'done' && before ? Math.round((1 - after / before) * 100) : 0;
  const sizes = state !== 'done' ? '' : before ? `${sizeText(before)} → ${sizeText(after)}${change > 0 ? ` (${t`${change} % smaller`})` : ''}` : sizeText(after);
  return h('li', {}, icon(RESULTS[state]), h('div', { class: 'grow' }, h('p', { class: 'cut' }, name || t('A file')), sizes && h('p', { class: 'soft small' }, sizes), note && h('p', { class: `small ${state === 'failed' ? 'problem' : 'soft'}` }, note)),
    number >= 0 && button({ label: t('Download'), icon: 'download', iconOnly: true, about: name, onClick: () => download(entryOf(job, number), name) }));
}

/** @param {Job} job */
function summary(job) {
  /** @type {Result[]} */
  const files = job.result.files;
  const count = (/** @type {string} */ state) => files.filter(file => file.state === state).length;
  return [count('done') && t`${count('done')} done`, count('kept') && many(count('kept'), '{n} left as it was', '{n} left as they were'), count('failed') && t`${count('failed')} did not work`, count('waiting') && t`${count('waiting')} not tried`].filter(Boolean).join(', ');
}

/** What did not work, with a button for everything that can help. @param {Job} job @param {Fixes} fixes */
function helpPanel(job, { labels, run }) {
  /** @type {Result[]} */
  const files = (job.result.files || []).filter((/** @type {Result} */ file) => file.ref);
  const failed = files.filter(file => file.state === 'failed');
  const waiting = files.filter(file => file.state === 'waiting');
  const fixes = [...new Set(files.filter(file => file.state === 'failed' || (file.state === 'kept' && file.fix)).map(file => file.fix || ''))].filter(fix => labels[fix]);
  if (!failed.length && !fixes.length) return null;
  /** @param {Result[]} some @param {string} [fix] */
  const again = (some, fix) => { void run(Object.fromEntries(some.map(file => [file.ref || '', fix ?? (labels[file.fix || ''] ? file.fix || 'again' : 'again')]))); };
  return h('section', { class: 'stack fill help-panel', 'aria-label': t('What you can do') },
    waiting.length > 0 && h('p', {}, h('strong', {}, t('Veil stopped early.')), ` ${many(waiting.length, 'The first files all failed in the same way, so {n} more was not tried.', 'The first files all failed in the same way, so {n} more were not tried.')}`),
    fixes.map(fix => {
      const some = files.filter(file => file.fix === fix && file.state !== 'done');
      return h('div', { class: 'row row-apart' }, h('p', { class: 'grow' }, h('strong', {}, many(some.length, '{n} file', '{n} files')), ` · ${some[0].note}`), button({ label: labels[fix], icon: fix === 'again' ? 'rotate-cw' : 'wrench', onClick: () => again([...some, ...(some[0].state === 'failed' ? waiting : [])], fix) }));
    }),
    failed.length > 1 && fixes.length !== 1 && h('div', {}, button({ label: t('Try all failed files again'), icon: 'rotate-cw', onClick: () => again([...failed, ...waiting]) })));
}

/**
 * ``owner`` is the addon in which files in the chosen folder can be seen, if there is one. ``back`` returns to the form, ``keep`` puts the file into another addon, ``more`` are the buttons after a success.
 * ``use`` returns what opens the file in another addon, if one can use it.
 * If somebody asked for a download, it starts by itself, but not with ``quiet``: then the task was started earlier.
 * @param {Job} job
 * @param {{ quiet?: boolean, owner: () => { id: string, name: string } | null, back: () => void, keep?: () => unknown, use?: (job: Job) => (() => unknown) | undefined, more: { label: string, run: () => void }[], fixes?: Fixes }} options
 */
export function resultCard(job, { owner, back, keep, use, more, fixes, quiet = false }) {
  return jobCard(job, now => {
    const help = fixes && helpPanel(now, fixes);
    if (now.state !== 'succeeded') return [...jobProblem(now, { label: t('Back'), run: back }), help];
    const place = owner();
    if (now.file && now.result.download && !quiet) { if (now.result.download === 'each' && now.result.entries.length) void downloadEach(now); else downloadJob(now); }
    const next = now.file ? use?.(now) : undefined;
    return [h('h2', { class: 'row' }, icon('circle-check'), t('Finished')), h('p', {}, summary(now)),
      now.result.folder && now.result.files.some((/** @type {Result} */ file) => file.state === 'done') && h('p', { class: 'soft' }, t`Saved in “${now.result.folder} / ${now.result.inside}”.`),
      h('div', { class: 'row' }, now.file && button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => downloadJob(now) }),
        now.file && now.result.entries?.length > 0 && button({ label: t('Download one by one'), icon: 'download', onClick: () => { void downloadEach(now); } }),
        now.file && keep && button({ label: t('Save in Veil'), icon: 'inbox', onClick: () => { void keep(); } }),
        next && button({ label: t('Use in another tool'), icon: 'wrench', onClick: () => { void next(); } }),
        now.result.folder && place && button({ label: t`Open ${place.name}`, icon: 'folder', onClick: () => { location.hash = `#/${place.id}`; } }),
        more.map(({ label, run }) => button({ label, onClick: run }))), help,
      h('ul', { class: 'list' }, now.result.files.map((/** @type {Result} */ result) => resultRow(now, result)))];
  });
}
