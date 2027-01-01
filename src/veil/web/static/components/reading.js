/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads texts aloud, one sentence after the other. The next sentences are made while one is heard, so there is no gap between them.
// Voices come from the computer with Veil, from a service of its owner, or from this browser. Nothing is left when it ends: no sound,
// no task and no timer.

import { api, apiSound, VeilError } from '../kit/api.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { createSentences, languageOf } from '../kit/sentences.js';

/** @typedef {{ id: string, name: string, language: string, gender: string, pack: string, engine: 'kokoro' | 'piper', ready: boolean }} Voice */
/** @typedef {{ voices: Voice[], services: { id: string, name: string, where: string, voices: string[] }[], voice: string, speed: number, slowest: number, fastest: number, samples: Record<string, string> }} Options */
/** What a reader does now. ``waiting`` means that the next sentence is not ready yet. @typedef {'waiting' | 'speaking' | 'paused'} ReaderState */
/** @typedef {{ add: (text: string) => void, finish: () => void, pause: () => void, resume: () => void, stop: () => void, faster: (speed: number) => void, level: () => number, paused: () => boolean, done: Promise<boolean> }} Reader
 *   ``done`` says whether it came to the end. ``level`` is how loud it is, from 0 to 1, or -1 if nobody knows. */

export const BROWSER = 'browser:';
const AHEAD = 2; // Sentences that are made while another one is heard.
const PAUSE = 0.12; // Seconds between two sentences.

/** @returns {Promise<Options>} */
export const readingOptions = () => api('/api/speech');

/** The voices of this browser. Some browsers find them a moment after they were asked. @returns {Promise<SpeechSynthesisVoice[]>} */
export function browserVoices() {
  const synthesis = globalThis.speechSynthesis;
  if (!synthesis) return Promise.resolve([]);
  const now = synthesis.getVoices();
  if (now.length) return Promise.resolve(now);
  return new Promise(resolve => {
    const end = () => { clearTimeout(timer); synthesis.removeEventListener('voiceschanged', end); resolve(synthesis.getVoices()); };
    const timer = setTimeout(end, 800);
    synthesis.addEventListener('voiceschanged', end);
  });
}

/** Where a voice comes from, and which one it is. @param {string} id @param {Options} options @param {SpeechSynthesisVoice[]} own */
export function isThere(id, options, own) {
  if (id.startsWith(BROWSER)) return own.some(voice => `${BROWSER}${voice.voiceURI}` === id);
  if (id.startsWith('service:')) { const [, service, ...name] = id.split(':'); return options.services.some(one => one.id === service && one.voices.includes(name.join(':'))); }
  return options.voices.some(voice => voice.id === id && voice.ready);
}

/** The best voice for a language: one of this computer, or one of the browser. Empty if there is none. @param {string} language such as "pt" @param {Options} options @param {SpeechSynthesisVoice[]} own */
export function bestVoice(language, options, own) {
  const wishes = [LANGUAGE, ...navigator.languages].map(one => one.toLowerCase().replace('_', '-')).filter(one => one.startsWith(language));
  /** @param {string} one */
  const fits = one => { const name = one.toLowerCase().replace('_', '-'); return name.split('-')[0] !== language ? 0 : wishes.includes(name) ? 2 : 1; };
  const here = options.voices.filter(voice => voice.ready && fits(voice.language)).sort((one, other) => fits(other.language) - fits(one.language) || Number(other.engine === 'kokoro') - Number(one.engine === 'kokoro'));
  const favourite = here.find(voice => voice.id === 'kokoro-af_heart' && fits(voice.language) === fits(here[0].language)) || here[0];
  if (favourite) return favourite.id;
  const found = own.filter(voice => fits(voice.lang)).sort((one, other) => fits(other.lang) - fits(one.lang) || Number(other.localService) - Number(one.localService))[0];
  return found ? `${BROWSER}${found.voiceURI}` : '';
}

/** Which voice reads this text: the wanted one if it is there, or the best one for its language. @param {string} wanted @param {string} text @param {Options} options @param {SpeechSynthesisVoice[]} own @param {string} [usual] */
export const voiceFor = (wanted, text, options, own, usual = LANGUAGE) => (wanted && isThere(wanted, options, own) ? wanted : bestVoice(languageOf(text, usual), options, own));

/** Let Veil make the sound of one sentence. @param {string} voice @param {string} text @param {number} speed @param {AbortSignal} signal @returns {Promise<ArrayBuffer>} */
export async function soundOf(voice, text, speed, signal) {
  signal.throwIfAborted();
  const { job } = await api('/api/speech', { voice, text, speed });
  const done = await new Promise((resolve, reject) => {
    /** @type {(() => void)[]} */
    const stops = [];
    const look = () => { const now = jobs.get(job.id); if (now && isFinished(now)) { stops.forEach(stop => stop()); resolve(now); } };
    const leave = () => { stops.forEach(stop => stop()); void api('/api/jobs/cancel', { id: job.id }).catch(() => {}); reject(new DOMException('', 'AbortError')); };
    stops.push(onNews(`job:${job.id}`, look), () => signal.removeEventListener('abort', leave));
    if (signal.aborted) { leave(); return; }
    signal.addEventListener('abort', leave, { once: true });
    noteJob(job);
    look();
  });
  if (done.state !== 'succeeded') throw new VeilError(done.error || t('Something went wrong. Please try again.'), '');
  return apiSound('/api/speech/sound', { job: job.id });
}

/**
 * Begin to read. Texts are added as they come. Call this while somebody presses something, because browsers only allow sounds then.
 * @param {{ voice?: string, speed?: number, language?: string, state?: (now: ReaderState) => void, said?: (sentence: string) => void, problem?: (error: unknown) => void, context?: AudioContext }} [wish]
 *   ``voice`` and ``speed`` (in percent) are those of this person if they are missing. ``language`` is the one that counts if the text says too little. ``said`` is told each sentence as it begins.
 * @returns {Reader}
 */
export function createReader({ voice = '', speed = 0, language = LANGUAGE, state = () => {}, said = () => {}, problem = () => {}, context } = {}) {
  const sound = context || new AudioContext();
  void sound.resume();
  const meter = sound.createAnalyser();
  meter.fftSize = 512;
  meter.connect(sound.destination);
  const samples = new Float32Array(meter.fftSize);
  const life = new AbortController();
  const parts = createSentences();
  /** @type {string[]} */
  const lines = [];
  /** @type {{ line: string, buffer: AudioBuffer }[]} */
  const ready = [];
  let complete = false;
  let making = false;
  let paused = false;
  let chosen = '';
  let own = false; // Whether this browser reads.
  let seen = '';
  /** @type {AudioBufferSourceNode | null} */
  let playing = null;
  let uttering = false;
  /** Whoever makes a reader knows that it waits first. @type {ReaderState} */
  let told = 'waiting';
  /** @type {(whole: boolean) => void} */
  let settle = () => {};
  const done = /** @type {Promise<boolean>} */ (new Promise(resolve => { settle = resolve; }));
  /** @type {Options | null} */
  let options = null;
  /** @type {SpeechSynthesisVoice[]} */
  let voices = [];

  const tell = () => { const now = paused ? 'paused' : playing || uttering ? 'speaking' : 'waiting'; if (now !== told && !life.signal.aborted) { told = now; state(now); } };
  /** @param {boolean} whole */
  const end = whole => {
    if (life.signal.aborted) return;
    life.abort();
    lines.length = ready.length = 0;
    if (playing) { playing.onended = null; playing.stop(); playing = null; }
    if (own) globalThis.speechSynthesis.cancel();
    meter.disconnect();
    if (!context) void sound.close();
    settle(whole);
  };
  /** @param {unknown} error */
  const fail = error => { if (!life.signal.aborted) { problem(error); end(false); } };
  const look = () => {
    if (life.signal.aborted) return;
    if (complete && !lines.length && !ready.length && !making && !playing && !uttering) { end(true); return; }
    tell();
    if (own) utter(); else { play(); void make(); }
  };
  const play = () => {
    if (playing || paused) return;
    const next = ready.shift();
    if (!next) return;
    playing = sound.createBufferSource();
    playing.buffer = next.buffer;
    playing.connect(meter);
    playing.onended = () => { playing = null; look(); };
    playing.start(sound.currentTime + PAUSE);
    said(next.line);
    tell();
  };
  const make = async () => {
    if (making || !chosen || own || ready.length >= AHEAD) return;
    const line = lines.shift();
    if (!line) return;
    making = true;
    try {
      const buffer = await sound.decodeAudioData(await soundOf(chosen, line, speed, life.signal));
      if (life.signal.aborted) return;
      ready.push({ line, buffer });
    } catch (error) { if (!(error instanceof DOMException && error.name === 'AbortError')) fail(error); return; } finally { making = false; }
    look();
  };
  const utter = () => {
    if (uttering || paused) return;
    const line = lines.shift();
    if (!line) return;
    const words = new SpeechSynthesisUtterance(line);
    const mine = voices.find(one => `${BROWSER}${one.voiceURI}` === chosen);
    if (mine) { words.voice = mine; words.lang = mine.lang; }
    words.rate = speed / 100;
    uttering = true;
    words.onend = () => { uttering = false; look(); };
    words.onerror = event => { uttering = false; if (['canceled', 'interrupted'].includes(event.error)) look(); else fail(new VeilError(t('This browser could not read the text aloud. Choose another voice.'), '')); };
    globalThis.speechSynthesis.speak(words);
    said(line);
    tell();
  };
  /** Choose the voice as soon as there is something to say: its language matters. */
  const choose = async () => {
    try {
      [options, voices] = await Promise.all([readingOptions(), browserVoices()]);
      if (life.signal.aborted) return;
      speed ||= options.speed;
      // A few more words make the guess better, if they come quickly.
      chosen = voiceFor(voice || options.voice, seen, options, voices, language);
      if (!chosen) throw new VeilError(t('There is no voice for this language yet. Choose one under “Voice”.'), 'no_voice');
      own = chosen.startsWith(BROWSER);
      look();
    } catch (error) { fail(error); }
  };
  let asked = false;
  /** @param {string[]} more */
  const take = more => {
    lines.push(...more);
    if (!asked && lines.length) { asked = true; void choose(); }
    look();
  };
  return {
    done,
    add: text => { if (life.signal.aborted || complete) return; if (seen.length < 1500) seen += text; take(parts.push(text)); },
    finish: () => { if (complete || life.signal.aborted) return; const rest = parts.end(); complete = true; take(rest); },
    pause: () => { if (paused || life.signal.aborted) return; paused = true; if (own) globalThis.speechSynthesis.pause(); else void sound.suspend(); tell(); },
    resume: () => { if (!paused || life.signal.aborted) return; paused = false; if (own) globalThis.speechSynthesis.resume(); else void sound.resume(); look(); },
    stop: () => end(false),
    faster: next => { speed = next; },
    paused: () => paused,
    level: () => {
      if (own) return -1;
      if (!playing || paused) return 0;
      meter.getFloatTimeDomainData(samples);
      return Math.min(1, Math.sqrt(samples.reduce((sum, one) => sum + one * one, 0) / samples.length) * 4);
    },
  };
}

const MOST_SAVED = 20 * 60; // Seconds of one sound file.

/** A whole text as one sound file, or nothing if only this browser can read it. @param {string} text @param {{ voice?: string, speed?: number, signal: AbortSignal, progress: (part: number) => void }} wish @returns {Promise<Blob | null>} */
export async function soundFile(text, { voice = '', speed = 0, signal, progress }) {
  const [options, voices] = await Promise.all([readingOptions(), browserVoices()]);
  const chosen = voiceFor(voice || options.voice, text, options, voices);
  if (!chosen) throw new VeilError(t('There is no voice for this language yet. Choose one under “Voice”.'), 'no_voice');
  if (chosen.startsWith(BROWSER)) return null;
  const { sentencesOf } = await import('../kit/sentences.js');
  const lines = sentencesOf(text);
  const rate = 24_000;
  const decoder = new OfflineAudioContext(1, 1, rate);
  /** @type {Blob[]} */
  const parts = [];
  let length = 0;
  for (const [index, line] of lines.entries()) {
    const buffer = await decoder.decodeAudioData(await soundOf(chosen, line, speed || options.speed, signal));
    const from = buffer.getChannelData(0);
    const pause = Math.round(rate * 2 * PAUSE);
    const plain = new Int16Array(from.length + pause);
    for (let at = 0; at < from.length; at += 1) plain[at] = Math.max(-1, Math.min(1, from[at])) * 32767;
    parts.push(new Blob([plain]));
    length += plain.length;
    if (length > MOST_SAVED * rate) throw new VeilError(t('This text is too long for one sound file.'), '');
    progress((index + 1) / lines.length);
  }
  const head = new DataView(new ArrayBuffer(44));
  const word = (/** @type {number} */ at, /** @type {string} */ name) => [...name].forEach((letter, index) => head.setUint8(at + index, letter.charCodeAt(0)));
  word(0, 'RIFF'); head.setUint32(4, 36 + length * 2, true); word(8, 'WAVEfmt '); head.setUint32(16, 16, true); head.setUint16(20, 1, true); head.setUint16(22, 1, true);
  head.setUint32(24, rate, true); head.setUint32(28, rate * 2, true); head.setUint16(32, 2, true); head.setUint16(34, 16, true); word(36, 'data'); head.setUint32(40, length * 2, true);
  return new Blob([head, ...parts], { type: 'audio/wav' });
}
