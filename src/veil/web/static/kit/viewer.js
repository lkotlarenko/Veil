/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows one picture or video after the other, full screen.

import { onAction } from '../input/actions.js';
import { focusables, focusElement } from '../input/focus.js';
import { showModal, toast } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';
import { prefs, setPrefs } from './prefs.js';

/**
 * ``sources`` are tried in order until one works. ``ready`` returns a promise if
 * an item must be loaded first. ``actions`` are more buttons, such as for putting an item somewhere else.
 * @typedef {{ name: string, sources: { url: string, kind: string }[], saved: boolean, download?: string, link?: string }} ViewerItem
 * @typedef {{ count: () => number, item: (index: number) => ViewerItem, need?: (index: number) => void, ready?: (index: number) => Promise<void> | undefined,
 *   save: (index: number) => Promise<void>, actions?: { label: string, icon: string, run: (index: number) => unknown }[], details?: (index: number, close: () => void) => import('./dom.js').Child[] }} ViewerList
 */

const HIDE_AFTER = 3000;
const MAX_ZOOM = 8;
const SKIP_SECONDS = 5;

/** @param {number} seconds */
function clock(seconds) {
  if (!Number.isFinite(seconds)) return '–:––';
  const whole = Math.floor(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = String(whole % 60).padStart(2, '0');
  return minutes < 60 ? `${minutes}:${rest}` : `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${rest}`;
}

/**
 * @param {ViewerList} list
 * @param {number} start
 * @returns {Promise<number>} the last position, when the viewer closes
 */
export async function openViewer(list, start) {
  let index = start;
  /** @type {HTMLImageElement | HTMLVideoElement | null} */
  let media = null;
  const view = { scale: 1, x: 0, y: 0 };
  let hideTimer = 0;
  let slideTimer = 0;
  let sliding = false;

  const area = h('div', { class: 'stage-media', tabIndex: 0, role: 'group', 'aria-label': 'Picture or video', data: { first: '' } });
  const title = h('p', { class: 'grow cut' });
  const position = h('span', { class: 'soft small' });
  /** @param {string} label @param {string} name @param {() => void} onClick @param {boolean} [pressed] */
  const tool = (label, name, onClick, pressed) => button({ label, icon: name, iconOnly: true, onClick, pressed });
  const saveButton = tool('Save', 'star', () => { void save(); }, false);
  const downloadLink = h('a', { class: 'button icon-only', 'aria-label': 'Download', title: 'Download', download: '' }, icon('download'));
  const postLink = h('a', { class: 'button icon-only', 'aria-label': 'Open the original page', title: 'Open the original page', target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'));
  const slideButton = tool('Slideshow', 'circle-play', () => slide(!sliding), false);
  const blurButton = tool('Blur', 'eye-off', () => blur(), prefs.blur);
  const fullButton = tool('Full screen', 'maximize', () => { void toggleFullScreen(); });
  const detailsButton = tool('Details', 'info', () => togglePanel(), false);

  const playButton = tool('Play or pause', 'pause', () => togglePlay());
  const muteButton = tool('Sound', 'volume-2', () => mute(), false);
  const loopButton = tool('Repeat', 'repeat', () => { setPrefs({ loop: !prefs.loop }); applyVideo(); }, prefs.loop);
  const time = h('span', {});
  const seek = h('input', { type: 'range', class: 'range', min: 0, max: 1000, value: 0, 'aria-label': 'Position', on: { input: () => { if (media instanceof HTMLVideoElement && media.duration) media.currentTime = (Number(seek.value) / 1000) * media.duration; } } });
  const volume = h('input', { type: 'range', class: 'range volume', min: 0, max: 100, step: 5, value: prefs.volume * 100, 'aria-label': 'Volume', on: { input: () => { setPrefs({ volume: Number(volume.value) / 100, muted: false }); applyVideo(); } } });
  const videoRow = h('div', { class: 'stage-video', hidden: true }, playButton, time, seek, loopButton, muteButton, volume);

  // A phone has less room, and there two taps or two fingers zoom.
  const zoomButtons = [tool('Zoom out', 'zoom-out', () => zoom(1 / 1.4)), tool('Zoom in', 'zoom-in', () => zoom(1.4))];
  for (const item of [...zoomButtons, fullButton]) item.classList.add('wide-only');

  const stage = h('div', { class: 'stage' }, area,
    h('button', { type: 'button', class: 'button icon-only stage-step previous', tabIndex: -1, 'aria-label': 'Previous', on: { click: () => go(-1) } }, icon('chevron-left')),
    h('button', { type: 'button', class: 'button icon-only stage-step next', tabIndex: -1, 'aria-label': 'Next', on: { click: () => go(1) } }, icon('chevron-right')),
    h('div', { class: 'stage-bar top' }, title, position, blurButton, button({ label: 'Close', icon: 'x', iconOnly: true, onClick: () => dialog.close() })),
    h('div', { class: 'stage-bar' }, videoRow, h('div', { class: 'stage-buttons' },
      tool('Previous', 'chevron-left', () => go(-1)), saveButton, (list.actions || []).map(action => tool(action.label, action.icon, () => action.run(index))), list.details && detailsButton, slideButton,
      zoomButtons, downloadLink, postLink, document.fullscreenEnabled && fullButton, tool('Next', 'chevron-right', () => go(1)))));
  const dialog = h('dialog', { class: 'viewer', 'aria-label': 'Viewer', data: { prompts: 'viewer' } }, stage);

  // --- Showing ---

  const wake = () => {
    stage.classList.remove('quiet');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      const busy = stage.querySelector('.stage-bar :focus, .stage-panel') || stage.querySelector('.stage-bar:hover');
      if (!busy && media && !(media instanceof HTMLVideoElement && media.paused)) stage.classList.add('quiet');
    }, HIDE_AFTER);
  };

  const drop = () => {
    if (media instanceof HTMLVideoElement) { media.pause(); media.removeAttribute('src'); media.load(); }
    media?.remove();
    media = null;
    clearTimeout(slideTimer);
  };

  /** @param {number} next */
  const show = next => {
    index = next;
    const waiting = list.ready?.(index);
    drop();
    if (waiting) {
      fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner')));
      void waiting.then(() => { if (index === next && dialog.open && !media && !list.ready?.(next)) show(next); });
      return;
    }
    const item = list.item(index);
    Object.assign(view, { scale: 1, x: 0, y: 0 });
    title.textContent = item.name;
    position.textContent = `${(index + 1).toLocaleString()} of ${list.count().toLocaleString()}`;
    showSaved(item.saved);
    downloadLink.hidden = !item.download;
    if (item.download) downloadLink.href = item.download;
    postLink.hidden = !item.link;
    if (item.link) postLink.href = item.link;
    load(item, 0);
    drawPanel();
    list.need?.(index + 5);
    wake();
  };

  /** @param {boolean} saved */
  const showSaved = saved => {
    saveButton.setAttribute('aria-pressed', String(saved));
    saveButton.setAttribute('aria-label', saved ? 'Remove from saved' : 'Save');
    saveButton.title = saved ? 'Remove from saved' : 'Save';
    fill(saveButton, icon('star', saved ? 'icon-filled' : ''));
  };

  /** @param {ViewerItem} item @param {number} attempt */
  const load = (item, attempt) => {
    const source = item.sources[attempt];
    const plays = source?.kind === 'video' || source?.kind === 'audio';
    videoRow.hidden = !plays;
    if (!source) {
      media = null;
      const wasVideo = item.sources.at(-1)?.kind === 'video';
      fill(area, h('div', { class: 'empty' }, icon(wasVideo ? 'film' : 'image'),
        h('p', {}, wasVideo ? 'This browser cannot play this video. It probably does not know the format.' : 'This file cannot be shown here. Your browser may not know its format, or it no longer exists.'),
        item.download && h('p', { class: 'small' }, wasVideo ? 'Download it and open it with a video player such as the one of your system.' : 'You can still download it.')));
      if (sliding) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000);
      return;
    }
    const failed = () => { if (media === element) { drop(); load(item, attempt + 1); } };
    const ready = () => {
      if (media !== element) return;
      area.querySelector('.empty')?.remove();
      if (sliding && element instanceof HTMLImageElement) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000);
      prepareNext();
    };
    /** @type {HTMLImageElement | HTMLVideoElement} */
    let element;
    if (plays) {
      const video = h('video', { class: 'private', playsInline: true, preload: 'auto', src: source.url, 'aria-label': item.name, on: {
        error: failed, loadeddata: () => { if (video.videoWidth || source.kind === 'audio') ready(); else failed(); }, // Only the sound can be played.
        timeupdate: showTime, durationchange: showTime,
        play: showPlaying, pause: showPlaying, ended: () => { if (sliding) go(1); },
      } });
      element = video;
      media = video;
      applyVideo();
      // Browsers refuse sound before the first click, but never a silent video.
      video.play().catch(() => { if (media === video && !video.error) { video.muted = true; video.play().catch(() => {}); } });
    } else {
      element = h('img', { class: 'private', alt: item.name, draggable: false, on: { error: failed, load: ready }, src: source.url });
      media = element;
    }
    fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner')));
    area.append(element);
    if (source.kind === 'audio') area.prepend(h('div', { class: 'stage-sound' }, icon('file-music')));
  };

  const prepareNext = () => {
    const source = index + 1 < list.count() ? list.item(index + 1).sources[0] : null;
    if (source?.kind === 'image') new Image().src = source.url;
  };

  /** @param {number} step */
  const go = step => {
    const next = index + step;
    if (next >= 0 && next < list.count()) show(next);
    else if (sliding && list.count()) show(0);
    else { wake(); toast(step > 0 ? 'This is the last one.' : 'This is the first one.'); }
  };

  // --- Video ---

  const applyVideo = () => {
    loopButton.setAttribute('aria-pressed', String(prefs.loop));
    fill(muteButton, icon(prefs.muted || !prefs.volume ? 'volume-x' : 'volume-2'));
    muteButton.setAttribute('aria-pressed', String(prefs.muted));
    if (media instanceof HTMLVideoElement) { media.loop = prefs.loop && !sliding; media.volume = prefs.volume; media.muted = prefs.muted; }
  };
  const mute = () => { setPrefs({ muted: !prefs.muted }); applyVideo(); };
  const showPlaying = () => {
    if (media instanceof HTMLVideoElement) fill(playButton, icon(media.paused ? 'play' : 'pause', 'icon-filled'));
    wake();
  };
  const showTime = () => {
    if (!(media instanceof HTMLVideoElement)) return;
    time.textContent = `${clock(media.currentTime)} / ${clock(media.duration)}`;
    if (media.duration) seek.value = String((media.currentTime / media.duration) * 1000);
  };
  const togglePlay = () => {
    if (!(media instanceof HTMLVideoElement)) return;
    if (media.paused) media.play().catch(() => {}); else media.pause();
  };
  /** @param {number} seconds */
  const skip = seconds => { if (media instanceof HTMLVideoElement && media.duration) { media.currentTime = Math.max(0, Math.min(media.duration, media.currentTime + seconds)); wake(); } };

  // --- Buttons ---

  const save = async () => {
    const mine = index;
    try { await list.save(mine); } catch (error) { toast(explain(error), { problem: true }); return; }
    const { saved } = list.item(mine);
    if (mine === index) showSaved(saved);
    toast(saved ? 'Saved.' : 'Removed from saved.');
  };
  /** @param {boolean} on */
  const slide = on => {
    sliding = on;
    slideButton.setAttribute('aria-pressed', String(on));
    clearTimeout(slideTimer);
    applyVideo();
    if (on) { toast(`Slideshow: every ${prefs.slideSeconds} seconds.`); if (media instanceof HTMLImageElement || !media) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000); }
  };
  const blur = () => { setPrefs({ blur: !prefs.blur }); blurButton.setAttribute('aria-pressed', String(prefs.blur)); };
  const toggleFullScreen = async () => {
    try { if (document.fullscreenElement) await document.exitFullscreen(); else await stage.requestFullscreen(); } catch { /* Refused by the browser. */ }
  };

  const panel = h('aside', { class: 'stage-panel', 'aria-label': 'Details' });
  const drawPanel = () => {
    if (!panel.isConnected || !list.details) return;
    const inside = panel.contains(document.activeElement);
    fill(panel, h('div', { class: 'dialog-head' }, h('h2', {}, 'Details'), button({ label: 'Close details', icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => togglePanel() })),
      h('div', { class: 'dialog-body' }, h('p', { class: 'grow' }, list.item(index).name), list.details(index, () => dialog.close()), slideChoice()));
    if (inside) panel.querySelector('button')?.focus();
  };
  const slideChoice = () => {
    const range = h('input', { type: 'range', class: 'range', min: 2, max: 30, value: prefs.slideSeconds, on: { input: () => { setPrefs({ slideSeconds: Number(range.value) }); label.textContent = text(); } } });
    const text = () => `Slideshow: ${prefs.slideSeconds} seconds for each picture`;
    const label = h('span', { class: 'label' }, text());
    return h('label', { class: 'field' }, label, range);
  };
  const togglePanel = () => {
    if (!list.details) return;
    const open = !panel.isConnected;
    detailsButton.setAttribute('aria-pressed', String(open));
    if (open) { stage.append(panel); drawPanel(); panel.querySelector('button')?.focus(); } else { panel.remove(); area.focus(); }
    wake();
  };

  // --- Zoom and gestures ---

  const place = () => {
    if (!media) return;
    const limitX = ((view.scale - 1) * area.clientWidth) / 2;
    const limitY = ((view.scale - 1) * area.clientHeight) / 2;
    view.x = Math.max(-limitX, Math.min(limitX, view.x));
    view.y = Math.max(-limitY, Math.min(limitY, view.y));
    media.style.transform = view.scale === 1 ? '' : `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
  };
  /** Zoom around a point. @param {number} factor @param {number} [clientX] @param {number} [clientY] */
  const zoom = (factor, clientX, clientY) => {
    const box = area.getBoundingClientRect();
    const x = clientX === undefined ? 0 : clientX - box.left - box.width / 2;
    const y = clientY === undefined ? 0 : clientY - box.top - box.height / 2;
    const scale = Math.max(1, Math.min(MAX_ZOOM, view.scale * factor));
    const real = scale / view.scale;
    view.x = x - (x - view.x) * real;
    view.y = y - (y - view.y) * real;
    view.scale = scale < 1.02 ? 1 : scale;
    place();
    wake();
  };

  /** @type {Map<number, { x: number, y: number }>} */
  const fingers = new Map();
  let startPoint = { x: 0, y: 0, time: 0 };
  let moved = false;
  let lastTap = 0;
  const spread = () => {
    const [a, b] = [...fingers.values()];
    return { distance: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  };
  area.addEventListener('pointerdown', event => {
    if (event.button) return;
    area.setPointerCapture(event.pointerId);
    fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (fingers.size === 1) { startPoint = { x: event.clientX, y: event.clientY, time: event.timeStamp }; moved = false; }
  });
  area.addEventListener('pointermove', event => {
    const finger = fingers.get(event.pointerId);
    if (!finger) return;
    const before = fingers.size === 2 ? spread() : null;
    const dx = event.clientX - finger.x;
    const dy = event.clientY - finger.y;
    fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (Math.hypot(event.clientX - startPoint.x, event.clientY - startPoint.y) > 10) moved = true;
    if (before) {
      const now = spread();
      moved = true;
      view.x += now.x - before.x;
      view.y += now.y - before.y;
      zoom(now.distance / Math.max(1, before.distance), now.x, now.y);
    } else if (view.scale > 1) { view.x += dx; view.y += dy; place(); }
  });
  /** @param {PointerEvent} event */
  const lift = event => {
    if (!fingers.delete(event.pointerId) || fingers.size) return;
    const dx = event.clientX - startPoint.x;
    const dy = event.clientY - startPoint.y;
    if (event.type === 'pointercancel') return;
    if (moved) {
      if (view.scale > 1 || event.timeStamp - startPoint.time > 800) return;
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1);
      else if (dy > 110 && dy > Math.abs(dx) * 1.5) dialog.close();
      return;
    }
    if (event.timeStamp - lastTap < 300) {
      lastTap = 0;
      if (view.scale > 1) zoom(0); else zoom(2.5, event.clientX, event.clientY);
      return;
    }
    lastTap = event.timeStamp;
    if (event.pointerType === 'mouse' && media instanceof HTMLVideoElement) togglePlay();
    else if (stage.classList.contains('quiet')) wake();
    else { clearTimeout(hideTimer); stage.classList.add('quiet'); }
  };
  area.addEventListener('pointerup', lift);
  area.addEventListener('pointercancel', lift);
  area.addEventListener('wheel', event => { event.preventDefault(); zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX, event.clientY); }, { passive: false });
  stage.addEventListener('pointermove', event => { if (event.pointerType === 'mouse') wake(); });

  // --- Keys and gamepad ---

  onAction(dialog, ({ action, x, y, repeated }) => {
    wake();
    const onStage = document.activeElement === area || document.activeElement === dialog;
    const isVideo = media instanceof HTMLVideoElement;
    if (action === 'back') { if (panel.isConnected) { togglePanel(); return true; } return false; }
    if (action === 'extra') { void save(); return true; }
    if (action === 'search') { togglePanel(); return true; }
    if (action === 'zoomIn' || action === 'zoomOut') { if (isVideo) skip(action === 'zoomIn' ? SKIP_SECONDS : -SKIP_SECONDS); else zoom(action === 'zoomIn' ? 1.25 : 0.8); return true; }
    if (action === 'pan') { view.x -= x * 18; view.y -= y * 18; place(); return true; }
    if (action === 'prevTab' || action === 'nextTab') { if (!repeated) go(action === 'nextTab' ? 1 : -1); return true; }
    if (!onStage) {
      if (action !== 'up' || panel.contains(document.activeElement)) return false;
      const active = document.activeElement;
      if (active === seek || videoRow.hidden) { area.focus(); return true; }
      if (videoRow.contains(active)) { area.focus(); return true; }
      return false;
    }
    if (action === 'confirm') { if (isVideo) togglePlay(); else if (view.scale > 1) zoom(0); else zoom(2.5); return true; }
    if (action === 'left' || action === 'right') { go(action === 'right' ? 1 : -1); return true; }
    if (action === 'down' || action === 'up') {
      const target = panel.isConnected ? focusables(panel)[0] : action === 'down' ? (isVideo ? playButton : saveButton) : null;
      if (target) focusElement(target);
      return true;
    }
    return false;
  });
  dialog.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const target = /** @type {HTMLElement} */ (event.target);
    const key = event.key.toLowerCase();
    const actions = /** @type {Record<string, () => void>} */ ({ s: () => { void save(); }, i: togglePanel, b: blur, f: () => { void toggleFullScreen(); }, m: mute });
    if (actions[key] && !event.repeat) actions[key]();
    else if (target !== area) return;
    else if (key === ' ' || key === 'enter') { if (media instanceof HTMLVideoElement) togglePlay(); else if (key === ' ') slide(!sliding); else zoom(view.scale > 1 ? 0 : 2.5); }
    else if (key === 'home') show(0);
    else return;
    event.preventDefault();
    wake();
  });
  dialog.addEventListener('focusin', wake);
  dialog.addEventListener('cancel', event => { if (panel.isConnected) { event.preventDefault(); togglePanel(); } });

  const closed = showModal(dialog);
  show(start);
  await closed;
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  drop();
  clearTimeout(hideTimer);
  clearTimeout(slideTimer);
  return index;
}
