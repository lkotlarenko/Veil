/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plays the queue. Two sounds take turns, so that the next song is ready before the present one ends.

import { t } from '../../kit/i18n.js';
import { PRESETS, createGraph } from './graph.js';
import { showPicture } from './parts.js';
import { createQueue } from './queue.js';

const KEY = 'veil.tunes.player';
const READY = 20; // Seconds before the end at which the next song is loaded.
const NOTE = 15; // Seconds after which the place in an episode is written down.
const STEP = 50; // Milliseconds between two steps of a fade.
const FALL = 6; // Seconds in which the sleep timer makes it quiet.
const AGAIN = 3; // Seconds after which "back" starts the same song again.
const TRIES = 3; // So many songs in a row may fail before it stops.
export const SPEEDS = [0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.25, 2.5];

/**
 * @typedef {{ key: string, kind: 'song' | 'episode', id: number, title: string, artist: string, album: string, seconds: number, art: string, large: string, song?: import('./parts.js').Song, episode?: import('./parts.js').Episode }} Track
 * @typedef {'track' | 'state' | 'time' | 'queue' | 'sound'} News
 * @typedef {{ audio: HTMLAudioElement, entry: import('./queue.js').Entry | null, level: number }} Deck
 */

/** A very short silence. Some browsers only allow sound that begins with a press of a button. */
const silence = () => {
  const data = new Uint8Array(44 + 80).fill(128, 44);
  const view = new DataView(data.buffer);
  /** @type {[number, string][]} */ ([[0, 'RIFF'], [8, 'WAVEfmt '], [36, 'data']]).forEach(([at, text]) => [...text].forEach((letter, index) => view.setUint8(at + index, letter.charCodeAt(0))));
  view.setUint32(4, data.length - 8, true); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, 8000, true); view.setUint32(28, 8000, true); view.setUint16(32, 1, true); view.setUint16(34, 8, true); view.setUint32(40, 80, true);
  return URL.createObjectURL(new Blob([data], { type: 'audio/wav' }));
};

/** @param {import('./parts.js').Host} host */
export function createPlayer(host) {
  const queue = createQueue();
  /** @type {Deck[]} */
  const decks = [0, 1].map(() => ({ audio: new Audio(), entry: null, level: 1 }));
  let active = 0;
  /** @type {Map<string, Track>} */
  const known = new Map();
  /** @type {Set<(news: News) => void>} */
  const listeners = new Set();
  const choice = { volume: 1, fade: 0, speed: 1, preset: 'flat', waves: matchMedia('(hover: hover)').matches };
  /** @type {import('./graph.js').Graph | null} */
  let graph = null;
  let wanted = false; // Somebody wants to hear something.
  let resume = 0; // Where the first song goes on after a new start of the page.
  let unlocked = false;
  let failed = 0;
  let heard = 0; // Seconds that somebody really listened to the present one.
  let noted = 0;
  let written = -1; // The place in an episode that Veil knows.
  let last = 0;
  let fading = 0;
  let change = 0; // The timer of a change without a gap.
  let prepared = ''; // What the other sound got ready.
  let turn = 0;
  let problem = '';
  /** @type {{ until: number, end: boolean, timer: number, quiet: number } | null} */
  let sleep = null;

  const deck = () => decks[active];
  const tell = (/** @type {News} */ news) => { for (const listener of [...listeners]) listener(news); };
  const current = () => { const entry = queue.now(); return entry ? known.get(entry.key) : undefined; };
  const place = () => (deck().entry === queue.now() ? deck().audio.currentTime : resume);
  const length = () => { const own = deck().audio.duration; return deck().entry === queue.now() && Number.isFinite(own) && own > 0 ? own : current()?.seconds || 0; };
  const speed = () => { const track = current(); return track?.kind === 'episode' ? track.episode?.speed || 1 : choice.speed; };
  const loud = () => { for (const one of decks) one.audio.volume = Math.max(0, Math.min(1, choice.volume * one.level * (sleep?.quiet ?? 1))); };
  /** Phones decide themselves how loud it is. Then two songs at once would only be noise. */
  const canFade = (() => { const probe = new Audio(); probe.volume = 0.5; return probe.volume === 0.5; })();

  // --- Remembering ---

  const remember = () => {
    try { host.memory.setItem(KEY, JSON.stringify({ ...queue.save(), place: Math.floor(place()), ...choice })); } catch { /* A private window may refuse. */ }
  };
  /** Write down what was heard of the present one. @param {boolean} over it does not go on */
  const note = over => {
    const track = known.get(deck().entry?.key || '');
    if (!track) return;
    if (track.kind === 'episode') {
      const position = deck().audio.currentTime;
      const seconds = heard - noted;
      if (seconds < 1 && Math.abs(position - written) < 1) return;
      noted = heard;
      written = position;
      if (track.episode) track.episode.position = position;
      void host.api('episode/heard', { id: track.id, position, seconds, length: length() }).catch(() => {}); // The next time tells more.
    } else if (over && heard >= 1) void host.api('heard', { id: track.id, seconds: heard }).catch(() => {});
    if (over) heard = noted = 0;
  };

  // --- What is known about songs ---

  /** @param {import('./parts.js').Song} song @returns {Track} */
  const ofSong = song => ({ key: `s${song.id}`, kind: 'song', id: song.id, title: song.title, artist: song.artist, album: song.album, seconds: song.seconds, song,
    art: song.cover ? host.url(`cover/${song.id}`, { v: String(song.version) }) : '', large: song.cover ? host.url(`cover/${song.id}`, { size: 'large', v: String(song.version) }) : '' });
  /** @param {import('./parts.js').Episode} episode @returns {Track} */
  const ofEpisode = episode => ({ key: `e${episode.id}`, kind: 'episode', id: episode.id, title: episode.title, artist: episode.show_title, album: '', seconds: episode.seconds, episode,
    art: showPicture(host, episode), large: showPicture(host, episode, true) });
  /** Ask for what is not known yet, and leave out what is not there any more. */
  const learn = async () => {
    const missing = [...new Set(queue.entries().map(entry => entry.key).filter(key => !known.has(key)))];
    const songs = missing.filter(key => key[0] === 's').map(key => Number(key.slice(1)));
    if (songs.length) for (const song of (await host.api('describe', { ids: songs })).songs) if (!song.away) known.set(`s${song.id}`, ofSong(song));
    for (const key of missing.filter(name => name[0] === 'e')) {
      try { known.set(key, ofEpisode((await host.api(`episode/${key.slice(1)}`)).episode)); } catch { /* It is gone. */ }
    }
    queue.keep(entry => known.has(entry.key));
    if (!current()) queue.clear();
    for (const key of [...known.keys()]) if (known.size > 2 * queue.entries().length + 50 && !queue.entries().some(entry => entry.key === key)) known.delete(key);
  };

  // --- Playing ---

  const unlock = () => {
    if (unlocked) return;
    unlocked = true;
    const quiet = silence();
    void Promise.all(decks.map(one => { one.audio.src = quiet; return one.audio.play().catch(() => {}); })).then(() => URL.revokeObjectURL(quiet));
  };
  const stopFade = () => {
    clearInterval(fading);
    clearTimeout(change);
    fading = change = 0;
    const other = decks[1 - active];
    if (!other.audio.paused) other.audio.pause();
    for (const one of decks) one.level = 1;
    loud();
  };
  /** @param {Deck} one @param {import('./queue.js').Entry} entry */
  const load = (one, entry) => {
    const track = known.get(entry.key);
    if (!track) return;
    one.entry = entry;
    one.audio.preload = 'auto';
    one.audio.src = host.url(track.kind === 'song' ? `song/${track.id}` : `episode/sound/${track.id}`);
    const rate = track.kind === 'episode' ? track.episode?.speed || 1 : choice.speed;
    one.audio.defaultPlaybackRate = one.audio.playbackRate = rate;
  };
  const sound = async () => {
    if (graph) { graph.run(true); return; }
    if (choice.preset === 'flat') return;
    graph = createGraph(decks.map(one => one.audio));
    graph.tune(choice.preset);
  };
  const play = async () => {
    if (!queue.now()) return;
    wanted = true;
    const mine = turn += 1;
    void sound();
    const one = deck();
    if (one.entry !== queue.now()) {
      load(one, /** @type {import('./queue.js').Entry} */ (queue.now()));
      const track = current();
      const at = resume || (track?.kind === 'episode' && !track.episode?.done ? track.episode?.position || 0 : 0);
      resume = 0;
      if (at) one.audio.currentTime = at;
      last = at;
    }
    loud();
    tell('state');
    try { await one.audio.play(); } catch (error) {
      if (mine !== turn || !wanted) return;
      if (/** @type {Error} */ (error).name === 'NotAllowedError') { wanted = false; tell('state'); }
    }
  };
  const pause = () => {
    wanted = false;
    turn += 1;
    stopFade();
    deck().audio.pause();
    note(false);
    remember();
    graph?.run(false);
    announce();
    tell('state');
  };
  /** Play another entry of the queue. @param {number} index @param {boolean} [go] */
  const jump = async (index, go = true) => {
    note(true);
    stopFade();
    const other = decks[1 - active];
    deck().audio.pause();
    queue.go(index);
    problem = '';
    resume = 0;
    if (other.entry && other.entry === queue.now() && deck().entry !== other.entry) { active = 1 - active; deck().audio.currentTime = 0; } else deck().entry = null;
    prepared = '';
    last = 0;
    announce();
    tell('track');
    remember();
    if (go) await play(); else { wanted = false; tell('state'); }
  };
  /** The next one takes over while this one ends. @param {number} index @param {number} seconds */
  const takeOver = (index, seconds) => {
    const from = deck();
    note(true);
    queue.go(index);
    active = 1 - active;
    const to = deck();
    last = to.audio.currentTime;
    prepared = '';
    to.level = seconds ? 0 : 1;
    loud();
    to.audio.play().catch(() => {});
    if (seconds) {
      const started = performance.now();
      fading = window.setInterval(() => {
        const part = Math.min(1, (performance.now() - started) / (seconds * 1000));
        to.level = Math.sin(part * Math.PI / 2);
        from.level = Math.cos(part * Math.PI / 2);
        loud();
        if (part === 1) stopFade();
      }, STEP);
    }
    announce();
    tell('track');
    tell('state');
    remember();
  };
  const stop = () => { note(true); wanted = false; deck().audio.pause(); deck().audio.currentTime = 0; last = 0; graph?.run(false); remember(); announce(); tell('state'); tell('time'); };
  const over = () => {
    if (sleep?.end) { setSleep(0); const next = queue.following(true); if (next < 0) stop(); else void jump(next, false); return; }
    const next = queue.following(true);
    if (next < 0) stop(); else void jump(next);
  };
  /** Songs of an album that follow each other belong together. @param {Track | undefined} a @param {Track | undefined} b */
  const together = (a, b) => !!a?.song?.album_id && a.song.album_id === b?.song?.album_id && b.song.track === a.song.track + 1;

  const tick = () => {
    const one = deck();
    const now = one.audio.currentTime;
    const rate = one.audio.playbackRate || 1;
    if (now > last && now - last < 5 * rate) heard += (now - last) / rate;
    last = now;
    tell('time');
    const track = current();
    if (!track) return;
    if (track.kind === 'episode' && heard - noted >= NOTE) { note(false); remember(); }
    const left = (one.audio.duration - now) / rate;
    if (!Number.isFinite(left) || one.audio.paused || fading || change || sleep?.end) return;
    const next = queue.following(true);
    if (next < 0) return;
    const entry = queue.entries()[next];
    const following = known.get(entry.key);
    const other = decks[1 - active];
    const mark = `${entry.uid} after ${one.entry?.uid}`;
    if (left < READY + choice.fade && prepared !== mark && other.audio.paused) { load(other, entry); prepared = mark; }
    if (prepared !== mark || track.kind !== 'song' || following?.kind !== 'song' || other.audio.readyState < 3) return;
    const fade = canFade && !together(track, following) ? Math.min(choice.fade, one.audio.duration / 3) : 0;
    if (fade ? left <= fade : left < 0.5) change = window.setTimeout(() => { change = 0; if (wanted && deck() === one) takeOver(next, fade); }, fade ? 0 : Math.max(0, left * 1000 - 30));
  };

  for (const one of decks) {
    const mine = (/** @type {() => void} */ run) => () => { if (deck() === one && one.entry) run(); };
    one.audio.addEventListener('timeupdate', mine(tick));
    one.audio.addEventListener('ended', mine(() => { if (!change) over(); }));
    one.audio.addEventListener('playing', mine(() => { failed = 0; problem = ''; tell('state'); announce(); }));
    one.audio.addEventListener('waiting', mine(() => tell('state')));
    one.audio.addEventListener('durationchange', mine(() => { tell('time'); announce(); }));
    // Another program, or a call, may stop the sound.
    one.audio.addEventListener('pause', mine(() => { if (wanted && one.audio.paused && !one.audio.ended && !one.audio.error) pause(); }));
    one.audio.addEventListener('error', mine(() => {
      if (!wanted) return;
      const track = current();
      failed += 1;
      problem = t`“${track?.title || ''}” could not be played.`;
      host.toast(problem, { problem: true });
      const next = queue.following(false);
      if (failed < TRIES && track?.kind === 'song' && next > queue.index()) void jump(next); else { wanted = false; tell('state'); }
    }));
  }

  // --- The sleep timer ---

  const fallAsleep = () => {
    if (!sleep) return;
    sleep.timer = window.setInterval(() => {
      if (!sleep) return;
      sleep.quiet -= STEP / 1000 / FALL;
      if (sleep.quiet <= 0) { pause(); setSleep(0); } else loud();
    }, STEP);
  };
  /** Stop after so many minutes, or with -1 at the end of this song. 0 means never. @param {number} minutes */
  const setSleep = minutes => {
    if (sleep) { clearTimeout(sleep.timer); clearInterval(sleep.timer); }
    sleep = minutes ? { until: minutes > 0 ? Date.now() + minutes * 60_000 : 0, end: minutes < 0, timer: minutes > 0 ? window.setTimeout(fallAsleep, minutes * 60_000) : 0, quiet: 1 } : null;
    if (sleep?.end) clearTimeout(change);
    loud();
    tell('sound');
  };

  // --- Keyboards, headphones and lock screens ---

  const session = navigator.mediaSession;
  const announce = () => {
    const track = current();
    if (!session) return;
    if (!track) { session.metadata = null; session.playbackState = 'none'; return; }
    if (session.metadata?.title !== track.title || session.metadata.artist !== track.artist) session.metadata = new MediaMetadata({ title: track.title, artist: track.artist, album: track.album, artwork: track.large ? [{ src: track.large, sizes: '800x800', type: 'image/webp' }] : [] });
    session.playbackState = wanted ? 'playing' : 'paused';
    try { if (length() > 0) session.setPositionState({ duration: length(), position: Math.min(length(), place()), playbackRate: speed() }); } catch { /* An older browser. */ }
  };
  /** @param {number} seconds */
  const seek = seconds => {
    const to = Math.max(0, Math.min(length() || seconds, seconds));
    stopFade();
    if (deck().entry === queue.now()) deck().audio.currentTime = last = to; else resume = to;
    announce();
    tell('time');
  };
  const previous = () => { if (place() > AGAIN || queue.index() <= 0) seek(0); else void jump(queue.index() - 1, wanted); };
  const next = () => { const to = queue.following(false); if (to >= 0) void jump(to, wanted); };
  /** @type {[MediaSessionAction, MediaSessionActionHandler][]} */
  const keys = [['play', () => { void play(); }], ['pause', pause], ['previoustrack', previous], ['nexttrack', next], ['seekto', event => { if (event.seekTime !== undefined) seek(event.seekTime); }],
    ['seekbackward', event => seek(place() - (event.seekOffset || 15))], ['seekforward', event => seek(place() + (event.seekOffset || 30))]];
  const listen = (/** @type {boolean} */ on) => { for (const [name, handler] of keys) try { session?.setActionHandler(name, on ? handler : null); } catch { /* An older browser. */ } };

  // --- Starting and ending ---

  try {
    const saved = JSON.parse(host.memory.getItem(KEY) || '{}');
    queue.restore(saved);
    resume = Math.max(0, Number(saved.place) || 0);
    for (const name of /** @type {const} */ (['volume', 'fade', 'speed'])) if (typeof saved[name] === 'number' && saved[name] >= 0 && saved[name] <= 12) choice[name] = saved[name];
    choice.volume = Math.min(1, choice.volume);
    choice.speed = SPEEDS.includes(choice.speed) ? choice.speed : 1;
    if (Object.hasOwn(PRESETS, saved.preset)) choice.preset = saved.preset;
    if (typeof saved.waves === 'boolean') choice.waves = saved.waves;
  } catch { /* Start with an empty queue. */ }
  loud();
  listen(true);
  addEventListener('pagehide', () => { note(false); remember(); }, { signal: host.signal });
  host.signal.addEventListener('abort', () => {
    note(true);
    if (sleep) { clearTimeout(sleep.timer); clearInterval(sleep.timer); }
    wanted = false;
    stopFade();
    listeners.clear();
    listen(false);
    if (session) { session.metadata = null; session.playbackState = 'none'; }
    for (const one of decks) { one.entry = null; one.audio.pause(); one.audio.removeAttribute('src'); one.audio.load(); }
    graph?.close();
  });

  /** @param {string[]} keysToPlay @param {number} start @param {{ mix?: boolean }} [options] */
  const playAll = async (keysToPlay, start, { mix } = {}) => {
    if (!keysToPlay.length) return;
    unlock();
    note(true);
    stopFade();
    deck().audio.pause();
    for (const one of decks) one.entry = null;
    queue.set(keysToPlay, start, mix);
    resume = heard = noted = 0;
    failed = 0;
    await learn();
    if (!queue.now()) { host.toast(t('These songs are no longer available, or their drive is not connected.'), { problem: true }); tell('track'); tell('state'); return; }
    announce();
    tell('track');
    tell('queue');
    remember();
    await play();
  };

  return {
    queue, choice, current, place, length, speed, canFade, remember,
    /** What is known about an entry. @param {string} key */
    track: key => known.get(key),
    /** Whether something plays, or would if it was loaded. */
    playing: () => wanted,
    waiting: () => wanted && deck().audio.readyState < 3,
    problem: () => problem,
    /** Hear about changes. Return what ends that. @param {(news: News) => void} listener */
    on: listener => { listeners.add(listener); return () => { listeners.delete(listener); }; },
    /** What the queue remembered from the last time. */
    begin: async () => { if (!queue.now()) return; await learn(); announce(); tell('track'); tell('state'); },
    /** Remember what a list knows already. @param {import('./parts.js').Song[]} songs */
    know: songs => { for (const song of songs) known.set(`s${song.id}`, ofSong(song)); },
    /** @param {number[]} ids @param {number} [start] @param {{ mix?: boolean }} [options] */
    playSongs: (ids, start = 0, options = {}) => playAll(ids.map(id => `s${id}`), start, options),
    /** @param {import('./parts.js').Episode} episode @param {number} [at] */
    playEpisode: async (episode, at) => {
      known.set(`e${episode.id}`, ofEpisode(episode));
      if (current()?.key === `e${episode.id}`) { if (at !== undefined) seek(at); unlock(); await play(); return; }
      if (at !== undefined) episode.position = at;
      await playAll([`e${episode.id}`], 0, { mix: false });
    },
    /** @param {string[]} keysToAdd @param {boolean} soon */
    add: async (keysToAdd, soon) => {
      const empty = !queue.now();
      const added = queue.add(keysToAdd, soon);
      await learn();
      tell(empty ? 'track' : 'queue');
      tell('state');
      remember();
      return added;
    },
    toggle: () => { if (wanted) pause(); else { unlock(); void play(); } },
    play: () => { unlock(); return play(); },
    pause, next, previous, seek, jump,
    /** @param {number} seconds */
    skip: seconds => seek(place() + seconds),
    /** @param {(items: import('./queue.js').Entry[]) => import('./queue.js').Entry[]} work */
    arrange: work => { queue.later(work(queue.entries().slice(queue.index() + 1))); tell('queue'); remember(); },
    empty: () => { pause(); note(true); for (const one of decks) one.entry = null; queue.clear(); announce(); tell('track'); remember(); },
    /** @param {boolean} on */
    setShuffle: on => { queue.setShuffle(on); tell('queue'); tell('state'); remember(); },
    /** @param {import('./queue.js').Repeat} to */
    setRepeat: to => { queue.setRepeat(to); tell('state'); remember(); },
    /** @param {number} volume */
    setVolume: volume => { choice.volume = volume; loud(); tell('sound'); remember(); },
    /** @param {number} seconds */
    setFade: seconds => { choice.fade = seconds; remember(); },
    /** @param {number} rate */
    setSpeed: rate => {
      const track = current();
      if (track?.kind === 'episode' && track.episode) {
        const { show } = track.episode;
        for (const other of known.values()) if (other.episode?.show === show) other.episode.speed = rate;
        void host.attempt(() => host.api('show/speed', { id: show, speed: rate }));
      } else choice.speed = rate;
      deck().audio.playbackRate = deck().audio.defaultPlaybackRate = speed();
      const other = decks[1 - active];
      if (other.audio.paused) { other.entry = null; prepared = ''; }
      announce();
      tell('sound');
      remember();
    },
    /** @param {string} preset */
    setPreset: preset => { choice.preset = preset; if (graph) graph.tune(preset); else if (wanted) void sound(); tell('sound'); remember(); },
    /** @param {boolean} on */
    setWaves: on => { choice.waves = on; tell('sound'); remember(); },
    sleeping: () => sleep, setSleep,
    /** The loudness of the tones, for a moving picture. Null if there is none. */
    levels: () => {
      if (!wanted || !choice.waves) return null;
      if (!graph) { graph = createGraph(decks.map(one => one.audio)); graph.tune(choice.preset); graph.run(true); }
      return graph.levels();
    },
    /** A song got or lost its heart. @param {number} id @param {boolean} loved */
    loved: (id, loved) => { const song = known.get(`s${id}`)?.song; if (song) song.loved = loved; tell('state'); },
  };
}
/** @typedef {ReturnType<typeof createPlayer>} Player */
