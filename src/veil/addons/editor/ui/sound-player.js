/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plays an edited sound from its parts. Nothing is made for this: the browser plays the original, jumps
// over what was cut out, and does what it can by itself. Only noise and loudness need Veil, see sound.js.

import { timeOf, totalOf } from './cuts.js';
import { BANDS, PLAIN } from './sound-look.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Spot} Spot
 * @typedef {import('./sound-look.js').Look} Look
 */

/** The end of a part is found a little early, so that nothing behind it is heard. */
const EARLY = 0.02;
/** The same as in sounds.py. */
const WIDTH = 1.1;
const SMOOTH = 0.02;

/**
 * ``moved`` learns where the player is, ``played`` whether it plays, ``unknown`` that the browser cannot play this.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ moved: (spot: Spot) => void, played: (on: boolean) => void, unknown: (ref: string) => void }} options
 */
export function createSoundPlayer(host, { moved, played, unknown }) {
  const audio = host.h('audio', { preload: 'auto', hidden: true });
  /** @type {Part[]} */
  let parts = [];
  /** @type {Spot} */
  let spot = { index: 0, at: 0 };
  /** @type {Look} */
  let look = PLAIN;
  let loop = false;
  let playing = false;
  let loaded = '';
  /** @type {Set<string>} */
  const strange = new Set();
  const part = () => /** @type {Part | undefined} */ (parts[spot.index]);

  // --- What the browser changes while it plays ---

  /** @type {{ context: AudioContext, source: MediaElementAudioSourceNode, steps: AudioNode[], fade: GainNode } | null} */
  let desk = null;
  let built = '';
  /** Browsers only allow this after a touch or a click. Until then, the sound is played as it is. */
  const connect = () => {
    if (desk || navigator.userActivation?.hasBeenActive === false) return;
    try {
      const context = new AudioContext();
      const source = context.createMediaElementSource(audio);
      const fade = context.createGain();
      fade.connect(context.destination);
      desk = { context, source, steps: [], fade };
      built = '';
    } catch { desk = null; }
  };
  /** @param {AudioContext} context */
  const stepsFor = context => {
    /** @param {BiquadFilterType} type @param {number} frequency @param {number} [width] @param {number} [gain] */
    const filter = (type, frequency, width = Math.SQRT1_2, gain = 0) => new BiquadFilterNode(context, { type, frequency: Math.min(frequency, context.sampleRate / 2), Q: width, gain });
    /** @type {AudioNode[]} */
    const steps = [];
    if (look.low) steps.push(filter('highpass', look.low, 0), filter('highpass', look.low, 0));
    if (look.hum) for (const times of [1, 2, 3, 4]) steps.push(filter('notch', look.hum * times, 12));
    if (look.high) steps.push(filter('lowpass', look.high, 0), filter('lowpass', look.high, 0));
    BANDS.forEach((band, index) => { if (look.bands[index]) steps.push(filter('peaking', band, WIDTH, look.bands[index])); });
    if (look.mono) steps.push(new GainNode(context, { channelCount: 1, channelCountMode: 'explicit', channelInterpretation: 'speakers' }));
    if (look.gain) steps.push(new GainNode(context, { gain: 10 ** (look.gain / 20) }));
    if (look.gain > 0 || look.bands.some(gain => gain > 0)) steps.push(new DynamicsCompressorNode(context, { threshold: -1, knee: 0, ratio: 20, attack: 0.002, release: 0.05 }));
    return steps;
  };
  const build = () => {
    audio.preservesPitch = !look.tape;
    audio.defaultPlaybackRate = look.speed;
    audio.playbackRate = look.speed;
    if (!desk) return;
    const { speed: _speed, tape: _tape, fade_in: _in, fade_out: _out, ...rest } = look;
    const wanted = JSON.stringify(rest);
    if (wanted === built) return;
    built = wanted;
    for (const node of [desk.source, ...desk.steps]) node.disconnect();
    desk.steps = stepsFor(desk.context);
    /** @type {AudioNode} */
    let last = desk.source;
    for (const node of [...desk.steps, desk.fade]) { last.connect(node); last = node; }
  };
  const fade = () => {
    if (!desk) return;
    const now = timeOf(parts, spot) / look.speed;
    const rest = totalOf(parts) / look.speed - now;
    const strong = Math.min(1, look.fade_in ? now / look.fade_in : 1, look.fade_out ? rest / look.fade_out : 1);
    desk.fade.gain.setTargetAtTime(Math.max(0, strong), desk.context.currentTime, SMOOTH);
  };

  // --- Playing ---

  const seek = () => { if (audio.readyState > 0 && Math.abs(audio.currentTime - spot.at) > 0.001) audio.currentTime = spot.at; };
  const load = () => {
    const now = part();
    if (!now || strange.has(now.ref) || loaded === now.ref) return;
    loaded = now.ref;
    audio.src = host.url('sounds/media', { file: now.ref });
  };
  const pause = () => {
    if (!playing) return;
    playing = false;
    audio.pause();
    played(false);
  };
  const start = async () => {
    audio.muted = false;
    try { await desk?.context.resume(); await audio.play(); } catch (error) {
      if (!(error instanceof DOMException) || error.name !== 'NotAllowedError') return; // It was only interrupted.
      if (!playing || audio.error) return;
      audio.muted = true;
      try { await audio.play(); host.toast('Your browser plays without sound until you touch or click the page once.'); } catch { pause(); }
    }
  };
  /** @param {Spot} next */
  const jump = next => {
    const other = parts[next.index].ref !== loaded;
    spot = next;
    if (other) { load(); if (strange.has(parts[next.index].ref)) { pause(); unknown(parts[next.index].ref); return; } void start(); } else seek();
  };
  const step = () => {
    const now = part();
    if (!playing || !now) return;
    if (!audio.seeking && audio.readyState > 1 && loaded === now.ref) {
      if (audio.currentTime >= now.to - EARLY || audio.ended) {
        const next = parts[spot.index + 1];
        if (loop) { jump({ index: spot.index, at: now.from }); if (audio.paused) void start(); } else if (!next) { spot = { index: spot.index, at: now.to }; pause(); } else if (next.ref === now.ref && Math.abs(next.from - now.to) < 0.001 && !audio.ended) spot = { index: spot.index + 1, at: next.from };
        else { const paused = audio.paused; jump({ index: spot.index + 1, at: next.from }); if (paused && playing) void start(); }
      } else spot = { index: spot.index, at: audio.currentTime };
      fade();
      moved(spot);
    }
    if (playing) requestAnimationFrame(step);
  };
  const play = () => {
    const now = part();
    if (!now || playing) return;
    if (strange.has(now.ref)) { unknown(now.ref); return; }
    if (spot.at >= now.to - 0.05 && spot.index === parts.length - 1 && !loop) spot = { index: 0, at: parts[0].from };
    else if (spot.at < now.from || spot.at >= now.to - 0.05) spot = { index: spot.index, at: now.from };
    playing = true;
    played(true);
    connect();
    build();
    load();
    seek();
    fade();
    void start();
    requestAnimationFrame(step);
  };

  audio.addEventListener('loadedmetadata', () => { build(); seek(); if (playing) void start(); });
  audio.addEventListener('error', () => {
    if (!loaded) return; // The page let go of it.
    const ref = loaded;
    strange.add(ref);
    loaded = '';
    audio.removeAttribute('src');
    if (playing) { pause(); unknown(ref); }
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });

  return {
    element: audio, play, pause,
    playing: () => playing,
    /** @param {boolean} on */
    setLoop: on => { loop = on; },
    /** @param {Part[]} next @param {Spot} at @param {Look} how */
    show: (next, at, how) => {
      parts = next;
      look = how;
      build();
      if (playing) { spot = { index: at.index, at: spot.at }; fade(); return; }
      spot = at;
      load();
      seek();
    },
    /** Let go of the sound, so that nothing is loaded any more. */
    close: () => { pause(); loaded = ''; audio.removeAttribute('src'); audio.load(); void desk?.context.suspend(); },
  };
}
