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

const MOST = 20;
/** What can become cards: packages from Anki, and tables. */
const ENDINGS = ['.apkg', '.colpkg', '.csv', '.tsv', '.txt'];

/** Whether a file of this device can become cards. @param {File} file */
export const isDeck = file => ENDINGS.some(ending => file.name.toLowerCase().endsWith(ending));

/** Bring cards in. Files that somebody dropped on the page start at once. @param {Host} host @param {{ files?: InputFile[], dropped?: File[] }} [given] */
export async function importCards(host, { files, dropped } = {}) {
  const { h, fill, button } = host;
  let progress = true;
  /** @type {(() => void)[]} */
  const stops = [];
  const problem = h('p', { class: 'problem', role: 'alert' });
  /** What happened to one file. @param {Job} job */
  const done = job => {
    if (job.state !== 'succeeded') return [h('h2', { class: 'row' }, host.icon(job.state === 'failed' ? 'triangle-exclamation-point' : 'x'), job.state === 'failed' ? t('That did not work') : t('Stopped')), h('p', { class: 'any-name' }, job.title), h('p', {}, job.state === 'failed' ? job.error : t('Nothing was changed.'))];
    const result = /** @type {any} */ (job.result);
    const notes = [
      result.decks.length > 0 && t`In ${result.decks.slice(0, 3).map((/** @type {string} */ name) => name.replaceAll('::', ' › ')).join(', ')}${result.deck_count > 3 ? ' …' : ''}`,
      result.updated > 0 && t`${many(result.updated, '{n} card text was', '{n} card texts were')} updated.`, result.same > 0 && t`${many(result.same, '{n} note was', '{n} notes were')} there already.`,
      result.media > 0 && t`With ${many(result.media, '{n} picture or sound', '{n} pictures and sounds')}.`,
      result.left_out > 0 && t`${many(result.left_out, '{n} file was', '{n} files were')} left out, because Veil only shows pictures and sound.`,
      result.skipped > 0 && many(result.skipped, '{n} note was left out, because Veil cannot show it.', '{n} notes were left out, because Veil cannot show them.'),
    ].filter(Boolean);
    return [h('h2', { class: 'row' }, host.icon('circle-check'), result.cards ? t`${many(result.cards, '{n} card', '{n} cards')} added` : t('Nothing new')), notes.length > 0 && h('ul', { class: 'stack stack-tight any-name' }, notes.map(note => h('li', {}, note)))];
  };
  /** One file after another, each with its own progress. @param {InputFile[]} chosen */
  const start = async chosen => {
    go.disabled = true;
    fill(problem);
    const close = button({ label: t('Close'), onClick: () => dialog.close() });
    const actions = h('div', { class: 'dialog-actions' }, close);
    /** @type {HTMLElement[]} */
    const cards = [];
    let left = 0;
    for (const file of chosen) {
      try {
        const { job } = await host.api('import', { files: [file.ref], progress });
        left += 1;
        const card = host.jobCard(job, ended => {
          left -= 1;
          // Now there is nothing to wait for any more.
          if (!left && cards.length === chosen.length) { const last = button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }); const focused = !dialog.body.contains(document.activeElement) || !!document.activeElement?.closest('.cd-import'); fill(actions, last); if (focused) queueMicrotask(() => last.focus()); }
          return done(ended);
        });
        stops.push(card.stop);
        cards.push(card.element);
      } catch (error) {
        if (chosen.length === 1) { fill(problem, host.explain(error)); go.disabled = false; return; }
        cards.push(h('section', { class: 'stack fill' }, h('h2', { class: 'any-name' }, file.name), h('p', { class: 'problem' }, host.explain(error))));
      }
    }
    if (!left) fill(actions, button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }));
    for (const card of cards) card.classList.remove('card');
    fill(dialog.body, h('div', { class: 'stack fill cd-import' }, cards), actions);
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('button'))?.focus();
  };
  const go = button({ label: t('Import'), icon: 'upload', kind: 'primary', disabled: true, onClick: () => { void start(field.files()); } });
  const field = host.fileField({ kinds: ['deck', 'text'], endings: ENDINGS, most: MOST, changed: chosen => { go.disabled = !chosen.length; } });
  const choice = host.switchField({ label: t('Include learning progress'), help: t('Cards then come back when they were due before. Otherwise, all of them are new.'), checked: true, onChange: on => { progress = on; } });
  const dialog = host.openDialog({ title: t('Import cards'), content: [h('p', { class: 'soft' }, t('Choose packages from Anki (.apkg), or tables with a front and a back in each line (.csv or .tsv).')), field.element, choice.element, problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  void field.load();
  if (files) field.set(files.slice(0, MOST));
  if (dropped) { await field.send(dropped.slice(0, MOST)); if (dialog.element.open && field.files().length) await start(field.files()); }
  await dialog.closed;
  for (const stop of stops) stop();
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
    host.switchField({ label: t('What you learned'), help: t('Leave it off if you give the package to someone else.'), checked: false, onChange: on => { options.progress = on; } }).element,
    keepers.length > 0 && host.choiceField({ label: t('Save'), options: [['', t('On this device')], ...keepers.map(({ id, name }) => /** @type {[string, string]} */ ([id, t`In ${name}`]))], value: '', onChange: value => { options.to = value; } }),
    problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  stop();
}
