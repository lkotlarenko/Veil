/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Listens during a whole conversation: it notices by itself when somebody begins and ends to speak. The microphone is open from
// ``openEars`` to ``close``, and nothing is kept but the last sentence. ``components/listening.js`` is for one sentence only.

import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { browserProblem, canRecord, createRecorder, earOptions, fullName, keepEars, loudness, openMicrophone, RATE, Recognition, samplesOf, unheard, usualEars, wordsOf } from './hearing.js';
import { createNotice, SURE, TICK, WAIT } from './notice.js';
import { setupCard } from './programs.js';

export { earOptions, keepEars };

/** ``listen``: somebody may speak now. ``guard``: only a clear voice counts, because Veil speaks itself. ``held``: everything counts until
 * the mode changes. ``off``: nothing is recorded. @typedef {'listen' | 'guard' | 'held' | 'off'} Mode */
/** @typedef {{ mode: (next: Mode) => void, mute: (on: boolean) => void, level: () => number, close: () => void, hears: boolean }} Ears ``hears`` is whether it notices a voice while Veil speaks */
/** What is written down later. It may be stopped. @typedef {(signal: AbortSignal) => Promise<string>} Words */
/**
 * ``pause`` is how long nobody says anything until a sentence counts as finished, in milliseconds. ``began`` is called when somebody speaks
 * during ``guard``, ``heard`` after each sentence, and ``still`` with a hint as long as nothing is heard, and without one afterwards.
 * @typedef {{ language: string, pause: number, began: () => void, heard: (words: Words) => void, problem: (error: unknown) => void, still: (hint: string) => void, context: AudioContext }} Wish
 */

const CLEAR = 300; // While Veil speaks, a little more is needed.
const BEFORE = 0.4; // Seconds before the first loud moment that are kept, because words begin quietly.
const FRESH = 12_000; // Without a voice, the recording begins again after this time.
const LONGEST = 55_000;

/** The computer with Veil listens. @param {Wish} wish @returns {Promise<Ears>} */
async function here({ language, pause, began, heard, problem, still, context }) {
  const stream = await openMicrophone();
  const listener = context.createAnalyser();
  listener.fftSize = 1024;
  const source = context.createMediaStreamSource(stream);
  source.connect(listener);
  const buffer = new Float32Array(listener.fftSize);
  /** @type {Mode} */
  let mode = 'off';
  let timer = 0;
  let level = 0;
  let muted = false;
  const notice = createNotice();
  /** @type {'' | 'dead' | 'quiet'} */
  let trouble = '';
  let closed = false;
  /** @type {{ recorder: MediaRecorder, parts: Blob[], began: number, kept: boolean } | null} */
  let taking = null;

  const take = () => {
    const recorder = createRecorder(stream);
    const mine = { recorder, parts: /** @type {Blob[]} */ ([]), began: performance.now(), kept: false };
    recorder.addEventListener('dataavailable', event => { if (event.data.size) mine.parts.push(event.data); });
    recorder.start();
    taking = mine;
    notice.forget();
  };
  const drop = () => { const was = taking; taking = null; if (was && was.recorder.state !== 'inactive') was.recorder.stop(); };
  /** The sentence is finished. @param {number} from when it began */
  const give = from => {
    const was = taking;
    if (!was) return;
    taking = null;
    const ended = new Promise(resolve => { was.recorder.addEventListener('stop', resolve, { once: true }); });
    was.recorder.stop();
    const skip = Math.max(0, Math.floor(((from - was.began) / 1000 - BEFORE) * RATE));
    heard(async signal => {
      await ended;
      signal.throwIfAborted();
      const samples = await samplesOf(new Blob(was.parts, { type: was.parts[0]?.type })).catch(() => null);
      signal.throwIfAborted();
      if (!samples || samples.length - skip < RATE / 4) return '';
      try { return await wordsOf(samples.slice(skip, skip + 60 * RATE), { language, signal, say: () => {} }); } catch (error) {
        if (error instanceof Error && error.message === t('Veil heard no words. Speak a little louder or closer to the microphone.')) return '';
        throw error;
      }
    });
  };
  const look = () => {
    if (!taking) return;
    level = loudness(listener, buffer);
    const now = performance.now();
    notice.hear(level, now, mode === 'guard' ? CLEAR : 0);
    const { spoke, first, latest } = notice;
    const next = mode === 'guard' || muted || context.state !== 'running' ? '' : notice.trouble(now);
    if (next !== trouble) { trouble = next; still(trouble && unheard(trouble, stream.getAudioTracks()[0]?.label)); }
    if (mode === 'held') { if (now - taking.began > LONGEST) { give(taking.began); setMode('off'); } return; }
    if (mode === 'guard') {
      if (spoke >= CLEAR) began(); else if (!spoke && now - taking.began > FRESH) { drop(); take(); }
      return;
    }
    if (spoke >= SURE && (now - latest > pause || now - first > LONGEST)) { give(first); setMode('off'); } else if (!spoke && now - taking.began > FRESH) { drop(); take(); }
  };
  /** @param {Mode} next */
  const setMode = next => {
    if (closed || next === mode) return;
    const before = mode;
    mode = next;
    if (trouble) { trouble = ''; still(''); }
    // Whoever interrupts was heard already. Everybody else begins anew, so that nothing is left of how loud Veil was.
    if (!(before === 'guard' && next === 'listen' && notice.spoke >= CLEAR)) notice.begin(performance.now());
    if (before === 'held' && next !== 'held' && taking) { if (performance.now() - taking.began > 300) give(taking.began); else drop(); }
    if (next === 'off') { clearInterval(timer); timer = 0; level = 0; drop(); return; }
    // Whoever interrupts Veil has begun to speak already, so that recording goes on. So does a sentence that somebody ends with a button.
    if (!(before === 'guard' && next === 'listen') && !(before === 'listen' && next === 'held')) drop();
    if (!taking) take();
    if (!timer) timer = window.setInterval(look, TICK);
  };
  const close = () => {
    if (closed) return;
    setMode('off');
    closed = true;
    source.disconnect();
    for (const track of stream.getTracks()) track.stop();
  };
  // A headset can be unplugged, and a phone call can take the microphone away.
  for (const track of stream.getTracks()) track.addEventListener('ended', () => { if (!closed) { close(); problem(browserProblem('audio-capture')); } });
  return { mode: setMode, mute: on => { muted = on; for (const track of stream.getTracks()) track.enabled = !on; }, level: () => (muted ? 0 : Math.min(1, level * 8)), close, hears: true };
}

/** The browser listens. It does not tell how loud it is, and it cannot notice a voice while Veil speaks. @param {Wish} wish @returns {Ears} */
function browser({ language, pause, heard, problem, still }) {
  /** @type {any} */
  let recognition = null;
  /** @type {Mode} */
  let mode = 'off';
  let words = '';
  let timer = 0;
  let waiting = 0;
  let muted = false;
  const end = () => { clearTimeout(timer); clearTimeout(waiting); still(''); const was = recognition; recognition = null; was?.abort(); };
  const give = () => { const found = words; words = ''; end(); mode = 'off'; heard(async () => found); };
  const start = () => {
    const mine = recognition = new Recognition();
    words = '';
    let fault = '';
    clearTimeout(waiting);
    waiting = window.setTimeout(() => still(unheard('quiet')), WAIT);
    Object.assign(mine, { lang: fullName(language), interimResults: true, continuous: true, maxAlternatives: 1 });
    mine.onresult = (/** @type {any} */ event) => {
      if (mine !== recognition) return;
      words = [...event.results].map(result => result[0].transcript).join(' ').replace(/\s+/g, ' ').trim();
      clearTimeout(timer);
      clearTimeout(waiting);
      still('');
      if (mode === 'listen' && words) timer = window.setTimeout(give, pause);
    };
    mine.onerror = (/** @type {any} */ event) => { fault = event.error; };
    mine.onend = () => {
      if (mine !== recognition) return;
      recognition = null;
      if (fault && !['no-speech', 'aborted'].includes(fault)) { mode = 'off'; problem(browserProblem(fault)); } else if (words && mode === 'listen') give(); else if (mode !== 'off' && !muted) start(); // Browsers stop after a while without words.
    };
    try { mine.start(); } catch { problem(browserProblem('')); }
  };
  /** @param {Mode} next */
  const setMode = next => {
    const before = mode;
    const wanted = next === 'guard' ? 'off' : next;
    if (wanted === before) return;
    mode = wanted;
    if (before === 'listen' && wanted === 'held') { clearTimeout(timer); return; }
    if (before === 'held' && words) { give(); return; }
    end();
    if (wanted !== 'off' && !muted) start();
  };
  return { mode: setMode, mute: on => { muted = on; if (on) end(); else if (mode !== 'off') start(); }, level: () => -1, close: () => { mode = 'off'; end(); }, hears: false };
}

/** Open the ears for a conversation. @param {import('./hearing.js').Way} way @param {Wish} wish @returns {Promise<Ears>} */
export async function openEars(way, wish) { return way === 'here' ? here(wish) : browser(wish); }

/** Ask who should listen. @param {{ ready: boolean, way: string, take: (way: import('./hearing.js').Way) => void }} now */
export function earChoice({ ready, way, take }) {
  const option = (/** @type {import('./hearing.js').Way} */ value, /** @type {string} */ sign, /** @type {string} */ name, /** @type {string} */ note) => h('button', { type: 'button', class: 'folder', 'aria-current': way === value ? 'true' : undefined, data: value === 'here' ? { first: '' } : {}, on: { click: () => take(value) } },
    icon(sign), h('span', { class: 'grow stack stack-none' }, h('span', {}, name), h('span', { class: 'soft small' }, note)), way === value && icon('check'));
  if (!canRecord() && !Recognition) return h('p', { class: 'problem' }, t('This browser cannot listen here. Open Veil over https, or use another browser.'));
  return h('div', { class: 'stack fill' }, h('p', {}, t('Who should listen and write down your words?')), h('div', { class: 'folder-list short' },
    canRecord() && option('here', 'monitor', t('My computer with Veil'), ready ? t('Private: your voice stays at home.') : t('Private: your voice stays at home. Needs a free program, which Veil sets up once.')),
    Recognition && option('browser', 'globe', t('This browser'), t('Works at once. Most browsers send your voice to their maker for that.'))));
}

/** Whether a conversation is possible in this browser at all. */
export const canTalk = () => canRecord() || !!Recognition;

/** Make sure that somebody can listen: ask who, and set up the free program if it is missing. It waits in ``place`` until that is done.
 * @param {HTMLElement} place @param {AbortSignal} signal @param {boolean} [again] ask who should listen, even if that is known
 * @returns {Promise<{ way: import('./hearing.js').Way, language: string, languages: { id: string, name: string }[] }>} */
export function readyEars(place, signal, again = false) {
  return new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('', 'AbortError')), { once: true });
    void (async () => {
      const options = await earOptions();
      let { way, language } = usualEars(options);
      const focus = () => { /** @type {HTMLElement | null} */ (place.querySelector('[data-first], button'))?.focus(); };
      const go = async () => {
        if (signal.aborted) return;
        if (!way) { fill(place, earChoice({ ready: options.ready, way, take: next => { way = next; void go(); } })); focus(); return; }
        if (way === 'here' && !options.ready) {
          const other = Recognition && button({ label: t('Who listens?'), icon: 'monitor', kind: 'quiet', onClick: () => { way = ''; void go(); } });
          const card = await setupCard({ programs: ['whisper'], reason: t('Writing down speech needs a free program and a model. Everything is done on this computer, and nothing is sent anywhere.'), ready: () => { options.ready = true; void go(); } }).catch(() => h('p', { class: 'problem' }, t('This is not possible here.')));
          if (card) { fill(place, card, h('div', { class: 'row' }, other)); focus(); return; }
        }
        keepEars({ way, language });
        resolve({ way, language, languages: options.languages });
      };
      if (again) way = '';
      await go();
    })().catch(reject);
  });
}
