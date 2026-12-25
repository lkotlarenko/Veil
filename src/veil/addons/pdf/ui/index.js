/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of PDF: files are chosen once, and every tool works with them.

import { t } from '../../kit/i18n.js';
import { createArrange } from './arrange.js';
import { cleanSection, picturesSection, shrinkSection } from './tools.js';

/**
 * @typedef {import('./arrange.js').OpenFile} OpenFile
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 */

const TOOLS = [['pages', t('Pages'), 'file-stack'], ['smaller', t('Make smaller'), 'shrink'], ['details', t('Hidden details'), 'eye-off'], ['pictures', t('To pictures'), 'images']];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill } = host;
  /** What is known about files that were opened. @type {Map<string, OpenFile>} */
  const opened = new Map();
  /** @type {OpenFile[]} */
  let files = [];
  let tool = 'pages';
  let run = 0;
  let ready = false;

  const problems = h('div', { class: 'stack stack-tight fill', role: 'status' });
  const work = h('div', { class: 'stack fill', hidden: true });
  const field = host.fileField({ kinds: ['book', 'image'], endings: ['.pdf'], sorted: true, changed: next => { if (ready) void open(next); } });

  /** @param {Job} job */
  const follow = job => {
    work.dataset.job = job.id;
    const back = () => { work.hidden = true; body.hidden = false; delete work.dataset.job; fill(work); host.focusElement(/** @type {HTMLElement} */ (tabs.querySelector('[aria-pressed="true"]'))); };
    const { element } = host.resultCard(job, { owner: tools.pictures.owner, back, keep: () => host.attempt(() => host.keepJob(job)), more: [{ label: t('Back to the files'), run: back }] });
    fill(work, element);
    body.hidden = true;
    work.hidden = false;
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  };
  /** Start a task and show it. @param {string} path @param {Record<string, unknown>} data */
  const begin = async (path, data) => { await host.attempt(async () => follow((await host.api(path, data)).job)); };

  const options = { start: begin };
  const arrange = createArrange(host, options);
  const tools = { smaller: shrinkSection(host, options), details: cleanSection(host, options), pictures: picturesSection(host, options) };
  /** @type {Record<string, HTMLElement>} */
  const sections = { pages: arrange.element, smaller: tools.smaller.element, details: tools.details.element, pictures: tools.pictures.element };
  const tabs = h('div', { class: 'choice pdf-tabs', role: 'group', 'aria-label': t('Tools') }, TOOLS.map(([id, name, symbol]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { tool: id }, on: { click: () => host.go(id === 'pages' ? '' : id) } }, host.icon(symbol), name)));
  const body = h('div', { class: 'stack fill' }, h('section', { class: 'card stack fill' }, h('h2', {}, t('Files')), field.element, problems), tabs, Object.values(sections));

  const draw = () => {
    for (const tab of tabs.querySelectorAll('button')) tab.setAttribute('aria-pressed', String(tab.dataset.tool === tool));
    for (const [id, section] of Object.entries(sections)) section.hidden = id !== tool;
    if (tool === 'details') void tools.details.look();
  };
  const share = () => {
    const pdfs = files.filter(file => file.kind !== 'image');
    arrange.use(files);
    for (const item of Object.values(tools)) item.use(pdfs);
    draw();
  };

  /** Learn how many pages every file has. @param {InputFile[]} next */
  const open = async next => {
    run += 1;
    const mine = run;
    /** @type {string[]} */
    const wrong = [];
    fill(problems);
    for (const file of next) {
      if (opened.has(file.ref)) continue;
      if (file.kind === 'image') { opened.set(file.ref, { ...file, pages: 1, version: '', thumb: host.url('page', { file: file.ref, size: 'small' }) }); continue; }
      try {
        const about = await host.api(`look?${new URLSearchParams({ file: file.ref })}`);
        opened.set(file.ref, { ...file, ...about, pages: about.pages, version: about.version });
      } catch (error) { wrong.push(`${file.name}: ${host.explain(error)}`); }
      if (mine !== run) return;
    }
    files = next.flatMap(file => opened.get(file.ref) || []);
    fill(problems, wrong.map(text => h('p', { class: 'problem' }, text)));
    share();
  };

  ready = true;
  fill(host.root, h('div', { class: 'tool pdf' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), body, work));
  share();
  return {
    show: async path => {
      tool = path in sections ? path : 'pages';
      draw();
      await Promise.all([field.load(), tools.pictures.load()]);
      const running = host.runningJob();
      if (running && !work.dataset.job) follow(running);
    },
    receive: given => {
      if (work.dataset.job) return;
      field.set(given.filter(file => file.kind === 'image' || file.name.toLowerCase().endsWith('.pdf')));
      host.focusElement(/** @type {HTMLElement} */ (tabs.querySelector('[aria-pressed="true"]')));
    },
  };
}
