/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The whole page of a tool that makes new files from chosen ones. The addon only brings its options.

import { toast } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { fileField } from './file-picker.js';
import { folderField } from './folder-field.js';

/**
 * ``read`` returns what the server needs, or a text that says what is missing. ``update`` learns about other files.
 * @typedef {import('./send-to.js').InputFile} InputFile
 * @typedef {import('../kit/events.js').Job} Job
 * @typedef {{ element: HTMLElement, read: () => Record<string, unknown> | string, update?: (files: InputFile[]) => void }} Options
 * @typedef {{ kinds: string[], inside: string, action: string, reason: string, options: (changed: () => void) => Options,
 *   estimate?: (files: InputFile[], options: Record<string, unknown>) => Promise<import('../kit/dom.js').Child> }} FileTool
 */

const GUESS_PAUSE = 400;
/**
 * @param {import('../shell/host.js').Host} host
 * @param {FileTool} tool
 * @returns {import('../shell/host.js').Page}
 */
export function fileTool(host, { kinds, inside, action, reason, options, estimate }) {
  let ready = false; // The parts below report changes while they are being made.
  const setup = h('div', { class: 'stack fill' });
  const work = h('div', { class: 'stack fill', hidden: true });
  const guess = h('p', { class: 'soft', role: 'status' });
  const start = button({ label: action, kind: 'primary', disabled: true, onClick: () => { void begin(); } });
  const chosen = options(() => update());
  const files = fileField({ kinds, changed: () => update() });
  const folder = folderField({ inside });
  const details = switchField({ label: t('Keep details'), help: t('Such as the date, the camera and the place. Switch this off before you share files with strangers.'), checked: true });
  const form = h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Files')), files.element),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('What you want')), chosen.element, details.element),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Where the results go')), folder.element),
    h('div', { class: 'stack fill' }, guess, h('div', {}, start), h('p', { class: 'soft small' }, t('Your original files always stay as they are.'))));

  let timer = 0;
  let asked = 0;
  function update() {
    if (!ready) return;
    const now = files.files();
    chosen.update?.(now);
    const values = now.length ? chosen.read() : t('Choose files first.');
    start.disabled = typeof values === 'string';
    clearTimeout(timer);
    asked += 1;
    const mine = asked;
    if (typeof values === 'string') { fill(guess, values); return; }
    fill(guess, estimate ? t('Estimating the size…') : '');
    if (estimate) timer = window.setTimeout(async () => {
      let answer;
      try { answer = await estimate(now, values); } catch (error) { answer = explain(error); }
      if (mine === asked) fill(guess, answer);
    }, GUESS_PAUSE);
  }

  /** @param {Job} job */
  function follow(job) {
    work.dataset.job = job.id;
    const again = () => { form.hidden = false; work.hidden = true; delete work.dataset.job; fill(work); host.focusElement(start.disabled ? /** @type {HTMLElement} */ (form.querySelector('button')) : start); };
    const { element } = host.resultCard(job, { owner: folder.owner, back: again, more: [{ label: t('More files'), run: () => { files.set([]); again(); } }] });
    fill(work, element);
    form.hidden = true;
    work.hidden = false;
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  }

  async function begin() {
    const values = chosen.read();
    if (typeof values === 'string') return;
    start.disabled = true;
    try {
      const reply = await host.api('start', { files: files.files().map(file => file.ref), folder: folder.value()?.id || '', details: details.input.checked, ...values });
      follow(reply.job);
    } catch (error) { toast(explain(error), { problem: true }); } finally { start.disabled = false; }
  }

  const checkPrograms = async () => {
    const card = await host.setupCard(reason, () => { void checkPrograms(); update(); });
    fill(setup, card);
  };

  ready = true;
  fill(host.root, h('div', { class: 'tool' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), setup, form, work));
  return {
    show: async () => {
      await Promise.all([files.load(), folder.load(), checkPrograms()]);
      const running = host.runningJob();
      if (running && !work.dataset.job) follow(running);
      else update();
    },
    receive: given => { if (work.dataset.job) return; files.set(given.filter(file => kinds.includes(file.kind))); host.focusElement(start.disabled ? /** @type {HTMLElement} */ (chosen.element.querySelector('button') || files.element.querySelector('button')) : start); },
  };
}
