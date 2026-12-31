/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The first page: go on listening, mixes made from the own songs, and what is new.

import { many, t } from '../../kit/i18n.js';
import { clock, coverUrl, covers, pictureOf, showPicture, songCount, tile } from './parts.js';

/** @typedef {(songs: import('./parts.js').Song[], play: (index: number) => void) => HTMLElement} ListOf */

/** @param {import('./parts.js').Kit} kit @param {ListOf} listOf @returns {import('./parts.js').View} */
export function createListen(kit, listOf) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill tn-page' });
  /** @param {string} title @param {HTMLElement[]} tiles @param {string} [className] */
  const shelf = (title, tiles, className = '') => tiles.length > 0 && h('section', { class: 'stack stack-tight fill' }, h('h2', {}, title), h('div', { class: `tn-tiles ${className}` }, tiles));

  /** @param {any} found */
  const draw = found => {
    const mixes = found.mixes.map((/** @type {{ id: string, name: string, about: string, icon: string, songs: number, covers: import('./parts.js').Cover[] }} */ mix) => tile(kit, {
      name: mix.name, note: mix.about, picture: covers(kit, mix.covers, mix.icon), open: () => host.go(`mix/${encodeURIComponent(mix.id)}`),
    }));
    const albums = (/** @type {any[]} */ list) => list.map(album => tile(kit, { name: album.name, note: album.artist, picture: pictureOf(kit, coverUrl(kit, album.cover ? { id: album.cover, version: album.version } : null), 'disc-3'), open: () => host.go(`album/${album.id}`) }));
    const episodes = found.episodes.map((/** @type {import('./parts.js').Episode} */ episode) => tile(kit, {
      name: episode.title, note: t`${episode.show_title} · ${clock(Math.max(0, episode.seconds - episode.position))} left`, picture: pictureOf(kit, showPicture(host, episode), 'podcast'),
      about: t`Continue with ${episode.title}`, open: () => { void player.playEpisode(episode); host.go('now'); },
    }));
    const some = mixes.length || found.lately.length || found.newest.length || episodes.length;
    const play = (/** @type {number} */ index) => { player.know(found.songs); void player.playSongs(found.songs.map((/** @type {{ id: number }} */ song) => song.id), index); };
    fill(element,
      h('div', { class: 'row' }, button({ label: t('Shuffle everything'), icon: 'shuffle', kind: 'primary', onClick: () => { void host.attempt(async () => { const { ids } = await host.api('ids'); await player.playSongs(ids, Math.floor(Math.random() * ids.length), { mix: true }); }); } }),
        button({ label: t('Favorites'), icon: 'heart', onClick: () => host.go('songs/loved') }),
        found.streak > 1 && h('span', { class: 'pill' }, host.icon('flame'), many(found.streak, 'One day in a row', '{n}-day streak'))),
      shelf(t('Continue listening'), episodes), shelf(t('Made for you'), mixes), shelf(t('Recently played'), albums(found.lately)), shelf(t('New in your library'), albums(found.newest)),
      found.songs.length > 0 && h('section', { class: 'stack stack-tight fill' }, h('h2', {}, t('New in your library')), listOf(found.songs, play)),
      !some && h('p', { class: 'soft' }, t('Albums and mixes appear here as soon as there are some songs with their names in the files.')));
  };
  const live = host.live(() => host.api('home'), draw);
  return { element, load: async () => { if (!element.childElementCount) host.showLoading(element); await live.reload(); } };
}

/** The songs of one mix. @param {import('./parts.js').Kit} kit @param {ListOf} listOf @returns {import('./parts.js').View} */
export function createMix(kit, listOf) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill tn-page' });
  return { element, load: async ([id = '']) => {
    host.showLoading(element);
    const [{ ids }, { mixes }] = await Promise.all([host.api(`mix?${new URLSearchParams({ mix: id })}`), host.api('home')]);
    const mix = mixes.find((/** @type {{ id: string }} */ one) => one.id === id);
    const { songs } = await host.api('describe', { ids });
    const play = (/** @type {number} */ index, mixed = false) => { player.know(songs); void player.playSongs(songs.map((/** @type {{ id: number }} */ song) => song.id), index, { mix: mixed }); };
    fill(element, h('header', { class: 'tn-head' }, covers(kit, mix?.covers || [], mix?.icon || 'sparkles'), h('div', { class: 'stack stack-tight' }, h('h2', {}, mix?.name || t('Mix')), h('p', { class: 'soft' }, [mix?.about, songCount(songs.length)].filter(Boolean).join(' · ')),
      h('div', { class: 'row' }, button({ label: t('Play'), icon: 'play', kind: 'primary', first: true, disabled: !songs.length, onClick: () => play(0) }), button({ label: t('Shuffle'), icon: 'shuffle', disabled: !songs.length, onClick: () => play(Math.floor(Math.random() * songs.length), true) }),
        button({ label: t('Save as a playlist'), icon: 'list-plus', disabled: !songs.length, onClick: () => { void host.askText({ title: t('Save as a playlist'), label: t('Name'), value: mix?.name || '', confirm: t('Save'), maxLength: 120 }, async name => { const saved = await host.api('playlist/save', { name, songs: ids }); host.go(`playlists/${saved.id}`); }); } })))),
      listOf(songs, index => play(index)));
  } };
}
