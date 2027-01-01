/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Songs, albums, artists, genres and folders.

import { many, t } from '../../kit/i18n.js';
import { addToPlaylist, clock, coverUrl, fileOf, heart, lasting, markPlaying, pictureOf, save, songCount, songMenu, songRow, tile } from './parts.js';

/** @type {[string, string, string][]} */
export const KINDS = [['songs', t('Songs'), 'music'], ['albums', t('Albums'), 'disc-3'], ['artists', t('Artists'), 'mic-vocal'], ['genres', t('Genres'), 'tag'], ['places', t('Folders'), 'folder']];
/** @type {[string, string][]} */
const SONG_SORTS = [['title', t('Title')], ['artist', t('Artist')], ['newest', t('Recently added')], ['plays', t('Most played')], ['longest', t('Longest')]];
/** @type {[string, string][]} */
const ALBUM_SORTS = [['title', t('Title')], ['artist', t('Artist')], ['year', t('Newest year')], ['newest', t('Recently added')]];
const KEY = 'veil.tunes.library';

/** @typedef {import('./parts.js').Song} Song @typedef {import('./parts.js').Kit} Kit */

/** @param {Kit} kit @returns {import('./parts.js').View} */
export function createLibrary(kit) {
  const { host, player } = kit;
  const { h, fill, button, icon } = host;
  const sorts = { songs: 'title', albums: 'title' };
  try { Object.assign(sorts, JSON.parse(host.memory.getItem(KEY) || '{}')); } catch { /* Start with the usual order. */ }
  let kind = 'songs';
  let loved = false;
  let inside = '';
  let shown = '';

  let pause = 0;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Title, artist or album'), 'aria-label': t('Search your music'), autocomplete: 'off', data: { search: '' }, on: { input: () => { clearTimeout(pause); pause = window.setTimeout(() => { void begin(); }, 250); } } });
  const kinds = h('div', { class: 'choice', role: 'group', 'aria-label': t('What to show') }, KINDS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const sortButton = button({ label: t('Sort'), icon: 'arrow-up-down', onClick: async () => {
    const which = kind === 'albums' ? 'albums' : 'songs';
    const chosen = await host.choose(t('Sort by'), (which === 'albums' ? ALBUM_SORTS : SONG_SORTS).map(([value, label]) => ({ value, label })), sorts[which]);
    if (chosen === undefined) return;
    sorts[which] = chosen;
    try { host.memory.setItem(KEY, JSON.stringify(sorts)); } catch { /* A private window may refuse. */ }
    await begin();
    sortButton.focus();
  } });
  const lovedButton = button({ label: t('Favorites'), icon: 'heart', pressed: false, onClick: () => host.go(loved ? 'songs' : 'songs/loved') });
  const mixButton = button({ label: t('Shuffle'), icon: 'shuffle', onClick: () => { void play(-1); } });
  const importButton = button({ label: t('Import songs'), icon: 'cloud-download', onClick: () => host.go('import') });
  const facts = h('p', { class: 'soft small', role: 'status' });
  const place = h('div');
  const way = h('div', { class: 'row' });
  const element = h('div', { class: 'stack fill tn-page' }, kinds, h('div', { class: 'addon-tools' }, h('label', { class: 'search' }, icon('search'), field), lovedButton, sortButton, mixButton, importButton), way, facts, place);

  /** What the list of songs shows, for the server. */
  const choice = () => ({ view: loved ? 'loved' : kind === 'places' ? 'place' : 'all', of: kind === 'places' ? inside : '', search: field.value, sort: kind === 'places' ? 'file' : sorts.songs });
  /** Play the whole list, also what was not loaded yet. @param {number} index @param {Song} [song] */
  const play = (index, song) => host.attempt(async () => {
    if (song) player.know([song]);
    const { ids } = await host.api(`ids?${new URLSearchParams(choice())}`);
    if (!ids.length) { host.toast(t('There is nothing to play here.')); return; }
    const at = song ? Math.max(0, ids.indexOf(song.id)) : index;
    await player.playSongs(ids, index < 0 ? Math.floor(Math.random() * ids.length) : at, index < 0 ? { mix: true } : {});
  });
  const nothing = () => (field.value ? host.emptyState({ icon: 'search', title: t('Nothing found'), text: t('Try another word.') })
    : loved ? host.emptyState({ icon: 'heart', title: t('No favorites yet'), text: t('The heart next to a song puts it here.') })
      : kind === 'songs' ? host.emptyState({ icon: 'music', title: t('No songs here') })
        : host.emptyState({ icon: 'tag', title: t('Nothing to show'), text: t('These names come from inside the music files. Yours do not have any.') }));
  const marked = () => markPlaying(kit, place);

  const songs = host.growingList({
    list: h('ul', { class: 'tn-list', 'aria-label': t('Songs') }), empty: nothing, drawn: marked,
    load: async from => { const found = await host.api(`songs?${new URLSearchParams({ ...choice(), from: String(from) })}`); if (!from) fill(facts, found.total ? `${songCount(found.total)} · ${lasting(found.seconds)}` : ''); return { items: found.songs, total: found.total }; },
    draw: (/** @type {Song} */ song, index) => songRow(kit, song, { play: () => { void play(index, song); }, drawn: () => { if (loved) void begin(); } }),
  });
  const groups = host.growingList({
    list: h('div', { class: 'tn-tiles' }), empty: nothing,
    load: async from => {
      const found = await host.api(`${kind}?${new URLSearchParams({ search: field.value, sort: sorts.albums, from: String(from) })}`);
      if (!from) fill(facts, kind === 'albums' ? many(found.total, '{n} album', '{n} albums') : kind === 'artists' ? many(found.total, '{n} artist', '{n} artists') : many(found.total, '{n} genre', '{n} genres'));
      return found;
    },
    draw: (/** @type {any} */ one) => tile(kit, {
      name: one.name, note: kind === 'albums' ? [one.artist, one.year || ''].filter(Boolean).join(' · ') : songCount(one.songs),
      picture: pictureOf(kit, coverUrl(kit, one.cover ? { id: one.cover, version: one.version } : null), kind === 'albums' ? 'disc-3' : kind === 'artists' ? 'mic-vocal' : 'tag', kind === 'artists' ? 'round' : ''),
      open: () => host.go(`${kind === 'albums' ? 'album' : kind === 'artists' ? 'artist' : 'genre'}/${encodeURIComponent(one.id)}`),
    }),
  });

  const begin = async () => {
    const group = !['songs', 'places'].includes(kind);
    const mine = `${kind}/${loved}/${inside}`;
    if (mine !== shown) { songs.clear(); groups.clear(); fill(facts); }
    shown = mine;
    [...kinds.children].forEach((item, index) => item.setAttribute('aria-pressed', String(KINDS[index][0] === kind)));
    lovedButton.hidden = kind !== 'songs';
    lovedButton.setAttribute('aria-pressed', String(loved));
    mixButton.hidden = group;
    sortButton.hidden = kind === 'artists' || kind === 'genres' || kind === 'places';
    fill(way);
    if (group) { fill(place, groups.element); await groups.start(); return; }
    if (kind === 'places') {
      const { items, name } = await host.api(`places?${new URLSearchParams({ inside })}`);
      const up = inside.includes('/') ? inside.slice(0, inside.lastIndexOf('/')) : '';
      fill(way, inside && button({ label: t('One folder up'), icon: 'arrow-up', kind: 'quiet', onClick: () => host.go(up ? `places/${encodeURIComponent(up)}` : 'places') }), name && h('h2', {}, name));
      const list = h('div', { class: 'folder-list short' }, items.map((/** @type {{ id: string, name: string, songs: number }} */ one) => h('button', { type: 'button', class: 'folder', on: { click: () => host.go(`places/${encodeURIComponent(one.id)}`) } }, icon('folder'), h('span', { class: 'grow any-name' }, one.name), h('span', { class: 'soft small' }, songCount(one.songs)))));
      fill(place, items.length > 0 && list, inside && songs.element);
      mixButton.hidden = !inside;
      if (!inside) { fill(facts); return; }
    } else fill(place, songs.element);
    await songs.start();
  };
  const stop = player.on(news => { if (news === 'track') marked(); });
  host.signal.addEventListener('abort', stop);
  return {
    element, changed: () => { void host.attempt(begin); },
    load: async ([first = 'songs', ...rest]) => {
      const next = KINDS.some(([name]) => name === first) ? first : 'songs';
      if (next !== kind) field.value = '';
      kind = next;
      loved = kind === 'songs' && rest[0] === 'loved';
      inside = kind === 'places' ? rest.join('/') : '';
      await begin();
    },
  };
}

/** One album, artist or genre. @param {Kit} kit @param {'album' | 'artist' | 'genre'} kind @returns {import('./parts.js').View} */
export function createGroup(kit, kind) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  let of = '';
  const head = h('header', { class: 'tn-head' });
  const albums = h('div', { class: 'stack fill' });
  const list = h('ul', { class: 'tn-list', 'aria-label': t('Songs') });
  const choice = () => ({ view: kind, of, sort: kind === 'album' ? 'album' : kind === 'artist' ? 'artist' : 'title' });
  /** @param {number} index @param {boolean} [mix] */
  const play = (index, mix = false) => host.attempt(async () => { const { ids } = await host.api(`ids?${new URLSearchParams(choice())}`); player.know(songs.items()); await player.playSongs(ids, mix ? Math.floor(Math.random() * ids.length) : index, { mix }); });
  const ids = async () => (await host.api(`ids?${new URLSearchParams(choice())}`)).ids;
  let disc = 0;
  const songs = host.growingList({
    list, empty: () => host.emptyState({ icon: 'music', title: t('No songs here'), text: t('Perhaps they were moved, or their drive is not connected.') }), drawn: () => markPlaying(kit, list),
    load: async from => {
      const found = await host.api(`songs?${new URLSearchParams({ ...choice(), from: String(from) })}`);
      if (!from) { disc = 0; draw(found.songs, found.total, found.seconds); }
      return { items: found.songs, total: found.total };
    },
    draw: (/** @type {Song} */ song, index, all) => {
      const row = songRow(kit, song, { number: kind === 'album', play: () => { void play(index); } });
      if (kind === 'album' && song.disc !== disc && all.some(one => one.disc > 1)) { disc = song.disc; row.dataset.disc = t`CD ${song.disc || 1}`; }
      return row;
    },
  });
  /** @param {Song[]} found @param {number} total @param {number} seconds */
  const draw = (found, total, seconds) => {
    const [first] = found;
    if (!first) { fill(head); return; }
    const withCover = found.find(song => song.cover);
    const makers = [...new Set(found.map(song => song.artist))];
    const name = kind === 'album' ? first.album : kind === 'genre' ? first.genre : first.artist;
    fill(head, pictureOf(kit, coverUrl(kit, withCover, true), kind === 'album' ? 'disc-3' : kind === 'artist' ? 'mic-vocal' : 'tag', kind === 'artist' ? 'round' : ''), h('div', { class: 'stack stack-tight' }, h('h2', {}, name),
      kind === 'album' && (makers.length === 1 ? button({ label: first.artist, icon: 'mic-vocal', kind: 'quiet', onClick: () => host.go(`artist/${first.artist_id}`) }) : h('p', {}, t('Various artists'))),
      h('p', { class: 'soft' }, [kind === 'album' && first.year, songCount(total), lasting(seconds)].filter(Boolean).join(' · ')),
      h('div', { class: 'row' }, button({ label: t('Play'), icon: 'play', kind: 'primary', first: true, onClick: () => { void play(0); } }), button({ label: t('Shuffle'), icon: 'shuffle', onClick: () => { void play(0, true); } }),
        button({ label: t('Add to a playlist'), icon: 'list-plus', iconOnly: true, onClick: async () => { await host.attempt(async () => addToPlaylist(kit, await ids())); } }),
        button({ label: t('Add to the end of the queue'), icon: 'list-end', iconOnly: true, onClick: () => { void host.attempt(async () => { const added = await player.add((await ids()).map((/** @type {number} */ id) => `s${id}`), false); host.toast(many(added, 'One song was added.', '{n} songs were added.')); }); } }))));
  };
  const stop = player.on(news => { if (news === 'track') markPlaying(kit, list); });
  host.signal.addEventListener('abort', stop);
  const begin = async () => {
    if (kind === 'artist') {
      const { items } = await host.api(`albums?${new URLSearchParams({ artist: of, sort: 'year' })}`);
      fill(albums, items.length > 0 && [h('h3', {}, t('Albums')), h('div', { class: 'tn-tiles' }, items.map((/** @type {any} */ one) => tile(kit, { name: one.name, note: one.year ? String(one.year) : '', picture: pictureOf(kit, coverUrl(kit, one.cover ? { id: one.cover, version: one.version } : null), 'disc-3'), open: () => host.go(`album/${one.id}`) }))), h('h3', {}, t('Songs'))]);
    }
    await songs.start();
  };
  return { element: h('div', { class: 'stack fill tn-page' }, head, albums, songs.element), changed: () => { void host.attempt(begin); }, load: async rest => { const next = rest.join('/'); if (next !== of) { songs.clear(); fill(head); fill(albums); } of = next; await begin(); } };
}

/** Everything about one song. @param {Kit} kit @returns {import('./parts.js').View} */
export function createSong(kit) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill tn-page' });
  let id = 0;
  const begin = async () => {
    /** @type {Song | undefined} */
    const song = (await host.api('describe', { ids: [id] })).songs[0];
    if (!song) { fill(element, host.emptyState({ icon: 'music', title: t('This song is no longer available') })); return; }
    const words = await host.api(`lyrics/${song.id}`).catch(() => null);
    /** @type {[string, string | number | false][]} */
    const facts = [[t('Artist'), song.artist], [t('Album'), song.album], [t('Genre'), song.genre], [t('Year'), song.year || ''], [t('Length'), clock(song.seconds)], [t('Played'), many(song.plays, 'once', '{n} times')], [t('Size'), host.sizeText(song.size)]];
    fill(element, h('header', { class: 'tn-head' }, pictureOf(kit, coverUrl(kit, song.cover ? song : null, true), 'music'), h('div', { class: 'stack stack-tight' }, h('h2', {}, song.title), song.artist && h('p', {}, song.artist),
      song.away && h('p', { class: 'problem' }, t('The drive with this song is not connected at the moment.')),
      h('div', { class: 'row' }, button({ label: t('Play'), icon: 'play', kind: 'primary', first: true, disabled: song.away, onClick: () => { player.know([song]); void player.playSongs([song.id]); } }), heart(kit, song), button({ label: t('More'), about: song.title, icon: 'ellipsis', iconOnly: true, onClick: () => { void songMenu(kit, song); } }),
        button({ label: t('Save on this device'), icon: 'download', iconOnly: true, disabled: song.away, onClick: () => save(kit, host.url(`download/${song.id}`)) })),
      !song.away && h('div', { class: 'row' }, host.openers('audio').map(({ id: other, icon, action }) => button({ label: action, icon, onClick: () => host.openIn(other, [fileOf(kit, song)]) }))))),
    h('dl', { class: 'facts' }, facts.filter(([, value]) => value !== '').flatMap(([label, value]) => [h('dt', {}, label), h('dd', {}, String(value))])),
    words && (words.text || words.lines.length > 0) && h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Lyrics')), h('p', { class: 'tn-words' }, words.text || words.lines.map((/** @type {[number, string]} */ [, line]) => line).join('\n'))));
  };
  return { element, load: async ([first = '']) => { id = Number(first) || 0; host.showLoading(element); await begin(); }, changed: () => { void host.attempt(begin); } };
}
