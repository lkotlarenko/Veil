/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A short film that plays on a tile while somebody points at it, with a button for its sound.

import { fill, h, icon } from './dom.js';
import { t } from './i18n.js';

/** @typedef {{ sound: () => boolean, muted: () => boolean, mute: (on: boolean) => void }} FilmSound ``sound`` says whether the films can have any. ``mute`` remembers what somebody wants. */

/**
 * @param {HTMLElement} button the tile @param {string} source @param {FilmSound} options
 * @param {(event: PointerEvent) => void} left the pointer leaves the button for the sound
 */
export function playFilm(button, source, { sound, muted, mute }, left) {
  const video = h('video', { class: 'private moving', loop: true, playsInline: true, disableRemotePlayback: true, tabIndex: -1, 'aria-hidden': 'true' });
  video.muted = !sound() || muted();
  let ended = false;
  const switcher = h('button', { type: 'button', class: 'tile-sound', tabIndex: -1, on: {
    click: (/** @type {Event} */ event) => { event.stopPropagation(); turn(); },
    pointerleave: (/** @type {PointerEvent} */ event) => { if (event.relatedTarget !== button && !button.contains(/** @type {Node | null} */ (event.relatedTarget))) left(event); },
  } });
  const draw = () => {
    const label = video.muted ? t('Sound on') : t('Sound off');
    fill(switcher, icon(video.muted ? 'volume-x' : 'volume-2'));
    switcher.title = label;
    switcher.setAttribute('aria-label', label);
  };
  const turn = () => {
    if (!sound()) return false;
    video.muted = !video.muted;
    mute(video.muted);
    draw();
    return true;
  };
  const begin = () => video.play().catch(() => {
    // Browsers only allow sound after somebody has used the page. Without it, the film always plays.
    if (ended || video.muted) return;
    video.muted = true;
    draw();
    video.play().catch(() => {});
  });
  video.addEventListener('playing', () => {
    if (ended) return;
    video.classList.add('ready');
    button.classList.add('playing');
    // Some browsers say whether there is any sound in it.
    const silent = /** @type {any} */ (video).mozHasAudio === false;
    if (sound() && !silent && !switcher.isConnected) {
      draw();
      switcher.style.transform = button.style.transform;
      switcher.style.marginInlineStart = `calc(${button.style.width} - var(--tap))`;
      button.after(switcher);
    }
  }, { once: true });
  video.addEventListener('error', () => stop(), { once: true });
  const stop = () => {
    if (ended) return;
    ended = true;
    button.classList.remove('playing');
    switcher.remove();
    video.pause();
    video.removeAttribute('src');
    video.load(); // The connection ends at once, so that the next one does not have to wait.
    video.remove();
  };
  video.src = source;
  button.querySelector('.name')?.before(video);
  void begin();
  /** Whether this is the button for the sound. @param {EventTarget | null} target */
  const has = target => target === switcher || switcher.contains(/** @type {Node | null} */ (target));
  return { stop, turn, has };
}
