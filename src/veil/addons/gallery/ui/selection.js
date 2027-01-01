/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing several files and doing something with all of them.

import { LOCALE, t } from '../../kit/i18n.js';
import { openCompare } from './compare.js';
import { MAX_CHANGED, filesText } from './parts.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

/** As many files as a tool takes at once. */
export const MAX_SENT = 100;
const PAGE = 100;

/**
 * @param {import('./parts.js').Host} host
 * @param {{ files: import('../../../web/static/kit/window.js').Window<GalleryItem>, grid: () => import('../../../web/static/kit/grid.js').Grid, list: () => string, album: () => number,
 *   library: () => import('./parts.js').Library, changes: () => import('./changes.js').Changes, done: () => void }} options
 *   ``list`` is the list that is shown now, and ``done`` runs when files were changed
 */
export function createSelection(host, { files, grid, list, album, library, changes, done }) {
  const { h, button, toast, explain } = host;
  /** The selected files, or null while files are opened as usual. @type {Map<number, GalleryItem> | null} */
  let selected = null;

  const start = button({ label: t('Select'), icon: 'circle-check', pressed: false, onClick: () => set(!selected) });
  const text = h('p', { class: 'grow', role: 'status' });
  const useButton = button({ label: t('Use in another tool'), icon: 'wrench', kind: 'primary', onClick: () => { if (selected) void host.sendTo([...selected.values()]); } });
  /** The same is under “More”, where small screens have it. */
  const quickButtons = [
    button({ label: t('Tags'), icon: 'tag', onClick: () => { void change(items => changes().tag(items)); } }),
    button({ label: t('Add to an album'), icon: 'images', onClick: () => { void change(items => changes().putIntoAlbum(items)); } })];
  const compareButton = button({ label: t('Compare'), icon: 'columns-2', onClick: () => { void openCompare(host, pair() || []); } });
  const moreButton = button({ label: t('More'), icon: 'ellipsis', onClick: () => { void openMore(); } });
  const element = h('div', { class: 'addon-selection', role: 'group', 'aria-label': t('Selected files'), hidden: true }, button({ label: t('Stop selecting'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => set(false) }), text, useButton, h('div', { class: 'row gallery-wide' }, quickButtons), compareButton, moreButton);

  /** Two pictures can be seen side by side. */
  const pair = () => { const items = [...selected?.values() || []]; return items.length === 2 && items.every(item => item.kind === 'image') ? items : null; };
  const describe = () => {
    element.hidden = !selected;
    start.setAttribute('aria-pressed', String(!!selected));
    if (!selected) return;
    text.textContent = selected.size ? t`${selected.size} selected` : t('Choose the files that you want to use.');
    const items = [...selected.values()];
    const kinds = [...new Set(items.map(item => item.kind))];
    useButton.hidden = !['image', 'video', 'audio'].some(kind => host.canSend([kind]));
    useButton.disabled = !items.length || items.length > MAX_SENT || items.some(item => item.web) || !host.canSend(kinds);
    quickButtons.forEach(item => { item.disabled = !items.length; });
    compareButton.hidden = !pair();
  };
  /** @param {boolean} on */
  const set = on => {
    if (on === !!selected) return;
    const inside = element.contains(document.activeElement);
    selected = on ? new Map() : null;
    describe();
    grid().refreshAll();
    if (on && files.count()) grid().focus(0); else if (inside) host.focusElement(start);
  };
  /** @param {number} index */
  const toggle = async index => {
    const asked = list();
    if (files.item(index) === undefined) await files.ready(index); // A press counts, also while the list still loads.
    if (asked !== list()) return;
    const item = files.item(index);
    if (!item || !selected) return;
    if (!selected.delete(item.id)) {
      if (selected.size >= MAX_CHANGED) { toast(t`You can select up to ${MAX_CHANGED.toLocaleString(LOCALE)} files.`); return; }
      selected.set(item.id, item);
    }
    describe();
    grid().refresh(index);
  };
  /** Do something with the selected files. Afterwards nothing is selected. @param {(items: GalleryItem[]) => Promise<boolean>} work */
  const change = async work => {
    if (!selected?.size || !await work([...selected.values()])) return;
    set(false);
    done();
  };
  const selectAll = async () => {
    try {
      const all = new Map();
      for (let from = 0; from < Math.min(files.count(), MAX_CHANGED); from += PAGE) {
        const reply = await host.api(`items?${new URLSearchParams({ list: list(), from: String(from), limit: String(PAGE) })}`);
        for (const item of reply.items) if (item) all.set(item.id, item);
      }
      if (!selected) return;
      selected = all;
      describe();
      grid().refreshAll();
      if (files.count() > MAX_CHANGED) toast(t`These are the first ${MAX_CHANGED.toLocaleString(LOCALE)} files.`);
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** What has something to see. @param {GalleryItem[]} items */
  const pictures = items => items.filter(item => !item.web && ['image', 'video'].includes(item.kind));
  /** @param {GalleryItem[]} items */
  const putIntoWords = async items => {
    const ids = pictures(items).map(({ id }) => String(id));
    return (await host.captions()).many({ count: ids.length, send: choice => host.api('captions/write', { ...choice, ids }) });
  };
  /** Everything that is shown now: a folder, an album or what a search found. */
  const describeShown = async () => {
    const shown = list();
    return (await host.captions()).many({ count: 0, send: choice => host.api('captions/list', { ...choice, list: shown }) });
  };
  /** @param {GalleryItem[]} items */
  const films = items => items.filter(item => !item.web && item.kind === 'video');
  /** @param {GalleryItem[]} items */
  const makeSubtitles = async items => {
    const ids = films(items).map(({ id }) => String(id));
    return (await host.spoken()).many({ count: ids.length, send: choice => host.api('subtitles/write', { ...choice, ids }) });
  };
  const subtitleShown = async () => {
    const shown = list();
    return (await host.spoken()).many({ count: 0, send: choice => host.api('subtitles/list', { ...choice, list: shown }) });
  };
  const openMore = async () => {
    const items = [...selected?.values() || []];
    const own = items.some(item => !item.web);
    const { tag, putIntoAlbum, rate, save, mark, move, download, remove, hasPlace } = changes();
    const free = items.every(item => item.change);
    const chosen = await host.choose(items.length ? filesText(items.length) : t('Select'), [
      { value: 'all', label: t('Select everything'), icon: 'list-checks' },
      ...(!items.length && files.count() ? [{ value: 'shown', label: t('Describe all pictures that are shown'), icon: 'captions' }, { value: 'hear', label: t('Make subtitles for all videos that are shown'), icon: 'captions' }] : []),
      ...(items.length ? [
        { value: 'tags', label: t('Tags'), icon: 'tag' },
        { value: 'album', label: t('Add to an album'), icon: 'images' },
        { value: 'stars', label: t('Rate'), icon: 'star' },
        ...(pictures(items).length ? [{ value: 'describe', label: t('Describe in words'), icon: 'captions' }] : []),
        ...(films(items).length ? [{ value: 'subtitles', label: t('Make subtitles'), icon: 'captions' }] : []),
        items.every(item => item.saved) ? { value: 'unsave', label: t('Remove from saved'), icon: 'bookmark' } : { value: 'save', label: t('Add to saved'), icon: 'bookmark' },
        ...(album() ? [{ value: 'out', label: t('Remove from this album'), icon: 'x' }] : []),
        ...(own && hasPlace() && free ? [{ value: 'move', label: t('Move to a folder'), icon: 'folder' }] : []),
        ...(own && hasPlace() ? [{ value: 'copy', label: t('Copy to a folder'), icon: 'copy' }] : []),
        ...(items.some(item => item.web) && hasPlace() ? [{ value: 'download', label: t('Save links to a folder'), icon: 'folder-down' }] : []),
        ...(items.length === 1 && own && host.canShare ? [{ value: 'share', label: t('Share with someone'), icon: 'share-2' }] : []),
        ...(free ? [{ value: 'delete', label: t('Delete'), icon: 'trash', danger: true }] : []),
      ] : []),
    ]);
    if (chosen === 'all') await selectAll();
    else if (chosen === 'shown') { if (await host.attempt(describeShown)) set(false); }
    else if (chosen === 'hear') { if (await host.attempt(subtitleShown)) set(false); }
    else if (chosen === 'subtitles') await change(makeSubtitles);
    else if (chosen === 'tags') await change(tag);
    else if (chosen === 'album') await change(putIntoAlbum);
    else if (chosen === 'describe') await change(putIntoWords);
    else if (chosen === 'stars') await change(rate);
    else if (chosen === 'save' || chosen === 'unsave') await change(items => save(items, chosen === 'save'));
    else if (chosen === 'out') await change(items => host.attempt(() => mark(items, { album: album(), inside: false })));
    else if (chosen === 'move' || chosen === 'copy') await change(items => move(items, chosen === 'copy'));
    else if (chosen === 'download') await change(download);
    else if (chosen === 'share') await host.share('file', items[0].id, items[0].name);
    else if (chosen === 'delete') await change(remove);
  };

  return {
    element, button: start, set, toggle,
    isOn: () => !!selected,
    /** Whether a file is selected, or nothing while files are opened as usual. @param {number} id */
    has: id => selected?.has(id),
  };
}
