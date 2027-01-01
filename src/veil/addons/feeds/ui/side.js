/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of feeds with their folders and how much is unread.

import { many, number, t } from '../../kit/i18n.js';
import { LOOSE, pathOf, signOf } from './parts.js';

/** @typedef {import('./parts.js').Choice} Choice @typedef {import('./parts.js').Feed} Feed */

const CLOSED = 'veil.feeds.closed';

/** @param {import('./parts.js').Host} host @param {{ add: () => void }} options */
export function createSide(host, { add }) {
  const { h, fill, icon, button } = host;
  /** @type {Set<number>} */
  const closed = new Set(JSON.parse(host.memory.getItem(CLOSED) || '[]'));
  /** @type {import('./parts.js').Sources | null} */
  let sources = null;
  let current = '';

  /** @param {Choice} choice @param {Node} sign @param {string} name @param {number} count @param {string} [problem] */
  const row = (choice, sign, name, count, problem = '') => {
    const path = pathOf(choice);
    return h('a', { class: 'fd-source', href: `#/${host.addon.id}/${path}`, 'aria-current': path === current ? 'page' : undefined, data: { path } }, sign, h('span', { class: 'grow any-name' }, name),
      problem && h('span', { class: 'fd-trouble', title: problem }, icon('triangle-exclamation-point'), h('span', { class: 'hidden-label' }, problem)),
      count > 0 && h('span', { class: 'fd-count' }, number(count), h('span', { class: 'hidden-label' }, ` ${choice.kind === 'starred' ? t('with a star') : t('unread')}`)));
  };
  /** @param {Feed[]} feeds */
  const rows = feeds => feeds.map(feed => h('li', {}, row({ kind: 'feed', id: feed.id }, signOf(host, feed), feed.title, feed.unread, feed.problem)));
  /** @param {Feed[]} feeds */
  const unread = feeds => feeds.reduce((sum, feed) => sum + feed.unread, 0);

  const views = h('nav', { class: 'fd-views', 'aria-label': t('Articles') });
  const list = h('div', { class: 'stack fill stack-tight' });
  const element = h('section', { class: 'fd-side stack fill', 'aria-label': t('Your feeds') }, views, list, h('div', { class: 'row' }, button({ label: t('Follow a website'), icon: 'plus', onClick: add })));

  const draw = () => {
    if (!sources) return;
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset : {};
    const { feeds, folders, starred } = sources;
    fill(views, row({ kind: 'unread', id: 0 }, icon('inbox'), t('Unread'), unread(feeds)), row({ kind: 'starred', id: 0 }, icon('star'), t('With a star'), starred), row({ kind: 'all', id: 0 }, icon('newspaper'), t('All articles'), 0));
    const loose = feeds.filter(feed => !feed.folder);
    /** @param {number} id @param {string} name @param {Feed[]} inside */
    const folder = (id, name, inside) => {
      const open = !closed.has(id);
      return h('section', { class: 'stack fill stack-none' }, h('div', { class: 'fd-folder' },
        button({ label: open ? t`Hide the feeds in ${name}` : t`Show the feeds in ${name}`, icon: open ? 'chevron-down' : 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => {
          if (open) closed.add(id); else closed.delete(id);
          try { host.memory.setItem(CLOSED, JSON.stringify([...closed].slice(-200))); } catch { /* A private window may refuse. */ }
          draw();
          host.focusElement(/** @type {HTMLElement} */ (list.querySelector(`[data-folder="${id}"] .button`)));
        } }), row({ kind: 'folder', id }, icon('folder'), name, unread(inside))), open && h('ul', { class: 'fd-inside' }, inside.length ? rows(inside) : h('li', { class: 'soft small fd-empty' }, t('This folder is empty.'))));
    };
    fill(list, feeds.length > 0 && h('h2', { class: 'fd-heading' }, many(feeds.length, 'One feed', '{n} feeds')), folders.map(one => folder(one.id, one.name, feeds.filter(feed => feed.folder === one.id))), loose.length > 0 && (folders.length ? folder(LOOSE, t('Without a folder'), loose) : h('ul', {}, rows(loose))));
    for (const section of list.querySelectorAll('.fd-folder')) /** @type {HTMLElement} */ (section).dataset.folder = section.querySelector('a')?.dataset.path?.split('/')[1];
    if (focused.path) /** @type {HTMLElement | null} */ (element.querySelector(`[data-path="${focused.path}"]`))?.focus({ preventScroll: true });
  };
  return {
    element,
    /** @param {import('./parts.js').Sources} next */
    draw: next => { sources = next; draw(); },
    /** @param {Choice} choice */
    mark: choice => { current = pathOf(choice); for (const link of /** @type {NodeListOf<HTMLElement>} */ (element.querySelectorAll('[data-path]'))) { if (link.dataset.path === current) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current'); } },
    /** Count at once what somebody read, without asking Veil again. @param {number} feed @param {number} change @param {number} [stars] */
    count: (feed, change, stars = 0) => {
      const found = sources?.feeds.find(one => one.id === feed);
      if (found) found.unread = Math.max(0, found.unread + change);
      if (sources) sources.starred = Math.max(0, sources.starred + stars);
      draw();
    },
  };
}
