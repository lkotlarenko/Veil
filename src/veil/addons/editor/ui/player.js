/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plays a film from its parts, turned and cropped as it will be. Nothing is made for this:
// the browser plays the original and jumps over what was cut out.

import { t } from '../../kit/i18n.js';
import { clamp, PLAIN_LOOK, timeOf, totalOf } from './cuts.js';
import { middleFrame } from './edits.js';
import { createFrame } from './frame.js';
import { createDesk } from './sound-desk.js';
import { lookToSend, PLAIN } from './sound-look.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./cuts.js').Source} Source
 * @typedef {import('./cuts.js').Spot} Spot
 */

const LARGE = 1280;
const PAUSE = 120;
/** The end of a part is found a little early, so that nothing behind it is seen. */
const EARLY = 0.015;
/** How often a video that was there already is loaded again, for example after the Wi-Fi was gone for a moment. */
const MORE_TRIES = 2;

/**
 * ``subtitles`` lie over the video while it is watched.
 * ``moved`` learns where the player is, ``played`` whether it plays.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ source: (ref: string) => Source | undefined, moved: (spot: Spot) => void, played: (on: boolean) => void, subtitles: ReturnType<import('../../../web/static/shell/host.js').Host['createSubtitles']>, cropped: (frame: import('./edits.js').Frame) => void }} options
 */
export function createPlayer(host, { source, moved, played, subtitles, cropped }) {
  const { h, icon } = host;
  const video = h('video', { class: 'private', playsInline: true, preload: 'auto', disableRemotePlayback: true, tabIndex: -1, 'aria-hidden': 'true' });
  const canvas = h('canvas', { class: 'private', hidden: true, width: 1, height: 1 });
  const plane = h('div', { class: 'ed-plane' }, video, canvas);
  const cell = h('div', { class: 'ed-cell' }, plane);
  const screen = h('div', { class: 'ed-screen' }, cell, subtitles.element);
  const badge = h('p', { class: 'ed-badge', hidden: true }, t('Before'));
  const note = h('p', { class: 'ed-note small', hidden: true }, t('This browser cannot play this video, so you see single pictures. The result will be fine.'));
  const status = h('div', { class: 'ed-status', role: 'status' });
  const element = h('div', { class: 'ed-stage', tabIndex: 0, role: 'group', 'aria-label': t('Preview') }, h('div', { class: 'ed-picture' }, screen), badge, note, status);

  /** @type {Part[]} */
  let parts = [];
  /** @type {Spot} */
  let spot = { index: 0, at: 0 };
  let together = true;
  let cropping = false;
  let before = false;
  let playing = false;
  /** What is done to the sound of the whole film. */
  let tone = PLAIN;
  const desk = createDesk(video, host.signal);
  let loaded = '';
  /** How often it may still be loaded again. Nobody knows before it was there once. */
  let tries = 0;
  let again = false;
  /** Videos that this browser does not know. @type {Set<string>} */
  const strange = new Set();
  const part = () => /** @type {Part | undefined} */ (parts[spot.index]);

  // --- Where everything is ---

  /** @param {Part} item @returns {{ width: number, height: number, frame: import('./edits.js').Frame }} the size of the whole turned video, and what is used of it */
  const shapeOf = item => {
    const { width, height } = source(item.ref) || { width: 16, height: 9 };
    const look = before ? PLAIN_LOOK : item;
    const [across, down] = look.turn % 180 ? [height, width] : [width, height];
    const whole = before || (cropping && item === part());
    return { width: across, height: down, frame: whole ? [0, 0, 1, 1] : look.crop || (look.ratio ? middleFrame(across / down, look.ratio) : [0, 0, 1, 1]) };
  };
  const frame = createFrame(host, { cropped, aspect: () => { const now = part(); if (!now) return 1; const { width, height } = shapeOf(now); return width / height; } });
  cell.append(frame.element);

  /** @param {HTMLElement} item @param {number} width @param {number} height */
  const size = (item, width, height) => { item.style.width = `${width}px`; item.style.height = `${height}px`; };
  const place = () => {
    const now = part();
    const area = /** @type {HTMLElement} */ (screen.parentElement);
    if (!now || !area.clientWidth) return;
    const { width, height, frame: used } = shapeOf(now);
    const [across, down] = [width * used[2], height * used[3]];
    // A film has the shape of its first part. Others get bars.
    const first = together && !cropping && !before ? shapeOf(parts[0]) : null;
    const [wide, high] = first ? [first.width * first.frame[2], first.height * first.frame[3]] : [across, down];
    const fit = Math.min(area.clientWidth / wide, area.clientHeight / high);
    const scale = Math.min(wide / across, high / down) * fit;
    size(screen, wide * fit, high * fit);
    size(cell, across * scale, down * scale);
    size(plane, width * scale, height * scale);
    plane.style.left = `${-used[0] * width * scale}px`;
    plane.style.top = `${-used[1] * height * scale}px`;
    const look = before ? PLAIN_LOOK : now;
    const lying = look.turn % 180 !== 0;
    for (const item of [video, canvas]) {
      size(item, (lying ? height : width) * scale, (lying ? width : height) * scale);
      item.style.transform = `translate(-50%, -50%) rotate(${look.turn}deg) scaleX(${look.mirror ? -1 : 1})`;
    }
    frame.element.hidden = !cropping || before;
    frame.place(across * scale, down * scale);
    frame.show(now);
  };

  // --- Pictures of videos that cannot be played ---

  let asked = '';
  let timer = 0;
  const askForPicture = () => {
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      const now = part();
      if (!now) return;
      const wanted = { file: now.ref, at: Math.round(spot.at * 1000), edge: LARGE };
      const key = JSON.stringify(wanted);
      if (key === asked) return;
      asked = key;
      try {
        const bitmap = await host.picture('films/frame', wanted);
        if (key === asked) {
          canvas.width = bitmap.width;
          canvas.height = bitmap.height;
          canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
          host.fill(status);
        }
        bitmap.close();
      } catch (error) { if (key === asked) { asked = ''; host.fill(status, icon('triangle-exclamation-point'), h('p', {}, host.explain(error))); } }
    }, PAUSE);
  };

  // --- Playing ---

  /** The newest wish, while the video still looks for an older one. */
  let late = false;
  const seek = () => {
    if (video.readyState < 1) return; // As soon as the video is there.
    if (video.seeking) { late = true; return; }
    late = false;
    if (Math.abs(video.currentTime - spot.at) > 0.001) video.currentTime = spot.at;
  };
  const fade = () => { const at = timeOf(parts, spot); desk.fade(at, totalOf(parts) - at, before ? PLAIN : tone); };
  const sound = () => {
    const now = part();
    if (!now) return;
    const look = before ? PLAIN_LOOK : now;
    video.defaultPlaybackRate = look.speed;
    video.playbackRate = look.speed;
    video.volume = clamp(look.volume / 100, 0, 1);
    // As long as nothing is done to the sound, the browser plays the video by itself.
    if (playing && !before && (look.volume > 100 || Object.keys(lookToSend(tone)).length)) desk.connect();
    desk.build(before ? PLAIN : tone, Math.max(1, look.volume / 100));
    fade();
    video.muted = look.volume === 0;
  };
  const draw = () => {
    const now = part();
    if (!now) return;
    const unknown = strange.has(now.ref);
    video.hidden = unknown;
    canvas.hidden = note.hidden = !unknown;
    if (!unknown && loaded !== now.ref) {
      loaded = now.ref;
      tries = 0;
      again = false;
      host.fill(status, icon('loader-circle', 'spinner'));
      video.src = host.url('films/media', { file: now.ref });
      void subtitles.open(video, now.ref);
    }
    place();
    sound();
    if (unknown) askForPicture(); else seek();
  };
  const pause = () => {
    if (!playing) return;
    playing = false;
    video.pause();
    desk.rest();
    played(false);
  };
  const start = async () => {
    try { await desk.resume(); await video.play(); } catch (error) {
      if (!(error instanceof DOMException) || error.name !== 'NotAllowedError') return; // It was only interrupted.
      // Without a touch or a click, for example with a gamepad, some browsers only play without sound.
      if (!playing || video.error) return;
      video.muted = true;
      try { await video.play(); host.toast(t('Your browser plays without sound until you touch or click the page once.')); } catch { pause(); }
    }
  };
  const step = () => {
    const now = part();
    if (!playing || !now) return;
    if (!video.seeking && video.readyState > 1 && loaded === now.ref) {
      if (video.currentTime >= now.to - EARLY || video.ended) {
        const next = parts[spot.index + 1];
        if (!next) { spot = { index: spot.index, at: now.to }; pause(); moved(spot); return; }
        const goesOn = next.ref === now.ref && Math.abs(next.from - now.to) < 0.001 && !video.ended;
        spot = { index: spot.index + 1, at: next.from };
        if (strange.has(next.ref)) { pause(); draw(); } else if (goesOn) { place(); sound(); } else { draw(); void start(); }
      } else spot = { index: spot.index, at: video.currentTime };
      fade();
      moved(spot);
    }
    if (playing) requestAnimationFrame(step);
  };
  const play = () => {
    const now = part();
    if (!now || playing) return;
    if (strange.has(now.ref)) { host.toast(t('This browser cannot play this video.')); return; }
    if (spot.at >= now.to - 0.05 && spot.index === parts.length - 1) spot = { index: 0, at: parts[0].from };
    else if (spot.at < now.from || spot.at >= now.to) spot = { index: spot.index, at: now.from };
    playing = true;
    played(true);
    draw();
    void start();
    requestAnimationFrame(step);
  };

  video.addEventListener('loadedmetadata', () => { if (!video.videoWidth) { video.dispatchEvent(new Event('error')); return; } sound(); seek(); if (playing) void start(); });
  video.addEventListener('loadeddata', () => { host.fill(status); if (!again) tries = MORE_TRIES; });
  video.addEventListener('seeked', () => { if (late) seek(); });
  video.addEventListener('error', () => {
    if (!loaded) return; // The page let go of it.
    if (tries > 0) { tries -= 1; again = true; video.load(); return; } // It goes on where it was, see loadedmetadata.
    strange.add(loaded);
    loaded = '';
    subtitles.close();
    pause();
    video.removeAttribute('src');
    host.fill(status);
    draw();
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); }, { signal: host.signal });
  new ResizeObserver(place).observe(element);

  return {
    element, play, pause,
    playing: () => playing,
    /** @param {Part[]} next @param {Spot} at @param {{ together: boolean, cropping: boolean, before: boolean, look: typeof PLAIN }} how */
    show: (next, at, how) => {
      parts = next;
      if (cropping && !how.cropping) frame.release();
      ({ together, cropping, before, look: tone } = how);
      if (playing) { spot = { index: at.index, at: spot.at }; place(); sound(); return; }
      spot = at;
      draw();
    },
    /** Let go of the video, so that nothing is loaded any more. */
    close: () => { pause(); loaded = ''; subtitles.close(); video.removeAttribute('src'); video.load(); host.fill(status); },
  };
}
