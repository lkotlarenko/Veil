/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Listens to somebody and gives back the words. Either the computer with Veil writes them down, which stays at home, or the browser does,
// which is quicker to begin with but usually asks its maker. Nobody is sent there without having chosen it.

import { VeilError } from '../kit/api.js';
import { choose } from '../kit/choose.js';
import { openDialog } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { earChoice } from './ears.js';
import { browserProblem, canRecord, createRecorder, earOptions, fullName, keepEars, loudness, NOTHING, openMicrophone, RATE, Recognition, samplesOf, unheard, usualEars, wordsOf } from './hearing.js';
import { createNotice, SURE, TICK, WAIT } from './notice.js';
import { setupCard } from './programs.js';

/** @typedef {import('./hearing.js').Way} Way */
/** What both ways are told. @typedef {{ language: string, seconds: number, signal: AbortSignal, heard: (words: string) => void, loud: (level: number) => void, say: (state: string) => void, done: Promise<void> }} Task */

const BARS = 24;
const PAUSE = 1500; // So long after the last word, somebody is finished.
const NOBODY = 9000; // So long without any word, nobody is there.

/** Record until somebody is finished, and let the computer with Veil write it down. @param {Task} task @returns {Promise<string>} */
async function here(task) {
  const { signal, seconds, loud, say, done, language } = task;
  const stream = await openMicrophone();
  const sound = new AudioContext();
  void sound.resume().catch(() => {}); // Some browsers let it sleep, because somebody had to allow the microphone first.
  let timer = 0;
  /** @type {Blob[]} */
  const parts = [];
  try {
    signal.throwIfAborted();
    const recorder = createRecorder(stream);
    recorder.addEventListener('dataavailable', event => { if (event.data.size) parts.push(event.data); });
    const ended = new Promise(resolve => { recorder.addEventListener('stop', resolve, { once: true }); });
    const listener = sound.createAnalyser();
    listener.fftSize = 1024;
    sound.createMediaStreamSource(stream).connect(listener);
    const samples = new Float32Array(listener.fftSize);
    const stop = () => { if (recorder.state !== 'inactive') recorder.stop(); };
    const began = performance.now();
    const notice = createNotice();
    notice.begin(began);
    /** @type {'' | 'dead' | 'quiet'} */
    let trouble = '';
    let said = false;
    timer = window.setInterval(() => {
      const level = loudness(listener, samples);
      const now = performance.now();
      loud(level);
      // Some browsers do not let a page measure. Then somebody says by hand that they are finished.
      const deaf = sound.state !== 'running';
      if (!deaf) notice.hear(level, now); else if (!said && now - began > WAIT) { said = true; say(t('Listening … Press “Done” when you have finished.')); }
      const next = deaf ? '' : notice.trouble(now);
      if (next !== trouble) { trouble = next; say(trouble ? unheard(trouble, stream.getAudioTracks()[0]?.label) : t('Listening …')); }
      if ((notice.spoke >= SURE && now - notice.latest > PAUSE) || (!deaf && notice.spoke < SURE && now - began > NOBODY) || now - began > seconds * 1000) stop();
    }, TICK);
    // A headset can be unplugged, and a phone call can take the microphone away.
    for (const track of stream.getTracks()) track.addEventListener('ended', stop);
    signal.addEventListener('abort', stop, { once: true });
    void done.then(stop);
    recorder.start(1000);
    say(t('Listening …'));
    await ended;
    signal.throwIfAborted();
    if (trouble && performance.now() - began >= NOBODY) throw trouble === 'dead' ? new VeilError(unheard('dead', stream.getAudioTracks()[0]?.label), '') : NOTHING();
  } finally {
    clearInterval(timer);
    for (const track of stream.getTracks()) track.stop();
    void sound.close();
  }
  loud(0);
  say(t('Writing down what you said …'));
  const samples = await samplesOf(new Blob(parts, { type: parts[0]?.type })).catch(() => { throw NOTHING(); });
  signal.throwIfAborted();
  return wordsOf(samples.subarray(0, seconds * RATE), { language, signal, say });
}

/** Let the browser listen. @param {Task} task @returns {Promise<string>} */
function browser({ signal, language, heard, say, done }) {
  return new Promise((resolve, reject) => {
    const recognition = new Recognition();
    let words = '';
    let problem = '';
    const hint = window.setTimeout(() => { if (!words) say(unheard('quiet')); }, WAIT);
    Object.assign(recognition, { lang: fullName(language), interimResults: true, continuous: false, maxAlternatives: 1 });
    recognition.onresult = (/** @type {any} */ event) => { words = [...event.results].map(result => result[0].transcript).join(' ').replace(/\s+/g, ' ').trim(); clearTimeout(hint); say(t('Listening …')); heard(words); };
    recognition.onerror = (/** @type {any} */ event) => { problem = event.error; };
    recognition.onstart = () => say(t('Listening …'));
    recognition.onend = () => {
      clearTimeout(hint);
      if (signal.aborted) reject(new DOMException('', 'AbortError'));
      else if (words) resolve(words); else reject(browserProblem(problem || 'no-speech'));
    };
    signal.addEventListener('abort', () => recognition.abort(), { once: true });
    void done.then(() => recognition.stop());
    try { recognition.start(); } catch { reject(browserProblem('')); }
  });
}

/**
 * Ask for the microphone and listen until somebody is finished. The words are empty if they changed their mind.
 * @param {{ from?: string }} [options] ``from`` is the name of an addon by others that wants the words. Then somebody has to press a
 *   button first, because such an addon could open this by itself.
 * @returns {Promise<string>}
 */
export async function listening({ from = '' } = {}) {
  const options = await earOptions();
  let { way, language } = usualEars(options);
  let words = '';
  /** Ends what goes on now. @type {AbortController | null} */
  let running = null;

  const bars = Array.from({ length: BARS }, () => h('span'));
  const levels = h('div', { class: 'levels', 'aria-hidden': 'true' }, bars);
  const state = h('p', { class: 'listen-state', role: 'status' });
  const shown = h('p', { class: 'listen-words any-name' });
  const place = h('div', { class: 'stack fill' });
  const dialog = openDialog({ title: t('Speak'), content: [place] });
  dialog.body.classList.add('fill');
  const keep = () => keepEars({ way, language });
  const nameOf = (/** @type {string} */ code) => options.languages.find(({ id }) => id === code)?.name || new Intl.DisplayNames([LANGUAGE], { type: 'language' }).of(code) || code;

  const languageButton = () => button({ label: nameOf(language), icon: 'languages', about: t('Language'), onClick: async () => {
    running?.abort();
    const known = options.languages.length ? options.languages : ['en', 'es', 'pt'].map(id => ({ id, name: nameOf(id) }));
    const chosen = await choose(t('Which language do you speak?'), known.map(({ id, name }) => ({ value: id, label: name })), language);
    if (chosen) { language = chosen; keep(); }
    void begin();
  } });
  const wayButton = () => (Recognition && canRecord() ? button({ label: t('Who listens?'), icon: way === 'browser' ? 'globe' : 'monitor', kind: 'quiet', onClick: () => { running?.abort(); askWay(); } }) : null);

  /** @param {Way} next */
  const take = next => { way = next; keep(); void begin(); };
  const askWay = () => {
    fill(place, earChoice({ ready: options.ready, way, take }));
    /** @type {HTMLElement | null} */ (place.querySelector('[data-first], button'))?.focus();
  };

  const stopped = (/** @type {unknown} */ error) => {
    fill(place, h('p', { class: 'problem', role: 'alert' }, explain(error)), h('div', { class: 'row' }, languageButton(), wayButton()),
      h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Try again'), icon: 'mic', kind: 'primary', first: true, onClick: () => { void begin(); } })));
    /** @type {HTMLElement | null} */ (place.querySelector('[data-first]'))?.focus();
  };

  const begin = async () => {
    if (!dialog.element.open) return;
    if (!way) { if (canRecord() && !Recognition) way = 'here'; else { askWay(); return; } }
    if (way === 'here' && !options.ready) {
      const card = await setupCard({ programs: ['whisper'], reason: t('Writing down speech needs a free program and a model. Everything is done on this computer, and nothing is sent anywhere.'), ready: () => { options.ready = true; void begin(); } }).catch(() => h('p', { class: 'problem' }, t('This is not possible here.')));
      if (card) { fill(place, card, h('div', { class: 'row' }, wayButton())); /** @type {HTMLElement | null} */ (place.querySelector('button'))?.focus(); return; }
      options.ready = true;
    }
    const mine = running = new AbortController();
    /** @type {() => void} */
    let finish = () => {};
    const done = new Promise(resolve => { finish = () => resolve(undefined); });
    const ready = button({ label: t('Done'), icon: 'check', kind: 'primary', first: true, onClick: () => { ready.disabled = true; finish(); } });
    fill(state, h('span', { class: 'listen-dot' }), t('Waiting for the microphone …'));
    fill(shown);
    levels.hidden = way === 'browser';
    fill(place, state, levels, shown, h('div', { class: 'row' }, languageButton(), wayButton()), h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), ready));
    ready.focus();
    try {
      words = await (way === 'here' ? here : browser)({
        language, seconds: options.seconds, signal: mine.signal, done: /** @type {Promise<void>} */ (done),
        heard: text => fill(shown, text), say: text => fill(state, h('span', { class: 'listen-dot' }), text),
        loud: level => { const oldest = /** @type {HTMLElement} */ (levels.firstElementChild); oldest.style.setProperty('--level', String(Math.min(1, Math.sqrt(level) * 2))); levels.append(oldest); },
      });
      keep();
      dialog.close();
    } catch (error) {
      if (!mine.signal.aborted) stopped(error);
    } finally {
      mine.abort();
      if (running === mine) running = null;
    }
  };

  void dialog.closed.then(() => running?.abort());
  if (from) {
    fill(place, h('p', {}, t`“${from}” gets the words that you say, but never your voice.`), h('div', { class: 'dialog-actions' },
      button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Start'), icon: 'mic', kind: 'primary', first: true, onClick: () => { void begin(); } })));
    /** @type {HTMLElement | null} */ (place.querySelector('[data-first]'))?.focus();
  } else void begin();
  await dialog.closed;
  return words;
}
