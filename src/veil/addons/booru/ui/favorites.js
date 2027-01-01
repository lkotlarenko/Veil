/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Saved posts as files on the computer that runs Veil.

import { t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/shell/host.js').Host} Host @typedef {import('./index.js').Source} Source */
/** @typedef {{ on: boolean, details: boolean, folder: string, chosen: boolean, inside: string, folders: { id: string, name: string }[] }} State */

/** @param {Host} host @param {Source | null} source @param {(job: import('../../../web/static/kit/events.js').Job, loud?: boolean) => void} follow */
export async function openFavorites(host, source, follow) {
  const { h, button, fill } = host;
  /** @type {State} */
  let state = await host.api('favorites');
  const where = h('div', { class: 'stack stack-tight fill' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  /** @param {() => Promise<unknown>} action */
  const attempt = async action => { try { await action(); fill(problem); } catch (error) { fill(problem, host.explain(error)); } };
  /** @param {string} name @param {boolean} value */
  const set = (name, value) => attempt(() => host.saveSettings({ [name]: value }));
  const on = host.switchField({ label: t('Also store saved posts as files'), help: t('The next time you choose the star, Veil also keeps the picture or video.'), checked: state.on, onChange: value => { void set('keep_favorites', value).then(draw); } });
  const details = host.switchField({ label: t('Store the tags beside each file'), help: t('As a small text file with the tags and the address of the post.'), checked: state.details, onChange: value => { void set('favorite_details', value); } });
  const now = button({ label: t('Store the saved posts of this source now'), icon: 'folder-down', onClick: () => attempt(async () => { const { job } = await host.api('favorites/keep', { source: source?.id }); follow(job, true); dialog.close(); }) });
  const draw = () => {
    fill(where, h('h3', {}, t('Folder')), h('p', { class: 'any-name' }, state.folder ? `${state.folder} / ${state.inside}` : state.folders.length ? t('Choose a folder for your favorites first.') : t('There is no folder to save files in. Add one in the Gallery first.')),
      state.folders.length > 0 && button({ label: state.folder ? t('Change') : t('Choose a folder'), about: t('Folder'), icon: 'folder', onClick: choose }));
    now.hidden = !on.input.checked || !state.folder || !source;
  };
  const choose = async () => {
    const chosen = await host.choose(t('Folder'), [...(state.chosen ? [{ value: '', label: t('Default folder'), icon: 'folder-down' }] : []), ...state.folders.map(one => ({ value: one.id, label: one.name, icon: 'folder' }))]);
    if (chosen === undefined) return;
    await attempt(async () => { state = await host.api('favorites/folder', { folder: chosen }); });
    draw();
    where.querySelector('button')?.focus();
  };
  const dialog = host.openDialog({ title: t('Favorites as files'), content: [on.element, where, details.element, now, h('p', { class: 'soft small' }, t('Every post is stored once. Files stay when you remove a post from your saved ones.')), problem] });
  dialog.body.classList.add('fill');
  draw();
  on.input.focus();
}
