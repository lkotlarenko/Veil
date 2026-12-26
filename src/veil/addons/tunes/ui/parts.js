/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What several pages of Tunes need: covers, songs in a list, and what can be done with them.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('./player.js').Player} Player
 * @typedef {{ id: number, title: string, artist: string, album: string, album_id: string, artist_id: string, genre: string, year: number, track: number, disc: number, seconds: number, size: number, ending: string,
 *   cover: boolean, loved: boolean, plays: number, broken: boolean, version: number, away?: boolean }} Song
 * @typedef {{ id: number, show: number, show_title: string, title: string, about: string, link: string, seconds: number, published: number, position: number, done: boolean, loaded: boolean, size: number, speed: number, picture: boolean, video: boolean }} Episode
 * @typedef {{ id: number, version: number }} Cover
 * @typedef {{ host: Host, player: Player }} Kit
 * ``load`` gets the rest of the address. ``changed`` is called when something changed on the server.
 * @typedef {{ element: HTMLElement, load: (rest: string[]) => Promise<void> | void, changed?: () => void, hide?: () => void }} View
 */

/** @param {number} seconds */
export function clock(seconds) {
  const whole = Math.max(0, Math.floor(seconds || 0));
  const [hours, minutes, rest] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, String(whole % 60).padStart(2, '0')];
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

/** How long something lasts, in words. @param {number} seconds */
export function lasting(seconds) {
  const minutes = Math.max(seconds > 0 ? 1 : 0, Math.round(seconds / 60));
  return minutes < 60 ? t`${minutes.toLocaleString(LOCALE)} min` : t`${Math.floor(minutes / 60).toLocaleString(LOCALE)} h ${minutes % 60} min`;
}

/** @param {number} count */
export const songCount = count => many(count, '{n} song', '{n} songs');

/** @param {Kit} kit @param {Cover | null | undefined} cover @param {boolean} [large] */
export const coverUrl = ({ host }, cover, large = false) => (cover ? host.url(`cover/${cover.id}`, { ...(large ? { size: 'large' } : {}), v: String(cover.version) }) : '');

/** The picture of a podcast, if it has one. @param {Host} host @param {{ show: number, picture: boolean }} episode @param {boolean} [large] */
export const showPicture = (host, { show, picture }, large = false) => (picture ? host.url(`show/picture/${show}`, large ? { size: 'large' } : {}) : '');

/** A picture that may be missing. @param {Kit} kit @param {string} url @param {string} sign @param {string} [className] */
export function pictureOf({ host: { h, icon } }, url, sign, className = '') {
  const box = h('span', { class: `tn-cover ${className}` }, icon(sign));
  if (url) box.append(h('img', { src: url, alt: '', loading: 'lazy', decoding: 'async', draggable: false, on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } }));
  return box;
}

/** Up to four covers in one picture. @param {Kit} kit @param {Cover[]} covers @param {string} sign */
export function covers(kit, covers, sign) {
  if (covers.length < 4) return pictureOf(kit, coverUrl(kit, covers[0]), sign);
  return kit.host.h('span', { class: 'tn-cover tn-four' }, covers.slice(0, 4).map(cover => kit.host.h('img', { src: coverUrl(kit, cover), alt: '', loading: 'lazy', decoding: 'async', draggable: false })));
}

/** A big button with a picture. @param {Kit} kit @param {{ name: string, note?: string, picture: HTMLElement, open: () => void, about?: string }} tile */
export function tile({ host: { h } }, { name, note, picture, open, about }) {
  return h('button', { type: 'button', class: 'tn-tile', 'aria-label': about, on: { click: open } }, picture, h('span', { class: 'tn-tile-text' }, h('span', { class: 'any-name' }, name), note && h('span', { class: 'soft small any-name' }, note)));
}

/** @param {Kit} kit @param {Song} song */
export async function love({ host, player }, song) {
  const loved = !song.loved;
  if (!await host.attempt(() => host.api('love', { id: song.id, loved }))) return;
  song.loved = loved;
  player.loved(song.id, loved);
}

/** Hearts are the only thing that is red. @param {Kit} kit @param {Song} song */
export function heart(kit, song) {
  const { h, icon } = kit.host;
  const made = h('button', { type: 'button', class: 'button quiet icon-only tn-heart', title: t('Favorite'), 'aria-label': t`Favorite: ${song.title}`, 'aria-pressed': String(song.loved), on: { click: async () => { await love(kit, song); made.setAttribute('aria-pressed', String(song.loved)); } } }, icon('heart'));
  return made;
}

/** The file of a song for other addons. @param {Kit} kit @param {Song} song */
export const fileOf = (kit, song) => ({ id: song.id, name: `${song.artist ? `${song.artist} – ` : ''}${song.title}${song.ending}`, kind: 'audio', size: song.size, thumb: song.cover ? coverUrl(kit, song) : '' });

/** @param {Kit} kit @param {string} address */
export const save = ({ host: { h } }, address) => h('a', { href: address, download: '' }).click();

/** Put songs into a playlist, also into a new one. @param {Kit} kit @param {number[]} ids @returns {Promise<void>} */
export async function addToPlaylist({ host }, ids) {
  if (!ids.length) return;
  await host.attempt(async () => {
    const { playlists } = await host.api('playlists');
    const chosen = await host.choose(t('Add to a playlist'), [{ value: 0, label: t('New playlist…'), icon: 'plus' }, ...playlists.map((/** @type {{ id: number, name: string, songs: number }} */ list) => ({ value: list.id, label: list.name, note: songCount(list.songs), icon: 'list-music' }))]);
    if (chosen === undefined) return;
    if (!chosen) {
      await host.askText({ title: t('New playlist'), label: t('Name'), confirm: t('Save'), maxLength: 120 }, async name => { await host.api('playlist/save', { name, songs: ids }); host.toast(t`Saved in “${name.trim()}”.`); });
      return;
    }
    const { added } = await host.api('playlist/add', { id: chosen, songs: ids });
    host.toast(added ? many(added, 'One song was added.', '{n} songs were added.') : t('These songs are in this playlist already.'));
  });
}

/** Everything that can be done with one song. @param {Kit} kit @param {Song} song @param {{ value: string, label: string, icon: string, run: () => void }[]} [more] */
export async function songMenu(kit, song, more = []) {
  const { host, player } = kit;
  const chosen = await host.choose(song.title, [
    { value: 'next', label: t('Play next'), icon: 'list-start' }, { value: 'last', label: t('Add to the end of the queue'), icon: 'list-end' }, { value: 'list', label: t('Add to a playlist'), icon: 'list-plus' },
    { value: 'love', label: song.loved ? t('Remove from the favorites') : t('Add to the favorites'), icon: 'heart' },
    ...more.map(({ value, label, icon }) => ({ value, label, icon })),
    ...(song.artist_id ? [{ value: 'artist', label: t('Go to the artist'), note: song.artist, icon: 'mic-vocal' }] : []), ...(song.album_id ? [{ value: 'album', label: t('Go to the album'), note: song.album, icon: 'disc-3' }] : []),
    { value: 'about', label: t('About this song'), icon: 'info' },
    ...(song.away ? [] : host.openers('audio').map(({ id, icon, action, name }) => ({ value: `open:${id}`, label: action, note: t`Opens ${name}.`, icon }))),
    ...(host.canShare ? [{ value: 'share', label: t('Share with others here'), icon: 'users-round' }] : []),
    { value: 'download', label: t('Save on this device'), icon: 'download' },
  ]);
  if (chosen === 'next' || chosen === 'last') { player.know([song]); await player.add([`s${song.id}`], chosen === 'next'); host.toast(chosen === 'next' ? t`“${song.title}” plays next.` : t`“${song.title}” is at the end of the queue.`); }
  else if (chosen === 'list') await addToPlaylist(kit, [song.id]);
  else if (chosen === 'love') await love(kit, song);
  else if (chosen === 'artist') host.go(`artist/${song.artist_id}`);
  else if (chosen === 'album') host.go(`album/${song.album_id}`);
  else if (chosen === 'about') host.go(`song/${song.id}`);
  else if (chosen?.startsWith('open:')) host.openIn(chosen.slice(5), [fileOf(kit, song)]);
  else if (chosen === 'share') await host.share('song', song.id, song.title);
  else if (chosen === 'download') save(kit, host.url(`download/${song.id}`));
  else more.find(({ value }) => value === chosen)?.run();
}

/**
 * One song in a list. A press plays it.
 * @param {Kit} kit @param {Song} song @param {{ play: () => void, number?: boolean, more?: { value: string, label: string, icon: string, run: () => void }[], drawn?: () => void }} options
 */
export function songRow(kit, song, { play, number = false, more, drawn }) {
  const { h, button } = kit.host;
  const off = song.away || song.broken;
  const note = song.away ? t('Not connected at the moment') : song.broken ? t('This file seems to be damaged') : [song.artist, number ? '' : song.album].filter(Boolean).join(' · ');
  return h('li', { class: 'tn-row', data: { song: song.id } },
    h('button', { type: 'button', class: 'tn-song', disabled: song.away, on: { click: play } },
      number ? h('span', { class: 'tn-number soft' }, song.track || '·') : pictureOf(kit, coverUrl(kit, song.cover ? song : null), 'music'),
      h('span', { class: 'tn-text' }, h('span', { class: 'tn-title' }, song.title), h('span', { class: `small ${off ? 'problem' : 'soft'}` }, note)),
      h('span', { class: 'soft small tn-time' }, clock(song.seconds))),
    heart(kit, song),
    button({ label: t('More'), about: song.title, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: async () => { await songMenu(kit, song, more); drawn?.(); } }));
}

/** Show which song of the lists on a page plays now. @param {Kit} kit @param {HTMLElement} area */
export function markPlaying({ player }, area) {
  const id = player.current()?.song?.id;
  for (const row of /** @type {NodeListOf<HTMLElement>} */ (area.querySelectorAll('.tn-row[data-song]'))) {
    const now = row.dataset.song === String(id);
    row.classList.toggle('now', now);
    const title = row.querySelector('.tn-song');
    if (now) title?.setAttribute('aria-current', 'true'); else title?.removeAttribute('aria-current');
  }
}
