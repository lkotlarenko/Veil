/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Booru Explorer.

import { sourceDialogs } from './sources.js';
import { moveOldLists } from './old.js';

/**
 * @typedef {{ id: string, alias: string, source_url: string, needs_key: boolean, has_key: boolean }} Source
 * @typedef {{ id: string, url: string, source: string, tags?: string[], mime?: string, thumb_url?: string, post_url?: string, url_candidates?: string[], search_tags?: string[] }} Post
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 */

const LAST_SOURCES = 'veil.booru.last-sources';
const LAST_FOLDER = 'veil.booru.last-folder';
const MANY_TAGS = 60;
/** @type {[string, string][]} */
const RATINGS = [['Everything', 'Everything'], ['Hide explicit posts', 'Hide explicit'], ['Only safe posts', 'Only safe']];

/** @param {string} url @param {string} [mime] @returns {'image' | 'video'} */
function kindOf(url, mime = '') {
  return mime.startsWith('video/') || /\.(mp4|webm|m4v|mov|ogv)(\?|$)/i.test(url) ? 'video' : 'image';
}

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, explain, toast } = host;
  /** @type {Source[]} */
  let sources = [];
  /** @type {Source | null} */
  let source = null;
  let opened = false; // Whether the saved lists of this source are here.
  /** @type {Post[]} */
  let saved = [];
  let savedUrls = new Set();
  /** @type {string[][]} */
  let pinned = [];
  let view = 'posts';
  let random = false;

  /** @param {() => Promise<unknown>} action */
  const attempt = async action => { try { await action(); } catch (error) { toast(explain(error), { problem: true }); } };

  // --- Parts of the page ---

  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const sourceButton = button({ label: '', onClick: () => host.go('') });
  const manageButton = button({ label: 'Sources', icon: 'settings', onClick: () => dialogs.manage() });
  const tabs = h('nav', { class: 'choice', 'aria-label': 'View' }, h('button', { type: 'button', on: { click: () => host.go(source?.id || '') } }, 'Posts'), h('button', { type: 'button', on: { click: () => host.go(`${source?.id}/saved`) } }, 'Saved'));
  const tags = host.tagInput({ label: 'Search tags', placeholder: 'Search tags, separated by commas', search: true, onChange: () => showPinned() });
  const avoid = host.tagInput({ label: 'Tags to avoid', placeholder: 'Tags to avoid', avoid: true, onChange: list => { void attempt(async () => {
    if (!source) return;
    const reply = await host.api('avoid', { source: source.id, tags: list });
    if (view === 'posts') feed.replace(reply);
  }); } });
  const filterButton = button({ label: 'Filter by rating', icon: 'funnel', iconOnly: true, pressed: false, onClick: () => openFilter() });
  const showFilter = () => {
    const { rating } = host.addon.values;
    filterButton.setAttribute('aria-pressed', String(rating !== RATINGS[0][0]));
    filterButton.title = `Filter by rating: ${rating}`;
  };
  const openFilter = () => {
    const dialog = host.openDialog({ title: 'Filter by rating', content: [
      host.choiceField({ label: 'Posts to show', options: RATINGS, value: host.addon.values.rating, onChange: rating => { void attempt(async () => {
        const reply = await host.api('rating', { rating });
        host.addon.values.rating = rating;
        showFilter();
        if (source && view === 'posts') feed.replace(reply);
      }); } }),
      h('p', { class: 'soft small' }, 'Sites rate their posts themselves. Posts without a rating only appear under “Everything”. This applies to all sources and devices, but not to posts you saved.'),
    ] });
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('[aria-pressed="true"]'))?.focus();
  };
  const randomButton = button({ label: 'Random order', icon: 'shuffle', iconOnly: true, pressed: false, onClick: () => { random = !random; randomButton.setAttribute('aria-pressed', String(random)); find(); } });
  const pinButton = button({ label: 'Pin this search', icon: 'pin', iconOnly: true, onClick: () => { void attempt(async () => {
    tags.take();
    const text = tags.tags().join(',');
    pinned = (await host.api('library/pin', { source: source?.id, tags: text, pinned: !isPinned() })).pinned;
    showPinned();
    toast(isPinned() ? 'Search pinned.' : 'Search is no longer pinned.');
  }); } });
  const form = h('form', { class: 'booru-search', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); tags.take(); avoid.take(); find(); } } },
    tags.element, avoid.element, h('div', { class: 'row' }, button({ label: 'Search', type: 'submit', kind: 'primary' }), filterButton, randomButton, pinButton));
  const pins = h('div', { class: 'chips', role: 'group', 'aria-label': 'Pinned searches' });
  const zipButton = button({ label: 'Download all', icon: 'download', onClick: () => { void attempt(downloadSaved); } });
  const clearButton = button({ label: 'Remove all', icon: 'trash', kind: 'danger', onClick: () => { void attempt(removeAllSaved); } });
  const keepButton = button({ label: 'Save all to a Gallery folder', icon: 'folder-down', onClick: () => { dropUnsaved(); void keepPosts(saved); } });
  const savedTools = h('div', { class: 'row' }, zipButton, keepButton, clearButton);
  const note = h('p', { class: 'soft small', role: 'status' });
  const message = h('div', {});
  const sourceTools = h('div', { class: 'row' }, sourceButton, tabs, manageButton);

  const feed = host.createFeed({
    load: (cursor, position) => host.api(`items?${new URLSearchParams({ cursor, position: String(position), limit: '200' })}`),
    changed: reset => { if (view === 'posts') { grid.setCount(feed.items().length, reset); describe(); } },
  });
  /** @returns {Post[]} */
  const items = () => (view === 'saved' ? saved : feed.items());
  /** @param {Post} post */
  const nameOf = post => (post.tags?.length ? post.tags.slice(0, 6).join(', ') : `Post ${String(post.id).replace(/^p/, '')}`);
  /** @param {string} url @param {string} path @param {Record<string, string>} [more] */
  const mediaUrl = (url, path = 'media', more = {}) => host.url(path, { source: source?.id || '', url, ...more });

  const grid = host.createGrid({
    label: 'Posts',
    tile: index => {
      const post = items()[index];
      return { name: nameOf(post), kind: kindOf(post.url, post.mime), saved: savedUrls.has(post.url), thumb: post.thumb_url ? mediaUrl(post.thumb_url, 'media', { kind: 'thumb' }) : '' };
    },
    open: index => { void open(index); },
    extra: index => { void attempt(async () => { await toggleSaved(index); toast(savedUrls.has(items()[index].url) ? 'Saved.' : 'Removed from saved.'); }); },
    need: last => { if (view === 'posts' && source && feed.items().length) feed.need(last); },
  });
  fill(host.root, h('header', { class: 'addon-head' }, h('div', { class: 'row row-apart' }, title, sourceTools), form, pins, savedTools, note), message, grid.element);

  const describe = () => {
    const count = items().length;
    const { loading, error, exhausted, hidden, total } = feed.state;
    note.textContent = !source || !count ? '' : view === 'saved' ? `${count} saved` : exhausted ? `${count.toLocaleString()} posts` : `${count.toLocaleString()} posts loaded${total > count ? ` of about ${total.toLocaleString()}` : ''}`;
    if (note.textContent && view === 'posts' && hidden) note.textContent += ` · ${hidden.toLocaleString()} hidden by your filters`;
    if (!source) return;
    if (view === 'saved') fill(message, !count && host.emptyState({ icon: 'star', title: 'Nothing saved yet', text: 'Open a post and choose the star to find it here, on all your devices.' }));
    else if (error) fill(message, host.emptyState({ icon: 'triangle-exclamation-point', title: count ? 'No more posts for now' : hidden ? 'Everything is hidden' : 'This did not work', text: error, action: { label: 'Try again', icon: 'refresh-cw', run: count || hidden ? feed.retry : find } }));
    else if (count) fill(message);
    else if (loading || (hidden && !exhausted)) host.showLoading(message);
    else if (hidden) fill(message, host.emptyState({ icon: 'funnel', title: 'Everything is hidden', text: `Your filters hide all ${hidden.toLocaleString()} posts of this search.`, action: { label: 'Change the rating filter', run: openFilter } }));
    else fill(message, host.emptyState({ icon: 'search', title: 'No posts', text: 'Nothing matches this search. Try fewer or other tags.' }));
  };

  // --- Choosing a source ---

  /** @returns {string[]} */
  const lastSources = () => { try { return JSON.parse(localStorage.getItem(LAST_SOURCES) || '[]'); } catch { return []; } };

  const showChoice = () => {
    const last = lastSources();
    const rank = (/** @type {Source} */ item) => (last.includes(item.id) ? last.indexOf(item.id) : last.length);
    const ordered = [...sources].sort((a, b) => rank(a) - rank(b));
    grid.setCount(0, true);
    fill(message, !sources.length
      ? host.emptyState({ icon: 'globe', title: 'Add your first source', text: 'Enter the address of an image board that you like. Veil finds out how to read it. Pictures are loaded through Veil, so the site does not see your device.', action: { label: 'Add a source', icon: 'plus', run: () => dialogs.add() } })
      : h('div', { class: 'booru-sources' }, ordered.map((item, index) => h('button', { type: 'button', data: index ? {} : { first: '' }, on: { click: () => host.go(item.id) } }, host.icon('globe'), h('span', { class: 'cut' }, item.alias))),
        h('button', { type: 'button', on: { click: () => dialogs.add() } }, host.icon('plus'), 'Add a source')));
  };

  const loadSources = async () => { sources = (await host.api('sources')).sources; };
  const dialogs = sourceDialogs(host, { sources: () => sources, changed: async () => {
    await loadSources();
    if (source && !sources.some(item => item.id === source?.id)) { source = null; feed.stop(); host.go(''); }
    if (!source) showChoice();
  } });

  /** @param {Source} next */
  const useSource = async next => {
    source = next;
    opened = false;
    feed.stop();
    // Nothing of the source before may be shown or saved here.
    [saved, savedUrls, pinned] = [[], new Set(), []];
    avoid.set([], true);
    tags.set([], true);
    random = false;
    randomButton.setAttribute('aria-pressed', 'false');
    fill(sourceButton, next.alias, host.icon('chevron-down'));
    sourceButton.setAttribute('aria-label', `Source: ${next.alias}. Choose another one`);
    try { localStorage.setItem(LAST_SOURCES, JSON.stringify([next.id, ...lastSources().filter(id => id !== next.id)].slice(0, 20))); } catch { /* Only for the order. */ }
    /** @type {any} */
    let library;
    try { library = await host.api(`library?source=${encodeURIComponent(next.id)}`); } catch (error) {
      if (source === next) host.go(''); // Back to the choice, where it can be tried again.
      throw error;
    }
    if (source !== next) return;
    opened = true;
    saved = library.saved;
    savedUrls = new Set(saved.map(post => post.url));
    pinned = library.pinned;
    avoid.set(library.avoid, true);
    showPinned();
    find();
  };

  // --- Searching ---

  const find = () => {
    if (!source) return;
    if (view !== 'posts') host.go(source.id);
    void feed.start(host.api('search', { source: source.id, tags: tags.tags().join(','), random_mode: random }));
  };
  const isPinned = () => pinned.some(entry => entry.join(',') === tags.tags().join(','));
  const showPinned = () => {
    const on = isPinned();
    pinButton.disabled = !tags.tags().length;
    pinButton.title = on ? 'Unpin this search' : 'Pin this search';
    pinButton.setAttribute('aria-label', pinButton.title);
    fill(pinButton, host.icon(on ? 'pin-off' : 'pin'));
    pins.hidden = !pinned.length || view !== 'posts' || !source;
    fill(pins, pinned.map(entry => h('button', { type: 'button', class: 'chip', on: { click: () => { tags.set(entry); find(); } } }, host.icon('pin'), entry.join(', '))));
  };

  // --- Saved posts ---

  /** @param {number} index */
  const toggleSaved = async index => {
    const post = items()[index];
    if (savedUrls.has(post.url)) {
      await host.api('library/unsave', { source: source?.id, urls: [post.url] });
      savedUrls.delete(post.url);
    } else {
      const item = { ...post, search_tags: post.search_tags || tags.tags() };
      await host.api('library/save', { source: source?.id, items: [item] });
      savedUrls.add(post.url);
      if (!saved.some(entry => entry.url === post.url)) saved.unshift(item);
    }
    grid.refresh(index);
  };
  const dropUnsaved = () => { saved = saved.filter(post => savedUrls.has(post.url)); };

  const downloadSaved = async () => {
    dropUnsaved();
    const { job } = await host.api('export', { source: source?.id, records: saved.map(post => ({ url: post.url, search_tags: post.search_tags || [] })) });
    host.watchJob(job);
    toast('Preparing a ZIP file with all saved posts.');
  };
  const removeAllSaved = async () => {
    if (!source || !await host.ask({ title: 'Remove all saved posts?', text: `This removes all ${savedUrls.size} saved posts of ${source.alias} on all your devices. It cannot be undone.`, confirm: 'Remove all' })) return;
    await host.api('library/unsave', { source: source.id, urls: [...savedUrls] });
    savedUrls.clear();
    saved = [];
    refreshView();
  };

  // --- Saving into a folder that another addon shows, such as the Gallery ---

  /** @param {Post[]} posts @param {boolean} [choose] ask for the folder, even if one was used before */
  const keepPosts = (posts, choose = false) => attempt(async () => {
    /** @type {import('../../../web/static/kit/folders.js').Folder[]} */
    const folders = (await host.api('folders')).folders;
    if (!folders.length) {
      toast('Choose a folder in the Gallery first. Then you can save posts there.', { action: { label: 'Open the Gallery', run: () => { location.hash = '#/gallery'; } } });
      return;
    }
    const known = folders.filter(folder => folder.name === localStorage.getItem(LAST_FOLDER));
    let folder = folders.length === 1 ? folders[0] : !choose && known.length === 1 ? known[0] : null;
    folder ||= await askFolder(folders);
    if (!folder || !source) return;
    localStorage.setItem(LAST_FOLDER, folder.name);
    const { name } = folder;
    const { job } = await host.api('keep', { source: source.id, folder: folder.id, posts: posts.map(post => ({ url: post.url, id: String(post.id) })) });
    const again = folders.length > 1 ? { action: { label: 'Other folder', run: () => { void keepPosts(posts, true); } } } : {};
    if (posts.length > 1) toast(`Saving ${posts.length} posts to “${name}”. You can go on in the meantime.`);
    const stop = host.watchJob(job, now => {
      if (now.state === 'queued' || now.state === 'running') return;
      queueMicrotask(() => stop());
      if (now.state !== 'succeeded') return;
      const { saved: added, present, failed } = now.result;
      const parts = posts.length === 1
        ? [added ? `Saved to “${name}”.` : `This post is already in “${name}”.`]
        : [`${added} saved to “${name}”.`, present && `${present} were already there.`, failed && `${failed} did not work. See Tasks.`];
      toast(parts.filter(Boolean).join(' '), { problem: !!failed, ...again });
    });
  });
  /** @param {import('../../../web/static/kit/folders.js').Folder[]} folders @returns {Promise<import('../../../web/static/kit/folders.js').Folder | null>} */
  const askFolder = async folders => {
    /** @type {import('../../../web/static/kit/folders.js').Folder | null} */
    let chosen = null;
    const dialog = host.openDialog({ title: 'Save to which folder?', content: [
      h('div', { class: 'folder-list' }, folders.map(folder => h('button', { type: 'button', class: 'folder', on: { click: () => { chosen = folder; dialog.close(); } } }, host.icon('folder'), h('span', { class: 'cut' }, folder.name)))),
      h('p', { class: 'soft small' }, `Veil makes a folder “${source?.alias}” inside and never replaces your files.`),
    ] });
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('.folder'))?.focus();
    await dialog.closed;
    return chosen;
  };

  // --- Viewer ---

  /** The page of a post, if it really belongs to the source. @param {Post} post */
  const pageOf = post => {
    const id = String(post.id ?? '').replace(/^p/i, '');
    if (!source || !/^\d+$/.test(id)) return undefined;
    const url = new URL(source.source_url);
    url.search = `?${new URLSearchParams({ page: 'post', s: 'view', id })}`;
    url.hash = '';
    return url.protocol === 'https:' ? url.href : undefined;
  };

  /** @param {number} index */
  const open = async index => {
    const last = await host.openViewer({
      count: () => items().length,
      item: position => {
        const post = items()[position];
        const urls = [...new Set([post.url, ...(post.url_candidates || [])])];
        return { name: nameOf(post), sources: urls.map(url => ({ url: mediaUrl(url), kind: kindOf(url, url === post.url ? post.mime : '') })), saved: savedUrls.has(post.url), download: mediaUrl(post.url, 'download'), link: pageOf(post) };
      },
      need: position => { if (view === 'posts') feed.need(position); },
      save: toggleSaved,
      keep: { label: 'Save to a Gallery folder', run: position => { void keepPosts([items()[position]]); } },
      details: (position, close) => {
        const all = items()[position].tags || [];
        return [h('h3', {}, all.length ? 'Tags' : 'This post has no tags.'), h('div', { class: 'stack stack-tight' }, all.slice(0, MANY_TAGS).map(tag => h('div', { class: 'tag-row' },
          h('button', { type: 'button', class: 'chip', 'aria-label': `Search for ${tag}`, on: { click: () => { close(); tags.set([tag]); find(); } } }, host.icon('search'), tag),
          button({ label: `Avoid ${tag}`, icon: 'ban', iconOnly: true, kind: 'quiet', onClick: () => { close(); avoid.set([...avoid.tags(), tag]); toast(`Posts with ${tag} are hidden from now on.`); } })))),
        all.length > MANY_TAGS && h('p', { class: 'soft small' }, `And ${all.length - MANY_TAGS} more.`)];
      },
    }, index);
    if (view === 'saved') { dropUnsaved(); refreshView(); }
    grid.focus(Math.min(last, items().length - 1));
  };

  // --- Views ---

  const refreshView = () => {
    const chosen = !!source;
    title.hidden = false;
    sourceButton.hidden = tabs.hidden = !chosen;
    manageButton.hidden = !sources.length;
    form.hidden = !chosen || !opened || view !== 'posts';
    savedTools.hidden = !chosen || view !== 'saved' || !saved.length;
    [...tabs.children].forEach((tab, index) => { if ((view === 'saved') === (index === 1)) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    showPinned();
    if (!chosen) { note.textContent = ''; showChoice(); return; }
    if (!opened) { note.textContent = ''; grid.setCount(0, true); host.showLoading(message); return; }
    if (view === 'saved') dropUnsaved();
    grid.setCount(items().length, true);
    describe();
  };

  showFilter();
  for (const element of [sourceButton, tabs, manageButton, form, pins, savedTools]) element.hidden = true;
  host.showLoading(message);
  const ready = loadSources().then(() => moveOldLists(host, sources)).catch(error => { toast(explain(error), { problem: true }); });
  let latest = '';
  return {
    show: path => {
      latest = path;
      return ready.then(async () => {
        if (latest !== path) return;
        const [id, part] = path.split('/');
        const next = sources.find(item => item.id === id) || null;
        const before = view;
        view = next && part === 'saved' ? 'saved' : 'posts';
        if (!next) { source = null; feed.stop(); refreshView(); return; }
        if (next.id !== source?.id) {
          const loading = useSource(next);
          refreshView();
          await attempt(() => loading);
          refreshView();
        } else if (before !== view) refreshView();
      });
    },
  };
}
