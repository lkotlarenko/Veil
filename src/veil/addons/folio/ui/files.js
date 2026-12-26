/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Chapters as files, and backups of the library.

import { many, t } from '../../kit/i18n.js';

/** @typedef {import('./parts.js').Host} Host @typedef {import('../../../web/static/kit/events.js').Job} Job @typedef {import('../../../web/static/kit/dom.js').Child} Child */

/** @param {Job} job */
const ended = job => ['succeeded', 'failed', 'cancelled', 'interrupted'].includes(job.state);

/** Show a job inside of a dialog, and then what came of it. @param {Host} host @param {{ body: HTMLElement, close: () => void }} dialog @param {Job} job @param {(job: Job) => Child[]} done */
function follow(host, dialog, job, done) {
  const { h, fill, button } = host;
  const card = host.jobCard(job, now => {
    if (now.state !== 'succeeded') return host.jobProblem(now, { label: t('Close'), run: () => dialog.close() });
    return [...done(now), h('div', { class: 'dialog-actions' }, button({ label: t('Done'), icon: 'check', kind: 'primary', onClick: () => dialog.close() }))];
  });
  card.element.classList.remove('card');
  fill(dialog.body, card.element);
  /** @type {HTMLElement | null} */ (card.element.querySelector('button'))?.focus();
  return { stop: card.stop };
}
/** What could not be done. @param {Host} host @param {{ failed: number, failures: { name: string, error: string }[] }} result */
const failures = ({ h }, { failed, failures: list }) => failed > 0 && h('p', { class: 'problem' }, t`${many(failed, '{n} chapter', '{n} chapters')} did not work. ${list[0]?.name}: ${list[0]?.error}`);

/** Say what comes of downloads, wherever somebody is. @param {Host} host @param {number[]} ids */
export async function download(host, ids) {
  await host.attempt(async () => {
    const { job } = await host.api('download', { ids });
    host.toast(ids.length === 1 ? t('The chapter is being downloaded.') : t`${many(ids.length, '{n} chapter', '{n} chapters')} are being downloaded. You can go on in the meantime.`);
    const stop = host.watchJob(job, now => {
      if (!ended(now)) return;
      stop();
      const result = /** @type {any} */ (now.result);
      if (now.state === 'failed') host.toast(now.error, { problem: true });
      else if (now.state === 'succeeded') host.toast(result.failed ? t`${many(result.failed, '{n} chapter', '{n} chapters')} could not be downloaded. ${result.failures[0]?.error || ''}` : t('Downloaded. You can read it without the internet now.'), { problem: result.failed > 0 });
    });
  });
}

/** Save chapters somewhere else. @param {Host} host @param {number[]} ids */
export async function saveChapters(host, ids) {
  const { h, icon } = host;
  const keepers = await host.keepers('book').catch(() => []);
  const chosen = await host.choose(t`Save ${many(ids.length, '{n} chapter', '{n} chapters')}`, [
    { value: '', label: t('On this device'), note: ids.length === 1 ? t('As one file') : t('As a ZIP file'), icon: 'download' },
    ...keepers.map(({ id, name }) => ({ value: id, label: t`In ${name}`, icon: 'inbox' })),
    { value: '/', label: t('In a folder of the Gallery'), note: t('Each page as a picture'), icon: 'images' },
  ]);
  if (chosen === undefined) return;
  const place = chosen === '/' ? await host.chooseSharedFolder({ inside: t('title of the chapter'), choose: true }) : null;
  if (chosen === '/' && !place) return;
  await host.attempt(async () => {
    const { job } = await host.api('export', { ids, to: chosen === '/' ? '' : chosen, folder: place?.folder.id || '' });
    const dialog = host.openDialog({ title: t('Save chapters'), content: [] });
    dialog.body.classList.add('fill');
    const { stop } = follow(host, dialog, job, now => {
      const result = /** @type {any} */ (now.result);
      if (!result.to && !place) host.downloadJob(now);
      const text = place ? t`${many(result.saved, '{n} picture', '{n} pictures')} saved in “${result.folder}”.` : result.to ? t`In ${keepers.find(keeper => keeper.id === result.to)?.name || t('the other addon')} now.` : t`“${result.name}” is on its way to your downloads.`;
      return [h('h2', { class: 'row' }, icon('circle-check'), t('Saved')), h('p', { class: 'any-name' }, text), failures(host, result)];
    });
    await dialog.closed;
    stop();
  });
}

/** @param {Host} host */
export async function saveBackup(host) {
  await host.attempt(async () => {
    const { job } = await host.api('backup', {});
    const { h, icon, button } = host;
    const dialog = host.openDialog({ title: t('Save a backup'), content: [] });
    dialog.body.classList.add('fill');
    const { stop } = follow(host, dialog, job, now => {
      host.downloadJob(now);
      return [h('h2', { class: 'row' }, icon('circle-check'), t('Backup saved')), h('p', {}, t`“${now.file}” is on its way to your downloads. It has your library, what you read, shelves, notes and bookmarks. It has no comics and no passwords.`),
        h('div', {}, button({ label: t('Download again'), icon: 'download', onClick: () => host.downloadJob(now) }))];
    });
    await dialog.closed;
    stop();
  });
}

/** @param {Host} host @returns {Promise<void>} */
export async function restoreBackup(host) {
  const { h, icon, button } = host;
  let stop = () => {};
  const go = button({ label: t('Restore'), icon: 'rotate-ccw-clock', kind: 'primary', disabled: true, onClick: () => { void host.attempt(async () => {
    go.disabled = true;
    const { job } = await host.api('restore', { file: field.files()[0].ref });
    stop = follow(host, dialog, job, now => {
      const result = /** @type {{ works: number, missing: string[], extensions: string[] }} */ (/** @type {unknown} */ (now.result));
      return [h('h2', { class: 'row' }, icon('circle-check'), t`${many(result.works, '{n} work', '{n} works')} restored`),
        result.missing.length > 0 && h('p', { class: 'any-name' }, t`Not here: ${result.missing.map(name => `“${name}”`).join(', ')}. Choose this folder in the settings of Folio, then restore the backup again.`),
        result.extensions.length > 0 && h('p', { class: 'any-name' }, t`Some works need extensions that are not installed: ${result.extensions.join(', ')}.`)];
    }).stop;
  }); } });
  const field = host.fileField({ kinds: ['backup', 'text'], most: 1, changed: files => { go.disabled = !files.length; } });
  const dialog = host.openDialog({ title: t('Restore a backup'), content: [h('p', { class: 'soft' }, t('Choose a backup of Folio (.json) or of the app Aidoku (.aib). Nothing in your library is lost: what you have read stays read.')), field.element, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  void field.load();
  await dialog.closed;
  stop();
}
