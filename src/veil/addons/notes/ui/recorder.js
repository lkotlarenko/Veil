/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Records a voice memo with the microphone of this device. Until it is saved, it is only in this browser.

import { LOCALE, t } from '../../kit/i18n.js';
import { clock, createPlayer } from './player.js';

const LONGEST = 4 * 3600; // Seconds.
const TICK = 100; // Milliseconds between two looks at how loud it is, only while something is recorded.
const BARS = 40;
const KINDS = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'];
const ELSE = t('You can still add a sound file.');

/** Why there is no microphone, in words that help. @param {unknown} error */
function refusal(error) {
  const name = error instanceof DOMException ? error.name : '';
  if (name === 'NotAllowedError' || name === 'SecurityError') return t`The microphone is not allowed for this page. You can allow it next to the address of the page or in the settings of the browser. ${ELSE}`;
  if (name === 'NotFoundError') return t`This device has no microphone. ${ELSE}`;
  return t`The microphone could not be used. Another program may be using it. ${ELSE}`;
}

/**
 * Record something and listen to it. Returns null if nothing should be kept.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @returns {Promise<File | null>}
 */
export async function record(host) {
  const { h, fill, button, icon } = host;
  if (!navigator.mediaDevices?.getUserMedia || !('MediaRecorder' in window)) {
    const dialog = host.openDialog({ title: t('No recording here yet'), content: [
      h('p', {}, isSecureContext ? t`This browser cannot record sound. ${ELSE}` : t`Browsers only allow the microphone on pages that they trust, and this device does not trust the certificate of Veil yet. The settings show how to change that once. ${ELSE}`),
      !isSecureContext && h('div', { class: 'dialog-actions' }, h('a', { class: 'button', href: '#/settings/security', on: { click: () => dialog.close() } }, t('Open the settings')))] });
    await dialog.closed;
    return null;
  }
  /** @type {MediaStream} */
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false }); } catch (error) { host.toast(refusal(error), { problem: true }); return null; }

  const mimeType = KINDS.find(kind => MediaRecorder.isTypeSupported(kind));
  /** @type {MediaRecorder} */
  let recorder;
  try { recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 64_000 }); } catch (error) {
    for (const track of stream.getTracks()) track.stop(); // Never keep the microphone without a recording.
    host.toast(refusal(error), { problem: true });
    return null;
  }
  /** @type {Blob[]} */
  const parts = [];
  recorder.addEventListener('dataavailable', event => { if (event.data.size) parts.push(event.data); });
  const sound = new AudioContext();
  const listener = sound.createAnalyser();
  listener.fftSize = 1024;
  sound.createMediaStreamSource(stream).connect(listener);
  const samples = new Uint8Array(listener.fftSize);

  /** @type {File | null} */
  let result = null;
  let seconds = 0;
  let before = performance.now();
  /** @type {number | undefined} */
  let timer;
  let url = '';
  let asking = false;
  /** @type {import('./player.js').Player | null} */
  let player = null;
  /** Keeps the display on, because many phones stop a recording in the dark. @type {{ release: () => Promise<void> } | null} */
  let awake = null;

  const time = h('p', { class: 'notes-clock', role: 'timer' }, clock(0));
  const levels = Array.from({ length: BARS }, () => h('span'));
  const bars = h('div', { class: 'notes-levels', 'aria-hidden': 'true' }, levels);
  const state = h('p', { class: 'soft row notes-state', role: 'status' });
  const body = h('div', { class: 'dialog-body fill' });
  const heading = h('h2', { id: 'notes-recorder' }, t('Recording'));
  const element = h('dialog', { class: 'dialog', 'aria-labelledby': 'notes-recorder', data: { locked: '' } },
    h('div', { class: 'dialog-head' }, heading, button({ label: t('Close'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void leave(); } })), body);

  const measure = () => {
    const now = performance.now();
    seconds += (now - before) / 1000;
    before = now;
    listener.getByteTimeDomainData(samples);
    let loudest = 0;
    for (const sample of samples) loudest = Math.max(loudest, Math.abs(sample - 128) / 128);
    const oldest = /** @type {HTMLElement} */ (bars.firstElementChild);
    oldest.style.setProperty('--level', String(Math.min(1, Math.sqrt(loudest))));
    bars.append(oldest);
    fill(time, clock(seconds));
    if (seconds >= LONGEST) { finish(); host.toast(t`A recording can be ${LONGEST / 3600} hours long. This one is complete.`); }
  };
  const listen = () => { before = performance.now(); timer = window.setInterval(measure, TICK); };
  const rest = () => { clearInterval(timer); timer = undefined; };
  /** Let go of the microphone. */
  const release = () => {
    rest();
    for (const track of stream.getTracks()) track.stop();
    if (sound.state !== 'closed') void sound.close();
    void awake?.release().catch(() => {});
    awake = null;
  };
  const finish = () => {
    if (recorder.state === 'inactive') return;
    if (recorder.state === 'recording') measure();
    rest();
    recorder.stop();
  };
  const pause = button({ label: t('Pause'), icon: 'pause', onClick: () => {
    if (recorder.state === 'recording') { measure(); rest(); recorder.pause(); } else if (recorder.state === 'paused') { recorder.resume(); listen(); }
    draw();
  } });
  const draw = () => {
    const paused = recorder.state === 'paused';
    fill(state, h('span', { class: `notes-dot${paused ? ' paused' : ''}` }), paused ? t('Paused') : t('Recording'));
    fill(pause, icon(paused ? 'mic' : 'pause'), paused ? t('Continue') : t('Pause'));
  };
  const away = async () => { if (await host.ask({ title: t('Delete this recording?'), text: t('It was not saved yet. This cannot be undone.'), confirm: t('Delete') })) element.close(); };
  /** Close, but never lose a recording by accident. */
  const leave = async () => {
    if (asking) return;
    asking = true;
    if (seconds < 1) element.close(); else await away();
    asking = false;
  };
  const review = () => {
    const blob = new Blob(parts, { type: recorder.mimeType });
    release();
    if (!element.open) return;
    if (!blob.size) { host.toast(t('Nothing was recorded. Please try again.'), { problem: true }); element.close(); return; }
    url = URL.createObjectURL(blob);
    const now = new Date();
    const name = host.textField({ label: t('Name'), maxLength: 80, autocapitalize: 'sentences', value: t`Voice memo ${now.toLocaleDateString(LOCALE, { dateStyle: 'medium' })} ${String(now.getHours()).padStart(2, '0')}.${String(now.getMinutes()).padStart(2, '0')}` });
    player = createPlayer(host, { name: t('Your recording'), url, seconds });
    fill(heading, t('Listen to it'));
    const save = button({ label: t('Save'), icon: 'check', kind: 'primary', onClick: () => { result = new File([blob], name.input.value.trim() || t('Voice memo'), { type: blob.type }); element.close(); } });
    fill(body, player.element, name.element, h('div', { class: 'dialog-actions' }, button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: () => { void leave(); } }), save));
    save.focus();
  };
  recorder.addEventListener('stop', review);
  // A headset can be unplugged, and a phone call can take the microphone away.
  for (const track of stream.getTracks()) track.addEventListener('ended', finish);

  const done = button({ label: t('Done'), icon: 'square', kind: 'primary', first: true, onClick: finish });
  fill(body, h('div', { class: 'notes-recorder' }, state, time, bars), h('div', { class: 'dialog-actions' }, pause, done));
  element.addEventListener('cancel', event => { event.preventDefault(); void leave(); });
  element.addEventListener('keydown', event => { if (event.key === 'Escape') { event.preventDefault(); void leave(); } }); // Browsers close a dialog at the second press, whatever it says.
  const warn = (/** @type {BeforeUnloadEvent} */ event) => event.preventDefault();
  addEventListener('beforeunload', warn);
  recorder.start(1000);
  listen();
  draw();
  void navigator.wakeLock?.request('screen').then(lock => { if (recorder.state === 'inactive') void lock.release(); else awake = lock; }).catch(() => {});
  await host.showModal(element, { dismissible: false });
  removeEventListener('beforeunload', warn);
  /** @type {import('./player.js').Player | null} */ (player)?.stop();
  if (recorder.state !== 'inactive') recorder.stop();
  release();
  if (url) URL.revokeObjectURL(url);
  return result;
}
