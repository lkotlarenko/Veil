/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Gallery.

/** @typedef {{ id: number, name: string, place: string, kind: 'image' | 'video' | 'audio', size: number, modified: number, saved: boolean, thumb: string, url: string, download_url: string }} GalleryItem */
/** @typedef {{ kind: '' | 'image' | 'video' | 'audio', sort: 'newest' | 'oldest' | 'name' | 'largest' | 'random' }} Choice */

const CHOICE_KEY = 'veil.gallery.view';
const REFRESH = 1500;
/** As many files as a tool takes at once. */
const MAX_SELECTED = 100;
/** @type {[Choice['kind'], string][]} */
const KINDS = [['', 'Pictures and videos'], ['image', 'Pictures'], ['video', 'Videos'], ['audio', 'Sound']];
/** @type {[Choice['sort'], string][]} */
const SORTS = [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['name', 'Name'], ['largest', 'Largest first'], ['random', 'Shuffled']];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, explain, toast } = host;
  /** @type {Choice} */
  const choice = { kind: '', sort: 'newest' };
  try { Object.assign(choice, JSON.parse(localStorage.getItem(CHOICE_KEY) || '{}')); } catch { /* Start with the usual order. */ }
  let view = '';
  let list = '';
  let typing = 0;
  let run = 0;
  /** The folder of this file is shown. @type {{ id: number, place: string } | null} */
  let near = null;
  /** @type {{ chosen: boolean, available: boolean, total: number, version: number }} */
  let state = { chosen: true, available: true, total: 0, version: 0 };
  let scanning = false;
  let found = 0;
  let refreshed = 0;
  let viewing = false;
  let problem = '';
  /** The selected files, or null while files are opened as usual. @type {Map<number, GalleryItem> | null} */
  let selected = null;

  const search = h('input', { class: 'input', type: 'search', placeholder: 'Search names and folders', 'aria-label': 'Search names and folders', autocomplete: 'off', spellcheck: false, data: { search: '' } });
  const note = h('p', { class: 'soft small', role: 'status' });
  const message = h('div', {});
  const chips = h('div', { class: 'row' });
  const tabs = h('nav', { class: 'choice', 'aria-label': 'Gallery' }, h('button', { type: 'button', on: { click: () => host.go('') } }, 'All files'), h('button', { type: 'button', on: { click: () => host.go('saved') } }, 'Saved'));
  const zipButton = button({ label: 'Download all', icon: 'download', onClick: () => { void downloadSaved(); } });
  const sendButton = button({ label: 'Use all in another tool', icon: 'wrench', onClick: () => { void sendSaved(); } });
  const selectButton = button({ label: 'Select', icon: 'circle-check', pressed: false, onClick: () => setSelecting(!selected) });
  const selectedText = h('p', { class: 'grow', role: 'status' });
  const useButton = button({ label: 'Use in another tool', icon: 'wrench', kind: 'primary', onClick: () => { if (selected) void host.sendTo([...selected.values()]); } });
  const selection = h('div', { class: 'addon-selection', role: 'group', 'aria-label': 'Selected files', hidden: true }, selectedText, useButton, button({ label: 'Stop selecting', icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => setSelecting(false) }));
  const form = h('form', { class: 'addon-tools', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); clearTimeout(typing); void find(); } } },
    h('label', { class: 'search' }, host.icon('search'), search),
    selectButton,
    button({ label: 'Sort and filter', icon: 'funnel', onClick: () => openOptions() }),
    button({ label: 'Random', icon: 'shuffle', onClick: () => { if (files.count()) void open(Math.floor(Math.random() * files.count())); } }));

  /** @type {import('../../../web/static/kit/window.js').Window<GalleryItem>} */
  const files = host.createWindow({
    load: async (from, limit) => (await host.api(`items?${new URLSearchParams({ list, from: String(from), limit: String(limit) })}`)).items,
    changed: (from, to) => grid.refreshRange(from, to),
    failed: error => {
      // Veil only remembers the newest lists. Another tab may have made some.
      if (/** @type {any} */ (error)?.code === 'list_gone') void find(true);
      else toast(explain(error), { problem: true });
    },
  });

  const grid = host.createGrid({
    label: 'Files',
    tile: index => {
      const item = files.item(index);
      return item ? { name: item.name, thumb: item.thumb, kind: item.kind, saved: item.saved, selected: selected?.has(item.id) } : { name: item === null ? 'This file no longer exists' : 'Loading', kind: 'image' };
    },
    open: index => { if (selected) toggleSelected(index); else void open(index); },
    extra: index => { void toggleSaved(index).then(saved => toast(saved ? 'Saved.' : 'Removed from saved.'), error => toast(explain(error), { problem: true })); },
    need: (last, first) => files.need(first, last),
  });

  fill(host.root, h('header', { class: 'addon-head' }, h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), h('div', { class: 'row' }, tabs, sendButton, zipButton)), form, chips, note), selection, message, grid.element);

  const describe = () => {
    const count = files.count();
    note.textContent = [count ? `${count.toLocaleString()} ${count === 1 ? 'file' : 'files'}` : '', scanning ? `Looking for files… ${found ? `${found.toLocaleString()} found` : ''}` : ''].filter(Boolean).join(' · ');
    fill(chips, near && button({ label: `Only “${near.place}”`, icon: 'x', onClick: () => { near = null; void find(); } }));
    chips.hidden = !near;
    selectButton.hidden = !['image', 'video', 'audio'].some(kind => host.canSend([kind]));
    zipButton.hidden = view !== 'saved' || !count;
    sendButton.hidden = zipButton.hidden || !(host.canSend(['image']) || host.canSend(['video']));
    const filtered = !!(search.value || choice.kind || near);
    if (count) fill(message);
    else if (problem) fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: 'That did not work', text: problem, action: { label: 'Try again', icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (!state.chosen) fill(message, host.emptyState({ icon: 'folder-open', title: 'Where are your pictures?', text: 'Choose a folder that the Gallery should show. Veil never changes your files.', action: { label: 'Choose folder', icon: 'folder', run: () => { void addFolder(); } } }));
    else if (!state.available) fill(message, host.emptyState({ icon: 'hard-drive', title: 'Your folders cannot be opened', text: 'Is the drive connected? Its files appear again as soon as it is there.', action: { label: 'Try again', icon: 'refresh-cw', run: () => { void find(); } } }));
    else if (view === 'saved') fill(message, host.emptyState({ icon: 'star', title: 'Nothing saved yet', text: 'Open a picture or video and choose the star to find it here.' }));
    else if (scanning && !state.total) host.showLoading(message);
    else if (filtered) fill(message, host.emptyState({ icon: 'search', title: 'No file matches', text: 'Try another word or another filter.', action: { label: 'Show all files', run: () => { search.value = ''; near = null; setChoice({ kind: '' }); } } }));
    else fill(message, host.emptyState({ icon: 'images', title: 'No files', text: 'There are no supported pictures or videos in your folders.', action: { label: 'Change folders', icon: 'folder', run: () => { void changeFolders(); } } }));
  };

  /** Ask for a new list. ``stay`` keeps the place on the page. @param {boolean} [stay] */
  const find = async (stay = false) => {
    run += 1;
    const mine = run;
    try {
      const reply = await host.api('browse', view === 'saved' ? { saved: true } : { search: search.value, ...choice, near: near?.id || 0 });
      if (mine !== run) return;
      problem = '';
      list = reply.list;
      state = reply;
      refreshed = Date.now();
      files.reset(reply.count);
      grid.setCount(reply.count, true, stay);
      if (reply.scan) follow(reply.scan);
    } catch (error) {
      if (mine !== run) return;
      problem = explain(error);
      files.reset(0);
      grid.setCount(0, true);
    }
    describe();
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

  // --- Options ---

  /** @param {Partial<Choice>} change */
  const setChoice = change => {
    Object.assign(choice, change);
    localStorage.setItem(CHOICE_KEY, JSON.stringify(choice));
    void find();
  };
  const openOptions = () => {
    const dialog = host.openDialog({ title: 'Sort and filter', content: [
      host.choiceField({ label: 'Order', options: SORTS, value: choice.sort, onChange: sort => setChoice({ sort }) }),
      host.choiceField({ label: 'Show', options: KINDS, value: choice.kind, onChange: kind => setChoice({ kind }) }),
      h('div', { class: 'row' },
        button({ label: 'Look for new files', icon: 'refresh-cw', onClick: () => { dialog.close(); void lookAgain(); } }),
        button({ label: 'Change folders', icon: 'folder', onClick: () => { dialog.close(); void changeFolders(); } }),
        button({ label: 'Prepare all previews', icon: 'images', onClick: () => { dialog.close(); void prepare(); } })),
      h('p', { class: 'soft small' }, 'Previews are made when you first see a picture. Preparing all of them takes a while and makes scrolling faster afterwards.'),
    ] });
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('[aria-pressed="true"]'))?.focus();
  };
  const lookAgain = async () => {
    try { follow((await host.api('scan', {})).job); describe(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const prepare = async () => {
    try { host.watchJob((await host.api('prepare', {})).job); toast('Previews are being prepared. You can go on in the meantime.'); } catch (error) { toast(explain(error), { problem: true }); }
  };
  const addFolder = async () => { if (await host.addFolder('folders')) void find(); };
  const changeFolders = async () => { if (await host.openSettings()) { near = null; void find(); } };
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(find, 300); });

  // --- Selecting ---

  const describeSelection = () => {
    selection.hidden = !selected;
    selectButton.setAttribute('aria-pressed', String(!!selected));
    if (!selected) return;
    selectedText.textContent = selected.size ? `${selected.size} selected` : 'Choose the files that you want to use.';
    useButton.disabled = !selected.size || !host.canSend([...new Set([...selected.values()].map(item => item.kind))]);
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
  const toggleSelected = index => {
    const item = files.item(index);
    if (!item || !selected) return;
    if (!selected.delete(item.id)) {
      if (selected.size >= MAX_SELECTED) { toast(`Tools take up to ${MAX_SELECTED} files at once.`); return; }
      selected.set(item.id, item);
    }
    describeSelection();
    grid.refresh(index);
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
    const last = await host.openViewer({
      count: files.count,
      ready: files.ready,
      item: position => {
        const item = files.item(position);
        if (!item) return { name: 'This file no longer exists', sources: [], saved: false };
        const { name, url, kind, saved } = item;
        return { name, sources: [{ url, kind }], ref: `${host.addon.id}:${item.id}`, saved, download: item.download_url };
      },
      need: position => files.need(position - 1, position),
      save: async position => { await toggleSaved(position); },
      actions: host.canSend(['image']) || host.canSend(['video']) ? [{ label: 'Use in another tool', icon: 'wrench', run: async position => {
        await files.ready(position);
        const item = files.item(position);
        if (item && host.canSend([item.kind])) void host.sendTo([item]);
      } }] : [],
      details: (position, close) => {
        const item = files.item(position);
        if (!item) return [];
        return [h('div', { class: 'stack stack-tight' }, h('h3', {}, 'Folder'), h('p', {}, item.place),
          button({ label: 'Show this folder', icon: 'folder', onClick: () => { near = { id: item.id, place: item.place }; search.value = ''; close(); if (view) host.go(''); else void find(); } })),
        h('div', { class: 'stack stack-tight' }, h('h3', {}, 'File'), h('p', {}, `${new Date(item.modified * 1000).toLocaleString()} · ${host.sizeText(item.size)}`))];
      },
    }, index);
    viewing = false;
    if (view === 'saved') await find(true);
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
      const reply = await host.api(`items?${new URLSearchParams({ list, from: '0', limit: String(MAX_SELECTED) })}`);
      const items = reply.items.filter(Boolean);
      if (files.count() > MAX_SELECTED) toast(`Tools take up to ${MAX_SELECTED} files at once. These are the first ${MAX_SELECTED}.`);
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

  /** The page stays in memory while others are shown. Other pages may have added files since. */
  const refresh = async () => {
    try { if ((await host.api('version')).version !== state.version) await find(true); } catch { /* The list that is there can still be used. */ }
  };

  const first = moveOldList().catch(() => {});
  let started = false;
  return {
    show: path => {
      const next = path === 'saved' ? 'saved' : '';
      const changed = next !== view || !started;
      started = true;
      view = next;
      [...tabs.children].forEach((tab, index) => tab.toggleAttribute('aria-current', false) || (index === (view ? 1 : 0) && tab.setAttribute('aria-current', 'page')));
      form.hidden = view === 'saved';
      if (!changed) return refresh();
      if (view === 'saved') near = null;
      host.showLoading(message);
      return first.then(() => find());
    },
  };
}
