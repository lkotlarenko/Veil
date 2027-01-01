/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Gallery.

import { LOCALE, many, sentences, t } from '../../kit/i18n.js';
import { createChanges } from './changes.js';
import { describeItem } from './details.js';
import { createFilters } from './filters.js';
import { EMPTY, TOP, filesText, finished, foldersText, newAlbum, takeOldList } from './parts.js';
import { createPlaces, pathOf, readPath } from './places.js';
import { createMotion } from './motion.js';
import { createFilms } from './films.js';
import { MAX_SENT, createSelection } from './selection.js';
import { createShape, tileOf } from './tiles.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

const REFRESH = 1500;
/** @type {Record<string, string>} */
const WAITING = {
  sizes: t('Reading the size of your pictures. Until then some are missing here.'),
  taken: t('Reading when your pictures were taken. Until then the order is not right yet.'),
  lengths: t('Reading how long your videos are. Until then the order is not right yet.'),
};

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
  /** The open folder, and whether its folders are shown instead of everything in it at once. */
  let place = TOP;
  let byFolder = false;
  /** Where somebody was before the saved files or an album. */
  let lastPath = '';
  /** @type {{ chosen: boolean, available: boolean, total: number, version: number, deep: boolean, at: number, file?: number }} */
  let state = { chosen: true, available: true, total: 0, version: 0, deep: true, at: -1 };
  let scanning = false;
  /** What is read from all files, because somebody uses a filter that needs it. @type {'' | 'measure' | 'motion/all'} */
  /** @type {'' | 'sizes' | 'taken' | 'lengths' | 'motion'} */
  let measuring = '';
  let found = 0;
  /** Nobody waits for this search, because the list is already there. */
  let quiet = false;
  /** End watching the search that runs. */
  let leave = () => {};
  let refreshed = 0;
  let viewing = false;
  /** A new list has to wait until the picture is closed. */
  let late = false;
  let problem = '';

  const search = h('input', { class: 'input', type: 'search', placeholder: t('Search names, folders and tags'), 'aria-label': t('Search names, folders and tags'), autocomplete: 'off', spellcheck: false, data: { search: '' } });
  const note = h('p', { class: 'soft small', role: 'status' });
  const message = h('div', {});
  const chips = h('div', { class: 'chips' });
  /** @param {string} label @param {() => string} path */
  const tab = (label, path) => h('button', { type: 'button', on: { click: () => host.go(path()) } }, label);
  const tabs = h('nav', { class: 'choice', 'aria-label': t('Gallery') }, tab(t('All files'), () => (view ? lastPath : pathOf(TOP, byFolder))), tab(t('Saved'), () => 'saved'), tab(t('Albums'), () => 'albums'));
  const zipButton = button({ label: t('Download all'), icon: 'download', onClick: () => { void downloadSaved(); } });
  const sendButton = button({ label: t('Use all in another tool'), icon: 'wrench', onClick: () => { void sendSaved(); } });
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
  const selection = createSelection(host, { files, grid: () => grid, list: () => list, album: () => (view === 'album' ? album : 0), library: () => library, changes: () => changes, done: () => { void find(true); } });
  /** Shows its name only where there is room. @param {string} label @param {string} sign @param {() => void} run */
  const slim = (label, sign, run) => h('button', { type: 'button', class: 'button gallery-slim', title: label, 'aria-label': label, on: { click: run } }, host.icon(sign), h('span', {}, label));
  const blurButton = slim(t('Blur'), 'eye-off', () => host.blur.toggle());
  const showBlur = () => {
    grid.still();
    blurButton.setAttribute('aria-pressed', String(host.blur.isOn()));
    blurButton.hidden = host.addon.values.blur_button === false;
  };
  const form = h('form', { class: 'addon-tools', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); clearTimeout(typing); void find(); } } },
    h('label', { class: 'search' }, host.icon('search'), search),
    selection.button,
    slim(t('Sort and filter'), 'funnel', () => { void latest().then(() => filters.open()); }),
    slim(t('Add'), 'plus', () => { void openAdd(); }),
    blurButton,
    button({ label: t('Random'), icon: 'shuffle', iconOnly: true, onClick: () => { if (files.count()) void open(Math.floor(Math.random() * files.count())); } }));

  const albumName = h('h2', { class: 'any-name' });
  const albumHead = h('div', { class: 'row', hidden: true },
    button({ label: t('All albums'), icon: 'arrow-left', iconOnly: true, onClick: () => host.go('albums') }), albumName,
    host.canShare && button({ label: t('Share with someone'), icon: 'share-2', iconOnly: true, kind: 'quiet', onClick: () => host.share('album', album, albumName.textContent || t('Album')) }),
    button({ label: t('Rename album'), icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void renameAlbum(); } }),
    button({ label: t('Delete album'), icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void deleteAlbum(); } }));

  /** @param {import('./parts.js').Library} next */
  const learn = next => {
    library = next;
    if (view === 'album') albumName.textContent = library.albums.find(item => item.id === album)?.name || t('Album');
    albums.setCount(library.albums.length, true, true);
  };
  const loadLibrary = async () => learn(await host.api('library'));
  /** Dialogs offer folders, tags and albums, so these must be known. A quick click may come before. */
  const latest = () => loadLibrary().catch(() => {});
  const changes = createChanges(host, { library: () => library, learned: learn, moved: () => { void loadLibrary().catch(() => {}); places.outdated(); void find(true); }, here: () => places.trail().map(({ id }) => id).filter(id => id > TOP) });
  const places = createPlaces(host, { kind: () => filters.query().kind, made: id => { places.outdated(); void find(true, false, id).then(arrive); }, removed: () => { places.outdated(); void find(true); }, refresh: () => { void lookAgain(); } });
  const filters = createFilters(host, { library: () => library, changed: () => { void find(); }, byFolder: () => !view && (byFolder || place !== TOP), tools: () => [
    ...(host.isOwner ? [{ label: t('Change folders'), icon: 'folder', run: () => { void changeFolders(); } }] : []),
    { label: t('Prepare all previews'), icon: 'images', run: () => { void prepare(); } },
    { label: t('Moving previews'), icon: 'film', run: () => { void openPreviews(); } },
    { label: t('Recently deleted'), icon: 'trash', run: () => { void changes.openDeleted(); } },
  ], resized: () => { grid.element.dataset.size = filters.size(); grid.setCount(files.count(), false, true); } });

  const motion = createMotion(host, { item: index => files.item(index), changed: index => grid.refresh(index) });
  const grid = host.createGrid({
    label: t('Files'),
    tile: index => {
      const item = files.item(index);
      if (item) motion.need(index);
      return item ? tileOf(host, item, { moving: motion.source(item), chosen: selection.has(item.id), choosing: selection.isOn() }) : { name: item === null ? t('This file no longer exists') : t('Loading'), kind: 'image' };
    },
    open: index => { if (selection.isOn()) void selection.toggle(index); else void open(index); },
    extra: index => { void toggleSaved(index).then(saved => toast(saved ? t('Saved.') : t('Removed from saved.')), error => toast(explain(error), { problem: true })); },
    need: (last, first) => { files.need(first, last); films?.look(); },
    film: { sound: () => !!host.addon.values.overview_sound, muted: () => host.addon.values.overview_mute !== false, mute: on => { void host.saveSettings({ overview_mute: on }).catch(() => {}); } },
  });

  grid.element.dataset.size = filters.size();
  const shape = createShape(host, grid);
  blurButton.before(shape.button);
  host.blur.follow(showBlur);
  const films = createFilms(host, { visible: () => grid.visible().map(index => files.item(index)).filter(item => !!item), free: () => !viewing });

  const albums = host.createGrid({
    label: t('Albums'), titled: true,
    tile: index => {
      const { name, cover, count } = library.albums[index];
      return { name, thumb: cover, kind: 'image', note: String(count), noteLabel: filesText(count) };
    },
    open: index => host.go(`album/${library.albums[index].id}`),
  });

  const content = h('div', { class: 'gallery-content' }, message, places.cards.element, grid.element, albums.element);
  fill(host.root, h('header', { class: 'addon-head' }, h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), h('div', { class: 'row' }, tabs, sendButton, zipButton)), albumHead, places.element, form, filters.quick, chips, note), selection.element, h('div', { class: 'gallery-body' }, places.side, content));

  const describe = () => {
    if (view === 'albums') {
      const { length } = library.albums;
      note.textContent = length ? many(length, '{n} album', '{n} albums') : '';
      fill(chips, length > 0 && button({ label: t('New album'), icon: 'plus', onClick: () => { void makeAlbum(); } }));
      chips.hidden = !length;
      zipButton.hidden = sendButton.hidden = filters.quick.hidden = true;
      fill(message, !length && host.emptyState({ icon: 'images', title: t('No albums yet'), text: t('An album collects pictures and videos from all your folders. The files stay where they are.'), action: { label: t('New album'), icon: 'plus', run: () => { void makeAlbum(); } } }));
      return;
    }
    const count = files.count();
    const inside = places.count();
    const limits = filters.limits();
    const open = place > TOP && !view ? places.trail().at(-1)?.name : '';
    const everything = state.deep && open ? t`in “${open}” and the folders inside it` : '';
    note.textContent = [inside ? foldersText(inside) : '', count ? `${filesText(count)}${everything && ` ${everything}`}` : '', scanning && !quiet ? sentences(t('Looking for files…'), found > 0 && t`${found.toLocaleString(LOCALE)} found`) : '', measuring ? WAITING[measuring] || t('Looking for moving pictures. Until then some are missing here.') : ''].filter(Boolean).join(' · ');
    fill(chips, limits.map(([label, change]) => h('button', { type: 'button', class: 'chip', 'aria-label': t`Remove: ${label}`, on: { click: () => { filters.set(change); focusSoon(); } } }, label, host.icon('x'))),
      limits.length > 1 && button({ label: t('Remove all filters'), kind: 'quiet', onClick: () => { filters.clear(); focusSoon(); } }));
    chips.hidden = !limits.length;
    selection.button.hidden = !count && !selection.isOn();
    zipButton.hidden = view !== 'saved' || !count;
    sendButton.hidden = zipButton.hidden || !(host.canSend(['image']) || host.canSend(['video']));
    filters.quick.hidden = !state.total && !filters.isOn();
    const filtered = !!(search.value || filters.isOn());
    if (count || inside) fill(message);
    else if (problem) fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: t('That did not work'), text: problem, action: { label: t('Try again'), icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (measuring) host.showLoading(message);
    else if (filtered && (state.total || view)) fill(message, host.emptyState({ icon: 'search', title: t('No file matches'), text: everything ? t`There is nothing like this in “${open}” and the folders inside it.` : t('Try another word or another filter.'), action: { label: t('Show all files'), run: () => { search.value = ''; filters.clear(); } } }));
    else if (view === 'album') fill(message, host.emptyState({ icon: 'images', title: t('This album is empty'), text: t('Go to all files, choose “Select”, and add some to this album.'), action: { label: t('Show all files'), icon: 'images', run: () => host.go('') } }));
    else if (view === 'saved') fill(message, host.emptyState({ icon: 'star', title: t('Nothing saved yet'), text: t('Open a picture or video and choose the star to find it here.') }));
    else if (!state.chosen && !host.isOwner) fill(message, host.emptyState({ icon: 'folder-open', title: t('No folder is open to you yet'), text: t('The owner of this Veil can open folders with pictures and videos for you, in the settings under “Users”.') }));
    else if (!state.chosen) fill(message, host.emptyState({ icon: 'folder-open', title: t('Where are your pictures?'), text: t('Choose a folder that the Gallery should show. Veil only changes your files when you ask it to.'), action: { label: t('Choose folder'), icon: 'folder', run: () => { void addFolder(); } } }));
    else if (!state.available) fill(message, host.emptyState({ icon: 'hard-drive', title: t('Your folders cannot be opened'), text: t('Is the drive connected? Its files appear again as soon as it is there.'), action: { label: t('Try again'), icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (scanning && !state.total) host.showLoading(message);
    else if (open) fill(message, host.emptyState({ icon: 'folder-open', title: t('This folder is empty'), text: places.free() ? t('To move files here, choose “Select” where they are, and then “More”.') : t('You can look at files here as soon as there are some.'), action: byFolder && places.free() ? { label: t('New folder'), icon: 'folder-plus', run: () => { void places.makeFolder(); } } : undefined }));
    else fill(message, host.emptyState({ icon: 'images', title: t('No files'), text: t('There are no supported pictures or videos in your folders.'), action: host.isOwner ? { label: t('Change folders'), icon: 'folder', run: () => { void changeFolders(); } } : undefined }));
  };
  /** The button that was pressed has gone. */
  const focusSoon = () => host.focusElement(/** @type {HTMLElement} */ (form.querySelector('button:not([hidden])')));

  /** A file that an address asks for. It opens as soon as its folder is there. */
  let wanted = 0;

  /** Ask for a new list. ``stay`` keeps the place on the page, ``anyway`` does not wait until a picture is closed, and ``from`` is a folder to find in it. @param {boolean} [stay] @param {boolean} [anyway] @param {number} [from] */
  const find = async (stay = false, anyway = false, from = 0) => {
    if (view === 'albums') { describe(); return; }
    // Behind an open picture, the list stays as it is. Otherwise its details would belong to another entry.
    if (viewing && !anyway) { late = true; return; }
    run += 1;
    const mine = run;
    try {
      const reply = await host.api('browse', { search: search.value, ...filters.query(), saved: view === 'saved', album, from, file: wanted, ...(view ? {} : { place, view: byFolder ? 'folders' : '' }) });
      if (mine !== run) return;
      if (viewing && !anyway) { late = true; return; }
      problem = '';
      list = reply.list;
      state = reply;
      refreshed = Date.now();
      files.reset(reply.count);
      if (!view) places.show(reply, byFolder, stay);
      places.element.hidden = !!view || !(reply.chosen || reply.total);
      grid.setCount(reply.count, true, stay);
      if (reply.scan && !scanning) follow(reply.scan, reply.known);
      if (reply.unread || reply.unlooked) void measure(reply.unread ? reply.needs : 'motion');
    } catch (error) {
      if (mine !== run) return;
      if (viewing && !anyway) { late = true; return; }
      if (/** @type {any} */ (error)?.code === 'folder_gone') { toast(explain(error)); location.replace(`#/${host.addon.id}/${pathOf(TOP, byFolder)}`); return; }
      problem = explain(error);
      files.reset(0);
      grid.setCount(0, true);
    }
    describe();
  };

  /** Some filters need to know something of all pictures. It is only read when somebody uses them. @param {'sizes' | 'taken' | 'lengths' | 'motion'} what */
  const measure = async what => {
    if (measuring) return;
    measuring = what;
    describe();
    let good = false;
    try { good = (await finished(host, (await (what === 'motion' ? host.api('motion/all', {}) : host.api('measure', { what }))).job)).state === 'succeeded'; } catch (error) { toast(explain(error), { problem: true }); }
    measuring = '';
    if (good) void find(true); else describe();
  };

  /** New files may move everything, so never do this while somebody looks at them. */
  const isFree = () => !viewing && !selection.isOn() && scrollY < 50 && !content.contains(document.activeElement) && !document.querySelector('dialog[open]');

  /** Show what a search for new files finds. @param {import('../../../web/static/kit/events.js').Job} job @param {boolean} silent @param {boolean} [asked] Somebody wants to know how it ends. */
  const follow = (job, silent, asked = false) => {
    leave();
    let ended = false;
    leave = () => { ended = true; queueMicrotask(() => stop()); };
    scanning = true;
    quiet = silent;
    found = 0;
    const stop = host.watchJob(job, now => {
      if (ended || now.state === 'queued') return;
      if (now.state === 'running') {
        found = now.done;
        if (!files.count() && found && Date.now() - refreshed > REFRESH) { refreshed = Date.now(); void find(); } else describe();
        return;
      }
      leave();
      leave = () => {};
      scanning = false;
      if (asked && now.state === 'succeeded') { places.outdated(); toast(now.result.changed || now.result.folders ? t('Your folders were refreshed.') : t('Nothing has changed in your folders.')); }
      if (now.result.folders) places.outdated();
      if (!now.result.changed && !now.result.folders) { state.total ||= now.done; describe(); return; }
      if (asked || !(files.count() || places.count()) || isFree()) { void find(); return; }
      describe();
      toast(t('The files in your folders have changed.'), { action: { label: t('Show'), run: () => { void find(); } } });
    });
  };

  // --- Folders and adding ---

  const lookAgain = async () => {
    try { follow((await host.api('scan', view ? {} : { place })).job, false, true); describe(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const prepare = async () => {
    try { host.watchJob((await host.api('prepare', {})).job); toast(t('Previews are being prepared. You can go on in the meantime.')); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const addFolder = async () => { if (await host.addFolder('folders')) { void loadLibrary(); places.outdated(); void find(); } };
  const changeFolders = async () => { if (await host.openSettings()) { void loadLibrary(); places.outdated(); void find(); } };
  /** What plays when somebody points at a video, in the settings. */
  const openPreviews = async () => { if (await host.openSettings('overviews')) { shape.draw(); films.look(); } };
  const makeAlbum = async () => {
    const made = await newAlbum(host);
    if (made) { await loadLibrary(); host.go(`album/${made.id}`); }
  };
  const openAdd = async () => {
    await latest();
    const chosen = await host.choose(t('Add to your Gallery'), [
      ...(host.isOwner ? [{ value: 'folder', label: t('A folder of this computer'), note: t('The Gallery shows its files. They stay where they are.'), icon: 'folder' }] : []),
      { value: 'web', label: t('From the web'), note: t('Save a picture or video, or keep its link.'), icon: 'globe' },
      { value: 'album', label: t('A new album'), note: t('Collect files from all your folders.'), icon: 'images' },
    ]);
    if (chosen === 'folder') void addFolder();
    else if (chosen === 'web') void changes.addFromWeb(album);
    else if (chosen === 'album') void makeAlbum();
  };
  const renameAlbum = () => host.askText({ title: t('Rename album'), label: t('Name'), value: library.albums.find(item => item.id === album)?.name || '', confirm: t('Rename'), maxLength: 80 },
    async name => learn(await host.api('albums/change', { id: album, name })));
  const deleteAlbum = async () => {
    if (!await host.ask({ title: t('Delete this album?'), text: t('Its files stay where they are. Only the album goes.'), confirm: t('Delete album') })) return;
    await host.attempt(async () => { learn(await host.api('albums/change', { id: album, delete: true })); host.go('albums'); });
  };
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(find, 300); });

  host.onKey({ b: () => host.blur.toggle(), m: () => { grid.turnSound(); }, '+': () => filters.zoom(1), '-': () => filters.zoom(-1) });
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back') return false;
    if (selection.isOn()) { selection.set(false); return true; }
    const around = view || !byFolder ? null : places.parent();
    if (around === null) return false;
    host.go(pathOf(around, true));
    return true;
  });
  /** Open the file from the address. Going back leads to its folder. */
  const openWanted = async () => {
    const at = state.file ?? -1;
    wanted = 0;
    // The address of a file only means that it opens once.
    history.replaceState(history.state, '', `#/${host.addon.id}/${pathOf(place, byFolder)}`);
    if (at < 0) { toast(t('This file is no longer available.')); return; }
    await files.ready(at);
    grid.focus(at);
    await open(at);
  };

  /** Another folder is open: begin at its top, or at the folder that somebody comes from. */
  const arrive = () => requestAnimationFrame(() => {
    if (state.at >= 0) places.cards.focus(state.at);
    else if (places.count()) places.cards.focus(0);
    else if (files.count()) grid.focus(0);
    else focusSoon();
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
    let left = false;
    let shown = new AbortController(); // For the details of one file.
    const last = await host.openViewer({
      count: files.count,
      ready: files.ready,
      item: position => {
        const item = files.item(position);
        if (!item) return { name: t('This file no longer exists'), sources: [], saved: false };
        const { name, url, kind, saved } = item;
        return { name, sources: [{ url, kind }], ref: item.web ? undefined : `${host.addon.id}:${item.id}`, saved, download: item.download_url };
      },
      need: position => files.need(position - 1, position),
      save: async position => { await toggleSaved(position); },
      actions: [{ label: t('Tags'), icon: 'tag', key: 't', wide: true, run: async position => {
        await files.ready(position);
        const item = files.item(position);
        if (item) await changes.editTags(item);
      } }, ...(host.canSend(['image']) || host.canSend(['video']) ? [{ label: t('Use in another tool'), icon: 'wrench', run: async (/** @type {number} */ position) => {
        await files.ready(position);
        const item = files.item(position);
        if (item?.web) toast(t('Save this file to a folder first. You find that in its details.'));
        else if (item && host.canSend([item])) void host.sendTo([item]);
      } }] : [])],
      caption: async (position, signal) => {
        const item = files.item(position);
        const { describe: words, autotag: tags } = host.addon.values;
        if (!(words || tags) || !item || item.web || !['image', 'video'].includes(item.kind)) return '';
        return (await host.captions()).textOf({ id: item.id, signal, words: !!words, tags: !!tags });
      },
      speech: {
        panel: (position, player, signal) => {
          const item = files.item(position);
          const place = h('div', { class: 'fill' });
          if (item) void host.spoken().then(spoken => { if (!signal.aborted) fill(place, spoken.panel({ id: item.id, ref: `${host.addon.id}:${item.id}`, name: item.name, signal, player, automatic: true })); });
          return place;
        },
        opened: (position, player, signal) => {
          const item = files.item(position);
          if (item && item.kind === 'video') void host.spoken().then(spoken => spoken.opened({ id: item.id, ref: `${host.addon.id}:${item.id}`, signal, player })).catch(() => {}); // The video itself is what counts.
        },
      },
      details: (position, close, redraw, player) => {
        const item = files.item(position);
        shown.abort();
        shown = new AbortController();
        return item ? describeItem(host, item, {
          changes, library: () => library, redraw, player, signal: shown.signal,
          changed: () => grid.refresh(position),
          close: () => { gone = true; close(); },
          showFolder: () => { left = true; search.value = ''; filters.enter(''); filters.forget(); host.go(pathOf(item.folder || TOP, true)); },
        }) : [];
      },
    }, index);
    viewing = false;
    shown.abort();
    if (left) { if (late) void find(); late = false; return; }
    if (view === 'saved' || gone || late) { late = false; await find(true); }
    grid.focus(Math.min(last, files.count() - 1));
  };

  const downloadSaved = async () => {
    try {
      host.watchJob((await host.api('export', {})).job);
      toast(t('Preparing a ZIP file with all saved files.'));
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  const sendSaved = async () => {
    try {
      const reply = await host.api(`items?${new URLSearchParams({ list, from: '0', limit: String(MAX_SENT) })}`);
      const items = reply.items.filter((/** @type {GalleryItem | null} */ item) => item && !item.web);
      if (!items.length) { toast(t('These are only links. Save them to a folder first.')); return; }
      if (files.count() > MAX_SENT) toast(t`Tools take up to ${MAX_SENT} files at once. These are the first ${MAX_SENT}.`);
      if (host.canSend([...new Set(items.map((/** @type {GalleryItem} */ item) => item.kind))])) await host.sendTo(items);
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  let started = false;
  /** The page stays in memory while others are shown. Other pages may have added files since. */
  const refresh = async () => {
    try {
      await loadLibrary();
      if (view === 'albums') describe();
      else if ((await host.api('version')).version !== state.version) { places.outdated(); await find(true); }
    } catch { /* What is there can still be used. */ }
  };

  host.onChange(() => { if (started && isFree()) void refresh(); });

  const first = takeOldList(host).catch(() => {});
  const page = {
    /** @param {string} path @returns {Promise<void>} */
    show: async path => {
      const [name, id, file] = path.split('/');
      if (name === 'previews') { // The address only opens the settings once.
        history.replaceState(history.state, '', `#/${host.addon.id}`);
        return page.show('').then(() => { void openPreviews(); });
      }
      if (name === 'tag') { // The address of a tag only sets the filter once.
        history.replaceState(history.state, '', `#/${host.addon.id}`);
        await page.show('');
        search.value = '';
        filters.forget();
        filters.set({ tags: [path.slice(4)] });
        return undefined;
      }
      wanted = name === 'file' ? Number(file) || 0 : 0;
      const next = name === 'saved' || name === 'albums' ? name : name === 'album' && Number(id) ? 'album' : '';
      const nextAlbum = next === 'album' ? Number(id) : 0;
      const to = (!next && readPath(wanted ? `folder/${id}` : path)) || { place: TOP, byFolder: false };
      const moved = !next && (to.place !== place || to.byFolder !== byFolder);
      const changed = next !== view || nextAlbum !== album || !started;
      const fresh = !started;
      const before = places.trail().map(crumb => crumb.id);
      const inside = content.contains(document.activeElement);
      if (!view) lastPath = pathOf(place, byFolder);
      started = true;
      view = next;
      album = nextAlbum;
      if (!next) { ({ place, byFolder } = to); places.goTo(place, byFolder); }
      const current = ['', 'saved', 'albums'].indexOf(view === 'album' ? 'albums' : view);
      [...tabs.children].forEach((tab, index) => tab.toggleAttribute('aria-current', false) || (index === current && tab.setAttribute('aria-current', 'page')));
      form.hidden = view === 'albums';
      grid.element.hidden = view === 'albums';
      albums.element.hidden = view !== 'albums';
      albumHead.hidden = view !== 'album';
      places.use(!view);
      if (!changed && !moved && !wanted) return refresh();
      selection.set(false);
      if (view) search.value = '';
      if (changed) {
        filters.enter(path && view ? path : '');
        host.showLoading(message);
        await first;
        await loadLibrary().catch(() => {});
      } else if (to.place) search.value = '';
      if (wanted) { search.value = ''; filters.forget(); } else if (moved && (place !== TOP || byFolder)) filters.leaveFolder();
      // Going outwards, the folder that somebody comes from is found again.
      const at = place === TOP ? 0 : before.indexOf(place);
      await find(false, false, (at >= 0 && byFolder && before[at + 1]) || 0);
      if (wanted) { void openWanted(); return undefined; }
      if (fresh || !moved) return undefined;
      if (state.at < 0) scrollTo(0, 0);
      // What was pressed in the list has gone. The tree and other buttons keep the focus.
      const byButtons = ['gamepad', 'keyboard'].includes(document.documentElement.dataset.input || '');
      if (state.at >= 0 || (byButtons && (inside || document.activeElement === document.body))) arrive();
      return undefined;
    },
  };
  return { ...page, canClose: () => true };
}
