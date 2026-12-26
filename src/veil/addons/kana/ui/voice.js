/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Speaks Japanese with a voice of this device, or with the one that Veil calculates. Voices that send the text to a service are never used.

import { t } from '../../kit/i18n.js';
import { wave } from './synth.js';

/** The choice in the settings that never asks the device. */
const OWN = 'The voice of Veil';
/** A voice of the device that has not begun after this time will not say anything. */
const PATIENCE = 1500;

/** @typedef {ReturnType<typeof createVoice>} Voice */

/** @param {import('./parts.js').Host} host */
export function createVoice(host) {
  const speech = 'speechSynthesis' in window ? speechSynthesis : null;
  const player = new Audio();
  let address = '';
  let timer = 0;
  let turn = 0;
  let told = false;
  /** Some devices have a voice that never speaks. After the first time, nobody has to wait for it again. */
  let silent = false;
  /** The browser forgets words that nobody holds, and then never says that they ended. @type {SpeechSynthesisUtterance | null} */
  let words = null;

  const find = () => speech?.getVoices().find(voice => /^ja\b|^ja[-_]/i.test(voice.lang) && voice.localService) || null;
  find(); // Browsers look for their voices when somebody asks for the first time.

  const stop = () => {
    turn += 1;
    clearTimeout(timer);
    words = null;
    if (speech?.speaking || speech?.pending) speech.cancel();
    player.pause();
  };

  /** @param {string} text */
  const calculate = async text => {
    const mine = turn;
    if (address) URL.revokeObjectURL(address);
    address = URL.createObjectURL(new Blob([wave(text)], { type: 'audio/wav' }));
    player.src = address;
    try { await player.play(); } catch (error) {
      if (mine !== turn || told || /** @type {Error} */ (error).name === 'AbortError') return;
      told = true;
      host.toast(/** @type {Error} */ (error).name === 'NotAllowedError' ? t('Your browser holds the sound back until you press something. Press the loudspeaker to hear it.') : t('Your browser could not play the sound. Check whether this page is muted, and try again.'));
    }
  };

  return {
    /**
     * @param {string} text as it is written
     * @param {string} [sound] as it is said, where a word such as は sounds different
     */
    say: (text, sound = text) => {
      stop();
      const mine = turn;
      const own = silent || host.addon.values.voice === OWN ? null : find();
      if (!speech || !own) { void calculate(sound); return; }
      words = new SpeechSynthesisUtterance(text);
      words.voice = own;
      words.lang = own.lang;
      words.rate = 0.85;
      const instead = () => { if (mine !== turn) return; silent = true; stop(); void calculate(sound); };
      words.onstart = () => clearTimeout(timer);
      words.onerror = instead;
      timer = window.setTimeout(instead, PATIENCE);
      speech.resume();
      speech.speak(words);
    },
    stop,
  };
}
