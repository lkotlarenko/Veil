/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the browser changes in a sound or a video while it plays. Only noise and loudness need Veil, see sound-try.js.

import { BANDS } from './sound-look.js';

/** @typedef {import('./sound-look.js').Look} Look */

/** The same as in cleaning.py. */
const WIDTH = 1.1;
const SMOOTH = 0.02;

/** @param {HTMLMediaElement} element @param {AbortSignal} signal ends it */
export function createDesk(element, signal) {
  /** @type {{ context: AudioContext, source: MediaElementAudioSourceNode, steps: AudioNode[], fade: GainNode } | null} */
  let desk = null;
  let built = '';

  /** @param {AudioContext} context @param {Look} look @param {number} boost */
  const stepsFor = (context, look, boost) => {
    /** @param {BiquadFilterType} type @param {number} frequency @param {number} [width] @param {number} [gain] */
    const filter = (type, frequency, width = Math.SQRT1_2, gain = 0) => new BiquadFilterNode(context, { type, frequency: Math.min(frequency, context.sampleRate / 2), Q: width, gain });
    /** @type {AudioNode[]} */
    const steps = [];
    if (boost !== 1) steps.push(new GainNode(context, { gain: boost }));
    if (look.low) steps.push(filter('highpass', look.low, 0), filter('highpass', look.low, 0));
    if (look.hum) for (const times of [1, 2, 3, 4]) steps.push(filter('notch', look.hum * times, 12));
    if (look.high) steps.push(filter('lowpass', look.high, 0), filter('lowpass', look.high, 0));
    BANDS.forEach((band, index) => { if (look.bands[index]) steps.push(filter('peaking', band, WIDTH, look.bands[index])); });
    if (look.mono) steps.push(new GainNode(context, { channelCount: 1, channelCountMode: 'explicit', channelInterpretation: 'speakers' }));
    if (look.gain) steps.push(new GainNode(context, { gain: 10 ** (look.gain / 20) }));
    if (boost > 1 || look.gain > 0 || look.bands.some(gain => gain > 0)) steps.push(new DynamicsCompressorNode(context, { threshold: -1, knee: 0, ratio: 20, attack: 0.002, release: 0.05 }));
    return steps;
  };

  return {
    /** Browsers only allow this after a touch or a click. Until then, everything is played as it is. */
    connect: () => {
      if (desk || navigator.userActivation?.hasBeenActive === false) return;
      try {
        const context = new AudioContext();
        const source = context.createMediaElementSource(element);
        const fade = context.createGain();
        fade.connect(context.destination);
        desk = { context, source, steps: [], fade };
        built = '';
        signal.addEventListener('abort', () => { void context.close(); }, { once: true });
      } catch { desk = null; }
    },
    /** ``boost`` is how much louder than the original this part is. @param {Look} look @param {number} [boost] */
    build: (look, boost = 1) => {
      if (!desk) return;
      const { speed: _speed, tape: _tape, fade_in: _in, fade_out: _out, ...rest } = look;
      const wanted = JSON.stringify([rest, boost]);
      if (wanted === built) return;
      built = wanted;
      for (const node of [desk.source, ...desk.steps]) node.disconnect();
      desk.steps = stepsFor(desk.context, look, boost);
      /** @type {AudioNode} */
      let last = desk.source;
      for (const node of [...desk.steps, desk.fade]) { last.connect(node); last = node; }
    },
    /** @param {number} now seconds since the beginning @param {number} rest seconds until the end @param {Look} look */
    fade: (now, rest, look) => {
      if (!desk) return;
      const strong = Math.min(1, look.fade_in ? now / look.fade_in : 1, look.fade_out ? rest / look.fade_out : 1);
      desk.fade.gain.setTargetAtTime(Math.max(0, strong), desk.context.currentTime, SMOOTH);
    },
    resume: async () => { await desk?.context.resume(); },
    rest: () => { void desk?.context.suspend(); },
  };
}
