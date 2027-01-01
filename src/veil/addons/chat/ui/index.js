/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Chat: the chat that is open, all chats in a panel next to it, and the models in a window above it.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { portrait } from './character.js';
import { createCharacters } from './characters.js';
import { createModels } from './models.js';
import { createTalk } from './talk.js';
import { createWorkspace } from './workspace.js';

/** @typedef {import('./types.js').Overview} Overview */
/** @typedef {{ id: number, title: string, folder: number | null, pinned: boolean, changed: number, writing: boolean, waiting: boolean, character: import('./types.js').Person | null }} Row */

const PAGE = 50;

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, icon, button } = host;
  /** @type {Overview} */
  let overview = { folders: [], prompts: [], models: [], usual: '', most_files: 10, keepers: [], view: { side: false, panel: false, focus: false }, ready: null, web: false, beginning: { prompt: '', preset: '' } };
  let folder = 0;
  /** Only chats with this character. @type {import('./types.js').Person | null} */
  let only = null;
  let shown = PAGE;
  let run = 0;

  const refresh = async () => { overview = await host.api('overview'); drawFolders(); talk.settle(); };
  const talk = createTalk(host, { about: () => overview, refresh, opened: id => { history.replaceState(null, '', `#/chat/chat/${id}`); mark(); }, person: who => { void characters.menu(who); }, people: () => { turn('people'); space.reveal('side'); characters.element.querySelector('button')?.focus(); } });
  const characters = createCharacters(host, {
    about: () => overview,
    begin: id => host.attempt(async () => { const found = await host.api('character/begin', { id, model: talk.model }); space.settle(); host.go(`chat/${found.chat.id}`); }),
    chatsWith: who => { only = who; shown = PAGE; turn('chats'); space.reveal('side'); drawFolders(); void load(); },
  });
  const models = createModels(host, { about: () => overview, refresh });

  const list = h('ul', { class: 'chat-list' });
  const finder = host.searchField({ label: t('Search in chats'), search: () => { shown = PAGE; void load(); }, down: () => { /** @type {HTMLElement | null} */ (list.querySelector('a'))?.focus(); } });
  const folders = h('div', { class: 'row' });
  const status = h('p', { class: 'soft small', role: 'status' });
  const more = button({ label: t('Show more'), onClick: () => { shown += PAGE; void load(); } });
  more.hidden = finder.element.hidden = true; // Until the first answer of Veil.
  const fresh = () => { if (talk.id || talk.busy()) host.go('new'); else { space.settle(); talk.focus(); } };
  const begin = button({ label: t('New chat'), icon: 'square-pen', kind: 'primary', onClick: fresh });
  const chats = h('div', { class: 'chat-side-part' }, begin, finder.element, folders, status, list, more);
  /** The two sides of the panel. @type {['chats' | 'people', string][]} */
  const sides = [['chats', t('Chats')], ['people', t('Characters')]];
  const turns = h('div', { class: 'chat-sides', role: 'group', 'aria-label': t('What this panel shows') }, sides.map(([name, label]) => h('button', { type: 'button', class: 'chat-side-turn', data: { side: name }, on: { click: () => turn(name) } }, label)));
  /** @param {'chats' | 'people'} name */
  const turn = name => {
    chats.hidden = name !== 'chats';
    characters.element.hidden = name !== 'people';
    for (const one of turns.querySelectorAll('button')) one.setAttribute('aria-pressed', String(one.dataset.side === name));
    if (name === 'people') void characters.load();
  };
  const side = h('nav', { class: 'chat-side', 'aria-label': t('Chats') }, turns, chats, characters.element);
  turn('chats');
  const space = createWorkspace(host, talk.element, { side, panel: talk.settings });
  talk.before.append(space.buttons.side, button({ label: t('New chat'), icon: 'square-pen', iconOnly: true, kind: 'quiet', onClick: fresh }));
  talk.after.append(space.buttons.panel, space.focus);
  /** The address of the chat below the models. */
  let below = '';
  /** @type {import('../../../web/static/kit/dialog.js').Dialog | null} */
  let managing = null;
  const manage = async () => {
    if (!managing) {
      const dialog = host.openDialog({ title: t('Models for chatting'), content: [models.element], className: 'large chat-window' });
      dialog.body.classList.add('fill');
      managing = dialog;
      void dialog.closed.then(() => { managing = null; if (location.hash === '#/chat/models') history.replaceState(null, '', `#/chat${below && `/${below}`}`); });
    }
    await models.show();
  };

  const mark = () => { if (talk.id) begin.removeAttribute('aria-current'); else begin.setAttribute('aria-current', 'page'); for (const link of list.querySelectorAll('a')) { if (link.dataset.chat === String(talk.id)) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current'); } };
  const drawFolders = () => {
    const name = overview.folders.find(({ id }) => id === folder)?.name || '';
    if (!name) folder = 0;
    fill(folders, only && button({ label: t`Only with ${only.name}`, icon: 'x', pressed: true, onClick: () => { only = null; drawFolders(); void load(); begin.focus(); } }), overview.folders.length > 0 && button({ label: t`Folder: ${name || t('all')}`, icon: 'folder', pressed: !!folder, onClick: () => { void chooseFolder(); } }),
      folder > 0 && button({ label: t('Change the folder'), icon: 'pencil', iconOnly: true, onClick: () => { void changeFolder(name); } }));
  };
  const chooseFolder = async () => {
    const chosen = await host.choose(t('Folder'), [{ value: 0, label: t('All') }, ...overview.folders.map(one => ({ value: one.id, label: one.name, note: many(one.count, '{n} chat', '{n} chats') }))], folder);
    if (chosen === undefined) return;
    folder = chosen;
    drawFolders();
    folders.querySelector('button')?.focus();
    await load();
  };
  /** @param {string} name */
  const changeFolder = async name => {
    const chosen = await host.choose(name, [{ value: 'name', label: t('Rename'), icon: 'pencil' }, { value: 'delete', label: t('Delete the folder'), note: t('The chats in it stay.'), icon: 'trash', danger: true }]);
    if (chosen === 'name') await host.askText({ title: t('Rename the folder'), label: t('Name'), value: name, confirm: t('Save'), maxLength: 60 }, next => host.api('folder', { id: folder, name: next }));
    if (chosen === 'delete' && await host.attempt(() => host.api('folder', { id: folder, remove: true }))) folder = 0;
    if (chosen) { await host.attempt(refresh); await load(); }
    folders.querySelector('button')?.focus();
  };

  /** When a chat was used last, in words. @param {Row} row */
  const when = row => {
    if (row.pinned) return t('On top');
    const day = (/** @type {Date} */ date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
    const days = Math.round((day(new Date()) - day(new Date(row.changed * 1000))) / 86_400_000);
    return days <= 0 ? t('Today') : days === 1 ? t('Yesterday') : days < 7 ? t('This week') : new Date(row.changed * 1000).toLocaleDateString(LOCALE, { month: 'long', year: 'numeric' });
  };
  /** @param {Row} row */
  const link = row => h('li', {}, h('a', { class: 'chat-link', href: `#/chat/chat/${row.id}`, data: { chat: String(row.id) } },
    h('span', { class: 'row' }, row.character && portrait(host, row.character, 'small'), row.pinned && icon('pin'), h('span', { class: 'cut grow' }, row.title), row.writing && h('span', { class: 'spinner', role: 'img', 'aria-label': t('Writing…') }), row.waiting && h('span', { role: 'img', 'aria-label': t('Waits for you') }, icon('shield-check'))),
    row.folder && !folder && h('span', { class: 'soft small cut' }, overview.folders.find(({ id }) => id === row.folder)?.name)));
  const load = async () => {
    run += 1;
    const mine = run;
    await host.attempt(async () => {
      /** @type {Row[]} */
      const rows = [];
      let total = Infinity;
      const search = finder.input.value.trim();
      while (rows.length < Math.min(shown, total)) {
        const part = await host.api(`chats?${new URLSearchParams({ search, folder: String(folder), character: String(only?.id || 0), from: String(rows.length) })}`);
        total = part.total;
        if (!part.chats.length) break;
        rows.push(...part.chats);
      }
      if (mine !== run) return;
      const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.chat : undefined;
      fill(list, rows.flatMap((row, index) => [(!index || when(row) !== when(rows[index - 1])) && h('li', { class: 'chat-when soft small' }, when(row)), link(row)]));
      mark();
      more.hidden = rows.length >= total;
      finder.element.hidden = !rows.length && !search && !folder && !only;
      fill(status, rows.length ? '' : search || folder || only ? t('No matches.') : t('No chats yet.'));
      if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-chat="${focused}"]`))?.focus();
    });
  };

  host.onChange(news => {
    talk.hear(news);
    if (news?.characters && !characters.element.hidden) void characters.load();
    if (!news || news.chats || news.stage === 'end') { void load(); void host.attempt(refresh); }
  });
  fill(host.root, h('div', { class: 'tool chat' }, space.element));
  let known = false;
  return {
    show: async path => {
      space.show(true);
      await host.attempt(refresh);
      if (!known) { space.use(overview.view); known = true; }
      const over = path === 'models';
      const [, who] = /^characters(?:\/(\d{1,15}))?$/.exec(path)?.map(one => one || '') || [];
      if (!over && who === undefined) below = path;
      const [, id] = /^chat\/(\d{1,15})$/.exec(below) || [];
      await Promise.all([load(), (async () => {
        try { await talk.open(id ? Number(id) : null, folder || null); } catch (error) { host.toast(host.explain(error), { problem: true }); host.go(''); }
      })()]);
      mark();
      if (over) await manage();
      if (who === undefined) return;
      history.replaceState(null, '', `#/chat${below && `/${below}`}`);
      turn('people');
      if (who) await characters.edit(Number(who)); else { space.reveal('side'); characters.element.querySelector('button')?.focus(); }
    },
    hide: () => space.show(false),
    canClose: () => !talk.busy(),
    receive: files => { void talk.read(files); },
  };
}
