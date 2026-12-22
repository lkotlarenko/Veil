/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Gallery.

/** @typedef {{ id: string, name: string, relative: string, mime: string, url: string, download_url: string }} GalleryItem */

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, explain, toast } = host;
  /** Names of all saved files. @type {Set<string>} */
  let savedPaths = new Set();
  /** @type {GalleryItem[]} */
  let savedItems = [];
  let view = '';
  let typing = 0;

  const search = h('input', { class: 'input', type: 'search', placeholder: 'Search names and folders', 'aria-label': 'Search names and folders', autocomplete: 'off', spellcheck: false, data: { search: '' } });
  const note = h('p', { class: 'soft small', role: 'status' });
  const message = h('div', {});
  const tabs = h('nav', { class: 'choice', 'aria-label': 'Gallery' }, h('button', { type: 'button', on: { click: () => host.go('') } }, 'All files'), h('button', { type: 'button', on: { click: () => host.go('saved') } }, 'Saved'));
  const randomButton = button({ label: 'Random', icon: 'shuffle', onClick: () => { void openRandom(); } });
  const zipButton = button({ label: 'Download all', icon: 'download', onClick: () => { void downloadSaved(); } });
  const form = h('form', { class: 'addon-tools', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); clearTimeout(typing); find(); } } },
    h('label', { class: 'search' }, host.icon('search'), search), randomButton);

  const feed = host.createFeed({
    load: (cursor, position) => host.api(`items?${new URLSearchParams({ cursor, position: String(position), limit: '200' })}`),
    changed: reset => { if (view === '') { grid.setCount(feed.items().length, reset); describe(); } },
  });
  /** @returns {GalleryItem[]} */
  const items = () => (view === 'saved' ? savedItems : feed.items());
  /** @param {GalleryItem} item */
  const kind = item => (item.mime.startsWith('video/') ? 'video' : 'image');

  const grid = host.createGrid({
    label: 'Files',
    tile: index => { const item = items()[index]; return { name: item.name, thumb: kind(item) === 'image' ? item.url : '', kind: kind(item), saved: savedPaths.has(item.relative) }; },
    open: index => { void open(index); },
    extra: index => { void toggleSaved(index).then(() => toast(savedPaths.has(items()[index].relative) ? 'Saved.' : 'Removed from saved.'), error => toast(explain(error), { problem: true })); },
    need: last => { if (view === '') feed.need(last); },
  });

  fill(host.root, h('header', { class: 'addon-head' }, h('div', { class: 'row row-apart' }, h('h1', { tabIndex: -1 }, host.addon.name), h('div', { class: 'row' }, tabs, zipButton)), form, note), message, grid.element);

  const describe = () => {
    const count = items().length;
    const { loading, error, exhausted } = feed.state;
    const all = view === '';
    note.textContent = !count ? '' : `${count.toLocaleString()}${all && !exhausted ? '+' : ''} ${count === 1 ? 'file' : 'files'}`;
    if (count) fill(message);
    else if (!all) fill(message, host.emptyState({ icon: 'star', title: 'Nothing saved yet', text: 'Open a picture or video and choose the star to find it here.' }));
    else if (loading) host.showLoading(message);
    else if (!host.addon.values.folder) fill(message, host.emptyState({ icon: 'folder-open', title: 'Where are your pictures?', text: 'Choose the folder that the Gallery should show. Veil only reads it and never changes your files.', action: { label: 'Choose folder', icon: 'folder', run: () => { void chooseFolder(); } } }));
    else fill(message, host.emptyState({ icon: 'images', title: 'No files', text: error || 'There is nothing to show.', action: search.value ? { label: 'Show all files', run: () => { search.value = ''; find(); } } : { label: 'Change folder', icon: 'folder', run: () => { void chooseFolder(); } } }));
  };

  const chooseFolder = async () => { if (await host.openSettings()) find(); };
  const find = () => { void feed.start(host.api('browse', { query: search.value })); };
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(find, 300); });

  const loadSaved = async () => {
    const reply = await host.api('saved');
    savedPaths = new Set(reply.paths);
    savedItems = reply.items;
  };

  /** @param {number} index */
  const toggleSaved = async index => {
    const { relative } = items()[index];
    const saved = !savedPaths.has(relative);
    await host.api('saved/change', { paths: [relative], saved });
    if (saved) savedPaths.add(relative); else savedPaths.delete(relative);
    grid.refresh(index);
  };

  /** @param {number} index */
  const open = async index => {
    const last = await host.openViewer({
      count: () => items().length,
      item: position => {
        const item = items()[position];
        return { name: item.name, sources: [{ url: item.url, kind: kind(item) }], saved: savedPaths.has(item.relative), download: item.download_url };
      },
      need: position => { if (view === '') feed.need(position); },
      save: toggleSaved,
      details: position => {
        const folder = items()[position].relative.split('/').slice(0, -1).join('/');
        return [folder && h('div', { class: 'stack stack-tight' }, h('h3', {}, 'Folder'), h('p', {}, folder), button({ label: 'Show this folder', icon: 'folder', onClick: () => { host.go(''); search.value = `${folder}/`; find(); } }))];
      },
    }, index);
    if (view === 'saved') { await loadSaved().catch(() => {}); grid.setCount(savedItems.length, true); describe(); }
    grid.focus(Math.min(last, items().length - 1));
  };

  const openRandom = async () => {
    try {
      const reply = await host.api('random', { cursor: feed.cursor() });
      search.value = '';
      feed.take(reply);
      if (reply.position >= 0) await open(reply.position);
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  const downloadSaved = async () => {
    try {
      const { job } = await host.api('export', { records: savedItems.map(item => ({ relative: item.relative })) });
      host.watchJob(job);
      toast('Preparing a ZIP file with all saved files.');
    } catch (error) { toast(explain(error), { problem: true }); }
  };

  /** Versions before 0.12.0 kept saved files in the browser. Hand them over once. */
  const moveOldList = async () => {
    const key = 'veil.saved.local.v1';
    /** @type {string[]} */
    let paths = [];
    try { paths = JSON.parse(localStorage.getItem(key) || '[]').map((/** @type {any} */ item) => item?.relative).filter(Boolean); } catch { return; }
    if (paths.length) await host.api('saved/change', { paths: paths.reverse().slice(0, 1000), saved: true });
    localStorage.removeItem(key);
  };

  const first = moveOldList().catch(() => {}).then(loadSaved).catch(error => toast(explain(error), { problem: true }));
  let started = false;
  return {
    show: path => {
      const next = path === 'saved' ? 'saved' : '';
      const changed = next !== view || !started;
      view = next;
      [...tabs.children].forEach((tab, index) => tab.toggleAttribute('aria-current', false) || (index === (view ? 1 : 0) && tab.setAttribute('aria-current', 'page')));
      form.hidden = view === 'saved';
      zipButton.hidden = view !== 'saved' || !savedItems.length;
      if (!changed) return;
      if (!started) { started = true; if (host.addon.values.folder) find(); else { feed.state.exhausted = true; } }
      grid.setCount(items().length, true);
      describe();
      void first.then(loadSaved).then(() => {
        zipButton.hidden = view !== 'saved' || !savedItems.length;
        if (view === 'saved') { grid.setCount(savedItems.length, true); describe(); }
      }).catch(() => {});
    },
  };
}
