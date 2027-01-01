/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows that somebody follows, and their episodes.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { clock, lasting, pictureOf, showPicture, tile } from './parts.js';

/** @typedef {import('./parts.js').Episode} Episode */

const DAY = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'medium' });
/** @param {number} seconds */
const day = seconds => (seconds ? DAY.format(new Date(seconds * 1000)) : '');

/** @param {import('./parts.js').Kit} kit @param {Episode} episode @param {(() => void)} drawn */
async function episodeMenu(kit, episode, drawn) {
  const { host, player } = kit;
  const chosen = await host.choose(episode.title, [
    { value: 'about', label: t('What it is about'), icon: 'info' }, { value: 'next', label: t('Play next'), icon: 'list-start' }, { value: 'last', label: t('Add to the end of the queue'), icon: 'list-end' },
    episode.loaded ? { value: 'unload', label: t('Delete the download'), icon: 'trash' } : { value: 'load', label: t('Download it to Veil'), note: t('Then it also plays without the internet.'), icon: 'download' },
    { value: 'mark', label: episode.done ? t('Mark as new') : t('Mark as heard'), icon: 'check' },
  ]);
  if (chosen === 'about') host.go(`podcasts/${episode.show}/${episode.id}`);
  else if (chosen === 'next' || chosen === 'last') { await player.add([`e${episode.id}`], chosen === 'next'); host.toast(chosen === 'next' ? t`“${episode.title}” plays next.` : t`“${episode.title}” is at the end of the queue.`); }
  else if (chosen === 'mark') { await host.attempt(() => host.api('episode/mark', { id: episode.id, done: !episode.done })); drawn(); }
  else if (chosen === 'unload') { await host.attempt(() => host.api('episode/unload', { id: episode.id })); drawn(); }
  else if (chosen === 'load') await loadEpisode(kit, episode);
}

/** @param {import('./parts.js').Kit} kit @param {Episode} episode */
const loadEpisode = ({ host }, episode) => host.attempt(async () => { host.watchJob((await host.api('episode/load', { id: episode.id })).job); host.toast(t('The download has started. You can go on.')); });

/** @param {import('./parts.js').Kit} kit @param {Episode} episode @param {{ show?: boolean, drawn: () => void }} options */
function episodeRow(kit, episode, { show = false, drawn }) {
  const { h, icon, button } = kit.host;
  const left = episode.position ? t`${lasting(Math.max(0, episode.seconds - episode.position))} left` : episode.seconds ? lasting(episode.seconds) : '';
  return h('li', { class: 'tn-row', data: { episode: episode.id } },
    h('button', { type: 'button', class: 'tn-song', on: { click: () => { void kit.player.playEpisode(episode); kit.host.go('now'); } } },
      show ? pictureOf(kit, showPicture(kit.host, episode), 'podcast') : h('span', { class: 'tn-number' }, icon(episode.done ? 'check' : 'play')),
      h('span', { class: 'tn-text' }, h('span', { class: 'tn-title' }, episode.title), h('span', { class: 'soft small' }, [show && episode.show_title, day(episode.published), episode.done ? t('heard') : left, episode.loaded && t('downloaded'), episode.video && t('film, only its sound')].filter(Boolean).join(' · ')),
        episode.position > 0 && episode.seconds > 0 && h('progress', { class: 'tn-part', max: episode.seconds, value: episode.position, 'aria-label': t('Heard so far') }))),
    button({ label: t('More'), about: episode.title, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void episodeMenu(kit, episode, drawn); } }));
}

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createPodcasts(kit) {
  const { host } = kit;
  const { h, fill, button } = host;
  const place = h('div', { class: 'stack fill' });
  const status = h('p', { class: 'soft small tn-status', role: 'status' });
  /** @param {any} job */
  const follow = job => host.watchJob(job, now => {
    const over = !['queued', 'running'].includes(now.state);
    look.disabled = !over;
    fill(status, over ? now.result?.text || now.error || '' : t('Looking for new episodes …'));
    if (over) void live.reload();
  });
  const look = button({ label: t('Look for new episodes'), icon: 'refresh-cw', onClick: () => { void host.attempt(async () => { follow((await host.api('show/refresh', {})).job); }); } });
  const add = () => host.askText({ title: t('Follow a podcast'), label: t('Address of the podcast'), confirm: t('Follow'), maxLength: 2000, help: t('Copy the address of its feed (RSS) or of its web page. Veil asks that server for the list of episodes.') }, async address => { host.go(`podcasts/${(await host.api('show/follow', { address })).id}`); });
  const element = h('div', { class: 'stack fill tn-page' }, h('div', { class: 'row' }, button({ label: t('Follow a podcast'), icon: 'plus', kind: 'primary', onClick: () => { void add(); } }), look), status, place);
  const live = host.live(() => host.api('shows'), ({ shows, going, newest, job }) => {
    look.hidden = !shows.length;
    if (job) follow(job);
    if (!shows.length) { fill(place, host.emptyState({ icon: 'podcast', title: t('No podcasts yet'), text: t('Veil does not suggest any. Follow the ones that you like with their address. Nothing is asked for on the internet before.') })); return; }
    const rows = (/** @type {string} */ title, /** @type {Episode[]} */ list) => list.length > 0 && h('section', { class: 'stack stack-tight fill' }, h('h2', {}, title), h('ul', { class: 'tn-list' }, list.map(episode => episodeRow(kit, episode, { show: true, drawn: () => { void live.reload(); } }))));
    fill(place, h('div', { class: 'tn-tiles' }, shows.map((/** @type {any} */ show) => tile(kit, { name: show.title, note: show.problem ? t('Could not be read the last time') : show.fresh ? many(show.fresh, 'One new episode', '{n} new episodes') : show.author, picture: pictureOf(kit, showPicture(host, { show: show.id, picture: show.picture }), 'podcast'), open: () => host.go(`podcasts/${show.id}`) }))),
      rows(t('Continue listening'), going), rows(t('Not heard yet'), newest));
  });
  return { element, load: () => live.reload() };
}

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createShow(kit) {
  const { host } = kit;
  const { h, fill, button } = host;
  let id = 0;
  let only = '';
  const head = h('div', { class: 'stack fill' });
  /** @type {[string, string][]} */
  const PARTS = [['', t('All')], ['new', t('Not heard')], ['loaded', t('Downloaded')]];
  const parts = h('div', { class: 'choice', role: 'group', 'aria-label': t('Which episodes') }, PARTS.map(([name, label]) => h('button', { type: 'button', on: { click: () => { only = name; episodes.clear(); void host.attempt(begin); } } }, label)));
  const episodes = host.growingList({
    list: h('ul', { class: 'tn-list', 'aria-label': t('Episodes') }), empty: () => host.emptyState({ icon: 'podcast', title: only === 'loaded' ? t('Nothing downloaded') : only ? t('Everything heard') : t('No episodes') }),
    load: async from => { const found = await host.api(`show/${id}?${new URLSearchParams({ from: String(from), only })}`); if (!from) draw(found.show); return { items: found.episodes, total: found.total }; },
    draw: (/** @type {Episode} */ episode) => episodeRow(kit, episode, { drawn: () => { void host.attempt(begin); } }),
  });
  /** @param {any} show */
  const draw = show => {
    fill(head, h('header', { class: 'tn-head' }, pictureOf(kit, showPicture(host, { show: show.id, picture: show.picture }, true), 'podcast'), h('div', { class: 'stack stack-tight' }, h('h2', {}, show.title), show.author && h('p', { class: 'soft' }, show.author),
      show.problem && h('p', { class: 'problem' }, show.problem),
      h('div', { class: 'row' }, show.link && h('a', { class: 'button', href: show.link, target: '_blank', rel: 'noopener noreferrer' }, host.icon('external-link'), t('Its web page')), button({ label: t('Stop following'), icon: 'trash', onClick: async () => {
        if (await host.ask({ title: t`Stop following “${show.title}”?`, text: t('Its episodes, downloads and the places where you stopped are deleted.'), confirm: t('Stop following') }) && await host.attempt(() => host.api('show/leave', { id }))) host.go('podcasts');
      } })))), show.about && h('details', { class: 'tn-about' }, h('summary', {}, t('About this podcast')), h('p', { class: 'tn-words' }, show.about)));
  };
  const begin = async () => { [...parts.children].forEach((item, index) => item.setAttribute('aria-pressed', String(PARTS[index][0] === only))); await episodes.start(); };
  return { element: h('div', { class: 'stack fill tn-page' }, head, parts, episodes.element), changed: () => { void host.attempt(begin); }, load: async ([first = '']) => { const next = Number(first) || 0; if (next !== id) { only = ''; episodes.clear(); fill(head); } id = next; await begin(); } };
}

/**
 * Play the episode that another addon found in a feed. Somebody who does not follow this podcast yet is asked first.
 * @param {import('./parts.js').Kit} kit @param {string} link the address of the feed, and behind ``#`` the one of the sound
 */
export async function playLink({ host, player }, link) {
  const [feed, sound = ''] = link.split('#');
  const given = { feed, sound: decodeURIComponent(sound) };
  let found = await host.api('episode/find', given);
  if (!found.show) {
    if (!await host.ask({ title: t('Follow this podcast?'), text: t`Tunes plays episodes of podcasts that you follow. Veil then asks ${new URL(feed).hostname} for the list of episodes.`, confirm: t('Follow') })) return;
    await host.api('show/follow', { address: feed });
    found = await host.api('episode/find', given);
  }
  if (!found.episode) { host.toast(t('This episode is not in the podcast any more.'), { problem: true }); host.go(found.show ? `podcasts/${found.show}` : 'podcasts'); return; }
  void player.playEpisode(found.episode);
  host.go('now');
}

/** What an episode is about. @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createEpisode(kit) {
  const { host, player } = kit;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill tn-page' });
  let id = 0;
  const begin = async () => {
    /** @type {Episode} */
    const episode = (await host.api(`episode/${id}`)).episode;
    /** @param {number} [at] */
    const play = at => { void player.playEpisode(episode, at); host.go('now'); };
    const chapters = h('div');
    fill(element, h('header', { class: 'tn-head' }, pictureOf(kit, showPicture(host, episode, true), 'podcast'), h('div', { class: 'stack stack-tight' }, h('h2', {}, episode.title), h('p', { class: 'soft' }, [episode.show_title, day(episode.published), episode.seconds > 0 && clock(episode.seconds)].filter(Boolean).join(' · ')),
      h('div', { class: 'row' }, button({ label: episode.position ? t`Continue at ${clock(episode.position)}` : t('Play'), icon: 'play', kind: 'primary', first: true, onClick: () => play() }), !episode.loaded && button({ label: t('Download'), icon: 'download', onClick: () => { void loadEpisode(kit, episode); } }),
        button({ label: t('More'), about: episode.title, icon: 'ellipsis', iconOnly: true, onClick: () => { void episodeMenu(kit, episode, () => { void host.attempt(begin); }); } })))),
    chapters, episode.about && h('p', { class: 'tn-words' }, episode.about), episode.link && h('p', {}, h('a', { href: episode.link, target: '_blank', rel: 'noopener noreferrer' }, t('Web page of this episode'))));
    const found = (await host.api(`episode/chapters/${id}`).catch(() => ({ chapters: [] }))).chapters;
    if (found.length) fill(chapters, h('h3', {}, t('Chapters')), chapterList(kit, found, at => play(at)));
  };
  return { element, load: async ([, second = '']) => { id = Number(second) || 0; host.showLoading(element); await begin(); }, changed: () => { void host.attempt(begin); } };
}

/** @param {import('./parts.js').Kit} kit @param {{ at: number, title: string }[]} chapters @param {(at: number) => void} go */
export function chapterList({ host: { h } }, chapters, go) {
  return h('ol', { class: 'tn-chapters' }, chapters.map(({ at, title }) => h('li', {}, h('button', { type: 'button', class: 'folder', data: { at: String(at) }, on: { click: () => go(at) } }, h('span', { class: 'soft tn-time' }, clock(at)), h('span', { class: 'grow any-name' }, title || t('Chapter'))))));
}
