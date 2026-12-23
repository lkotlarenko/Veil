/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Gallery.

import { createChanges } from './changes.js';
import { describeItem } from './details.js';
import { createFilters } from './filters.js';
import { EMPTY, MAX_CHANGED, filesText, finished, newAlbum } from './parts.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

const REFRESH = 1500;
/** As many files as a tool takes at once. */
const MAX_SENT = 100;
const PAGE = 100;

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, explain, toast } = host;
  /** @type {'' | 'saved' | 'albums' | 'album'} */
  let view = '';
  let album = 0;
  /** @type {import('./parts.js').Library} */
  let library = EMPTY;
  let list = '';
  let typing = 0;
  let run = 0;
  /** The folder of this file is shown. @type {{ id: number, place: string } | null} */
  let near = null;
  /** @type {{ chosen: boolean, available: boolean, total: number, version: number }} */
  let state = { chosen: true, available: true, total: 0, version: 0 };
  let scanning = false;
  let measuring = false;
  let found = 0;
  let refreshed = 0;
  let viewing = false;
  /** A new list has to wait until the picture is closed. */
  let late = false;
  let problem = '';
  /** The selected files, or null while files are opened as usual. @type {Map<number, GalleryItem> | null} */
  let selected = null;

  const search = h('input', { class: 'input', type: 'search', placeholder: 'Search names, folders and tags', 'aria-label': 'Search names, folders and tags', autocomplete: 'off', spellcheck: false, data: { search: '' } });
  const note = h('p', { class: 'soft small', role: 'status' });
  const message = h('div', {});
  const chips = h('div', { class: 'chips' });
  /** @param {string} label @param {string} path */
  const tab = (label, path) => h('button', { type: 'button', on: { click: () => host.go(path) } }, label);
  const tabs = h('nav', { class: 'choice', 'aria-label': 'Gallery' }, tab('All files', ''), tab('Saved', 'saved'), tab('Albums', 'albums'));
  const zipButton = button({ label: 'Download all', icon: 'download', onClick: () => { void downloadSaved(); } });
  const sendButton = button({ label: 'Use all in another tool', icon: 'wrench', onClick: () => { void sendSaved(); } });
  const selectButton = button({ label: 'Select', icon: 'circle-check', pressed: false, onClick: () => setSelecting(!selected) });
  const selectedText = h('p', { class: 'grow', role: 'status' });
  const useButton = button({ label: 'Use in another tool', icon: 'wrench', kind: 'primary', onClick: () => { if (selected) void host.sendTo([...selected.values()]); } });
  /** The same is under “More”, where small screens have it. */
  const quickButtons = [
    button({ label: 'Tags', icon: 'tag', onClick: () => { void change(items => changes.tag(items)); } }),
    button({ label: 'Add to an album', icon: 'images', onClick: () => { void change(items => changes.putIntoAlbum(items)); } })];
  const moreButton = button({ label: 'More', icon: 'ellipsis', onClick: () => { void openMore(); } });
  const selection = h('div', { class: 'addon-selection', role: 'group', 'aria-label': 'Selected files', hidden: true }, button({ label: 'Stop selecting', icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => setSelecting(false) }), selectedText, useButton, h('div', { class: 'row gallery-wide' }, quickButtons), moreButton);
  const form = h('form', { class: 'addon-tools', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); clearTimeout(typing); void find(); } } },
    h('label', { class: 'search' }, host.icon('search'), search),
    selectButton,
    button({ label: 'Sort and filter', icon: 'funnel', onClick: () => { void latest().then(() => filters.open()); } }),
    button({ label: 'Add', icon: 'plus', onClick: () => { void openAdd(); } }),
    button({ label: 'Random', icon: 'shuffle', iconOnly: true, onClick: () => { if (files.count()) void open(Math.floor(Math.random() * files.count())); } }));

  const albumName = h('h2', { class: 'any-name' });
  const albumHead = h('div', { class: 'row', hidden: true },
    button({ label: 'All albums', icon: 'arrow-left', iconOnly: true, onClick: () => host.go('albums') }), albumName,
    button({ label: 'Rename album', icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void renameAlbum(); } }),
    button({ label: 'Delete album', icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void deleteAlbum(); } }));

  /** @param {import('./parts.js').Library} next */
  const learn = next => {
    library = next;
    if (view === 'album') albumName.textContent = library.albums.find(item => item.id === album)?.name || 'Album';
    albums.setCount(library.albums.length, true, true);
  };
  const loadLibrary = async () => learn(await host.api('library'));
  /** Dialogs offer folders, tags and albums, so these must be known. A quick click may come before. */
  const latest = () => loadLibrary().catch(() => {});
  const changes = createChanges(host, { library: () => library, learned: learn, moved: () => { void loadLibrary().catch(() => {}); void find(true); } });
  const filters = createFilters(host, { library: () => library, changed: () => { void find(); }, tools: () => [
    { label: 'Look for new files', icon: 'refresh-cw', run: () => { void lookAgain(); } },
    { label: 'Change folders', icon: 'folder', run: () => { void changeFolders(); } },
    { label: 'Prepare all previews', icon: 'images', run: () => { void prepare(); } },
    { label: 'Recently deleted', icon: 'trash', run: () => { void changes.openDeleted(); } },
  ] });

  /** @type {import('../../../web/static/kit/window.js').Window<GalleryItem>} */
  const files = host.createWindow({
    load: async (from, limit) => (await host.api(`items?${new URLSearchParams({ list, from: String(from), limit: String(limit) })}`)).items,
    changed: (from, to) => grid.refreshRange(from, to),
    failed: error => {
      // Veil only remembers the newest lists. Another tab may have made some.
      if (/** @type {any} */ (error)?.code === 'list_gone') void find(true, true);
      else toast(explain(error), { problem: true });
    },
  });

  const grid = host.createGrid({
    label: 'Files',
    tile: index => {
      const item = files.item(index);
      return item ? { name: item.name, thumb: item.thumb, kind: item.kind, saved: item.saved, selected: selected?.has(item.id), note: !selected && item.stars ? `${item.stars} ★` : '', noteLabel: item.stars ? `${item.stars} ${item.stars === 1 ? 'star' : 'stars'}` : '' } : { name: item === null ? 'This file no longer exists' : 'Loading', kind: 'image' };
    },
    open: index => { if (selected) void toggleSelected(index); else void open(index); },
    extra: index => { void toggleSaved(index).then(saved => toast(saved ? 'Saved.' : 'Removed from saved.'), error => toast(explain(error), { problem: true })); },
    need: (last, first) => files.need(first, last),
  });

  const albums = host.createGrid({
    label: 'Albums', titled: true,
    tile: index => {
      const { name, cover, count } = library.albums[index];
      return { name, thumb: cover, kind: 'image', note: String(count), noteLabel: filesText(count) };
    },
    open: index => host.go(`album/${library.albums[index].id}`),
  });

  fill(host.root, h('header', { class: 'addon-head' }, h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), h('div', { class: 'row' }, tabs, sendButton, zipButton)), albumHead, form, chips, note), selection, message, grid.element, albums.element);

  const describe = () => {
    if (view === 'albums') {
      const { length } = library.albums;
      note.textContent = length ? `${length.toLocaleString()} ${length === 1 ? 'album' : 'albums'}` : '';
      fill(chips, length > 0 && button({ label: 'New album', icon: 'plus', onClick: () => { void makeAlbum(); } }));
      chips.hidden = !length;
      zipButton.hidden = sendButton.hidden = true;
      fill(message, !length && host.emptyState({ icon: 'images', title: 'No albums yet', text: 'An album collects pictures and videos from all your folders. The files stay where they are.', action: { label: 'New album', icon: 'plus', run: () => { void makeAlbum(); } } }));
      return;
    }
    const count = files.count();
    const limits = filters.limits();
    note.textContent = [count ? filesText(count) : '', scanning ? `Looking for files… ${found ? `${found.toLocaleString()} found` : ''}` : '', measuring ? 'Reading the size of your pictures. Until then some are missing here.' : ''].filter(Boolean).join(' · ');
    fill(chips, near && button({ label: `Only “${near.place}”`, icon: 'x', onClick: () => { near = null; void find(); } }),
      limits.map(([label, change]) => h('button', { type: 'button', class: 'chip', 'aria-label': `Remove: ${label}`, on: { click: () => { filters.set(change); focusSoon(); } } }, label, host.icon('x'))),
      limits.length > 1 && button({ label: 'Remove all filters', kind: 'quiet', onClick: () => { filters.clear(); focusSoon(); } }));
    chips.hidden = !near && !limits.length;
    selectButton.hidden = !count && !selected;
    zipButton.hidden = view !== 'saved' || !count;
    sendButton.hidden = zipButton.hidden || !(host.canSend(['image']) || host.canSend(['video']));
    const filtered = !!(search.value || near || limits.length);
    if (count) fill(message);
    else if (problem) fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: 'That did not work', text: problem, action: { label: 'Try again', icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (measuring) host.showLoading(message);
    else if (filtered && (state.total || view)) fill(message, host.emptyState({ icon: 'search', title: 'No file matches', text: 'Try another word or another filter.', action: { label: 'Show all files', run: () => { search.value = ''; near = null; filters.clear(); } } }));
    else if (view === 'album') fill(message, host.emptyState({ icon: 'images', title: 'This album is empty', text: 'Go to all files, choose “Select”, and add some to this album.', action: { label: 'Show all files', icon: 'images', run: () => host.go('') } }));
    else if (view === 'saved') fill(message, host.emptyState({ icon: 'star', title: 'Nothing saved yet', text: 'Open a picture or video and choose the star to find it here.' }));
    else if (!state.chosen) fill(message, host.emptyState({ icon: 'folder-open', title: 'Where are your pictures?', text: 'Choose a folder that the Gallery should show. Veil only changes your files when you ask it to.', action: { label: 'Choose folder', icon: 'folder', run: () => { void addFolder(); } } }));
    else if (!state.available) fill(message, host.emptyState({ icon: 'hard-drive', title: 'Your folders cannot be opened', text: 'Is the drive connected? Its files appear again as soon as it is there.', action: { label: 'Try again', icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (scanning && !state.total) host.showLoading(message);
    else fill(message, host.emptyState({ icon: 'images', title: 'No files', text: 'There are no supported pictures or videos in your folders.', action: { label: 'Change folders', icon: 'folder', run: () => { void changeFolders(); } } }));
  };
  /** The button that was pressed has gone. */
  const focusSoon = () => host.focusElement(/** @type {HTMLElement} */ (form.querySelector('button:not([hidden])')));

  /** Ask for a new list. ``stay`` keeps the place on the page, and ``anyway`` does not wait until a picture is closed. @param {boolean} [stay] @param {boolean} [anyway] */
  const find = async (stay = false, anyway = false) => {
    if (view === 'albums') { describe(); return; }
    // Behind an open picture, the list stays as it is. Otherwise its details would belong to another entry.
    if (viewing && !anyway) { late = true; return; }
    run += 1;
    const mine = run;
    try {
      const reply = await host.api('browse', { search: search.value, ...filters.query(), near: near?.id || 0, saved: view === 'saved', album });
      if (mine !== run) return;
      if (viewing && !anyway) { late = true; return; }
      problem = '';
      list = reply.list;
      state = reply;
      refreshed = Date.now();
      files.reset(reply.count);
      grid.setCount(reply.count, true, stay);
      if (reply.scan) follow(reply.scan);
      if (reply.unread) void measure();
    } catch (error) {
      if (mine !== run) return;
      if (viewing && !anyway) { late = true; return; }
      problem = explain(error);
      files.reset(0);
      grid.setCount(0, true);
    }
    describe();
  };

  /** Filters for the size need the size of all pictures. It is only read when somebody uses them. */
  const measure = async () => {
    if (measuring) return;
    measuring = true;
    describe();
    let good = false;
    try { good = (await finished(host, (await host.api('measure', {})).job)).state === 'succeeded'; } catch (error) { toast(explain(error), { problem: true }); }
    measuring = false;
    if (good) void find(true); else describe();
  };

  /** New files may move everything, so never do this while somebody looks at them. */
  const isFree = () => !viewing && !selected && scrollY < 50 && !grid.element.contains(document.activeElement) && !document.querySelector('dialog[open]');

  /** Show what a search for new files finds. @param {import('../../../web/static/kit/events.js').Job} job */
  const follow = job => {
    if (scanning) return;
    scanning = true;
    found = 0;
    const stop = host.watchJob(job, now => {
      if (now.state === 'queued') return;
      if (now.state === 'running') {
        found = now.done;
        if (!files.count() && found && Date.now() - refreshed > REFRESH) { refreshed = Date.now(); void find(); } else describe();
        return;
      }
      if (!scanning) return;
      scanning = false;
      queueMicrotask(() => stop());
      if (!now.result.changed) { state.total ||= now.done; describe(); return; }
      if (!files.count() || isFree()) { void find(); return; }
      describe();
      toast('The files in your folders have changed.', { action: { label: 'Show', run: () => { void find(); } } });
    });
  };

  // --- Folders and adding ---

  const lookAgain = async () => {
    try { follow((await host.api('scan', {})).job); describe(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const prepare = async () => {
    try { host.watchJob((await host.api('prepare', {})).job); toast('Previews are being prepared. You can go on in the meantime.'); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const addFolder = async () => { if (await host.addFolder('folders')) { void loadLibrary(); void find(); } };
  const changeFolders = async () => { if (await host.openSettings()) { near = null; void loadLibrary(); void find(); } };
  const makeAlbum = async () => {
    const made = await newAlbum(host);
    if (made) { await loadLibrary(); host.go(`album/${made.id}`); }
  };
  const openAdd = async () => {
    await latest();
    const chosen = await host.choose('Add to your Gallery', [
      { value: 'folder', label: 'A folder of this computer', note: 'The Gallery shows its files. They stay where they are.', icon: 'folder' },
      { value: 'web', label: 'From the web', note: 'Save a picture or video, or keep its link.', icon: 'globe' },
      { value: 'album', label: 'A new album', note: 'Collect files from all your folders.', icon: 'images' },
    ]);
    if (chosen === 'folder') void addFolder();
    else if (chosen === 'web') void changes.addFromWeb(album);
    else if (chosen === 'album') void makeAlbum();
  };
  const renameAlbum = () => host.askText({ title: 'Rename album', label: 'Name', value: library.albums.find(item => item.id === album)?.name || '', confirm: 'Rename', maxLength: 80 },
    async name => learn(await host.api('albums/change', { id: album, name })));
  const deleteAlbum = async () => {
    if (!await host.ask({ title: 'Delete this album?', text: 'Its files stay where they are. Only the album goes.', confirm: 'Delete album' })) return;
    await host.attempt(async () => { learn(await host.api('albums/change', { id: album, delete: true })); host.go('albums'); });
  };
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(find, 300); });

  // --- Selecting ---

  const describeSelection = () => {
    selection.hidden = !selected;
    selectButton.setAttribute('aria-pressed', String(!!selected));
    if (!selected) return;
    selectedText.textContent = selected.size ? `${selected.size} selected` : 'Choose the files that you want to use.';
    const items = [...selected.values()];
    const kinds = [...new Set(items.map(item => item.kind))];
    useButton.hidden = !['image', 'video', 'audio'].some(kind => host.canSend([kind]));
    useButton.disabled = !items.length || items.length > MAX_SENT || items.some(item => item.web) || !host.canSend(kinds);
    quickButtons.forEach(item => { item.disabled = !items.length; });
  };
  /** @param {boolean} on */
  const setSelecting = on => {
    if (on === !!selected) return;
    const inside = selection.contains(document.activeElement);
    selected = on ? new Map() : null;
    describeSelection();
    grid.refreshAll();
    if (on && files.count()) grid.focus(0); else if (inside) host.focusElement(selectButton);
  };
  /** @param {number} index */
  const toggleSelected = async index => {
    const asked = list;
    if (files.item(index) === undefined) await files.ready(index); // A press counts, also while the list still loads.
    if (asked !== list) return;
    const item = files.item(index);
    if (!item || !selected) return;
    if (!selected.delete(item.id)) {
      if (selected.size >= MAX_CHANGED) { toast(`You can select up to ${MAX_CHANGED.toLocaleString()} files.`); return; }
      selected.set(item.id, item);
    }
    describeSelection();
    grid.refresh(index);
  };
  /** Do something with the selected files. Afterwards nothing is selected. @param {(items: GalleryItem[]) => Promise<boolean>} work */
  const change = async work => {
    if (!selected?.size || !await work([...selected.values()])) return;
    setSelecting(false);
    void find(true);
  };
  const selectAll = async () => {
    try {
      const all = new Map();
      for (let from = 0; from < Math.min(files.count(), MAX_CHANGED); from += PAGE) {
        const reply = await host.api(`items?${new URLSearchParams({ list, from: String(from), limit: String(PAGE) })}`);
        for (const item of reply.items) if (item) all.set(item.id, item);
      }
      if (!selected) return;
      selected = all;
      describeSelection();
      grid.refreshAll();
      if (files.count() > MAX_CHANGED) toast(`These are the first ${MAX_CHANGED.toLocaleString()} files.`);
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  const openMore = async () => {
    const items = [...selected?.values() || []];
    const own = items.some(item => !item.web);
    const chosen = await host.choose(items.length ? filesText(items.length) : 'Select', [
      { value: 'all', label: 'Select everything', icon: 'list-checks' },
      ...(items.length ? [
        { value: 'tags', label: 'Tags', icon: 'tag' },
        { value: 'album', label: 'Add to an album', icon: 'images' },
        { value: 'stars', label: 'Give stars', icon: 'star' },
        items.every(item => item.saved) ? { value: 'unsave', label: 'Remove from saved', icon: 'bookmark' } : { value: 'save', label: 'Add to saved', icon: 'bookmark' },
        ...(view === 'album' ? [{ value: 'out', label: 'Remove from this album', icon: 'x' }] : []),
        ...(own ? [{ value: 'move', label: 'Move to a folder', icon: 'folder' }, { value: 'copy', label: 'Copy to a folder', icon: 'copy' }] : []),
        ...(items.some(item => item.web) && library.folders.length ? [{ value: 'download', label: 'Save links to a folder', icon: 'folder-down' }] : []),
        { value: 'delete', label: 'Delete', icon: 'trash', danger: true },
      ] : []),
    ]);
    if (chosen === 'all') await selectAll();
    else if (chosen === 'tags') await change(changes.tag);
    else if (chosen === 'album') await change(changes.putIntoAlbum);
    else if (chosen === 'stars') await change(changes.rate);
    else if (chosen === 'save' || chosen === 'unsave') await change(files => changes.save(files, chosen === 'save'));
    else if (chosen === 'out') await change(files => host.attempt(() => changes.mark(files, { album, inside: false })));
    else if (chosen === 'move' || chosen === 'copy') await change(files => changes.move(files, chosen === 'copy'));
    else if (chosen === 'download') await change(changes.download);
    else if (chosen === 'delete') await change(changes.remove);
  };
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !selected) return false;
    setSelecting(false);
    return true;
  });

  // --- Files ---

  /** @param {number} index */
  const toggleSaved = async index => {
    const item = files.item(index);
    if (!item) return false;
    await host.api('saved/change', { ids: [item.id], saved: !item.saved });
    item.saved = !item.saved;
    grid.refresh(index);
    return item.saved;
  };

  /** @param {number} index */
  const open = async index => {
    viewing = true;
    let gone = false;
    const last = await host.openViewer({
      count: files.count,
      ready: files.ready,
      item: position => {
        const item = files.item(position);
        if (!item) return { name: 'This file no longer exists', sources: [], saved: false };
        const { name, url, kind, saved } = item;
        return { name, sources: [{ url, kind }], ref: item.web ? undefined : `${host.addon.id}:${item.id}`, saved, download: item.download_url };
      },
      need: position => files.need(position - 1, position),
      save: async position => { await toggleSaved(position); },
      actions: host.canSend(['image']) || host.canSend(['video']) ? [{ label: 'Use in another tool', icon: 'wrench', run: async position => {
        await files.ready(position);
        const item = files.item(position);
        if (item?.web) toast('Save this file to a folder first. You find that in its details.');
        else if (item && host.canSend([item.kind])) void host.sendTo([item]);
      } }] : [],
      details: (position, close, redraw) => {
        const item = files.item(position);
        return item ? describeItem(host, item, {
          changes, library: () => library, redraw,
          changed: () => grid.refresh(position),
          close: () => { gone = true; close(); },
          showFolder: () => { near = { id: item.id, place: item.place }; search.value = ''; filters.enter(''); filters.clear(); if (view) host.go(''); },
        }) : [];
      },
    }, index);
    viewing = false;
    if (view === 'saved' || gone || late) { late = false; await find(true); }
    if (near && last >= files.count()) return;
    grid.focus(Math.min(last, files.count() - 1));
  };

  const downloadSaved = async () => {
    try {
      host.watchJob((await host.api('export', {})).job);
      toast('Preparing a ZIP file with all saved files.');
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  const sendSaved = async () => {
    try {
      const reply = await host.api(`items?${new URLSearchParams({ list, from: '0', limit: String(MAX_SENT) })}`);
      const items = reply.items.filter((/** @type {GalleryItem | null} */ item) => item && !item.web);
      if (!items.length) { toast('These are only links. Save them to a folder first.'); return; }
      if (files.count() > MAX_SENT) toast(`Tools take up to ${MAX_SENT} files at once. These are the first ${MAX_SENT}.`);
      if (host.canSend([...new Set(items.map((/** @type {GalleryItem} */ item) => item.kind))])) await host.sendTo(items);
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  /** Versions before 0.12.0 kept saved files in the browser. Hand them over once. */
  const moveOldList = async () => {
    const key = 'veil.saved.local.v1';
    /** @type {string[]} */
    let paths = [];
    try { paths = JSON.parse(localStorage.getItem(key) || '[]').map((/** @type {any} */ item) => item?.relative).filter(Boolean); } catch { return; }
    if (paths.length) await host.api('saved/import', { paths: paths.reverse().slice(0, 1000) });
    localStorage.removeItem(key);
  };

  let started = false;
  /** The page stays in memory while others are shown. Other pages may have added files since. */
  const refresh = async () => {
    try {
      await loadLibrary();
      if (view === 'albums') describe();
      else if ((await host.api('version')).version !== state.version) await find(true);
    } catch { /* What is there can still be used. */ }
  };

  host.onChange(() => { if (started && isFree()) void refresh(); });

  const first = moveOldList().catch(() => {});
  return {
    show: path => {
      const [name, id] = path.split('/');
      const next = name === 'saved' || name === 'albums' ? name : name === 'album' && Number(id) ? 'album' : '';
      const nextAlbum = next === 'album' ? Number(id) : 0;
      const changed = next !== view || nextAlbum !== album || !started;
      started = true;
      view = next;
      album = nextAlbum;
      const current = ['', 'saved', 'albums'].indexOf(view === 'album' ? 'albums' : view);
      [...tabs.children].forEach((tab, index) => tab.toggleAttribute('aria-current', false) || (index === current && tab.setAttribute('aria-current', 'page')));
      form.hidden = view === 'albums';
      grid.element.hidden = view === 'albums';
      albums.element.hidden = view !== 'albums';
      albumHead.hidden = view !== 'album';
      if (!changed) return refresh();
      setSelecting(false);
      if (view) { near = null; search.value = ''; }
      filters.enter(path);
      host.showLoading(message);
      return first.then(() => loadLibrary().catch(() => {})).then(() => find());
    },
  };
}
