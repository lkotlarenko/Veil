/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads a book aloud with the voices of this device. Voices that would send the text to somebody are left out.

import { t } from '../../kit/i18n.js';
import { saveLook } from './look.js';

/** @returns {Promise<SpeechSynthesisVoice[]>} */
async function voices() {
  if (!('speechSynthesis' in window)) return [];
  const own = () => speechSynthesis.getVoices().filter(voice => voice.localService);
  if (!speechSynthesis.getVoices().length) await new Promise(resolve => { speechSynthesis.addEventListener('voiceschanged', resolve, { once: true }); setTimeout(resolve, 1500); });
  return own();
}

/**
 * @param {{ host: import('./parts.js').Host, look: import('./look.js').Look, language: () => string, sentences: (section: number) => { start: number, finish: number, text: string }[],
 *   prepare: (section: number) => Promise<boolean>, now: (section: number, sentence: { start: number, finish: number } | null) => void, changed: () => void }} options
 *   ``prepare`` shows a part of the book, and says whether there is one. ``now`` learns which sentence is read.
 */
export function createAloud({ host, look, language, sentences, prepare, now, changed }) {
  const { h, button, icon, fill } = host;
  /** @type {SpeechSynthesisVoice[]} */
  let known = [];
  let section = -1;
  let list = /** @type {ReturnType<typeof sentences>} */ ([]);
  let at = 0;
  let on = false;
  let paused = false;
  let run = 0;

  const voice = () => {
    const wanted = language().slice(0, 2).toLowerCase();
    return known.find(one => one.voiceURI === look.voice) || known.find(one => one.lang.slice(0, 2).toLowerCase() === wanted && one.default) || known.find(one => one.lang.slice(0, 2).toLowerCase() === wanted) || known.find(one => one.default) || known[0];
  };
  const speak = () => {
    const mine = run += 1;
    speechSynthesis.cancel();
    if (!on || paused) return;
    const sentence = list[at];
    if (!sentence) { void further(); return; }
    now(section, sentence);
    const words = new SpeechSynthesisUtterance(sentence.text);
    const chosen = voice();
    if (chosen) { words.voice = chosen; words.lang = chosen.lang; }
    words.rate = look.speed / 100;
    words.onend = () => { if (mine === run) { at += 1; speak(); } };
    words.onerror = event => { if (mine === run && !['canceled', 'interrupted'].includes(event.error)) { stop(); host.toast(t('This device could not read the text aloud.'), { problem: true }); } };
    speechSynthesis.speak(words);
  };
  const further = async () => {
    const mine = run;
    if (!await prepare(section + 1)) { stop(); return; }
    if (mine !== run || !on) return;
    section += 1; list = sentences(section); at = 0;
    speak();
  };
  const stop = () => { on = false; paused = false; run += 1; if ('speechSynthesis' in window) speechSynthesis.cancel(); now(section, null); draw(); changed(); };
  /** @param {number} step */
  const skip = step => { if (!on) return; at = Math.max(0, Math.min(list.length, at + step)); speak(); };
  const pause = () => { paused = !paused; if (paused) { run += 1; speechSynthesis.cancel(); } else speak(); draw(); };

  const playButton = button({ label: t('Pause'), icon: 'pause', iconOnly: true, onClick: () => pause() });
  /** @param {string} label @param {string} sign @param {() => void} onClick */
  const tool = (label, sign, onClick) => button({ label, icon: sign, iconOnly: true, onClick });
  const speedButton = button({ label: '', onClick: async () => {
    const speed = await host.choose(t('How fast'), [60, 80, 100, 120, 140, 160, 200].map(value => ({ value, label: `${value} %` })), look.speed);
    if (speed) { look.speed = speed; saveLook(host, look); draw(); speak(); }
  } });
  const voiceButton = tool(t('Voice'), 'mic-vocal', async () => {
    const chosen = await host.choose(t('Voice'), known.toSorted((a, b) => Number(b.lang.slice(0, 2) === language().slice(0, 2)) - Number(a.lang.slice(0, 2) === language().slice(0, 2)) || a.lang.localeCompare(b.lang)).map(one => ({ value: one.voiceURI, label: one.name, note: one.lang })), voice()?.voiceURI);
    if (chosen) { look.voice = chosen; saveLook(host, look); speak(); }
  });
  const bar = h('div', { class: 'stage-buttons bk-aloud', role: 'group', 'aria-label': t('Read aloud'), hidden: true }, tool(t('Sentence before'), 'skip-back', () => skip(-1)), playButton, tool(t('Next sentence'), 'skip-forward', () => skip(1)), speedButton, voiceButton, tool(t('Stop reading aloud'), 'x', () => stop()));
  const draw = () => {
    bar.hidden = !on;
    playButton.setAttribute('aria-label', paused ? t('Go on') : t('Pause'));
    playButton.title = paused ? t('Go on') : t('Pause');
    fill(playButton, icon(paused ? 'play' : 'pause'));
    fill(speedButton, `${look.speed} %`);
    speedButton.setAttribute('aria-label', t`How fast: ${look.speed} %`);
  };
  return {
    bar, stop, pause, skip,
    active: () => on,
    /** @param {number} from @param {number} letter */
    start: async (from, letter) => {
      known = await voices();
      if (!known.length) { host.toast(t('This browser has no voice of its own to read aloud. You can add one in the settings of your device.'), { problem: true }); return; }
      section = from; list = sentences(section);
      at = Math.max(0, list.findIndex(one => one.finish > letter));
      if (list.length && list[list.length - 1].finish <= letter) at = list.length;
      on = true; paused = false;
      draw(); changed(); speak();
    },
  };
}
