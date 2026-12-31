/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Going through the folders: where you are, the folders inside, and the tree beside them.

import { LOCALE, t } from '../../kit/i18n.js';
import { FROM_WEB, TOP, filesText } from './parts.js';
import { createTree } from './tree.js';

/** @typedef {import('./parts.js').Folder} Folder */
/** @typedef {{ id: number, name: string }} Crumb */

/** Remembers on this device whether the tree is open. */
const KEY = 'veil.gallery.tree';

/** The part of the address for a folder. @param {number} place @param {boolean} byFolder */
export const pathOf = (place, byFolder) => {
  const name = place === FROM_WEB ? 'web' : String(place);
  if (place === TOP) return byFolder ? 'folders' : '';
  return `${byFolder ? 'folder' : 'all'}/${name}`;
};

/** The folder and the view that an address means, or null if it means something else. @param {string} path @returns {{ place: number, byFolder: boolean } | null} */
export const readPath = path => {
  const [view, id] = path.split('/');
  if (view === 'folders') return { place: TOP, byFolder: true };
  if (view !== 'folder' && view !== 'all') return null;
  return { place: id === 'web' ? FROM_WEB : /^\d{1,9}$/.test(id) ? Number(id) : TOP, byFolder: view === 'folder' };
};

/**
 * @param {import('./parts.js').Host} host
 * @param {{ kind: () => string, made: (id: number) => void, removed: () => void, refresh: () => void }} options
 *   ``kind`` is the kind of files that are shown, ``made`` and ``removed`` run after a folder was made or taken away again,
 *   and ``refresh`` reads the open folder again
 */
export function createPlaces(host, { kind, made, removed, refresh }) {
  const { h, icon, button, fill, toast, explain } = host;
  /** @type {Crumb[]} */
  let trail = [];
  let place = TOP;
  let byFolder = false;
  /** Whether somebody may do more than look here. */
  let free = false;
  /** The tree was loaded once. */
  let ready = false;
  let treeOpen = host.memory.getItem(KEY) === 'open';

  // --- The way to this folder ---

  const crumbs = h('ol', { class: 'gallery-trail' });
  const way = h('nav', { class: 'grow', 'aria-label': t('Current location') }, crumbs);
  let width = 0;

  /** Leave out folders in the middle until the rest fits. */
  const fit = () => {
    const items = /** @type {HTMLElement[]} */ ([...crumbs.children]);
    const gap = items.find(item => item.classList.contains('gallery-trail-more'));
    if (!gap) return;
    const middle = items.slice(items.indexOf(gap) + 1, -1);
    gap.hidden = true;
    for (const item of middle) item.hidden = false;
    for (const item of middle) {
      if (crumbs.scrollWidth <= crumbs.clientWidth) return;
      gap.hidden = false;
      item.hidden = true;
    }
  };
  new ResizeObserver(() => { if (way.clientWidth !== width) { width = way.clientWidth; fit(); } }).observe(way);

  const showHidden = async () => {
    const hidden = trail.filter((_, index) => /** @type {HTMLElement} */ (crumbs.querySelector(`[data-at="${index}"]`))?.hidden);
    const chosen = await host.choose(t('Go to a folder'), hidden.map(({ id, name }) => ({ value: id, label: name, icon: 'folder' })));
    if (chosen !== undefined) host.go(pathOf(chosen, byFolder));
  };
  const drawTrail = () => {
    const last = trail.length - 1;
    const arrow = () => icon('chevron-right');
    fill(crumbs, trail.flatMap(({ id, name }, index) => {
      const item = h('li', { data: { at: index } }, index > 0 && arrow(), index === last ? h('span', { class: 'cut', 'aria-current': 'page', title: name }, name)
        : h('a', { class: 'button quiet', href: `#/${host.addon.id}/${pathOf(id, byFolder)}`, title: name }, h('span', { class: 'cut' }, name)));
      return index === 0 && last > 1 ? [item, h('li', { class: 'gallery-trail-more', hidden: true }, arrow(), button({ label: t('Parent folders'), icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void showHidden(); } }))] : [item];
    }));
    fit();
  };

  // --- The folders inside ---

  /** @type {import('../../../web/static/kit/window.js').Window<Folder>} */
  const folders = host.createWindow({
    load: async (from, limit) => (await host.api(`folders?${new URLSearchParams({ place: String(place), from: String(from), limit: String(limit), kind: kind(), covers: '1' })}`)).folders,
    changed: (from, to) => cards.refreshRange(from, to),
    failed: error => toast(explain(error), { problem: true }),
  });
  const cards = host.createGrid({
    label: t('Folders'), titled: true, ratio: 0.75, prompts: 'page',
    tile: index => {
      const folder = folders.item(index);
      return folder ? { name: folder.name, thumbs: folder.covers, kind: 'folder', note: folder.count?.toLocaleString(LOCALE), noteLabel: folder.count ? filesText(folder.count) : t('no files') } : { name: t('Loading'), kind: 'folder' };
    },
    open: index => { const folder = folders.item(index); if (folder) host.go(pathOf(folder.id, true)); },
    need: (last, first) => folders.need(first, last),
  });
  cards.element.classList.add('gallery-folders');

  // --- The tree ---

  const tree = createTree(host, { label: t('Folders'), roots: [], links: true, open: folder => host.go(pathOf(folder.id, byFolder)) });
  const follow = async () => {
    if (side.hidden || !side.checkVisibility()) return; // There is no room for it on small screens.
    if (!ready) { ready = true; await tree.reload(); }
    await tree.choose(trail.map(crumb => crumb.id));
  };
  const side = h('aside', { class: 'gallery-side', 'aria-label': t('Folder tree'), hidden: true }, tree.element);
  // The window became wide enough.
  new ResizeObserver(() => { if (side.clientWidth && !ready) void follow(); }).observe(side);
  const treeButton = button({ label: t('Folder tree'), icon: 'panel-left', iconOnly: true, pressed: treeOpen, onClick: () => {
    treeOpen = !treeOpen;
    host.memory.setItem(KEY, treeOpen ? 'open' : 'closed');
    treeButton.setAttribute('aria-pressed', String(treeOpen));
    side.hidden = !treeOpen;
    void follow();
  } });
  treeButton.classList.add('gallery-side-button');

  // --- New folders ---

  const makeFolder = async () => {
    let id = 0;
    const around = trail.at(-1)?.name || '';
    if (!await host.askText({ title: t('New folder'), label: t('Name'), confirm: t('Create folder'), maxLength: 100, help: t`It is made in “${around}”, also on your computer.` }, async name => { ({ id } = await host.api('folders/new', { place, name })); })) return;
    toast(t('The folder was created.'), { action: { label: t('Undo'), run: () => { void host.attempt(async () => { await host.api('folders/remove', { place: id }); removed(); }); } } });
    made(id);
  };
  const newButton = h('button', { type: 'button', class: 'button gallery-new gallery-slim', title: t('New folder'), 'aria-label': t('New folder'), on: { click: () => { void makeFolder(); } } }, icon('folder-plus'), h('span', {}, t('New folder')));

  const refreshButton = h('button', { type: 'button', class: 'button gallery-new gallery-slim', title: t('Refresh folder'), 'aria-label': t('Refresh folder'), on: { click: refresh } }, icon('refresh-cw'), h('span', {}, t('Refresh folder')));

  // --- One view or the other ---

  const byFolderLink = h('a', {}, t('Folders'));
  const allLink = h('a', {}, t('All items'));
  const element = h('div', { class: 'gallery-place' }, treeButton, way, refreshButton, newButton, h('nav', { class: 'choice', 'aria-label': t('View') }, byFolderLink, allLink));
  /** Both views of the place that is asked for, also before the server answers. @param {number} to @param {boolean} view */
  const goTo = (to, view) => {
    for (const [link, folderView] of /** @type {[HTMLAnchorElement, boolean][]} */ ([[byFolderLink, true], [allLink, false]])) {
      link.href = `#/${host.addon.id}/${pathOf(to, folderView)}`;
      if (folderView === view) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    }
  };

  return {
    element, side, cards, makeFolder, goTo,
    count: folders.count,
    /** What contains the open folder. */
    parent: () => (trail.length > 1 ? trail[trail.length - 2].id : null),
    trail: () => trail,
    /** Whether somebody may put files here. */
    free: () => free,
    /** Show what the server says about this place. @param {{ place: { id: number, trail: Crumb[], change: boolean }, folders: number }} reply @param {boolean} view @param {boolean} stay */
    show: (reply, view, stay) => {
      ({ id: place, trail, change: free } = reply.place);
      byFolder = view;
      way.hidden = !trail.length;
      newButton.hidden = !byFolder || !free;
      drawTrail();
      goTo(place, byFolder);
      folders.reset(reply.folders);
      cards.element.hidden = !reply.folders; // An empty grid would still leave a gap.
      cards.setCount(reply.folders, true, stay);
      void follow();
    },
    /** This part of the page is only there for all files. @param {boolean} on */
    use: on => {
      element.hidden = !on;
      side.hidden = !on || !treeOpen;
      if (!on) { folders.reset(0); cards.setCount(0, true); }
    },
    /** Folders may have come or gone. */
    outdated: () => { if (ready) { ready = false; void follow(); } },
  };
}
