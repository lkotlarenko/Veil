/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The big player: the cover with its light, the words, what comes next, and how it sounds.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { PRESETS } from './graph.js';
import { clock, heart, pictureOf, songMenu } from './parts.js';
import { SPEEDS } from './player.js';
import { chapterList } from './podcasts.js';

const SHOWN = 200; // Rows of the queue. More comes as soon as these were played.
const BARS = 28;
const BEAT = 40; // Milliseconds between two pictures of the sound.
const JUMP = 5; // Seconds of one press of a direction button.

/** @typedef {import('./player.js').Track} Track */

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createNow(kit) {
  const { host, player } = kit;
  const { h, fill, icon, button } = host;
  let visible = false;
  let part = 'queue';
  let key = '';

  // --- The cover ---

  const glow = h('div', { class: 'tn-glow', 'aria-hidden': 'true' });
  const art = h('div', { class: 'tn-art' });
  const waves = h('canvas', { class: 'tn-waves', width: BARS * 8, height: 48, 'aria-hidden': 'true' });
  const title = h('h2', { class: 'tn-now-title' });
  const people = h('div', { class: 'row tn-people' });
  const marks = h('div', { class: 'row tn-people' });
  let beat = 0;
  let before = 0;
  const calm = () => document.documentElement.dataset.motion === 'less';
  const paint = (/** @type {number} */ moment) => {
    beat = 0;
    if (!visible || !player.playing() || !player.choice.waves || calm() || document.hidden) { waves.getContext('2d')?.clearRect(0, 0, waves.width, waves.height); return; }
    beat = requestAnimationFrame(paint);
    if (moment - before < BEAT) return;
    before = moment;
    const levels = player.levels();
    const sheet = waves.getContext('2d');
    if (!levels || !sheet) return;
    sheet.clearRect(0, 0, waves.width, waves.height);
    sheet.fillStyle = getComputedStyle(waves).color;
    for (let bar = 0; bar < BARS; bar += 1) {
      // Low tones are few, high ones many: each bar covers a little more than the one before.
      const from = Math.floor((levels.length * 0.7) * (bar / BARS) ** 1.7);
      const to = Math.max(from + 1, Math.floor((levels.length * 0.7) * ((bar + 1) / BARS) ** 1.7));
      let sum = 0;
      for (let at = from; at < to; at += 1) sum += levels[at];
      const tall = Math.max(2, sum / (to - from) / 255 * waves.height);
      sheet.fillRect(bar * 8 + 1, waves.height - tall, 6, tall);
    }
  };
  const move = () => { waves.hidden = calm() || !player.choice.waves; if (!beat) beat = requestAnimationFrame(paint); };
  document.addEventListener('visibilitychange', () => { if (!document.hidden && visible) move(); }, { signal: host.signal });

  // --- The place in the song ---

  const place = h('input', { type: 'range', class: 'range', min: 0, max: 1, step: 0.1, value: 0, 'aria-label': t('Position') });
  const [at, all] = [h('span', { class: 'tn-time' }), h('span', { class: 'tn-time' })];
  let moving = false;
  const time = () => {
    const [now, length] = [moving ? Number(place.value) : player.place(), player.length()];
    place.max = String(Math.max(1, length));
    if (!moving) place.value = String(now);
    place.setAttribute('aria-valuetext', t`${clock(now)} of ${clock(length)}`);
    fill(at, clock(now));
    fill(all, clock(length));
    follow(now);
  };
  place.addEventListener('input', () => { moving = true; time(); });
  place.addEventListener('change', () => { moving = false; player.seek(Number(place.value)); });
  host.onAction(place, ({ action }) => {
    if (action === 'confirm') { player.toggle(); return true; }
    const step = action === 'left' ? -JUMP : action === 'right' ? JUMP : 0;
    if (!step) return false;
    player.skip(step);
    return true;
  });

  // --- Buttons ---

  const play = h('button', { type: 'button', class: 'button icon-only primary tn-play', data: { first: '' }, on: { click: () => player.toggle() } });
  const shuffle = button({ label: t('Shuffle'), icon: 'shuffle', iconOnly: true, kind: 'quiet', pressed: false, onClick: () => player.setShuffle(!player.queue.shuffle()) });
  const repeat = h('button', { type: 'button', class: 'button quiet icon-only', on: { click: () => player.setRepeat(player.queue.repeat() === 'off' ? 'all' : player.queue.repeat() === 'all' ? 'one' : 'off') } });
  const back = button({ label: t('15 seconds back'), icon: 'rotate-ccw', iconOnly: true, kind: 'quiet', onClick: () => player.skip(-15) });
  const ahead = button({ label: t('30 seconds ahead'), icon: 'rotate-cw', iconOnly: true, kind: 'quiet', onClick: () => player.skip(30) });
  const sleep = button({ label: t('Sleep timer'), icon: 'moon', onClick: async () => {
    const now = player.sleeping();
    const minutes = await host.choose(t('Stop the music'), [...(now ? [{ value: 0, label: t('Switch the sleep timer off'), icon: 'x' }] : []), ...[15, 30, 45, 60, 90].map(value => ({ value, label: t`In ${value} minutes`, icon: 'moon' })), { value: -1, label: player.current()?.kind === 'episode' ? t('At the end of this episode') : t('At the end of this song'), icon: 'circle-stop' }]);
    if (minutes !== undefined) player.setSleep(minutes);
  } });
  const speed = button({ label: t('Speed'), icon: 'gauge', onClick: async () => {
    const chosen = await host.choose(t('Speed'), SPEEDS.map(value => ({ value, label: value === 1 ? t('Normal') : `${value.toLocaleString(LOCALE)}×` })), player.speed());
    if (chosen !== undefined) player.setSpeed(chosen);
  } });
  const state = () => {
    const on = player.playing();
    fill(play, icon(on ? 'pause' : 'play'));
    play.title = on ? t('Pause') : t('Play');
    play.setAttribute('aria-label', play.title);
    shuffle.setAttribute('aria-pressed', String(player.queue.shuffle()));
    const again = player.queue.repeat();
    fill(repeat, icon(again === 'one' ? 'repeat-1' : 'repeat'));
    repeat.title = again === 'one' ? t('Repeat this song') : again === 'all' ? t('Repeat everything') : t('Repeat nothing');
    repeat.setAttribute('aria-label', repeat.title);
    repeat.setAttribute('aria-pressed', String(again !== 'off'));
    const song = player.current()?.song;
    marks.querySelector('.tn-heart')?.setAttribute('aria-pressed', String(!!song?.loved));
    if (on) move();
  };
  const sounds = () => {
    const now = player.sleeping();
    fill(sleep, icon('moon'), !now ? t('Sleep timer') : now.end ? t('Stops after this') : t`Until ${new Date(now.until).toLocaleTimeString(LOCALE, { timeStyle: 'short' })}`);
    sleep.setAttribute('aria-pressed', String(!!now));
    fill(speed, icon('gauge'), player.speed() === 1 ? t('Speed') : `${player.speed().toLocaleString(LOCALE)}×`);
    move();
  };

  // --- Next, words, chapters and sound ---

  /** @type {{ from: number, element: HTMLElement }[]} */
  let lines = [];
  let line = -1;
  const body = h('div', { class: 'tn-now-body' });
  /** Move the words, or the chapters, along. @param {number} now */
  const follow = now => {
    if (!lines.length) return;
    let next = -1;
    lines.forEach(({ from }, index) => { if (from <= now + 0.2) next = index; });
    if (next === line) return;
    lines[line]?.element.removeAttribute('aria-current');
    line = next;
    const element = lines[line]?.element;
    if (!element) return;
    element.setAttribute('aria-current', 'true');
    const box = element.closest('.tn-lyrics');
    // Whoever walks through the lines themselves is not pulled away.
    if (box && !box.contains(document.activeElement)) box.scrollTo({ top: element.offsetTop - box.clientHeight / 2 + element.clientHeight / 2, behavior: calm() ? 'auto' : 'smooth' });
  };
  const queueList = host.createOrder({
    label: t('What comes next'), name: (/** @type {import('./queue.js').Entry} */ entry) => tracks.get(entry.key)?.title || '',
    row: (/** @type {import('./queue.js').Entry} */ entry, index) => {
      const track = tracks.get(entry.key);
      return [h('button', { type: 'button', class: 'tn-song grow', on: { click: () => { void player.jump(player.queue.index() + 1 + index); } } }, pictureOf(kit, track?.art || '', track?.kind === 'episode' ? 'podcast' : 'music'), h('span', { class: 'tn-text' }, h('span', { class: 'tn-title' }, track?.title || ''), h('span', { class: 'soft small' }, track?.artist || ''))),
        button({ label: t('Take out of the queue'), about: track?.title, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => player.arrange(items => items.filter((_, other) => other !== index)) })];
    },
    changed: items => player.arrange(all => [...items, ...all.slice(items.length)]),
  });
  /** @type {Map<string, Track>} */
  let tracks = new Map();
  const drawQueue = () => {
    const later = player.queue.entries().slice(player.queue.index() + 1);
    tracks = new Map(later.slice(0, SHOWN).map(entry => [entry.key, /** @type {Track} */ (player.track(entry.key))]));
    // The list has just changed itself, and the focus is on one of its buttons.
    if (queueList.items().map(entry => entry.uid).join() !== later.slice(0, SHOWN).map(entry => entry.uid).join()) queueList.set(later.slice(0, SHOWN));
    fill(body, later.length ? [queueList.element, later.length > SHOWN && h('p', { class: 'soft small' }, many(later.length - SHOWN, 'One more song follows.', '{n} more songs follow.')), h('div', { class: 'row' }, button({ label: t('Empty the queue'), icon: 'trash', onClick: () => player.arrange(() => []) }))].flat()
      : h('p', { class: 'soft' }, t('Nothing comes after this. “Play next” in the menu of a song puts it here.')));
  };
  const drawWords = async () => {
    const track = player.current();
    fill(body, h('p', { class: 'soft', role: 'status' }, t('One moment…')));
    /** @type {{ lines: [number, string][], text: string } | null} */
    const found = track?.song ? await host.api(`lyrics/${track.id}`).catch(() => null) : null;
    if (player.current() !== track || part !== 'words') return;
    if (!found?.text && !found?.lines.length) { fill(body, h('p', { class: 'soft' }, t('There are no lyrics in this file. A file with the same name and the ending .lrc next to it would be shown here.'))); return; }
    if (!found.lines.length) { fill(body, h('p', { class: 'tn-words' }, found.text)); return; }
    lines = found.lines.map(([from, text]) => ({ from, element: h('button', { type: 'button', class: 'tn-lyric', on: { click: () => player.seek(from) } }, text || '♪') }));
    fill(body, h('div', { class: 'tn-lyrics', role: 'group', 'aria-label': t('Lyrics') }, lines.map(({ element }) => element)));
    line = -1;
    follow(player.place());
  };
  const drawChapters = async () => {
    const track = player.current();
    fill(body, h('p', { class: 'soft', role: 'status' }, t('One moment…')));
    const { chapters } = await host.api(`episode/chapters/${track?.id}`).catch(() => ({ chapters: [] }));
    if (player.current() !== track || part !== 'chapters') return;
    if (!chapters.length) { fill(body, h('p', { class: 'soft' }, t('This episode has no chapters.')), track?.episode?.about && h('p', { class: 'tn-words' }, track.episode.about)); return; }
    const list = chapterList(kit, chapters, from => { player.seek(from); });
    lines = [.../** @type {NodeListOf<HTMLElement>} */ (list.querySelectorAll('[data-at]'))].map(element => ({ from: Number(element.dataset.at), element }));
    fill(body, list);
    line = -1;
    follow(player.place());
  };
  const drawSound = () => {
    const { choice } = player;
    fill(body, h('div', { class: 'stack fill' },
      player.canFade && host.sliderField({ label: t('Volume'), min: 0, max: 100, value: Math.round(choice.volume * 100), usual: 100, text: value => `${value} %`, changed: value => player.setVolume(value / 100) }).element,
      host.presetCards({ label: t('Equalizer'), presets: Object.entries(PRESETS).map(([id, { label, help }]) => ({ id, name: label, help })), value: choice.preset, onChange: id => player.setPreset(id) }),
      player.canFade && host.sliderField({ label: t('Blend songs into each other'), min: 0, max: 12, value: choice.fade, usual: 0, text: value => (value ? many(value, '{n} second', '{n} seconds') : t('No, without a gap')), changed: value => player.setFade(value) }).element,
      player.canFade && h('p', { class: 'soft small' }, t('Songs of an album that follow each other are never blended.')),
      host.switchField({ label: t('Show the sound as a moving picture'), help: t('On some phones the music then stops when the screen is locked.'), checked: choice.waves, onChange: on => player.setWaves(on) }).element));
  };
  const parts = h('div', { class: 'choice', role: 'group', 'aria-label': t('More about this') });
  const draw = () => {
    const track = player.current();
    if (!track) return;
    /** @type {[string, string][]} */
    const names = [['queue', t('Up next')], track.kind === 'song' ? ['words', t('Lyrics')] : ['chapters', t('Chapters')], ['sound', t('Sound')]];
    if (!names.some(([name]) => name === part)) part = part === 'words' || part === 'chapters' ? names[1][0] : 'queue';
    fill(parts, names.map(([name, label]) => h('button', { type: 'button', 'aria-pressed': String(name === part), on: { click: () => { part = name; draw(); /** @type {HTMLElement | null} */ (parts.querySelector('[aria-pressed="true"]'))?.focus(); } } }, label)));
    lines = [];
    if (part === 'queue') drawQueue(); else if (part === 'words') void drawWords(); else if (part === 'chapters') void drawChapters(); else drawSound();
  };

  const full = h('div', { class: 'tn-now' }, glow, h('div', { class: 'tn-now-main' }, art, waves, h('div', { class: 'stack stack-tight tn-now-names' }, title, people), h('div', { class: 'tn-place' }, place, h('div', { class: 'row row-apart soft small' }, at, all)),
    h('div', { class: 'tn-controls' }, shuffle, back, button({ label: t('Previous song'), icon: 'skip-back', iconOnly: true, kind: 'quiet', onClick: () => player.previous() }), play, button({ label: t('Next song'), icon: 'skip-forward', iconOnly: true, kind: 'quiet', onClick: () => player.next() }), ahead, repeat), marks),
  h('div', { class: 'stack fill tn-now-side' }, parts, body));
  const empty = host.emptyState({ icon: 'music', title: t('Nothing plays'), text: t('Choose a song, an album or an episode first.'), action: { label: t('To the library'), run: () => host.go('songs') } });
  const element = h('div', { class: 'tn-page' });

  const track = () => {
    const now = player.current();
    fill(element, now ? full : empty);
    if (!now) { key = ''; return; }
    if (key !== now.key) {
      key = now.key;
      fill(glow, now.large && h('img', { src: now.large, alt: '', decoding: 'async', on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } }));
      fill(art, pictureOf(kit, now.large, now.kind === 'song' ? 'music' : 'podcast'));
      fill(title, now.title);
      const { song, episode } = now;
      fill(people, song ? [song.artist && button({ label: song.artist, icon: 'mic-vocal', kind: 'quiet', onClick: () => host.go(`artist/${song.artist_id}`) }), song.album && button({ label: song.album, icon: 'disc-3', kind: 'quiet', onClick: () => host.go(`album/${song.album_id}`) })]
        : [episode && button({ label: episode.show_title, icon: 'podcast', kind: 'quiet', onClick: () => host.go(`podcasts/${episode.show}`) })]);
      fill(marks, song && heart(kit, song), sleep, speed, song && button({ label: t('More'), about: song.title, icon: 'ellipsis', iconOnly: true, onClick: () => { void songMenu(kit, song); } }));
      shuffle.hidden = repeat.hidden = now.kind !== 'song';
      back.hidden = ahead.hidden = now.kind === 'song';
      if (part !== 'sound') draw();
    }
    if (!parts.childElementCount) draw();
    if (part === 'queue') drawQueue();
    time();
    state();
    sounds();
  };
  const stop = player.on(news => {
    if (!visible) return;
    if (news === 'track') track(); else if (news === 'time') time(); else if (news === 'state') state(); else if (news === 'sound') sounds(); else if (part === 'queue') drawQueue();
  });
  host.signal.addEventListener('abort', () => { stop(); visible = false; });
  return { element, load: () => { visible = true; key = ''; track(); }, hide: () => { visible = false; } };
}

