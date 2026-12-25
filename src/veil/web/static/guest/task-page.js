/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A form for an addon that makes one file from others: choose files, choose options, start, get the result.

import { jobCard, jobProblem } from '../components/job-card.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/**
 * ``task`` is a function of ``tasks`` in the backend. ``options`` returns more fields for the form, and ``read``
 * their values, or a text that says what is missing. ``describe`` turns the answer of the task into a sentence.
 * @typedef {{ kinds: string[], action: string, task: string, most?: number, describe?: (answer: any) => string,
 *   options?: (changed: () => void) => { element: HTMLElement, read: () => unknown | string } }} TaskPage
 */

/** @param {import('./host.js').GuestHost} host @param {TaskPage} page */
export function taskPage(host, { kinds, action, task, most = 100, describe, options }) {
  const start = button({ label: action, kind: 'primary', disabled: true, onClick: () => { void begin(); } });
  const hint = h('p', { class: 'soft', role: 'status' });
  const work = h('div', { class: 'stack fill', hidden: true });
  /** @type {{ element: HTMLElement, read: () => unknown } | undefined} */
  let chosen;
  const update = () => {
    const values = files.files().length ? chosen?.read() : t('Choose files first.');
    start.disabled = typeof values === 'string';
    fill(hint, typeof values === 'string' ? values : '');
  };
  /** @type {import('./host.js').GivenFile[]} */
  let now = [];
  const files = host.fileField({ kinds, most, changed: next => { if (now.length || next.length) { now = next; update(); } } });
  chosen = options?.(update);
  const form = h('div', { class: 'stack fill' }, h('section', { class: 'card stack fill' }, h('h2', {}, t('Files')), files.element),
    chosen && h('section', { class: 'card stack fill' }, h('h2', {}, t('What you want')), chosen.element), h('div', { class: 'stack fill' }, hint, h('div', {}, start)));
  const back = () => { form.hidden = false; work.hidden = true; fill(work); host.focusElement(start.disabled ? /** @type {HTMLElement} */ (form.querySelector('button')) : start); };

  /** @param {import('../kit/events.js').Job} job */
  const follow = job => {
    const { element } = jobCard(job, done => (done.state !== 'succeeded' ? jobProblem(done, { label: t('Back'), run: back }) : [
      h('h2', { class: 'row' }, icon('circle-check'), t('Finished')), describe && h('p', {}, describe(done.result.answer)),
      h('div', { class: 'row' }, done.file && button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => { void host.attempt(() => host.downloadJob(done)); } }),
        done.file && button({ label: t('Save in Veil'), icon: 'inbox', onClick: () => { void host.attempt(() => host.keepJob(done)); } }), button({ label: t('Back'), onClick: back }))]));
    fill(work, element);
    form.hidden = true;
    work.hidden = false;
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  };
  const begin = async () => {
    start.disabled = true;
    try { follow(await host.startTask(task, { data: chosen?.read() ?? null, files: files.files(), title: `${action}: ${files.files()[0].name}` })); } catch (error) { toast(explain(error), { problem: true }); } finally { update(); }
  };

  return {
    element: h('div', { class: 'tool' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), form, work),
    /** Call this when the page appears. */
    show: () => { const running = host.runningJob(); if (running) follow(running); else update(); },
    /** Call this with files from other addons. @param {import('./host.js').GivenFile[]} given */
    receive: given => { back(); files.set(given.filter(file => kinds.includes(file.kind)).slice(0, most)); },
  };
}
