/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Own lists of songs.

import { t } from '../../kit/i18n.js';
import { covers, coverUrl, lasting, markPlaying, pictureOf, save, songCount, songRow, tile } from './parts.js';

/** @typedef {import('./parts.js').Song} Song */
const MOST_FILE = 2 * 1024 * 1024;

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createPlaylists(kit) {
  const { host } = kit;
  const { h, fill, button } = host;
  const place = h('div');
  const file = h('input', { type: 'file', accept: '.m3u,.m3u8,audio/x-mpegurl', class: 'hidden-label', tabIndex: -1, 'aria-hidden': 'true', on: { change: () => { const chosen = file.files?.[0]; file.value = ''; if (chosen) void bringIn(chosen); } } });
  /** @param {File} chosen */
  const bringIn = chosen => host.attempt(async () => {
    if (chosen.size > MOST_FILE) throw new Error(t('This file is too large for a playlist.'));
    const found = await host.api('playlist/import', { name: chosen.name.replace(/\.m3u8?$/i, ''), text: await chosen.text() });
    host.toast(found.missing ? t`${songCount(found.found)} found. ${found.missing} are not in your music.` : t`${songCount(found.found)} found.`);
    host.go(`playlists/${found.id}`);
  });
  const make = () => host.askText({ title: t('New playlist'), label: t('Name'), confirm: t('Save'), maxLength: 120 }, async name => { host.go(`playlists/${(await host.api('playlist/save', { name })).id}`); });
  const element = h('div', { class: 'stack fill tn-page' }, h('div', { class: 'row' }, button({ label: t('New playlist'), icon: 'plus', kind: 'primary', onClick: () => { void make(); } }), button({ label: t('Bring in a playlist file'), icon: 'file-up', onClick: () => { void host.openFiles(file); } }), file), place);
  const live = host.live(() => host.api('playlists'), ({ playlists }) => {
    fill(place, playlists.length ? h('div', { class: 'tn-tiles' }, playlists.map((/** @type {any} */ list) => tile(kit, { name: list.name, note: `${songCount(list.songs)} · ${lasting(list.seconds)}`, picture: covers(kit, list.covers, 'list-music'), open: () => host.go(`playlists/${list.id}`) })))
      : host.emptyState({ icon: 'list-music', title: t('No playlists yet'), text: t('Make one here, or choose “Add to a playlist” next to a song. Playlist files of other players (.m3u) work, too.') }));
  });
  return { element, load: () => live.reload() };
}

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createPlaylist(kit) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  let id = 0;
  let version = 0;
  let arranging = false;
  /** @type {Song[]} */
  let songs = [];
  const element = h('div', { class: 'stack fill tn-page' });
  const place = h('div');
  /** @param {number} index @param {boolean} [mix] */
  const play = (index, mix = false) => {
    const there = songs.filter(song => !song.away);
    player.know(there);
    void player.playSongs(there.map(song => song.id), mix ? Math.floor(Math.random() * there.length) : Math.max(0, there.indexOf(songs[index])), { mix });
  };
  /** @param {Song[]} next */
  const arrange = async next => {
    const before = songs;
    songs = next;
    if (await host.attempt(async () => { ({ version } = await host.api('playlist/arrange', { id, songs: next.map(song => song.id), version })); })) return;
    songs = before;
    await begin();
  };
  const order = host.createOrder({
    label: t('Songs in this playlist'), name: (/** @type {Song} */ song) => song.title,
    row: (/** @type {Song} */ song, index) => [pictureOf(kit, coverUrl(kit, song.cover ? song : null), 'music'), h('span', { class: 'grow tn-text' }, h('span', { class: 'tn-title' }, song.title), h('span', { class: 'soft small' }, song.artist)),
      button({ label: t('Take out'), about: song.title, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { const next = songs.filter((_, at) => at !== index); order.set(next); void arrange(next); host.focusElement(/** @type {HTMLElement} */ (order.list.children[Math.min(index, next.length - 1)]?.querySelector('button') || arrangeButton)); } })],
    changed: next => { void arrange(next); },
  });
  const arrangeButton = button({ label: t('Change the order'), icon: 'arrow-up-down', pressed: false, onClick: () => { arranging = !arranging; arrangeButton.setAttribute('aria-pressed', String(arranging)); body(); } });
  const body = () => {
    if (!songs.length) { fill(place, host.emptyState({ icon: 'music', title: t('This playlist is empty'), text: t('Choose “Add to a playlist” next to a song to fill it.') })); return; }
    if (arranging) { order.set(songs); fill(place, order.element); return; }
    fill(place, h('ul', { class: 'tn-list', 'aria-label': t('Songs') }, songs.map((song, index) => songRow(kit, song, { play: () => play(index), more: [{ value: 'out', label: t('Take out of this playlist'), icon: 'x', run: () => { void arrange(songs.filter((_, at) => at !== index)).then(body); } }] }))));
    markPlaying(kit, place);
  };
  const begin = async () => {
    const { playlist } = await host.api(`playlist/${id}`);
    ({ version, songs } = playlist);
    arrangeButton.hidden = songs.length < 2 && !arranging;
    fill(element, h('header', { class: 'tn-head' }, covers(kit, playlist.covers, 'list-music'), h('div', { class: 'stack stack-tight' }, h('h2', {}, playlist.name), h('p', { class: 'soft' }, songs.length ? `${songCount(songs.length)} · ${lasting(songs.reduce((sum, song) => sum + song.seconds, 0))}` : t('No songs yet')),
      h('div', { class: 'row' }, button({ label: t('Play'), icon: 'play', kind: 'primary', first: true, disabled: !songs.length, onClick: () => play(0) }), button({ label: t('Shuffle'), icon: 'shuffle', disabled: !songs.length, onClick: () => play(0, true) }), arrangeButton,
        button({ label: t('More'), about: playlist.name, icon: 'ellipsis', iconOnly: true, onClick: () => { void menu(playlist.name); } })))), place);
    body();
  };
  /** @param {string} name */
  const menu = async name => {
    const chosen = await host.choose(name, [{ value: 'name', label: t('Another name'), icon: 'pencil' }, { value: 'file', label: t('Save as a playlist file'), note: t('Other players can read it (.m3u8).'), icon: 'download' },
      ...(host.canShare ? [{ value: 'share', label: t('Share with others here'), note: t('They can listen to it, or keep a copy.'), icon: 'users-round' }] : []), { value: 'delete', label: t('Delete this playlist'), note: t('The songs stay.'), icon: 'trash', danger: true }]);
    if (chosen === 'name') { if (await host.askText({ title: t('Another name'), label: t('Name'), value: name, confirm: t('Save'), maxLength: 120 }, next => host.api('playlist/save', { id, name: next }))) await begin(); } else if (chosen === 'file') save(kit, host.url(`export/${id}`));
    else if (chosen === 'share') await host.share('playlist', id, name);
    else if (chosen === 'delete' && await host.ask({ title: t`Delete “${name}”?`, text: t('The songs stay where they are. Only this list disappears.'), confirm: t('Delete') }) && await host.attempt(() => host.api('playlist/delete', { id }))) host.go('playlists');
  };
  const stop = player.on(news => { if (news === 'track') markPlaying(kit, place); });
  host.signal.addEventListener('abort', stop);
  return { element, load: async ([first = '']) => { const next = Number(first) || 0; if (next !== id) { arranging = false; arrangeButton.setAttribute('aria-pressed', 'false'); host.showLoading(element); } id = next; await begin(); }, changed: () => { if (!arranging) void host.attempt(begin); } };
}

