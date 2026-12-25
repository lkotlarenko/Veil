/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Speaks Japanese with a voice of this device. Voices that send the text to a service are never used.

import { t } from '../../kit/i18n.js';

/** @returns {{ own: SpeechSynthesisVoice | null, remote: boolean }} */
function find() {
  const voices = 'speechSynthesis' in window ? speechSynthesis.getVoices().filter(voice => /^ja\b|^ja[-_]/i.test(voice.lang)) : [];
  return { own: voices.find(voice => voice.localService) || null, remote: voices.some(voice => !voice.localService) };
}

export const voice = {
  ready: () => !!find().own,
  /** Why there is no sound, and what to do about it. */
  why: () => (find().remote
    ? t('The Japanese voice of this browser works through the internet, so Veil does not use it. Add a Japanese voice in the language settings of your device, and restart the browser.')
    : t('This browser has no Japanese voice. Add one in the language settings of your device, and restart the browser. Until then, the text below each character tells you how it sounds.')),
  /** @param {string} text */
  say: text => {
    const { own } = find();
    if (!own) return;
    speechSynthesis.cancel();
    const words = new SpeechSynthesisUtterance(text);
    words.voice = own;
    words.lang = own.lang;
    words.rate = 0.85;
    speechSynthesis.speak(words);
  },
  stop: () => { if ('speechSynthesis' in window) speechSynthesis.cancel(); },
  /** Browsers find their voices a little later. @param {() => void} handler */
  onChange: handler => { if ('speechSynthesis' in window) speechSynthesis.addEventListener('voiceschanged', handler); return () => { if ('speechSynthesis' in window) speechSynthesis.removeEventListener('voiceschanged', handler); }; },
};
