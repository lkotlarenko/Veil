/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All folders in one place: which ones the tools use, their names in Veil, the usual one for new files, and who may open them.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { askText, choose } from '../kit/choose.js';
import { ask, openDialog, showLoading, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { pickFolder } from '../kit/folders.js';
import { choiceField } from '../kit/form.js';
import { many, t } from '../kit/i18n.js';
import { createOrder } from '../kit/order.js';
import { attempt, section } from './settings-parts.js';
import { rightOf, rights } from './settings-users.js';

/** @typedef {import('../kit/folders.js').Folder & { real: string, main: boolean, free: number | null, change: boolean, usable: boolean }} Folder */
/** @typedef {{ addon: { id: string, name: string, icon: string }, setting: string, label: string, help: string, shared: boolean, maximum: number, folders: Folder[] }} Group */
/** @typedef {{ groups: Group[], chooses: boolean, main: boolean }} State */

const API = '/api/my-folders';

/** Who may open one folder. @param {Group} group @param {Folder} folder */
async function openAccess({ addon }, folder) {
  /** @type {import('./settings-users.js').Users} */
  const users = await api('/api/users');
  const people = users.profiles.filter(profile => !profile.owner);
  if (!people.length) {
    openDialog({ title: t`Who may open “${folder.name}”?`, content: [h('p', {}, t('Only you use this Veil. As soon as you add a person, you can open folders for them here.')), h('p', {}, h('a', { class: 'button', href: '#/settings/users/people' }, icon('users'), t('Add a person')))] });
    return;
  }
  /** @type {Map<string, string>} */
  const wanted = new Map();
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = async () => {
    try {
      for (const profile of people) {
        const right = wanted.get(profile.id);
        if (right === undefined) continue;
        const given = profile.folders.map(one => (one.id === folder.id && one.addon === addon.id ? { ...one, open: right !== 'none', change: right === 'change' } : one)).filter(one => one.open);
        await api('/api/users/folders', { id: profile.id, folders: given.map(one => ({ addon: one.addon, folder: one.id, change: one.change })) });
      }
      toast(t('Saved.'));
      dialog.close();
    } catch (error) { fill(problem, explain(error)); }
  };
  const dialog = openDialog({ title: t`Who may open “${folder.name}”?`, content: [h('p', { class: 'soft' }, t('“Look and change” also allows adding, editing, moving and deleting files.')),
    people.map(profile => { const now = profile.folders.find(one => one.id === folder.id && one.addon === addon.id); return choiceField({ label: profile.name, options: rights(), value: now ? rightOf(now) : 'none', onChange: right => { wanted.set(profile.id, right); } }); })].flat(),
  foot: [problem, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', onClick: () => { void save(); } })] });
}

/** @param {{ changed: (addon: import('./host.js').AddonInfo) => void, list: () => import('./settings-addons.js').AddonList }} shell @returns {import('./settings.js').Part} */
export function foldersPart(shell) {
  const usual = h('div', { class: 'stack fill' });
  const lists = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'settings-part' }, section(t('Default folder'), 'folder-down', h('p', { class: 'soft' }, t('New files go there whenever you have not chosen another folder: from the Gallery, the Editor, Fetch, the Downloader, Scan, Drop and other tools.')), usual),
    section(t('Your folders'), 'folder', lists));
  /** @type {State | null} */
  let state = null;
  let known = '';

  /** @param {State} next @param {boolean} [quiet] what is on the page is right already */
  const show = (next, quiet = false) => {
    const news = JSON.stringify(next);
    if (news === known) return;
    known = news;
    state = next;
    if (quiet) return;
    const focus = /** @type {HTMLElement | null} */ (document.activeElement);
    const at = element.contains(focus) ? focus?.closest('[data-folder]') : null;
    const back = at instanceof HTMLElement ? at.dataset.folder : '';
    drawUsual();
    drawLists();
    if (back) /** @type {HTMLElement | null} */ (element.querySelector(`[data-folder="${back}"] button`) || element.querySelector('button'))?.focus();
  };
  const load = async (quiet = false) => { show(await api(API), quiet); };

  const everything = () => {
    /** @type {Map<string, Folder>} */
    const found = new Map();
    for (const { folders } of state?.groups || []) for (const folder of folders) if (folder.usable && folder.change && !folder.missing) found.set(folder.id, folder);
    return [...found.values()];
  };
  const drawUsual = () => {
    const all = everything();
    const main = all.find(folder => folder.main);
    const change = button({ label: main ? t('Change') : t('Choose'), about: t('Default folder'), icon: 'folder', onClick: () => { void attempt(async () => {
      const id = await choose(t('Default folder'), [{ value: '', label: t('No default folder'), icon: 'x', note: t('Veil uses the folder that you used last.') }, ...all.map(folder => ({ value: folder.id, label: folder.name, icon: 'folder', note: folder.free === null ? undefined : t`${sizeText(folder.free)} free` }))], main?.id || '');
      if (id === undefined) return;
      show(await api(`${API}/main`, { id }));
      toast(t('Saved.'));
      usual.querySelector('button')?.focus();
    }); } });
    fill(usual, h('div', { class: 'row' }, icon(main ? 'folder' : 'info'), h('span', { class: 'grow any-name' }, main ? h('strong', {}, main.name) : all.length ? t('None. Veil uses the folder that you used last.') : t('Add a folder below first.')), all.length > 0 && change));
  };

  /** @param {Group} group @param {string[]} ids @param {boolean} [quiet] */
  const store = async (group, ids, quiet = false) => {
    const { values } = await api('/api/settings', { addon: group.addon.id, values: { [group.setting]: ids } });
    const addon = shell.list().addons.find(one => one.id === group.addon.id);
    if (addon) { addon.values = values; shell.changed(addon); }
    await load(quiet);
  };
  /** @param {Group} group @param {Folder} folder */
  const more = (group, folder) => attempt(async () => {
    const chooses = state?.chooses;
    const what = await choose(folder.name, [
      { value: 'name', label: t('Change the name in Veil'), icon: 'pencil', note: t('The folder on the computer keeps its name.') },
      ...(folder.usable && folder.change && !folder.main ? [{ value: 'main', label: t('Use as default folder'), icon: 'folder-down' }] : []),
      ...(chooses && group.shared ? [{ value: 'who', label: t('Who may open it'), icon: 'users' }] : []),
      ...(chooses ? [{ value: 'remove', label: t('Remove from this list'), icon: 'x', note: t('The folder and its files stay on the computer.') }] : [])]);
    if (what === 'name') await askText({ title: t('Name in Veil'), label: t('Name'), value: folder.name, confirm: t('Save'), maxLength: 60, help: t`On the computer it is called “${folder.real}”. Leave this empty to use that name.` }, async (/** @type {string} */ name) => { show(await api(`${API}/name`, { id: folder.id, name })); });
    if (what === 'main') { show(await api(`${API}/main`, { id: folder.id })); toast(t`New files go to “${folder.name}” now.`); }
    if (what === 'who') await openAccess(group, folder);
    if (what === 'remove' && await ask({ title: t`Remove “${folder.name}” from ${group.addon.name}?`, text: t('The folder and its files stay on the computer. What Veil knows about them, such as tags, goes away.'), confirm: t('Remove') })) await store(group, group.folders.filter(one => one !== folder).map(one => one.id));
  });

  const drawLists = () => {
    const groups = (state?.groups || []).filter(group => state?.chooses || group.folders.length);
    fill(lists, !groups.length && h('p', { class: 'soft' }, t('Nobody has opened a folder for you yet. The owner of this Veil can do that.')), groups.map(group => {
      const order = createOrder({ label: group.addon.name, name: (/** @type {Folder} */ folder) => folder.name,
        row: folder => [icon(folder.missing ? 'triangle-exclamation-point' : 'folder'), h('span', { class: 'grow stack stack-none', data: { folder: folder.id } }, h('strong', { class: 'any-name' }, folder.name),
          h('span', { class: 'soft small any-name' }, [folder.missing ? t('cannot be opened now') : folder.free !== null && t`${sizeText(folder.free)} free`, folder.name !== folder.real && t`on the computer: ${folder.real}`, !folder.change && t('only to look at')].filter(Boolean).join(' · ')),
          folder.main && h('span', {}, h('span', { class: 'badge' }, t('Default folder')))),
        h('span', { data: { folder: folder.id } }, button({ label: t('More'), about: folder.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void more(group, folder); } }))],
        fixed: !state?.chooses, changed: items => { void attempt(() => store(group, items.map(one => one.id), true)); } });
      order.set(group.folders);
      const add = button({ label: t('Add folder'), about: group.addon.name, icon: 'plus', onClick: () => { void attempt(async () => {
        const folder = await pickFolder();
        if (folder && !group.folders.some(one => one.id === folder.id)) await store(group, [...group.folders.map(one => one.id), folder.id]);
      }); } });
      return h('section', { class: 'stack stack-tight fill', data: { option: group.addon.id } }, h('h3', { class: 'row' }, icon(group.addon.icon), group.addon.name, h('span', { class: 'soft small' }, many(group.folders.length, '{n} folder', '{n} folders'))),
        group.help && h('p', { class: 'soft small' }, group.help), group.folders.length > 0 && order.element, state?.chooses && group.folders.length < group.maximum && h('div', {}, add));
    }));
  };

  showLoading(lists);
  const failed = (/** @type {unknown} */ error) => { fill(lists, h('p', { class: 'problem' }, explain(error))); };
  load().catch(failed);
  const stop = onNews('addons', () => { load().catch(failed); });
  return { element, stop };
}
