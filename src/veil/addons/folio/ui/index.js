/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Folio. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createDiscover } from './discover.js';
import { createEverywhere } from './everywhere.js';
import { createExtensions } from './extensions.js';
import { createFeed } from './feed.js';
import { createLibrary } from './library.js';
import { createPast } from './past.js';
import { openReader } from './reader.js';
import { createSite } from './site.js';
import { createWork } from './work.js';

/** @type {[string, string][]} */
const TABS = [['', t('Library')], ['discover', t('Discover')], ['history', t('History')], ['marks', t('Bookmarks')]];

/** Pages without tabs, and what is behind them. @type {Record<string, [string, string]>} */
const BEHIND = { work: ['', t('Library')], feed: ['discover', t('Discover')], site: ['discover', t('Discover')], everywhere: ['discover', t('Discover')], extensions: ['discover', t('Discover')] };
/** Pages on which works are found. */
const FINDERS = ['feed', 'site', 'everywhere'];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, icon, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  /** What is behind the reader, and where it returns to. @type {string | null} */
  let path = null;
  /** Counts the opened readers. A new one can open while the last one closes. */
  let readers = 0;
  let reading = false;
  /** How far each page was scrolled. @type {Map<string, number>} */
  const scrolls = new Map();

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'work' ? createWork(host) : name === 'feed' ? createFeed(host) : name === 'site' ? createSite(host) : name === 'everywhere' ? createEverywhere(host) : name === 'extensions' ? createExtensions(host) : name === 'discover' ? createDiscover(host) : name === 'history' || name === 'marks' ? createPast(host, name === 'marks') : createLibrary(host);
    views.set(name, made);
    return made;
  };
  const settings = button({ label: t('Settings of Folio'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings().then(saved => { if (saved) void view(current).show(0, ''); }); } });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Parts of Folio') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  const head = h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), settings);
  /** Where the page before this one is. */
  let before = '';
  const goBack = button({ label: t('Library'), icon: 'arrow-left', kind: 'quiet', onClick: () => host.go(before) });
  const back = h('div', {}, goBack);
  fill(host.root, h('div', { class: 'stack fill' }, head, tabs, back, place));
  host.onChange(() => { if (host.root.isConnected && !reading) views.get(current)?.changed?.(); });

  host.onAction(host.root, ({ action }) => { if (action !== 'back' || !(current in BEHIND)) return false; host.go(before); return true; });

  /** @param {number} chapter @param {number} page */
  const read = async (chapter, page) => {
    const mine = readers += 1;
    reading = true;
    const { work, chapter: last } = await openReader(host, chapter, page);
    if (mine !== readers) return;
    reading = false;
    // The address changed already if somebody used the back button of the browser, or opened something else.
    if (`${location.hash}/`.startsWith(`#/${host.addon.id}/read/${last}/`)) location.replace(`#/${host.addon.id}/${path ?? (work ? `work/${work}` : '')}`);
  };

  return {
    show: async next => {
      const [name = '', id = '', page = ''] = next.split('/');
      const number = /^\d{1,15}$/.test(id) ? Number(id) : 0;
      if (name === 'read' && number) { void read(number, /^\d{1,5}$/.test(page) ? Number(page) - 1 : -1); return; }
      const known = name in BEHIND || TABS.some(([tab]) => tab === name) ? name : '';
      if (path !== null && known !== current) scrolls.set(current, scrollY);
      const inside = known in BEHIND;
      if (inside) {
        // A work goes back to the page on which somebody found it.
        const found = path !== null && ((known === 'work' && FINDERS.includes(current)) || (known === 'site' && current === 'everywhere')) ? path : '';
        const [parent, label] = BEHIND[known];
        if (known !== 'work' || current !== 'work') { before = found || parent; fill(goBack, icon('arrow-left'), found ? t('Back') : label); }
      }
      const returned = known !== current && (known === '' || ((current === 'work' || current === 'site') && FINDERS.includes(known)));
      current = known;
      path = next;
      head.hidden = tabs.hidden = inside;
      back.hidden = !inside;
      [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === known) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
      const now = view(known);
      if (now.element.parentElement !== place) { fill(place, now.element); scrollTo(0, returned ? scrolls.get(known) || 0 : 0); }
      await now.show(number, next.split('/').slice(1).join('/'));
    },
    canClose: () => !reading,
    receive: files => { void /** @type {ReturnType<typeof createLibrary>} */ (view('')).take(files); },
  };
}
