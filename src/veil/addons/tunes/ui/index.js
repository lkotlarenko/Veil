/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Tunes. Its parts are only made when somebody opens them. The player stays while the page is hidden, so that
// music goes on in other addons.

import { t } from '../../kit/i18n.js';
import { createBar } from './bar.js';
import { createBring } from './bring.js';
import { createGroup, createLibrary, createSong } from './library.js';
import { createListen, createMix } from './listen.js';
import { createNow } from './now.js';
import { markPlaying, songRow } from './parts.js';
import { createPlayer } from './player.js';
import { createPlaylist, createPlaylists } from './playlists.js';
import { createEpisode, createPodcasts, createShow, playLink } from './podcasts.js';
import { createStatistics } from './statistics.js';

/** @type {[string, string][]} */
const TABS = [['', t('Listen')], ['songs', t('Library')], ['playlists', t('Playlists')], ['podcasts', t('Podcasts')], ['statistics', t('Statistics')]];
const LIBRARY = ['songs', 'albums', 'artists', 'genres', 'places'];
/** Pages with a way back, and the tab to which they belong. @type {Record<string, string>} */
const INNER = { album: 'songs', artist: 'songs', genre: 'songs', song: 'songs', import: 'songs', mix: '', now: '', playlist: 'playlists', show: 'podcasts', episode: 'podcasts' };
/** Pages that work without any songs. */
const ALWAYS = ['import', 'podcasts', 'show', 'episode', 'now', 'statistics'];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  const player = createPlayer(host);
  const kit = { host, player };
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  let path = '';
  let turn = 0;
  let scanning = false;
  /** @type {{ chosen: boolean, available: boolean, fill: boolean, songs: number, scan: any } | null} */
  let state = null;
  /** Where somebody was before each inner page. @type {string[]} */
  const way = [];

  /** @param {import('./parts.js').Song[]} songs @param {(index: number) => void} play */
  const listOf = (songs, play) => { const list = h('ul', { class: 'tn-list', 'aria-label': t('Songs') }, songs.map((song, index) => songRow(kit, song, { play: () => play(index) }))); markPlaying(kit, list); return list; };
  /** @param {string} name @returns {import('./parts.js').View} */
  const make = name => {
    switch (name) {
      case 'songs': return createLibrary(kit);
      case 'album': case 'artist': case 'genre': return createGroup(kit, name);
      case 'song': return createSong(kit);
      case 'import': return createBring(kit);
      case 'mix': return createMix(kit, listOf);
      case 'now': return createNow(kit);
      case 'playlists': return createPlaylists(kit);
      case 'playlist': return createPlaylist(kit);
      case 'podcasts': return createPodcasts(kit);
      case 'show': return createShow(kit);
      case 'episode': return createEpisode(kit);
      case 'statistics': return createStatistics(kit);
      default: return createListen(kit, listOf);
    }
  };
  /** @param {string} name */
  const view = name => { const known = views.get(name) || make(name); views.set(name, known); return known; };
  let returning = false; // The button "Back" was pressed, so the page before is not behind the next one.
  const leave = () => { returning = way.length > 0; host.go(way.pop() ?? INNER[current] ?? ''); };

  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const settings = button({ label: t('Settings of Tunes'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings().then(saved => { if (saved) void show(path); }); } });
  const tabs = h('div', { class: 'choice no-print', role: 'group', 'aria-label': t('Parts of Tunes') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => { way.length = 0; host.go(name); } } }, label)));
  const status = h('p', { class: 'soft small tn-status', role: 'status' });
  const place = h('div');
  const bar = createBar(kit);
  fill(host.root, h('div', { class: 'stack fill tn-all' }, h('div', { class: 'row' }, back, h('h1', { class: 'grow', tabIndex: -1 }, host.addon.name), settings), tabs, status, place, bar.element));

  /** @param {any} job */
  const follow = job => {
    if (scanning) return;
    scanning = true;
    fill(status, t('Looking for songs …'));
    host.watchJob(job, now => {
      if (['queued', 'running'].includes(now.state)) return;
      scanning = false;
      fill(status, now.state === 'failed' ? now.error : '');
      if (host.root.isConnected && now.result?.changed) void show(path);
    });
  };
  const choose = async () => { if (await host.addFolder('folders')) await show(path); };
  /** What to do before there are songs, or null. */
  const missing = () => {
    if (!state || state.songs) return null;
    if (!state.chosen) {
      return host.isOwner ? host.emptyState({ icon: 'music', title: t('Where is your music?'), text: t('Choose the folder with your songs. Tunes only reads it. Podcasts work without a folder.'), action: { label: t('Choose a folder'), icon: 'folder-plus', run: () => { void choose(); } } })
        : host.emptyState({ icon: 'music', title: t('No music for you yet'), text: t('Ask the owner of this Veil to open a folder with music for you in the settings, under “Users”. Podcasts work without it.') });
    }
    if (!state.available) return host.emptyState({ icon: 'hard-drive', title: t('Your music is not connected'), text: t('Connect the drive with your folder, then open this page again.') });
    return scanning ? h('p', { class: 'soft' }, t('Your songs appear here in a moment.')) : host.emptyState({ icon: 'music', title: t('No songs in this folder'), text: t('Tunes plays MP3, FLAC, Ogg, Opus, M4A, AAC and WAV files.'), action: { label: t('Look again'), icon: 'refresh-cw', run: () => { void host.attempt(async () => follow((await host.api('scan', {})).job)); } }, also: state.fill ? { label: t('Import songs'), icon: 'cloud-download', run: () => host.go('import') } : undefined });
  };

  /** @param {string} next */
  const show = async next => {
    const mine = turn += 1;
    const parts = next.split('/').map(decodeURIComponent);
    let [name] = parts;
    if (LIBRARY.includes(name)) name = 'songs';
    else if (name === 'playlists' && parts[1]) name = 'playlist';
    else if (name === 'podcasts' && parts[1]) name = parts[2] ? 'episode' : 'show';
    else if (!(name in INNER) && !TABS.some(([tab]) => tab === name)) name = '';
    if (!(name in INNER)) way.length = 0; else if (path !== next && !returning) { if (way.at(-1) === next) way.pop(); else if (host.root.dataset.shown !== undefined) way.push(path); }
    returning = false;
    if (way.length > 30) way.shift();
    if (current !== name) views.get(current)?.hide?.();
    path = next;
    current = name;
    host.root.dataset.shown = name;
    const tab = INNER[name] ?? name;
    [...tabs.children].forEach((item, index) => { if (TABS[index][0] === tab) item.setAttribute('aria-current', 'page'); else item.removeAttribute('aria-current'); });
    back.hidden = !(name in INNER);
    tabs.hidden = name === 'now';
    settings.hidden = name === 'now';
    bar.hide(name === 'now');
    if (!place.childElementCount) host.showLoading(place);
    state = await host.api('library');
    if (mine !== turn) return;
    if (state?.scan) follow(state.scan);
    const nothing = ALWAYS.includes(name) ? null : missing();
    if (nothing) { fill(place, nothing); return; }
    const page = view(name);
    fill(place, page.element);
    await page.load(name === 'songs' ? parts : parts.slice(1));
  };
  host.onChange(() => {
    if (!host.root.isConnected) return;
    if (place.firstElementChild !== views.get(current)?.element) void host.attempt(() => show(path)); else views.get(current)?.changed?.();
  });
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !(current in INNER)) return false;
    leave();
    return true;
  });
  host.showPrompts(bar.element, [[['south'], t('Press')], [['east'], t('Back')]]);

  void host.attempt(() => player.begin());
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} files */
  const take = files => host.attempt(async () => {
    const { job } = await host.api('take', { files: files.map(({ ref }) => ref) });
    host.watchJob(job, now => {
      if (['queued', 'running'].includes(now.state)) return;
      /** @type {number[]} */
      const songs = now.result?.songs || [];
      host.toast(now.result?.text || now.error || '', { problem: now.state !== 'succeeded', ...(songs.length ? { action: { label: t('Play'), run: () => { void player.playSongs(songs); } } } : {}) });
      if (host.root.isConnected) void show(path);
    });
  });
  return {
    show: next => show(next), receiveLink: link => { void host.attempt(() => playLink(kit, link)); }, receive: files => { void take(files); }, hide: () => views.get(current)?.hide?.(), canClose: () => !player.playing(),
    settingsChanged: () => { if (host.root.isConnected) void host.attempt(() => show(path)); },
  };
}

