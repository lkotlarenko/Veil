/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What every way of listening needs: the microphone, plain samples, the words of a recording, and what to say if something is missing.

import { api, upload, VeilError } from '../kit/api.js';
import { isFinished, jobs, noteJob, onNews } from '../kit/events.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { memory } from '../kit/memory.js';

/** @typedef {import('../kit/events.js').Job} Job */
/** @typedef {{ ready: boolean, seconds: number, languages: { id: string, name: string }[] }} Options */
/** @typedef {'here' | 'browser'} Way */

const LAST = 'veil.dictation';
export const RATE = 16_000; // Samples in a second, as the program on the computer wants them.
const KINDS = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'];
export const NOTHING = () => new VeilError(t('Veil heard no words. Speak a little louder or closer to the microphone.'), 'nothing');

/** The recognition of the browser has no types yet. @type {any} */
export const Recognition = /** @type {any} */ (globalThis).SpeechRecognition || /** @type {any} */ (globalThis).webkitSpeechRecognition;
export const canRecord = () => !!navigator.mediaDevices?.getUserMedia && 'MediaRecorder' in globalThis;

/** What was chosen the last time in this browser. @returns {{ way?: unknown, language?: unknown }} */
function last() {
  try { return Object(JSON.parse(memory.getItem(LAST) || '{}')); } catch { return {}; }
}

/** Why there is no microphone, in words that help. @param {unknown} error */
export function refusal(error) {
  const name = error instanceof DOMException ? error.name : '';
  if (name === 'NotAllowedError' || name === 'SecurityError') return new VeilError(t('The microphone is not allowed for this page. You can allow it next to the address of the page or in the settings of the browser.'), '');
  if (name === 'NotFoundError') return new VeilError(t('This device has no microphone.'), '');
  return new VeilError(t('The microphone could not be used. Another program may be using it.'), '');
}

/** A language as browsers write it, with the country of this browser if that is known. @param {string} language */
export const fullName = language => navigator.languages.find(name => name.toLowerCase().split('-')[0] === language) || { en: 'en-US', es: 'es-ES', pt: 'pt-BR' }[language] || language;

/** What to say while nobody is heard. ``dead`` is a microphone without any sound. @param {'dead' | 'quiet'} why @param {string} [name] of the microphone */
export const unheard = (why, name = '') => (why === 'quiet' ? t('I cannot hear you. Speak a little louder or closer to the microphone.')
  : name ? t`No sound comes from “${name}”. It may be switched off, or your browser uses the wrong microphone.` : t('No sound comes from the microphone. It may be switched off, or your browser uses the wrong one.'));

/** One channel of whole numbers, which is all that is sent. @param {Blob} recording */
export async function samplesOf(recording) {
  const sound = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await recording.arrayBuffer());
  const samples = new Int16Array(sound.length);
  const channels = Array.from({ length: sound.numberOfChannels }, (_, at) => sound.getChannelData(at));
  for (let at = 0; at < samples.length; at += 1) {
    let sum = 0;
    for (const channel of channels) sum += channel[at];
    samples[at] = Math.max(-1, Math.min(1, sum / channels.length)) * 32767;
  }
  return samples;
}

/** Wait for a task of Veil, and say what it does. @param {Job} first @param {{ signal: AbortSignal, say: (state: string) => void }} task @returns {Promise<Job>} */
function finished(first, { signal, say }) {
  return new Promise((resolve, reject) => {
    /** @type {(() => void)[]} */
    const stops = [];
    const end = (/** @type {() => void} */ then) => { stops.forEach(stop => stop()); then(); };
    const look = () => {
      const job = jobs.get(first.id);
      if (!job) return;
      if (job.state === 'queued' || job.current) say(job.current || t('Writing down what you said …'));
      if (isFinished(job)) end(() => resolve(job));
    };
    stops.push(onNews(`job:${first.id}`, look));
    const stop = () => end(() => { void api('/api/jobs/cancel', { id: first.id }).catch(() => {}); reject(new DOMException('', 'AbortError')); });
    signal.addEventListener('abort', stop, { once: true });
    stops.push(() => signal.removeEventListener('abort', stop));
    noteJob(first);
    look(); // It may be done already.
  });
}

/** What went wrong in the recognition of a browser. @param {string} kind */
export function browserProblem(kind) {
  if (kind === 'not-allowed') return refusal(new DOMException('', 'NotAllowedError'));
  if (kind === 'audio-capture') return refusal(new DOMException('', 'NotFoundError'));
  if (kind === 'no-speech') return NOTHING();
  if (kind === 'language-not-supported') return new VeilError(t('This browser does not know the language. Choose another one, or let your computer with Veil listen.'), '');
  return new VeilError(t('This browser could not listen. Many browsers need the internet for that. Let your computer with Veil listen instead.'), '');
}

/** What listens, and in which language: as the last time in this browser, or whatever is there. @param {Options} options @returns {{ way: Way | '', language: string }} */
export function usualEars(options) {
  const before = last();
  return {
    way: before.way === 'browser' && Recognition ? 'browser' : before.way === 'here' && canRecord() ? 'here' : options.ready && canRecord() ? 'here' : '',
    language: typeof before.language === 'string' && /^[a-z]{2,3}$/.test(before.language) ? before.language : LANGUAGE.split('-')[0],
  };
}

/** @param {{ way: Way | '', language: string }} choice */
export function keepEars(choice) { try { memory.setItem(LAST, JSON.stringify(choice)); } catch { /* This browser remembers nothing. */ } }

/** @returns {Promise<Options>} */
export const earOptions = () => api('/api/dictation').catch(() => ({ ready: false, seconds: 60, languages: [] }));

/** Ask for the microphone. It does not hear what this computer says itself, as far as the browser can do that. */
export async function openMicrophone() {
  try { return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false }); } catch (error) { throw refusal(error); }
}

/** @param {MediaStream} stream */
export function createRecorder(stream) {
  const mimeType = KINDS.find(kind => MediaRecorder.isTypeSupported(kind));
  return new MediaRecorder(stream, mimeType ? { mimeType } : {});
}

/** How loud it is, from 0 to 1. @param {AnalyserNode} listener @param {Float32Array<ArrayBuffer>} samples */
export function loudness(listener, samples) {
  listener.getFloatTimeDomainData(samples);
  return Math.sqrt(samples.reduce((sum, one) => sum + one * one, 0) / samples.length);
}

/** Let the computer with Veil write down what was said. @param {Int16Array<ArrayBuffer>} samples @param {{ language: string, signal: AbortSignal, say: (state: string) => void }} task @returns {Promise<string>} */
export async function wordsOf(samples, task) {
  const reply = await upload(`/api/dictation?${new URLSearchParams({ language: task.language })}`, new Blob([samples]), () => {}, task.signal);
  const job = await finished(reply.job, task);
  if (job.state !== 'succeeded') throw new VeilError(job.error || t('Something went wrong. Please try again.'), '');
  return (await api('/api/dictation/words', { job: job.id })).text;
}
