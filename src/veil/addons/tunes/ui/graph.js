/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The equalizer, and the moving picture of the sound. It is only made when somebody uses one of them: without it, the
// browser plays the sound directly, which phones also do while they are locked.

import { t } from '../../kit/i18n.js';

const TONES = [60, 230, 910, 3600, 14000];

/** What each preset adds to the five tones, in decibels. @type {Record<string, { label: string, help: string, gains: number[] }>} */
export const PRESETS = {
  flat: { label: t('As recorded'), help: t('Changes nothing.'), gains: [0, 0, 0, 0, 0] },
  bass: { label: t('More bass'), help: t('For small speakers.'), gains: [6, 4, 0, 0, 0] },
  bright: { label: t('Brighter'), help: t('Clearer cymbals and voices.'), gains: [0, 0, 0, 3, 5] },
  warm: { label: t('Warmer'), help: t('Softer high tones.'), gains: [2, 3, 0, -2, -4] },
  voice: { label: t('Voices'), help: t('For podcasts and audio books.'), gains: [-6, -1, 3, 4, 0] },
  lively: { label: t('Lively'), help: t('More bass and more high tones.'), gains: [5, 2, -1, 2, 5] },
  night: { label: t('Quiet evening'), help: t('Less bass for the neighbours.'), gains: [-9, -4, 1, 1, -2] },
};

/** @param {HTMLAudioElement[]} sounds */
export function createGraph(sounds) {
  const context = new AudioContext();
  const filters = TONES.map((tone, index) => new BiquadFilterNode(context, { type: index === 0 ? 'lowshelf' : index === TONES.length - 1 ? 'highshelf' : 'peaking', frequency: tone, Q: 0.9 }));
  const room = new GainNode(context); // Louder tones need room, or they crackle.
  const analyser = new AnalyserNode(context, { fftSize: 256, smoothingTimeConstant: 0.8 });
  for (const sound of sounds) context.createMediaElementSource(sound).connect(room);
  [room, ...filters, analyser].reduce((from, to) => { from.connect(to); return to; });
  analyser.connect(context.destination);
  const levels = new Uint8Array(analyser.frequencyBinCount);
  return {
    /** @param {string} preset */
    tune: preset => {
      const { gains } = PRESETS[preset] || PRESETS.flat;
      filters.forEach((filter, index) => filter.gain.setTargetAtTime(gains[index], context.currentTime, 0.05));
      room.gain.setTargetAtTime(10 ** (-Math.max(0, ...gains) / 20), context.currentTime, 0.05);
    },
    /** How loud the tones are now, from low to high, from 0 to 255. */
    levels: () => { analyser.getByteFrequencyData(levels); return levels; },
    /** A silent computer needs no processor. @param {boolean} on */
    run: on => { void (on ? context.resume() : context.suspend()).catch(() => {}); },
    close: () => { void context.close().catch(() => {}); },
  };
}
/** @typedef {ReturnType<typeof createGraph>} Graph */
