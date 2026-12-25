/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The removal of Veil from this computer: a backup first, then what happens to the data, and one more question.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { ask, openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { makeForm } from './settings-backup.js';
import { farewell } from './upkeep.js';

/** @param {import('./upkeep.js').Update} update */
export const whyNotRemoved = update => (update.installed ? t('Veil can only be removed at the computer where it is installed. Open this page there.')
  : t('This copy of Veil was not installed with an installer. Quit it and delete its folder.'));

/** Ask what happens to the data, and remove Veil. */
export async function openUninstall() {
  /** @type {import('./upkeep.js').Update} */
  const update = await api('/api/update');
  if (!update.can_remove) {
    openDialog({ title: t('Uninstall Veil'), content: [h('p', {}, whyNotRemoved(update))] });
    return;
  }
  const others = (await api('/api/users')).profiles.length > 1;
  const area = h('div', { class: 'stack fill' });
  let saved = false;

  /** @param {boolean} deleteData */
  const remove = deleteData => attempt(async () => {
    const sure = await ask(deleteData ? { title: t('Remove Veil and everything in it?'), confirm: t('Yes, remove everything'),
      text: `${others ? t('The settings and saved items of everybody who uses this Veil are deleted.') : t('Your settings and saved items are deleted.')} ${saved ? t('Only your backup can bring them back. Check that its download has finished.') : t('You have not made a backup yet. Without one, nobody can bring them back.')}` }
      : { title: t('Remove Veil?'), confirm: t('Yes, remove Veil'), text: t('The program goes away. Your settings and saved items stay on this computer.') });
    if (!sure) return;
    await api('/api/uninstall', { delete_data: deleteData });
    farewell('circle-check', t('Veil is being removed'), deleteData ? t`${others ? t('The settings and saved items of everybody') : t('Your settings and saved items')} are deleted too. Your pictures and videos stay. You can close this page.`
      : t('Your settings and saved items stay on this computer, in case you install Veil again. You can close this page.'));
  });

  const backup = () => attempt(async () => {
    const contents = await api('/api/backup/contents');
    fill(area, h('p', {}, t('Save the backup outside of Veil, ideally on another drive. Come back here when the download has finished.')),
      makeForm(contents, () => { saved = true; }), h('div', {}, button({ label: t('Back'), icon: 'arrow-left', kind: 'quiet', first: true, onClick: () => { choose(); area.querySelector('button')?.focus(); } })));
    area.querySelector('button')?.focus();
  });

  const choose = () => fill(area,
    h('div', { class: 'stack stack-tight fill' }, saved ? h('p', { class: 'row' }, icon('circle-check'), h('span', { class: 'grow' }, t('You have saved a backup.'))) : h('p', {}, t('A backup lets you bring everything back later, also on another computer.')),
      h('div', {}, button({ label: saved ? t('Make another backup') : t('Make a backup first'), icon: 'archive', kind: saved ? '' : 'primary', onClick: () => { void backup(); } }))),
    h('p', {}, t('What should happen to your settings, saved items and password?')),
    others && h('p', {}, t('This is about everybody who uses this Veil. “Remove everything” also deletes what the others keep in Veil.')),
    h('p', { class: 'soft' }, t('Your folders with pictures and videos are never touched.')),
    h('div', { class: 'dialog-actions' },
      button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }),
      button({ label: t('Remove Veil, keep my data'), onClick: () => { void remove(false); } }),
      button({ label: t('Remove everything'), kind: 'danger', onClick: () => { void remove(true); } })));
  choose();
  const dialog = openDialog({ title: t('Uninstall Veil'), content: [area] });
}
