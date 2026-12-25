/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All works, what somebody is reading, and ways to find something.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { restoreBackup, saveBackup } from './files.js';
import { STATUSES, chapterName, chooseShelves, chooseStatus, coverPicture, manageShelves, progressText, statusName } from './parts.js';

const KEY = 'veil.folio.library';
/** @type {[string, string][]} */
const SORTS = [['title', t('Title')], ['read', t('Last read')], ['updated', t('New chapters first')], ['added', t('Added last')]];
const COVER = 1.5;

/** @typedef {import('./parts.js').Work} Work @typedef {import('./parts.js').Shelf} Shelf @typedef {import('./parts.js').Chapter} Chapter */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View & { take: (files: import('../../../web/static/components/send-to.js').InputFile[]) => Promise<void> }} */
export function createLibrary(host) {
  const { h, fill, icon, button } = host;
  const choice = { search: '', status: '', shelf: 0, unread: false, sort: 'title' };
  try { const { sort, unread } = JSON.parse(host.memory.getItem(KEY) || '{}'); Object.assign(choice, { sort: sort || 'title', unread: !!unread }); } catch { /* Start with the usual order. */ }
  /** @type {{ total: number, statuses: Record<string, number>, shelves: Shelf[], unfinished: (Work & { chapter: Chapter })[], chosen: boolean, available: boolean, online: number, scan: any } | null} */
  let state = null;
  let scanning = false;
  let run = 0;
  /** The first answer tells how many there are, so it need not be asked for again. @type {(Work | null)[] | null} */
  let first = null;

  const query = (/** @type {number} */ start, /** @type {number} */ limit) => `works?${new URLSearchParams({ search: choice.search, status: choice.status, shelf: String(choice.shelf), unread: choice.unread ? '1' : '', sort: choice.sort, start: String(start), limit: String(limit) })}`;
  /** @type {import('../../../web/static/kit/window.js').Window<Work>} */
  const list = host.createWindow({
    load: async (from, limit) => { if (from === 0 && first) { const known = first; first = null; return known; } return (await host.api(query(from, limit))).items; },
    changed: (from, to) => grid.refreshRange(from, to), failed: error => host.toast(host.explain(error), { problem: true }),
  });
  const grid = host.createGrid({
    label: t('Works'), ratio: COVER, titled: true, prompts: 'folio-library',
    tile: index => { const work = list.item(index); return work ? { name: work.title, thumb: work.cover, kind: 'book', note: work.unread ? work.unread.toLocaleString(LOCALE) : '', noteLabel: work.unread ? many(work.unread, '{n} unread chapter', '{n} unread chapters') : t('all read') } : { name: '…', kind: 'book' }; },
    open: index => { const work = list.item(index); if (work) host.go(`work/${work.id}`); },
    extra: index => { const work = list.item(index); if (work) void menu(work, index); },
    need: (last, from) => list.need(from, last),
  });
  grid.element.classList.add('fo-grid');
  host.showPrompts(grid.element, [[['south'], t('Open')], [['west'], t('More')], [['east'], t('Back')], [['l2', 'r2'], t('Scroll')], [['north'], t('Search')]]);

  /** @param {Work} work @param {number} index */
  const menu = async (work, index) => {
    const chosen = await host.choose(work.title, [
      { value: 'open', label: t('Open'), icon: 'book-open' }, { value: 'status', label: t('Status'), note: statusName(work.status), icon: 'flag' }, { value: 'shelves', label: t('Shelves'), icon: 'library' },
      work.unread ? { value: 'read', label: t('Mark everything as read'), icon: 'check' } : { value: 'unread', label: t('Mark everything as unread'), icon: 'undo-2' },
    ]);
    if (chosen === 'open') { host.go(`work/${work.id}`); return; }
    if (chosen === 'status') await chooseStatus(host, work);
    else if (chosen === 'shelves') await chooseShelves(host, work.id);
    else if (chosen) await host.attempt(() => host.api('read', { work: work.id, read: chosen === 'read' }));
    if (chosen) { await load(true); grid.focus(Math.min(index, list.count() - 1)); }
  };

  // --- Finding ---

  let pause = 0;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search titles, people and tags'), 'aria-label': t('Search your library'), autocomplete: 'off', data: { search: '' }, on: { input: () => {
    clearTimeout(pause);
    pause = window.setTimeout(() => { choice.search = field.value; void load(); }, 250);
  } } });
  const filterButton = button({ label: t('Everything'), icon: 'funnel', onClick: async () => {
    if (!await host.attempt(async () => { state = await host.api('overview'); }) || !state) return;
    const { shelves, statuses } = state;
    const chosen = await host.choose(t('Show'), [
      { value: '', label: t('Everything'), icon: 'library', note: many(state.total, '{n} work', '{n} works') },
      ...STATUSES.map(([key, label, sign]) => ({ value: `s-${key}`, label, icon: sign, note: many(statuses[key] || 0, '{n} work', '{n} works') })),
      ...shelves.map(shelf => ({ value: `${shelf.id}`, label: shelf.name, icon: 'folder', note: many(shelf.works, '{n} work', '{n} works') })),
      { value: 'manage', label: shelves.length ? t('Change shelves…') : t('Make a shelf…'), icon: 'pencil' },
    ], choice.shelf ? `${choice.shelf}` : choice.status ? `s-${choice.status}` : '');
    if (chosen === undefined) return;
    if (chosen === 'manage') await manageShelves(host);
    else Object.assign(choice, { status: chosen.startsWith('s-') ? chosen.slice(2) : '', shelf: Number(chosen) || 0 });
    await load();
    filterButton.focus();
  } });
  const sortButton = button({ label: t('Sort'), icon: 'arrow-up-down', onClick: async () => {
    const chosen = await host.choose(t('Sort by'), SORTS.map(([value, label]) => ({ value, label })), choice.sort);
    if (chosen === undefined) return;
    choice.sort = chosen;
    remember();
    await load();
    sortButton.focus();
  } });
  const unreadButton = button({ label: t('Unread'), icon: 'eye', pressed: choice.unread, onClick: () => { choice.unread = !choice.unread; unreadButton.setAttribute('aria-pressed', String(choice.unread)); remember(); void load(); } });
  const remember = () => { try { host.memory.setItem(KEY, JSON.stringify({ sort: choice.sort, unread: choice.unread })); } catch { /* A private window may refuse. */ } };

  // --- Files ---

  /** @param {any} job */
  const follow = job => {
    if (scanning) return;
    scanning = true;
    note(job);
    const stop = host.watchJob(job, now => {
      note(now);
      if (!['succeeded', 'failed', 'cancelled', 'interrupted'].includes(now.state)) return;
      scanning = false;
      stop();
      fill(status);
      if (now.state === 'failed') host.toast(now.error || t('The folders could not be read.'), { problem: true });
      void load(true);
    });
  };
  /** @param {any} job */
  const note = job => fill(status, t`Looking for comics and books… ${job.current || ''}`);
  const scan = async () => { await host.attempt(async () => follow((await host.api('scan', {})).job)); };
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} files */
  const take = async files => {
    await host.attempt(async () => {
      const { job } = await host.api('take', { files: files.map(file => file.ref) });
      host.toast(files.length === 1 ? t('The file is being added.') : t`${files.length} files are being added.`);
      const stop = host.watchJob(job, now => {
        if (now.state === 'succeeded') {
          stop();
          const result = /** @type {any} */ (now.result);
          host.toast(result.failed ? t`${many(result.failed, '{n} file', '{n} files')} could not be added: ${result.failures[0]?.error || ''}` : t('Added to your library.'), { problem: result.failed > 0 });
          void load(true);
        } else if (['failed', 'cancelled', 'interrupted'].includes(now.state)) { stop(); if (now.state === 'failed') host.toast(now.error || t('The files could not be added.'), { problem: true }); }
      });
    });
  };
  const addFiles = async () => {
    const go = button({ label: t('Add to Folio'), icon: 'plus', kind: 'primary', disabled: true, onClick: () => { const files = chosen.files(); dialog.close(); void take(files); } });
    const chosen = host.fileField({ kinds: ['book'], changed: files => { go.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t('Add comics and books'), content: [h('p', { class: 'soft' }, t('Choose CBZ or PDF files. Folio keeps its own copy of them.')), chosen.element, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void chosen.load();
    await dialog.closed;
  };

  /** Ask catalogs and extensions for news. Nothing ever does this by itself. */
  const check = () => host.attempt(async () => {
    const { job } = await host.api('check', {});
    checkButton.disabled = true;
    fill(status, t('Checking for new chapters…'));
    const stop = host.watchJob(job, now => {
      if (now.state === 'running') { fill(status, t`Checking for new chapters… ${now.done} of ${now.total}`); return; }
      if (!['succeeded', 'failed', 'cancelled', 'interrupted'].includes(now.state)) return;
      stop();
      checkButton.disabled = false;
      const result = /** @type {{ found: { id: number, title: string, fresh: number }[], failed: number, failures: { name: string, error: string }[] }} */ (/** @type {unknown} */ (now.result));
      if (now.state !== 'succeeded') { fill(status); if (now.state === 'failed') host.toast(now.error, { problem: true }); return; }
      fill(status, result.found.length ? [t('New:'), ' '] : t('There are no new chapters.'), result.found.slice(0, 8).flatMap(({ id, title, fresh }, index) => [index > 0 && ', ', h('a', { href: `#/${host.addon.id}/work/${id}` }, `${title} (${fresh})`)]), result.found.length > 8 && ` ${many(result.found.length - 8, 'and {n} more work', 'and {n} more works')}`,
        result.failed > 0 && h('span', { class: 'problem' }, ` ${many(result.failed, '{n} work could not be checked.', '{n} works could not be checked.')} ${result.failures[0]?.name}: ${result.failures[0]?.error}`));
      void load(true);
    });
  });
  const more = async () => {
    const chosen = await host.choose(t('Library'), [
      { value: 'save', label: t('Save a backup'), note: t('What you read, shelves, notes and bookmarks'), icon: 'download' },
      { value: 'restore', label: t('Restore a backup'), note: t('From Folio or the app Aidoku'), icon: 'rotate-ccw-clock' },
    ]);
    if (chosen === 'save') await saveBackup(host);
    else if (chosen === 'restore') { await restoreBackup(host); await load(true); }
  };

  // --- Drawing ---

  const status = h('p', { class: 'soft small', role: 'status' });
  const amount = h('p', { class: 'soft small', role: 'status' });
  const going = h('section', { class: 'stack stack-tight fill', 'aria-label': t('Continue reading'), hidden: true });
  const tools = h('div', { class: 'fo-tools' }, h('div', { class: 'search' }, icon('search'), field), h('div', { class: 'row fo-narrow' }, filterButton, sortButton, unreadButton));
  const scanButton = button({ label: t('Look for new files'), icon: 'folder-open', onClick: () => { void scan(); } });
  const checkButton = button({ label: t('Check for new chapters'), icon: 'refresh-cw', onClick: () => { void check(); } });
  const actions = h('div', { class: 'row fo-narrow' }, button({ label: t('Add files'), icon: 'plus', onClick: () => { void addFiles(); } }), scanButton, checkButton, button({ label: t('Backup'), icon: 'file-archive', onClick: () => { void more(); } }));
  const message = h('div', { hidden: true });
  const element = h('div', { class: 'stack fill' }, going, tools, actions, status, message, amount, grid.element);

  const chooseFolders = async () => { if (await host.addFolder('folders')) await load(); };
  const drawMessage = () => {
    if (!state) return;
    const empty = !list.count();
    const filtered = choice.search || choice.status || choice.shelf || choice.unread;
    tools.hidden = !state.total && !filtered;
    scanButton.hidden = !state.chosen;
    checkButton.hidden = !state.online;
    message.hidden = !empty;
    actions.hidden = empty && !state.total && !state.chosen;
    if (!empty) return;
    const had = message.contains(document.activeElement);
    if (state.total || filtered) fill(message, h('p', { class: 'soft' }, t('Nothing matches. Try another word, or show everything.')));
    else if (scanning) host.showLoading(message);
    else if (!host.isOwner) {
      const nothing = host.emptyState({ icon: 'book-open', title: t('Read your comics and books'), text: t('Add CBZ and PDF files from this device. Veil keeps a copy that only you see.'), action: { label: t('Add files'), icon: 'plus', run: () => { void addFiles(); } } });
      nothing.append(h('div', { class: 'row' }, button({ label: t('Look on the internet'), icon: 'compass', onClick: () => host.go('discover') }), button({ label: t('Restore a backup'), icon: 'rotate-ccw-clock', onClick: () => { void restoreBackup(host).then(() => load(true)); } })));
      fill(message, nothing);
    } else if (state.chosen) fill(message, host.emptyState({ icon: 'book-open', title: t('No comics or books yet'), text: state.available ? t('There are no CBZ or PDF files and no folders with pictures in the folders you chose.') : t('The folders you chose cannot be opened now. Maybe a drive is not connected.'), action: { label: t('Choose another folder'), icon: 'folder-open', run: () => { void chooseFolders(); } } }));
    else {
      const nothing = host.emptyState({ icon: 'book-open', title: t('Read your comics and books'), text: t('Choose the folder in which they are. Veil only reads it and never changes anything. CBZ and PDF files and folders with pictures work.'), action: { label: t('Choose a folder'), icon: 'folder-open', run: () => { void chooseFolders(); } } });
      nothing.append(h('div', { class: 'row' }, button({ label: t('Add single files'), icon: 'plus', onClick: () => { void addFiles(); } }), button({ label: t('Look on the internet'), icon: 'compass', onClick: () => host.go('discover') }), button({ label: t('Restore a backup'), icon: 'rotate-ccw-clock', onClick: () => { void restoreBackup(host).then(() => load(true)); } })));
      fill(message, nothing);
    }
    if (had) /** @type {HTMLElement | null} */ (message.querySelector('button'))?.focus();
  };
  const drawGoing = () => {
    const items = state?.unfinished || [];
    going.hidden = !items.length || !!choice.search;
    const active = document.activeElement instanceof HTMLElement && going.contains(document.activeElement) ? document.activeElement.dataset.work : '';
    fill(going, h('h2', {}, t('Continue reading')), h('ul', { class: 'fo-going' }, items.map((item, index) => {
      const { chapter } = item;
      const open = h('button', { type: 'button', class: 'fo-go', data: { work: String(item.id), ...(index ? {} : { first: '' }) }, on: { click: () => host.go(`read/${chapter.id}`) } }, coverPicture(host, item.cover),
        h('span', { class: 'fo-text' }, h('strong', { class: 'cut' }, item.title), h('span', { class: 'cut small' }, chapterName(chapter)), h('span', { class: 'soft small' }, progressText(chapter)),
          chapter.pages > 0 && h('progress', { class: 'progress', max: chapter.pages, value: chapter.page, 'aria-hidden': 'true' })));
      return h('li', {}, open);
    })));
    if (active) /** @type {HTMLElement | null} */ (going.querySelector(`[data-work="${active}"]`))?.focus({ preventScroll: true });
  };
  /** @param {boolean} [stay] */
  const load = async (stay = false) => {
    const mine = run += 1;
    const [overview, works] = await Promise.all([host.api('overview'), host.api(query(0, 100))]);
    if (mine !== run) return;
    state = overview;
    first = works.items;
    list.reset(works.total);
    if (overview.scan) follow(overview.scan);
    const shelf = overview.shelves.find((/** @type {Shelf} */ item) => item.id === choice.shelf);
    if (choice.shelf && !shelf) { choice.shelf = 0; void load(stay); return; }
    fill(filterButton, icon('funnel'), shelf?.name || (choice.status ? statusName(choice.status) : t('Everything')));
    fill(sortButton, icon('arrow-up-down'), SORTS.find(([key]) => key === choice.sort)?.[1] || t('Sort'));
    fill(amount, works.total > 0 && many(works.total, '{n} work', '{n} works'));
    drawGoing();
    drawMessage();
    grid.setCount(works.total, true, stay);
    if (works.total) list.need(0, 0);
  };
  return { element, show: () => load(true), changed: () => { load(true).catch(() => {}); }, take };
}
