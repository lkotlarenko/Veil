/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Packages of cards: in and out.

import { some } from './parts.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 */

/** Follow a task inside of the dialog. @param {Host} host @param {{ body: HTMLElement }} dialog @param {Job} job @param {(job: Job) => import('../../../web/static/kit/dom.js').Child[]} finished */
function follow(host, dialog, job, finished) {
  const card = host.jobCard(job, finished);
  card.element.classList.remove('card');
  host.fill(dialog.body, card.element);
  /** @type {HTMLElement | null} */ (card.element.querySelector('button'))?.focus();
  return card.stop;
}

/** @param {Host} host @param {InputFile[]} [files] */
export async function importCards(host, files) {
  const { h, fill, button } = host;
  let progress = true;
  let stop = () => {};
  const problem = h('p', { class: 'problem', role: 'alert' });
  const go = button({ label: 'Import', icon: 'upload', kind: 'primary', disabled: true, onClick: async () => {
    go.disabled = true;
    fill(problem);
    try { stop = follow(host, dialog, (await host.api('import', { files: field.files().map(file => file.ref), progress })).job, done); } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
  } });
  const field = host.fileField({ kinds: ['deck'], most: 1, changed: chosen => { go.disabled = !chosen.length; } });
  const choice = host.switchField({ label: 'Also take over what was learned', help: 'Cards then come back when they were due before. Otherwise, all of them are new.', checked: true, onChange: on => { progress = on; } });
  /** @param {Job} job */
  const done = job => {
    if (job.state !== 'succeeded') return host.jobProblem(job, { label: 'Close', run: () => dialog.close() });
    const result = /** @type {any} */ (job.result);
    const notes = [
      result.updated > 0 && `${some(result.updated, 'card text was', 'card texts were')} updated.`, result.same > 0 && `${some(result.same, 'note was', 'notes were')} there already.`,
      result.media > 0 && `With ${some(result.media, 'picture or sound', 'pictures and sounds')}.`,
      result.left_out > 0 && `${some(result.left_out, 'file was', 'files were')} left out, because Veil only shows pictures and sound.`,
      result.skipped > 0 && `${some(result.skipped, 'note was', 'notes were')} left out, because Veil cannot show ${result.skipped === 1 ? 'it' : 'them'}.`,
    ].filter(Boolean);
    return [h('h2', { class: 'row' }, host.icon('circle-check'), result.cards ? `${some(result.cards, 'card')} added` : 'Nothing new'), notes.length > 0 && h('ul', { class: 'stack stack-tight' }, notes.map(note => h('li', {}, note))),
      h('div', { class: 'dialog-actions' }, button({ label: 'Done', kind: 'primary', onClick: () => dialog.close() }))];
  };
  const dialog = host.openDialog({ title: 'Import cards', content: [h('p', { class: 'soft' }, 'Choose a package from Anki. Its name ends with .apkg.'), field.element, choice.element, problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  void field.load();
  if (files) field.set(files.slice(0, 1));
  await dialog.closed;
  stop();
}

/** @param {Host} host @param {import('./parts.js').Deck} [deck] */
export async function exportCards(host, deck) {
  const { h, fill, button } = host;
  const options = { progress: false, media: true, to: '' };
  let stop = () => {};
  const problem = h('p', { class: 'problem', role: 'alert' });
  const keepers = await host.keepers().catch(() => []);
  const go = button({ label: 'Export', icon: 'download', kind: 'primary', first: true, onClick: async () => {
    go.disabled = true;
    fill(problem);
    try { stop = follow(host, dialog, (await host.api('export', { deck: deck?.id || 0, ...options })).job, done); } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
  } });
  /** @param {Job} job */
  const done = job => {
    if (job.state !== 'succeeded') return host.jobProblem(job, { label: 'Close', run: () => dialog.close() });
    const result = /** @type {any} */ (job.result);
    const place = keepers.find(keeper => keeper.id === result.to)?.name;
    if (!place) host.downloadJob(job);
    return [h('h2', { class: 'row' }, host.icon('circle-check'), `${some(result.cards, 'card')} exported`), h('p', {}, place ? `“${result.name}” is in ${place} now.` : `“${result.name}” is on its way to your downloads.`),
      h('div', { class: 'dialog-actions' }, !place && button({ label: 'Download again', icon: 'download', onClick: () => host.downloadJob(job) }), button({ label: 'Done', kind: 'primary', onClick: () => dialog.close() }))];
  };
  const dialog = host.openDialog({ title: deck ? `Export “${deck.short}”` : 'Export all cards', content: [
    h('p', { class: 'soft' }, 'You get a package that Anki and Veil can open.'),
    host.switchField({ label: 'Pictures and sound', checked: true, onChange: on => { options.media = on; } }).element,
    host.switchField({ label: 'What you learned', help: 'Leave it off if you give the package to somebody else.', checked: false, onChange: on => { options.progress = on; } }).element,
    keepers.length > 0 && host.choiceField({ label: 'Save', options: [['', 'On this device'], ...keepers.map(({ id, name }) => /** @type {[string, string]} */ ([id, `In ${name}`]))], value: '', onChange: value => { options.to = value; } }),
    problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  stop();
}
