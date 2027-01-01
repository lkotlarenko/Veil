/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The whole page of a tool that makes new files from chosen ones. The addon only brings its options.

import { toast } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { fileField } from './file-picker.js';
import { folderField } from './folder-field.js';

/**
 * ``read`` returns what the server needs, or a text that says what is missing. ``update`` learns about other files.
 * ``job`` is the kind of the task that makes the files. An addon with other tasks needs it. ``more`` is something of its own above the button
 * that starts, and learns about every other choice.
 * @typedef {import('./send-to.js').InputFile} InputFile
 * @typedef {import('../kit/events.js').Job} Job
 * @typedef {{ element: HTMLElement, read: () => Record<string, unknown> | string, update?: (files: InputFile[]) => void }} Options
 * @typedef {{ element: HTMLElement, update: (files: InputFile[], values: Record<string, unknown> | string) => void, show: () => unknown }} More
 * ``whole`` lets people choose a whole folder instead of single files, and shows the results of that itself in the place of the form. ``videos`` are some that can be tried out.
 * @typedef {{ element: HTMLElement, ready: () => boolean, note: () => import('../kit/dom.js').Child, videos: () => InputFile[], start: (values: Record<string, unknown>) => Promise<void>, show: () => Promise<unknown> }} Whole
 * @typedef {{ kinds: string[], inside: string, action: string, reason: string, options: (changed: () => void) => Options,
 *   job?: string, fixes?: Record<string, string>, whole?: (tool: { changed: () => void, cover: (element: HTMLElement | null) => void }) => Whole, more?: (tool: { start: () => Promise<void>, changed: () => void }) => More,
 *   estimate?: (files: InputFile[], options: Record<string, unknown>) => Promise<import('../kit/dom.js').Child> }} FileTool
 */

const GUESS_PAUSE = 400;
/**
 * @param {import('../shell/host.js').Host} host
 * @param {FileTool} tool
 * @returns {import('../shell/host.js').Page}
 */
export function fileTool(host, { kinds, inside, action, reason, options, estimate, job: kind, fixes, whole, more }) {
  let ready = false; // The parts below report changes while they are being made.
  const setup = h('div', { class: 'stack fill' });
  const work = h('div', { class: 'stack fill', hidden: true });
  const guess = h('p', { class: 'soft', role: 'status' });
  const start = button({ label: action, kind: 'primary', disabled: true, onClick: () => { void begin(); } });
  const chosen = options(() => update());
  const files = fileField({ kinds, changed: () => update() });
  const folder = folderField({ inside, both: true });
  const details = switchField({ label: t('Keep details'), help: t('Such as the date, the camera and the place. Switch this off before you share files with strangers.'), checked: true, onChange: () => update() });
  const own = more?.({ start: () => begin(), changed: () => update() });
  /** Shows something else in the place of the form, and the form again without it. @param {HTMLElement | null} element */
  const cover = element => { fill(work, element); form.hidden = !!element; work.hidden = !element; if (element) work.dataset.job = 'whole'; else { delete work.dataset.job; update(); } };
  const folderOf = whole?.({ changed: () => update(), cover });
  let isWhole = false;
  const which = folderOf && choiceField({ label: t('What to use'), options: [['', t('Files')], ['whole', t('A whole folder')]], value: '', onChange: value => { isWhole = value === 'whole'; layout(); update(); } });
  const layout = () => { files.element.hidden = place.hidden = isWhole; if (folderOf) folderOf.element.hidden = !isWhole; };
  const place = h('section', { class: 'card stack fill' }, h('h2', {}, t('Save results to')), folder.element);
  const form = h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Files')), which, files.element, folderOf?.element),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Options')), chosen.element, details.element),
    place, own?.element,
    h('div', { class: 'stack fill' }, guess, h('div', {}, start), h('p', { class: 'soft small' }, whole ? t('Your original files stay as they are, unless you decide otherwise when you have seen the results.') : t('Your original files always stay as they are.'))));
  layout();

  let timer = 0;
  let asked = 0;
  function update() {
    if (!ready) return;
    const now = isWhole && folderOf ? folderOf.videos() : files.files();
    chosen.update?.(now);
    folder.expect(now.length);
    const values = isWhole ? (folderOf?.ready() ? chosen.read() : t('Choose a folder first.')) : now.length ? chosen.read() : t('Choose files first.');
    start.disabled = typeof values === 'string';
    own?.update(now, typeof values === 'string' ? values : { details: details.input.checked, ...values });
    clearTimeout(timer);
    asked += 1;
    const mine = asked;
    if (typeof values === 'string') { fill(guess, values); return; }
    if (isWhole) { fill(guess, folderOf?.note()); return; }
    fill(guess, estimate ? t('Estimating the size…') : '');
    if (estimate) timer = window.setTimeout(async () => {
      let answer;
      try { answer = await estimate(now, values); } catch (error) { answer = explain(error); }
      if (mine === asked) fill(guess, answer);
    }, GUESS_PAUSE);
  }

  /** The files that were started last, to try some of them again. @type {Record<string, unknown> | null} */
  let last = null;
  /** @param {Job} job @param {boolean} [quiet] */
  function follow(job, quiet = false) {
    work.dataset.job = job.id;
    const again = () => { form.hidden = false; work.hidden = true; delete work.dataset.job; fill(work); host.focusElement(start.disabled ? /** @type {HTMLElement} */ (form.querySelector('button')) : start); };
    const { element } = host.resultCard(job, { quiet, owner: folder.owner, back: again, ...(fixes && last ? { fixes: { labels: fixes, run: some => send({ ...last, files: Object.keys(some), fixes: some }) } } : {}), more: [{ label: t('More files'), run: () => { files.set([]); again(); } }] });
    fill(work, element);
    form.hidden = true;
    work.hidden = false;
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  }

  async function begin() {
    const values = chosen.read();
    if (typeof values === 'string') return;
    if (isWhole && folderOf) {
      start.disabled = true;
      try { await folderOf.start({ details: details.input.checked, ...values }); } catch (error) { toast(explain(error), { problem: true }); } finally { start.disabled = false; }
      return;
    }
    await send({ files: files.files().map(file => file.ref), ...folder.question(), details: details.input.checked, ...values });
  }

  /** @param {Record<string, unknown>} question */
  async function send(question) {
    start.disabled = true;
    try {
      const reply = await host.api('start', question);
      last = question;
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
      await Promise.all([files.load(), folder.load(), checkPrograms(), own?.show(), folderOf?.show()]);
      const running = host.runningJob(kind);
      if (running && !work.dataset.job) follow(running, true);
      else update();
    },
    receive: given => { if (work.dataset.job) return; if (isWhole) /** @type {HTMLElement | null} */ (which?.querySelector('button'))?.click(); files.set(given.filter(file => kinds.includes(file.kind))); host.focusElement(start.disabled ? /** @type {HTMLElement} */ (chosen.element.querySelector('button') || files.element.querySelector('button')) : start); },
  };
}
