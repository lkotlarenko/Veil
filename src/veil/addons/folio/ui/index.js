/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Folio. Its parts are only made when somebody opens them.

import { createLibrary } from './library.js';
import { createPast } from './past.js';
import { openReader } from './reader.js';
import { createWork } from './work.js';

/** @type {[string, string][]} */
const TABS = [['', 'Library'], ['history', 'History'], ['marks', 'Bookmarks']];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  /** What is behind the reader, and where it returns to. @type {string | null} */
  let path = null;
  /** Counts the opened readers. A new one can open while the last one closes. */
  let readers = 0;
  let reading = false;
  let scroll = 0;

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'work' ? createWork(host) : name === 'history' || name === 'marks' ? createPast(host, name === 'marks') : createLibrary(host);
    views.set(name, made);
    return made;
  };
  const settings = button({ label: 'Settings of Folio', icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings().then(saved => { if (saved) void view(current).show(0); }); } });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': 'Parts of Folio' }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  const head = h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), settings);
  const back = h('div', {}, button({ label: 'Library', icon: 'arrow-left', kind: 'quiet', onClick: () => host.go('') }));
  fill(host.root, h('div', { class: 'stack fill' }, head, tabs, back, place));
  host.onChange(() => { if (host.root.isConnected && !reading) views.get(current)?.changed?.(); });

  /** @param {number} chapter @param {number} page */
  const read = async (chapter, page) => {
    const mine = readers += 1;
    reading = true;
    const work = await openReader(host, chapter, page);
    if (mine !== readers) return;
    reading = false;
    // The address changed already if somebody used the back button of the browser.
    if (location.hash.startsWith(`#/${host.addon.id}/read/`)) location.replace(`#/${host.addon.id}/${path ?? (work ? `work/${work}` : '')}`);
  };

  return {
    show: async next => {
      const [name = '', id = '', page = ''] = next.split('/');
      const number = /^\d{1,15}$/.test(id) ? Number(id) : 0;
      if (name === 'read' && number) { void read(number, /^\d{1,5}$/.test(page) ? Number(page) - 1 : -1); return; }
      const known = ['work', 'history', 'marks'].includes(name) ? name : '';
      if (!current && path !== null && known) scroll = scrollY;
      const returned = !known && current !== '';
      current = known;
      path = next;
      head.hidden = tabs.hidden = known === 'work';
      back.hidden = known !== 'work';
      [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === known) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
      const now = view(known);
      if (now.element.parentElement !== place) { fill(place, now.element); scrollTo(0, returned ? scroll : 0); }
      await now.show(number);
    },
    receive: files => { void /** @type {ReturnType<typeof createLibrary>} */ (view('')).take(files); },
  };
}
