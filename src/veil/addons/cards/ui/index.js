/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Cards. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createBrowser } from './browse.js';
import { createDecks } from './decks.js';
import { createDropping } from './dropping.js';
import { createEditor } from './edit.js';
import { createStats } from './stats.js';
import { createStudy } from './study.js';

/** @type {[string, string][]} */
const TABS = [['', t('Decks')], ['browse', t('Browse')], ['stats', t('Statistics')]];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  /** Where somebody came from before writing a card. */
  let from = '';
  let path = '';
  /** Pictures and sounds of another addon that go on a new card. @type {import('../../../web/static/components/send-to.js').InputFile[]} */
  let waiting = [];
  const leave = () => { host.go(from); };

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'study' ? createStudy(host, text => fill(title, text)) : name === 'browse' ? createBrowser(host) : name === 'stats' ? createStats(host)
      : name === 'add' ? createEditor(host, true, leave) : name === 'edit' ? createEditor(host, false, leave) : createDecks(host);
    views.set(name, made);
    return made;
  };

  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const settings = button({ label: t('Settings of Cards'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings(); } });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Parts of Cards') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => leave() });
  const head = h('div', { class: 'row row-apart' }, h('div', { class: 'row' }, back, title), settings);
  const dropping = createDropping(host, files => { host.go(''); /** @type {ReturnType<typeof createDecks>} */ (view('')).importDropped(files); });
  fill(host.root, h('div', { class: 'stack fill cd-page' }, head, tabs, place), dropping.element);

  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !['add', 'edit'].includes(current)) return false;
    leave();
    return true;
  });
  host.onChange(() => { if (host.root.isConnected) views.get(current)?.changed?.(); });

  return {
    show: async next => {
      dropping.turn(true);
      const [name = '', id = ''] = next.split('/');
      const known = ['study', 'browse', 'stats', 'add', 'edit'].includes(name) ? name : '';
      const writing = known === 'add' || known === 'edit';
      if (writing && current !== known) from = path;
      if (current !== known) views.get(current)?.hide?.();
      current = known;
      path = next;
      const now = view(known);
      if (known !== 'study') fill(title, known === 'add' ? t('New card') : known === 'edit' ? t('Edit') : host.addon.name);
      tabs.hidden = writing || known === 'study';
      settings.hidden = writing || known === 'study';
      back.hidden = !writing && known !== 'study';
      if (known === 'study') from = '';
      [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === known) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
      if (now.element.parentElement !== place) fill(place, now.element);
      await now.show(/^\d{1,15}$/.test(id) ? Number(id) : 0);
      if (known === 'add' && waiting.length) { const files = waiting; waiting = []; await now.attach?.(files); }
      if (writing) /** @type {HTMLElement | null} */ (host.root.querySelector('.cd-edit textarea'))?.focus({ preventScroll: true });
    },
    canClose: () => ![...views.values()].some(item => item.writing?.()),
    hide: () => { dropping.turn(false); views.get(current)?.hide?.(); },
    receive: files => {
      const decks = files.filter(({ kind }) => kind === 'deck' || kind === 'text');
      if (decks.length) { /** @type {ReturnType<typeof createDecks>} */ (view('')).importFiles(decks); return; }
      waiting = files;
      host.go('add');
    },
    settingsChanged: () => {},
  };
}
