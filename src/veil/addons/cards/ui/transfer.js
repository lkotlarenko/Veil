/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Packages of cards: in and out.

import { many, t } from '../../kit/i18n.js';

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
  const go = button({ label: t('Import'), icon: 'upload', kind: 'primary', disabled: true, onClick: async () => {
    go.disabled = true;
    fill(problem);
    try { stop = follow(host, dialog, (await host.api('import', { files: field.files().map(file => file.ref), progress })).job, done); } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
  } });
  const field = host.fileField({ kinds: ['deck'], most: 1, changed: chosen => { go.disabled = !chosen.length; } });
  const choice = host.switchField({ label: t('Also take over what was learned'), help: t('Cards then come back when they were due before. Otherwise, all of them are new.'), checked: true, onChange: on => { progress = on; } });
  /** @param {Job} job */
  const done = job => {
    if (job.state !== 'succeeded') return host.jobProblem(job, { label: t('Close'), run: () => dialog.close() });
    const result = /** @type {any} */ (job.result);
    const notes = [
      result.updated > 0 && t`${many(result.updated, '{n} card text was', '{n} card texts were')} updated.`, result.same > 0 && t`${many(result.same, '{n} note was', '{n} notes were')} there already.`,
      result.media > 0 && t`With ${many(result.media, '{n} picture or sound', '{n} pictures and sounds')}.`,
      result.left_out > 0 && t`${many(result.left_out, '{n} file was', '{n} files were')} left out, because Veil only shows pictures and sound.`,
      result.skipped > 0 && many(result.skipped, '{n} note was left out, because Veil cannot show it.', '{n} notes were left out, because Veil cannot show them.'),
    ].filter(Boolean);
    return [h('h2', { class: 'row' }, host.icon('circle-check'), result.cards ? t`${many(result.cards, '{n} card', '{n} cards')} added` : t('Nothing new')), notes.length > 0 && h('ul', { class: 'stack stack-tight' }, notes.map(note => h('li', {}, note))),
      h('div', { class: 'dialog-actions' }, button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }))];
  };
  const dialog = host.openDialog({ title: t('Import cards'), content: [h('p', { class: 'soft' }, t('Choose a package from Anki. Its name ends with .apkg.')), field.element, choice.element, problem, h('div', { class: 'dialog-actions' }, go)] });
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
  const keepers = await host.keepers('deck').catch(() => []);
  const go = button({ label: t('Export'), icon: 'download', kind: 'primary', first: true, onClick: async () => {
    go.disabled = true;
    fill(problem);
    try { stop = follow(host, dialog, (await host.api('export', { deck: deck?.id || 0, ...options })).job, done); } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
  } });
  /** @param {Job} job */
  const done = job => {
    if (job.state !== 'succeeded') return host.jobProblem(job, { label: t('Close'), run: () => dialog.close() });
    const result = /** @type {any} */ (job.result);
    const place = keepers.find(keeper => keeper.id === result.to)?.name;
    if (!place) host.downloadJob(job);
    return [h('h2', { class: 'row' }, host.icon('circle-check'), t`${many(result.cards, '{n} card', '{n} cards')} exported`), h('p', {}, place ? t`“${result.name}” is in ${place} now.` : t`“${result.name}” is on its way to your downloads.`),
      h('div', { class: 'dialog-actions' }, !place && button({ label: t('Download again'), icon: 'download', onClick: () => host.downloadJob(job) }), button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }))];
  };
  const dialog = host.openDialog({ title: deck ? t`Export “${deck.short}”` : t('Export all cards'), content: [
    h('p', { class: 'soft' }, t('You get a package that Anki and Veil can open.')),
    host.switchField({ label: t('Pictures and sound'), checked: true, onChange: on => { options.media = on; } }).element,
    host.switchField({ label: t('What you learned'), help: t('Leave it off if you give the package to somebody else.'), checked: false, onChange: on => { options.progress = on; } }).element,
    keepers.length > 0 && host.choiceField({ label: t('Save'), options: [['', t('On this device')], ...keepers.map(({ id, name }) => /** @type {[string, string]} */ ([id, t`In ${name}`]))], value: '', onChange: value => { options.to = value; } }),
    problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  stop();
}
