/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Books. Its parts are only made when somebody opens them.

import { many, t } from '../../kit/i18n.js';
import { createBook } from './book.js';
import { createHome } from './home.js';
import { createLibrary, createShelf } from './library.js';
import { createMarks } from './marks.js';
import { createStatistics } from './statistics.js';

/** @type {[string, string][]} */
const TABS = [['', t('Reading')], ['library', t('Library')], ['marks', t('Marks')], ['statistics', t('Statistics')]];
const LIBRARY = ['library', 'authors', 'series', 'shelves', 'places'];
/** Pages with a way back, and the tab to which they belong. @type {Record<string, string>} */
const INNER = { book: 'library', shelf: 'library' };
const NUMBER = /^\d{1,15}$/;

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  /** What is behind the reader. @type {string | null} */
  let path = null;
  let turn = 0;
  let scanning = false;
  let reading = 0;
  /** Where somebody was before each inner page. @type {string[]} */
  const way = [];
  let returning = false;

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'library' ? createLibrary(host) : name === 'shelf' ? createShelf(host) : name === 'book' ? createBook(host) : name === 'marks' ? createMarks(host) : name === 'statistics' ? createStatistics(host) : createHome(host, { choose, follow });
    views.set(name, made);
    return made;
  };
  const leave = () => { returning = way.length > 0; host.go(way.pop() ?? INNER[current] ?? ''); };
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const add = button({ label: t('Add books'), icon: 'plus', iconOnly: true, kind: 'quiet', onClick: () => { void bring(); } });
  const settings = button({ label: t('Settings of Books'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings().then(saved => { if (saved) void show(path || ''); }); } });
  const tabs = h('div', { class: 'choice no-print', role: 'group', 'aria-label': t('Parts of Books') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => { way.length = 0; host.go(name); } } }, label)));
  const status = h('p', { class: 'soft small bk-status', role: 'status' });
  const place = h('div');
  fill(host.root, h('div', { class: 'stack fill' }, h('div', { class: 'row bk-top' }, back, h('h1', { class: 'grow', tabIndex: -1 }, host.addon.name), add, settings), tabs, status, place));

  /** @param {any} job */
  const follow = job => {
    if (scanning) return;
    scanning = true;
    fill(status, t('Looking for books …'));
    host.watchJob(job, now => {
      if (['queued', 'running'].includes(now.state)) return;
      scanning = false;
      fill(status, now.state === 'failed' ? now.error : '');
      if (host.root.isConnected && !reading && (now.result?.changed || now.result?.read)) views.get(current)?.changed?.();
    });
  };
  const choose = async () => { if (await host.addFolder('folders')) await show(path || ''); };
  /** Add books of this device or of other addons. */
  const bring = async () => {
    const go = button({ label: t('Add'), icon: 'plus', kind: 'primary', disabled: true, onClick: () => { dialog.close(); void take(field.files()); } });
    const field = host.fileField({ kinds: ['ebook', 'book', 'text'], endings: ['.txt', '.md'], changed: files => { go.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t('Add books'), content: [h('p', { class: 'soft' }, t('Veil keeps a copy of them. The files themselves stay where they are.')), field.element, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void field.load();
    await dialog.closed;
  };
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} files */
  const take = files => host.attempt(async () => {
    if (!files.length) return;
    const { job } = await host.api('take', { files: files.map(({ ref }) => ref) });
    fill(status, many(files.length, 'Adding one book …', 'Adding {n} books …'));
    host.watchJob(job, now => {
      if (['queued', 'running'].includes(now.state)) return;
      fill(status);
      /** @type {number[]} */
      const books = now.result?.books || [];
      if (books.length === 1 && files.length === 1) { host.go(`read/${books[0]}`); return; }
      host.toast(now.result?.text || now.error || '', { problem: now.state !== 'succeeded' });
      if (host.root.isConnected) void show(path || '');
    });
  });

  /** @param {number} id @param {string[]} rest */
  const read = async (id, rest) => {
    const mine = turn += 1;
    reading += 1;
    const [kind = '', first = '', second = ''] = rest;
    try {
      const { openReader } = await import('./reader.js');
      if (mine !== turn) return;
      await openReader(host, id, kind === 'mark' && NUMBER.test(first) ? { mark: Number(first) } : kind === 'at' && NUMBER.test(first) ? { place: { section: Number(first), letter: NUMBER.test(second) ? Number(second) : 0 } } : {});
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { reading -= 1; }
    // The address changed already if somebody used the back button of the browser, or opened something else.
    if (`${location.hash}/`.startsWith(`#/${host.addon.id}/read/${id}/`)) location.replace(`#/${host.addon.id}/${path ?? `book/${id}`}`);
  };

  /** @param {string} next */
  const show = async next => {
    const parts = next.split('/').map(decodeURIComponent);
    let [name] = parts;
    if (name === 'read' && NUMBER.test(parts[1] || '')) { void read(Number(parts[1]), parts.slice(2)); return; }
    const mine = turn += 1;
    if (LIBRARY.includes(name)) name = 'library'; else if (!(name in INNER) && !TABS.some(([tab]) => tab === name)) name = '';
    if (!(name in INNER)) way.length = 0; else if (path !== null && path !== next && !returning) way.push(path);
    returning = false;
    if (way.length > 30) way.shift();
    path = next;
    current = name;
    const tab = INNER[name] ?? name;
    [...tabs.children].forEach((item, index) => { if (TABS[index][0] === tab) item.setAttribute('aria-current', 'page'); else item.removeAttribute('aria-current'); });
    back.hidden = !(name in INNER);
    const page = view(name);
    if (page.element.parentElement !== place) fill(place, page.element);
    await page.load(name === 'library' ? parts : parts.slice(1));
    if (mine !== turn) return;
  };
  host.onChange(() => { if (host.root.isConnected && !reading && path !== null) views.get(current)?.changed?.(); });
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !(current in INNER)) return false;
    leave();
    return true;
  });
  return {
    show: next => show(next), receive: files => { void take(files); }, canClose: () => !reading,
    settingsChanged: () => { if (host.root.isConnected && path !== null) void host.attempt(() => show(path || '')); },
  };
}
