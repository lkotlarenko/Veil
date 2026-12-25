/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plays a sound. The controls of the browser look different everywhere and do not work with a gamepad.

import { t } from '../../kit/i18n.js';

const STEP = 5; // Seconds of one press of a direction button.

/** @param {number} seconds */
export function clock(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const [hours, minutes, rest] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, String(whole % 60).padStart(2, '0')];
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

/** @typedef {{ element: HTMLElement, play: HTMLButtonElement, stop: () => void }} Player */

/**
 * ``started`` is called before it plays, so that only one sound is heard. Nothing is loaded before somebody wants to hear it.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ name: string, url: string, seconds: number, started?: () => void }} sound
 * @returns {Player}
 */
export function createPlayer(host, { name, url, seconds, started = () => {} }) {
  const { h, fill, icon } = host;
  const audio = h('audio', { preload: 'none', src: url });
  const time = h('span', { class: 'soft small notes-time' });
  const place = h('input', { type: 'range', class: 'range', min: 0, max: Math.max(1, seconds), step: 0.1, value: 0, 'aria-label': t`Position in ${name}` });
  let moving = false; // Somebody moves the slider right now.
  const play = h('button', { type: 'button', class: 'button icon-only', on: { click: () => {
    if (!audio.paused) { audio.pause(); return; }
    started();
    audio.play().catch(error => { if (error.name !== 'AbortError') host.toast(t('This sound cannot be played right now. Please try again.'), { problem: true }); });
  } } });
  const draw = () => {
    const now = moving ? Number(place.value) : audio.currentTime;
    if (!moving) place.value = String(now);
    fill(time, `${clock(now)} / ${clock(seconds)}`);
    place.setAttribute('aria-valuetext', t`${clock(now)} of ${clock(seconds)}`);
  };
  const state = () => {
    const label = `${audio.paused ? t('Play') : t('Pause')}: ${name}`;
    fill(play, icon(audio.paused ? 'play' : 'pause'));
    play.setAttribute('aria-label', label);
    play.title = audio.paused ? t('Play') : t('Pause');
    draw();
  };
  /** @param {number} seconds */
  const jump = seconds => {
    // Without a start, the browser knows nothing yet. It remembers the place until then.
    if (audio.readyState === 0) audio.load();
    audio.currentTime = seconds;
  };
  place.addEventListener('input', () => { moving = true; draw(); });
  place.addEventListener('change', () => { moving = false; jump(Number(place.value)); draw(); });
  host.onAction(place, ({ action }) => {
    if (action === 'confirm') { play.click(); return true; }
    const step = action === 'left' ? -STEP : action === 'right' ? STEP : 0;
    if (!step) return false;
    // At the beginning, left leads to the button.
    if (step < 0 && Number(place.value) <= 0) { host.focusElement(play); return true; }
    place.value = String(Math.max(0, Math.min(seconds, Number(place.value) + step)));
    jump(Number(place.value));
    draw();
    return true;
  });
  for (const news of ['play', 'pause', 'ended']) audio.addEventListener(news, state);
  audio.addEventListener('timeupdate', draw);
  state();
  const element = h('div', { class: 'notes-player' }, h('span', { class: 'cut' }, name), play, place, time);
  return { element, play, stop: () => audio.pause() };
}
